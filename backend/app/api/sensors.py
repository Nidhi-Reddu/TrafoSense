from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.core.deps import ANY
from app.core.security import sha256, rate_limit
from app.database.session import get_db
from app.models import SensorReading, DeviceCredential, Transformer, utcnow, aware
from app.schemas import ReadingIn
from app.services.common import comm_status, latest_reading, evaluate_reading
from app.api.transformers import get_tr, reading_out

router = APIRouter(prefix="/sensors", tags=["sensors"])


def store_reading(db: Session, t: Transformer, p: ReadingIn) -> dict:
    """Shared by HTTP and MQTT ingestion. Returns {'duplicate': bool}."""
    ts = p.timestamp
    if db.query(SensorReading.id).filter_by(transformer_id=t.id, device_timestamp=ts).first():
        return {"duplicate": True}
    now = utcnow()
    c, lv, pv = p.current, p.voltage, p.voltage_phase
    r = SensorReading(transformer_id=t.id, device_timestamp=ts, received_at=now, delay_seconds=(now - ts).total_seconds(),
                      temperature=p.temperature, i_r=c.R if c else None, i_y=c.Y if c else None, i_b=c.B if c else None,
                      v_ry=lv.RY if lv else None, v_yb=lv.YB if lv else None, v_br=lv.BR if lv else None,
                      v_rn=pv.RN if pv else None, v_yn=pv.YN if pv else None, v_bn=pv.BN if pv else None,
                      oil_level=p.oil_level, oil_level_percent=p.oil_level_percent, frequency=p.frequency,
                      sensor_status=p.sensor_status, is_demo=False, source="ESP32_LIVE")
    if c and t.rated_current_a:
        r.loading_pct = round(max(c.R, c.Y, c.B) / t.rated_current_a * 100, 2)
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"duplicate": True}
    evaluate_reading(db, t, r)
    return {"duplicate": False}


@router.post("/readings")
def ingest(p: ReadingIn, x_device_key: str = Header(..., alias="X-Device-Key"), db: Session = Depends(get_db)):
    rate_limit(f"dev:{sha256(x_device_key)[:16]}", 300, 60)
    cred = db.query(DeviceCredential).filter_by(key_hash=sha256(x_device_key), active=True).first()
    if not cred:
        raise HTTPException(401, "Invalid device key")
    t = db.get(Transformer, cred.transformer_id)
    if t.code != p.transformer_id:
        raise HTTPException(403, "Device key is not authorised for this transformer_id")
    res = store_reading(db, t, p)
    return {"success": True, "message": "Duplicate reading ignored" if res["duplicate"] else "Sensor data received successfully",
            "transformer_id": t.code, "duplicate": res["duplicate"]}


@router.get("/latest/{code}")
def latest(code: str, _=Depends(ANY), db: Session = Depends(get_db)):
    t = get_tr(db, code); r = latest_reading(db, t.id)
    cs = comm_status(db, t)
    return {"transformer_id": code, "reading": reading_out(r), "communication": cs,
            "is_live": cs["status"] == "ONLINE", "note": "Reading is NOT live." if cs["status"] in ("STALE", "OFFLINE", "DEMO") else None}


@router.get("/history/{code}")
def history(code: str, start: Optional[datetime] = None, end: Optional[datetime] = None,
            limit: int = Query(500, ge=1, le=5000), _=Depends(ANY), db: Session = Depends(get_db)):
    t = get_tr(db, code)
    q = db.query(SensorReading).filter_by(transformer_id=t.id)
    if start: q = q.filter(SensorReading.device_timestamp >= start)
    if end: q = q.filter(SensorReading.device_timestamp <= end)
    rows = q.order_by(SensorReading.device_timestamp.desc()).limit(limit).all()[::-1]
    srcs = sorted({r.source for r in rows})
    return {"transformer_id": code, "source": srcs[0] if len(srcs) == 1 else srcs, "count": len(rows), "readings": [reading_out(r) for r in rows]}


@router.get("/status/{code}")
def status(code: str, _=Depends(ANY), db: Session = Depends(get_db)):
    return {"transformer_id": code} | comm_status(db, get_tr(db, code))
