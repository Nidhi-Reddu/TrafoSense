import math
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models import (AuditLog, Alert, SensorReading, Transformer, Prediction, aware, utcnow)


def audit(db: Session, user, action, entity="", detail=None, ip=""):
    db.add(AuditLog(user_id=getattr(user, "id", None), action=action, entity=entity, detail=detail or {}, ip=ip))
    db.commit()


def thresholds(t: Transformer) -> dict:
    return {**settings.DEFAULT_THRESHOLDS, **(t.thresholds or {})}


def rated_current(kva, volts):
    return round(kva * 1000 / (math.sqrt(3) * volts), 2) if kva and volts else None


def latest_reading(db, tid):
    return (db.query(SensorReading).filter_by(transformer_id=tid)
            .order_by(SensorReading.device_timestamp.desc()).first())


def comm_status(db, t: Transformer, now=None) -> dict:
    """ONLINE / STALE / OFFLINE / SENSOR_ERROR / NO_DATA / DEMO. Demo samples are never ONLINE."""
    now = now or utcnow()
    r = latest_reading(db, t.id)
    if not r:
        return {"status": "NO_DATA", "last_reading_at": None, "age_seconds": None, "source": None}
    if r.is_demo:
        return {"status": "DEMO", "last_reading_at": aware(r.device_timestamp), "age_seconds": None, "source": "DEMO_SAMPLE"}
    age = (now - aware(r.received_at)).total_seconds()
    if age <= settings.ONLINE_SECONDS:
        st = "ONLINE"
    elif age <= settings.STALE_SECONDS:
        st = "STALE"
    else:
        st = "OFFLINE"
    if r.sensor_status == "ERROR" and st == "ONLINE":
        st = "SENSOR_ERROR"
    since = now - timedelta(hours=1)
    n = db.query(SensorReading).filter(SensorReading.transformer_id == t.id, SensorReading.received_at >= since,
                                       SensorReading.is_demo == False).count()  # noqa
    expected = int(3600 / max(t.expected_interval_s or 60, 1))
    delayed = db.query(SensorReading).filter(SensorReading.transformer_id == t.id, SensorReading.received_at >= now - timedelta(hours=24),
                                             SensorReading.delay_seconds > settings.ONLINE_SECONDS,
                                             SensorReading.is_demo == False).count()  # noqa
    return {"status": st, "last_reading_at": aware(r.device_timestamp), "last_received_at": aware(r.received_at),
            "age_seconds": round(age), "source": "ESP32_LIVE", "readings_last_hour": n,
            "expected_last_hour": expected, "missing_last_hour_estimate": max(expected - n, 0),
            "delayed_readings_24h": delayed}


def phase_stats(r: SensorReading):
    cur = [x for x in (r.i_r, r.i_y, r.i_b) if x is not None]
    imb = None
    if len(cur) == 3 and sum(cur) > 0:
        avg = sum(cur) / 3
        imb = round(max(abs(c - avg) for c in cur) / avg * 100, 2)
    return imb


def health_indicator(db, t: Transformer, r: SensorReading | None) -> dict:
    """RULE_BASED_V1: documented in docs/ML_DOCUMENTATION.md. NOT a model output."""
    if not r or r.sensor_status == "ERROR" or r.temperature is None:
        return {"score": None, "status": "NO_DATA", "method": "RULE_BASED_V1", "components": {}}
    th = thresholds(t)
    comp = {}
    # temperature: 0 below warn, up to 40 at critical
    span = max(th["temp_critical"] - th["temp_warn"], 1e-6)
    comp["temperature"] = round(min(max((r.temperature - th["temp_warn"]) / span, 0), 1) * 30 + (10 if r.temperature >= th["temp_critical"] else 0), 1)
    if r.loading_pct is not None:  # 0 up to 80%, 25 at critical loading
        comp["loading"] = round(min(max((r.loading_pct - 80) / max(th["loading_critical"] - 80, 1), 0), 1) * 25, 1)
    imb = phase_stats(r)
    if imb is not None:
        comp["current_imbalance"] = round(min(max((imb - 5) / max(th["imbalance_critical"] - 5, 1), 0), 1) * 15, 1)
    dev = voltage_dev(r, th)
    if dev is not None:
        comp["voltage"] = round(min(max((dev - 5) / max(th["voltage_dev_critical"] - 5, 1), 0), 1) * 15, 1)
    if r.oil_level == "LOW" or (r.oil_level_percent is not None and r.oil_level_percent < 20):
        comp["oil_level"] = 15.0
    score = max(0.0, round(100 - sum(comp.values()), 1))
    status = "HEALTHY" if score >= 80 else "WARNING" if score >= 50 else "CRITICAL"
    return {"score": score, "status": status, "method": "RULE_BASED_V1", "components": comp}


def voltage_dev(r, th):
    nominal_ll = th["voltage_nominal_ll"]
    devs = []
    for v in (r.v_ry, r.v_yb, r.v_br):
        if v is not None:
            devs.append(abs(v - nominal_ll) / nominal_ll * 100)
    for v in (r.v_rn, r.v_yn, r.v_bn):
        if v is not None:
            n = nominal_ll / math.sqrt(3)
            devs.append(abs(v - n) / n * 100)
    return round(max(devs), 2) if devs else None


