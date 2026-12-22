import secrets
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from app.core.deps import ANY, ADMIN, STAFF, client_ip
from app.core.security import sha256
from app.database.session import get_db
from app.models import Transformer, DeviceCredential, Alert, aware
from app.schemas import TransformerIn, TransformerUpdate
from app.services.common import (comm_status, latest_reading, health_indicator, rated_current, latest_real_prediction, audit, thresholds, phase_stats)
from app.core.config import settings

router = APIRouter(tags=["transformers"])


def get_tr(db, code) -> Transformer:
    t = db.query(Transformer).filter_by(code=code).first()
    if not t:
        raise HTTPException(404, f"Transformer {code} not found")
    return t


def reading_out(r):
    if not r:
        return None
    return {"timestamp": aware(r.device_timestamp), "received_at": aware(r.received_at), "temperature": r.temperature,
            "current": {"R": r.i_r, "Y": r.i_y, "B": r.i_b}, "voltage_ll": {"RY": r.v_ry, "YB": r.v_yb, "BR": r.v_br},
            "voltage_ph": {"RN": r.v_rn, "YN": r.v_yn, "BN": r.v_bn}, "oil_level": r.oil_level,
            "oil_level_percent": r.oil_level_percent, "frequency": r.frequency, "loading_pct": r.loading_pct,
            "sensor_status": r.sensor_status, "source": r.source}


def summary(db, t):
    r = latest_reading(db, t.id); cs = comm_status(db, t); h = health_indicator(db, t, r)
    p = latest_real_prediction(db, t.id)
    return {"code": t.code, "name": t.name, "location": t.location, "capacity_kva": t.capacity_kva,
            "voltage_rating_v": t.voltage_rating_v, "phase_config": t.phase_config, "rated_current_a": t.rated_current_a,
            "is_demo": t.is_demo, "data_label": "DEMO / SAMPLE" if t.is_demo else "ESP32_LIVE",
            "communication": cs, "latest": reading_out(r), "current_imbalance_pct": phase_stats(r) if r else None,
            "health": h, "failure_risk": {"risk_class": p.risk_class, "predicted_label": p.predicted_label, "at": p.created_at, "source": "ML_MODEL"} if p else None}


@router.get("/transformers")
def list_tr(q: str = "", location: str = "", status: str = "", sort: str = "code", order: str = "asc",
            page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), _=Depends(ANY), db: Session = Depends(get_db)):
    qs = db.query(Transformer)
    if q:
        qs = qs.filter(Transformer.code.ilike(f"%{q}%") | Transformer.name.ilike(f"%{q}%"))
    if location:
        qs = qs.filter(Transformer.location == location)
    items = [summary(db, t) for t in qs.all()]
    if status:
        items = [i for i in items if i["health"]["status"] == status.upper() or i["communication"]["status"] == status.upper()]
    keymap = {"code": lambda i: i["code"], "location": lambda i: i["location"], "capacity": lambda i: i["capacity_kva"] or 0,
              "temperature": lambda i: (i["latest"] or {}).get("temperature") or -1, "health": lambda i: i["health"]["score"] if i["health"]["score"] is not None else -1}
    items.sort(key=keymap.get(sort, keymap["code"]), reverse=order == "desc")
    total = len(items)
    return {"total": total, "page": page, "page_size": page_size, "items": items[(page - 1) * page_size: page * page_size],
            "locations": sorted({t.location for t in db.query(Transformer) if t.location})}


@router.get("/dashboard/summary")
def dashboard(_=Depends(ANY), db: Session = Depends(get_db)):
    items = [summary(db, t) for t in db.query(Transformer).all()]
    cnt = lambda s: sum(1 for i in items if i["health"]["status"] == s)
    return {"total": len(items), "healthy": cnt("HEALTHY"), "warning": cnt("WARNING"), "critical": cnt("CRITICAL"), "no_data": cnt("NO_DATA"),
            "high_failure_risk": sum(1 for i in items if i["failure_risk"] and i["failure_risk"]["risk_class"] in ("High", "Critical")),
            "active_alerts": db.query(Alert).filter(Alert.status != "RESOLVED").count(),
            "health_method": "RULE_BASED_V1 (not an ML output)", "demo_mode": settings.DEMO_MODE,
            "previous_period_comparison": None}


@router.post("/transformers", status_code=201)
def create(body: TransformerIn, request: Request, u=Depends(ADMIN), db: Session = Depends(get_db)):
    if db.query(Transformer).filter_by(code=body.code).first():
        raise HTTPException(409, "Transformer code already exists")
    d = body.model_dump()
    t = Transformer(**d, rated_current_a=rated_current(body.capacity_kva, body.voltage_rating_v))
    db.add(t); db.commit(); audit(db, u, "TRANSFORMER_CREATED", t.code, {}, client_ip(request))
    return summary(db, t)


@router.get("/transformers/{code}")
def get_one(code: str, _=Depends(ANY), db: Session = Depends(get_db)):
    t = get_tr(db, code)
    return summary(db, t) | {"thresholds": thresholds(t), "expected_interval_s": t.expected_interval_s}


@router.put("/transformers/{code}")
def update(code: str, body: TransformerUpdate, request: Request, u=Depends(ADMIN), db: Session = Depends(get_db)):
    t = get_tr(db, code)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(t, k, v)
    t.rated_current_a = rated_current(t.capacity_kva, t.voltage_rating_v)
    db.commit(); audit(db, u, "TRANSFORMER_UPDATED", code, body.model_dump(exclude_unset=True), client_ip(request))
    return summary(db, t)


@router.post("/transformers/{code}/device-key", status_code=201)
def device_key(code: str, request: Request, u=Depends(ADMIN), db: Session = Depends(get_db)):
    """Issue a device API key for the ESP32. Shown ONCE; only a SHA-256 hash is stored."""
    t = get_tr(db, code)
    key = "tsk_" + secrets.token_urlsafe(32)
    db.add(DeviceCredential(transformer_id=t.id, key_hash=sha256(key), label=f"{code} device")); db.commit()
    audit(db, u, "DEVICE_KEY_ISSUED", code, {}, client_ip(request))
    return {"transformer_id": code, "device_key": key, "note": "Store this in the ESP32 firmware config now; it cannot be shown again."}
