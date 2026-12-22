from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.deps import ANY, OPS
from app.database.session import get_db
from app.models import Alert, utcnow
from app.services.common import audit

router = APIRouter(prefix="/alerts", tags=["alerts"])


def out(a):
    return {"id": a.id, "transformer_id": a.transformer.code, "alert_type": a.alert_type, "severity": a.severity,
            "timestamp": a.created_at, "last_seen_at": a.last_seen_at, "description": a.description, "data_source": a.data_source,
            "status": a.status, "is_demo": a.is_demo, "label": "DEMO / SAMPLE" if a.is_demo else None,
            "acknowledged_at": a.acknowledged_at, "resolved_at": a.resolved_at}


@router.get("")
def list_alerts(status: str = "", severity: str = "", transformer_id: str = "", page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                _=Depends(ANY), db: Session = Depends(get_db)):
    q = db.query(Alert)
    if status: q = q.filter(Alert.status == status.upper())
    if severity: q = q.filter(Alert.severity == severity.upper())
    if transformer_id:
        from app.models import Transformer
        q = q.join(Transformer).filter(Transformer.code == transformer_id)
    total = q.count()
    rows = q.order_by(Alert.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"total": total, "items": [out(a) for a in rows]}


def _get(db, id):
    a = db.get(Alert, id)
    if not a: raise HTTPException(404, "Alert not found")
    return a


@router.post("/{id}/acknowledge")
def ack(id: int, u=Depends(OPS), db: Session = Depends(get_db)):
    a = _get(db, id)
    if a.status == "RESOLVED": raise HTTPException(409, "Alert already resolved")
    a.status, a.acknowledged_by, a.acknowledged_at = "ACKNOWLEDGED", u.id, utcnow(); db.commit()
    audit(db, u, "ALERT_ACK", str(id)); return out(a)


@router.post("/{id}/resolve")
def resolve(id: int, u=Depends(OPS), db: Session = Depends(get_db)):
    a = _get(db, id)
    a.status, a.resolved_by, a.resolved_at = "RESOLVED", u.id, utcnow()
    if not a.acknowledged_at: a.acknowledged_by, a.acknowledged_at = u.id, utcnow()
    db.commit(); audit(db, u, "ALERT_RESOLVE", str(id)); return out(a)
