import os, tempfile
from datetime import datetime, timezone, timedelta
d = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{d}/t.db", SECRET_KEY="x" * 40, SEED_ADMIN_PASSWORD="Admin#Pass12345", DEMO_MODE="true",
                  ENABLE_BACKGROUND="false", PRIVATE_DATA_DIR=f"{d}/priv", MODEL_ARTIFACT_DIR=f"{d}/art")
import pytest
from fastapi.testclient import TestClient
from app.main import app

P = "/api/v1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as c:
        yield c


def hdr(c, ident="admin", pw="Admin#Pass12345"):
    r = c.post(f"{P}/auth/login", json={"identifier": ident, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def now(offset=0):
    return (datetime.now(timezone.utc) - timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")


def payload(ts=None, **kw):
    p = {"transformer_id": "TR-001", "timestamp": ts or now(), "temperature": 65.5, "current": {"R": 28.4, "Y": 27.9, "B": 29.1},
         "voltage": {"RY": 433, "YB": 432, "BR": 434}, "oil_level": "NORMAL", "sensor_status": "ONLINE"}
    p.update(kw); return p


def test_auth_and_roles(c):
    assert c.post(f"{P}/auth/login", json={"identifier": "admin", "password": "bad"}).status_code == 401
    assert c.get(f"{P}/auth/me").status_code == 401
    h = hdr(c)
    assert c.get(f"{P}/auth/me", headers=h).json()["role"] == "ADMIN"
    r = c.post(f"{P}/users", headers=h, json={"email": "v@x.com", "full_name": "V", "password": "Viewer#Pass123", "role": "VIEWER"})
    assert r.status_code == 201
    hv = hdr(c, "v@x.com", "Viewer#Pass123")
    assert c.post(f"{P}/transformers", headers=hv, json={"code": "ZZ-1"}).status_code == 403
    assert c.post(f"{P}/alerts/1/acknowledge", headers=hv).status_code == 403
    assert c.post(f"{P}/auth/logout", headers=hv).status_code == 200
    assert c.get(f"{P}/auth/me", headers=hv).status_code == 401  # revoked


def test_esp32_ingestion(c):
    h = hdr(c)
    assert c.post(f"{P}/transformers", headers=h, json={"code": "TR-001", "location": "Cuttack", "capacity_kva": 100}).status_code == 201
    key = c.post(f"{P}/transformers/TR-001/device-key", headers=h).json()["device_key"]
    dk = {"X-Device-Key": key}
    assert c.post(f"{P}/sensors/readings", json=payload()).status_code == 422          # no key
    assert c.post(f"{P}/sensors/readings", headers={"X-Device-Key": "nope"}, json=payload()).status_code == 401
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(transformer_id="TR-999")).status_code == 403
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(temperature=999)).status_code == 422   # out of range
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(ts="2026-12-21T12:00:00")).status_code == 422  # naive ts
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(ts="2099-01-01T00:00:00Z")).status_code == 422  # future
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(foo=1)).status_code == 422  # unknown field
    ts = now(5)
    r = c.post(f"{P}/sensors/readings", headers=dk, json=payload(ts))
    assert r.status_code == 200 and r.json()["success"] and not r.json()["duplicate"]
    assert c.post(f"{P}/sensors/readings", headers=dk, json=payload(ts)).json()["duplicate"] is True
    lat = c.get(f"{P}/sensors/latest/TR-001", headers=h).json()
    assert lat["is_live"] and lat["reading"]["source"] == "ESP32_LIVE" and lat["reading"]["loading_pct"] is not None
    assert c.get(f"{P}/sensors/status/TR-001", headers=h).json()["status"] == "ONLINE"