def raise_alert(db, t, alert_type, severity, desc, value=None, source="ESP32_LIVE", demo=False):
    """One open alert per (transformer, type); repeat detections only refresh last_seen_at / severity."""
    a = (db.query(Alert).filter(Alert.transformer_id == t.id, Alert.alert_type == alert_type,
                                Alert.status.in_(("OPEN", "ACKNOWLEDGED")), Alert.is_demo == demo).first())
    if a:
        a.last_seen_at = utcnow(); a.value = value; a.description = desc
        if severity == "CRITICAL":
            a.severity = "CRITICAL"
        return a
    a = Alert(transformer_id=t.id, alert_type=alert_type, severity=severity, description=desc, value=value,
              data_source=source, is_demo=demo)
    db.add(a)
    return a


def evaluate_reading(db, t: Transformer, r: SensorReading):
    """Threshold alerts from ACTUAL incoming ESP32 measurements (never for demo/stale/delayed data)."""
    if r.is_demo or (r.delay_seconds or 0) > settings.STALE_SECONDS:
        return []
    th = thresholds(t); out = []
    if r.sensor_status == "ERROR":
        out.append(raise_alert(db, t, "SENSOR_COMM_FAILURE", "WARNING", "Device reported sensor_status=ERROR"))
    if r.temperature is not None:
        if r.temperature >= th["temp_critical"]:
            out.append(raise_alert(db, t, "HIGH_TEMPERATURE", "CRITICAL", f"Temperature {r.temperature} °C ≥ {th['temp_critical']} °C", r.temperature))
        elif r.temperature >= th["temp_warn"]:
            out.append(raise_alert(db, t, "HIGH_TEMPERATURE", "WARNING", f"Temperature {r.temperature} °C ≥ {th['temp_warn']} °C", r.temperature))
    if r.loading_pct is not None:
        if r.loading_pct >= th["loading_critical"]:
            out.append(raise_alert(db, t, "OVERLOADING", "CRITICAL", f"Loading {r.loading_pct:.1f}% ≥ {th['loading_critical']}%", r.loading_pct))
        elif r.loading_pct >= th["loading_warn"]:
            out.append(raise_alert(db, t, "OVERLOADING", "WARNING", f"Loading {r.loading_pct:.1f}% ≥ {th['loading_warn']}%", r.loading_pct))
    dev = voltage_dev(r, th)
    if dev is not None:
        if dev >= th["voltage_dev_critical"]:
            out.append(raise_alert(db, t, "ABNORMAL_VOLTAGE", "CRITICAL", f"Voltage deviation {dev}% ≥ {th['voltage_dev_critical']}%", dev))
        elif dev >= th["voltage_dev_warn"]:
            out.append(raise_alert(db, t, "ABNORMAL_VOLTAGE", "WARNING", f"Voltage deviation {dev}% ≥ {th['voltage_dev_warn']}%", dev))
    imb = phase_stats(r)
    if imb is not None:
        if imb >= th["imbalance_critical"]:
            out.append(raise_alert(db, t, "CURRENT_IMBALANCE", "CRITICAL", f"Current imbalance {imb}% ≥ {th['imbalance_critical']}%", imb))
        elif imb >= th["imbalance_warn"]:
            out.append(raise_alert(db, t, "CURRENT_IMBALANCE", "WARNING", f"Current imbalance {imb}% ≥ {th['imbalance_warn']}%", imb))
    if r.oil_level == "LOW" or (r.oil_level_percent is not None and r.oil_level_percent < 20):
        out.append(raise_alert(db, t, "LOW_OIL_LEVEL", "WARNING", "Oil level reported LOW" if r.oil_level == "LOW" else f"Oil level {r.oil_level_percent}% < 20%", r.oil_level_percent))
    db.commit()
    return out


def check_comm_failures(db):
    """Run periodically: raise SENSOR_COMM_FAILURE for transformers whose live device went OFFLINE."""
    n = 0
    for t in db.query(Transformer).filter_by(is_demo=False).all():
        cs = comm_status(db, t)
        if cs["status"] == "OFFLINE":
            raise_alert(db, t, "SENSOR_COMM_FAILURE", "WARNING",
                        f"No valid reading for {cs['age_seconds']} s (last received {cs.get('last_received_at')})", cs["age_seconds"])
            n += 1
    db.commit()
    return n


RECS = {
    "HIGH_TEMPERATURE": "Inspect abnormal temperature trends; check cooling, oil condition and loading.",
    "OVERLOADING": "Review load on the transformer; consider load transfer or capacity upgrade.",
    "ABNORMAL_VOLTAGE": "Investigate abnormal voltage readings; check tap changer and supply side.",
    "CURRENT_IMBALANCE": "Check phase-wise loading imbalance; rebalance feeders/consumers.",
    "LOW_OIL_LEVEL": "Inspect oil-level abnormalities; check for leaks and top-up as required.",
    "SENSOR_COMM_FAILURE": "Inspect sensor node, power supply and 4G/network connectivity.",
}


def rule_recommendations(db, t):
    """Recommendations derived ONLY from currently open alerts (documented engineering rules)."""
    alerts = db.query(Alert).filter(Alert.transformer_id == t.id, Alert.status != "RESOLVED").all()
    return [{"source": "RULE_BASED", "alert_type": a.alert_type, "severity": a.severity,
             "action": RECS.get(a.alert_type, "Schedule transformer inspection.")} for a in alerts]


def latest_real_prediction(db, tid):
    return (db.query(Prediction).filter(Prediction.transformer_id == tid, Prediction.status == "PREDICTED")
            .order_by(Prediction.created_at.desc()).first())