def test_alerts_from_real_readings_and_stale(c):
    h = hdr(c); dk = {"X-Device-Key": c.post(f"{P}/transformers/TR-001/device-key", headers=h).json()["device_key"]}
    r = c.post(f"{P}/sensors/readings", headers=dk, json=payload(now(2), temperature=95, oil_level="LOW"))
    assert r.status_code == 200
    al = [a for a in c.get(f"{P}/alerts?transformer_id=TR-001", headers=h).json()["items"]]
    types = {a["alert_type"] for a in al}
    assert {"HIGH_TEMPERATURE", "LOW_OIL_LEVEL"} <= types and all(not a["is_demo"] for a in al)
    a = al[0]
    assert c.post(f"{P}/alerts/{a['id']}/acknowledge", headers=h).json()["status"] == "ACKNOWLEDGED"
    assert c.post(f"{P}/alerts/{a['id']}/resolve", headers=h).json()["status"] == "RESOLVED"
    # old reading -> stale/offline, never ONLINE
    from app.database.session import SessionLocal
    from app.models import SensorReading
    with SessionLocal() as db:
        for x in db.query(SensorReading).filter_by(is_demo=False):
            x.received_at = datetime.now(timezone.utc) - timedelta(hours=2)
        db.commit()
    s = c.get(f"{P}/sensors/status/TR-001", headers=h).json()
    assert s["status"] == "OFFLINE"
    assert c.get(f"{P}/sensors/latest/TR-001", headers=h).json()["is_live"] is False


def test_demo_data_is_labelled_and_not_live(c):
    h = hdr(c)
    t = c.get(f"{P}/transformers/DEMO-001", headers=h).json()
    assert t["is_demo"] and t["communication"]["status"] == "DEMO" and t["data_label"] == "DEMO / SAMPLE"
    demo_alerts = [a for a in c.get(f"{P}/alerts", headers=h).json()["items"] if a["is_demo"]]
    assert demo_alerts and all("DEMO" in a["description"] for a in demo_alerts)


def test_prediction_is_honest_without_model(c):
    h = hdr(c)
    r = c.post(f"{P}/predictions/run", headers=h, json={"transformer_id": "TR-001", "data_source": "HISTORICAL_DATASET"}).json()
    assert r["prediction_status"] == "DEMO" and r["risk_class"] is None and r["failure_probability"] is None and r["prediction_horizon"] is None
    assert "Validated ML model not connected" in r["message"]
    assert c.get(f"{P}/models/status", headers=h).json()["status"] == "NOT_TRAINED"
    assert c.get(f"{P}/models/evaluation", headers=h).json()["available"] is False
    assert len(c.get(f"{P}/predictions/history/TR-001", headers=h).json()) == 1


def test_maintenance_reports_datasets(c):
    h = hdr(c)
    m = c.post(f"{P}/maintenance", headers=h, json={"transformer_id": "TR-001", "priority": "HIGH", "reason": "High temperature alert", "reason_source": "SENSOR_ANOMALY"}).json()
    uid = c.get(f"{P}/auth/me", headers=h).json()["id"]
    assert c.put(f"{P}/maintenance/{m['id']}", headers=h, json={"assigned_to": uid, "status": "IN_PROGRESS"}).json()["assigned_engineer"]
    assert c.put(f"{P}/maintenance/{m['id']}", headers=h, json={"status": "COMPLETED"}).json()["completed_at"]
    assert c.get(f"{P}/reports/health?transformer_id=TR-001", headers=h).status_code == 200
    csvr = c.get(f"{P}/reports/export/csv?type=alerts", headers=h); assert csvr.status_code == 200 and "text/csv" in csvr.headers["content-type"]
    pdf = c.get(f"{P}/reports/export/pdf?type=health", headers=h); assert pdf.content[:4] == b"%PDF"
    assert c.post(f"{P}/datasets/upload", headers=h, files={"file": ("x.txt", b"a,b\n1,2", "text/plain")}).status_code == 415
    up = c.post(f"{P}/datasets/upload", headers=h, files={"file": ("d.csv", b"a,b\n1,2\n3,4\n", "text/csv")})
    assert up.status_code == 201
    v = c.post(f"{P}/datasets/validate", headers=h, json={"dataset_id": up.json()["dataset_id"]}).json()
    assert v["status"] == "INVALID" and "schema.json is not configured" in v["errors"][0]
    d = c.get(f"{P}/dashboard/summary", headers=h).json()
    assert d["total"] >= 6 and d["high_failure_risk"] == 0
