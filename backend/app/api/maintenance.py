from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.deps import ANY, STAFF, OPS
from app.database.session import get_db
from app.models import MaintenanceRecord, Transformer, User, utcnow
from app.schemas import MaintenanceCreate, MaintenanceUpdate
from app.services.common import audit, rule_recommendations
from app.api.transformers import get_tr

router = APIRouter(prefix="/maintenance", tags=["maintenance"])


def out(m):
    return {"id": m.id, "transformer_id": m.transformer.code, "location": m.transformer.location, "priority": m.priority,
            "reason": m.reason, "reason_source": m.reason_source, "recommended_action": m.recommended_action,
            "assigned_engineer": m.assignee.full_name if m.assignee else None, "assigned_to": m.assigned_to,
            "status": m.status, "created_at": m.created_at, "completed_at": m.completed_at, "notes": m.notes,
            "is_demo": m.is_demo, "label": "DEMO / SAMPLE" if m.is_demo else None}


@router.get("")
def list_m(status: str = "", _=Depends(ANY), db: Session = Depends(get_db)):
    q = db.query(MaintenanceRecord)
    q = q.filter(MaintenanceRecord.status == status.upper()) if status else q.filter(MaintenanceRecord.status != "COMPLETED")
    return [out(m) for m in q.order_by(MaintenanceRecord.created_at.desc())]


@router.get("/history")
def hist(transformer_id: str = "", _=Depends(ANY), db: Session = Depends(get_db)):
    q = db.query(MaintenanceRecord)
    if transformer_id: q = q.filter_by(transformer_id=get_tr(db, transformer_id).id)
    return [out(m) for m in q.order_by(MaintenanceRecord.created_at.desc())]


@router.get("/suggestions")
def suggestions(_=Depends(ANY), db: Session = Depends(get_db)):
    """Rule-based suggestions from currently open alerts. Not stored until a user creates a record."""
    out_ = []
    for t in db.query(Transformer).all():
        for r in rule_recommendations(db, t):
            out_.append({"transformer_id": t.code, **r})
    return out_


@router.post("", status_code=201)
def create(b: MaintenanceCreate, u=Depends(STAFF), db: Session = Depends(get_db)):
    t = get_tr(db, b.transformer_id)
    if b.assigned_to and not db.get(User, b.assigned_to): raise HTTPException(404, "Assignee not found")
    m = MaintenanceRecord(transformer_id=t.id, priority=b.priority, reason=b.reason, reason_source=b.reason_source,
                          recommended_action=b.recommended_action, assigned_to=b.assigned_to, is_demo=t.is_demo)
    db.add(m); db.commit(); audit(db, u, "MAINT_CREATED", str(m.id)); return out(m)


@router.put("/{id}")
def update(id: int, b: MaintenanceUpdate, u=Depends(OPS), db: Session = Depends(get_db)):
    m = db.get(MaintenanceRecord, id)
    if not m: raise HTTPException(404, "Not found")
    d = b.model_dump(exclude_unset=True)
    if ("assigned_to" in d or "priority" in d) and u.role not in ("ADMIN", "ENGINEER"):
        raise HTTPException(403, "Only Administrator/Engineer can assign or re-prioritise")
    if d.get("assigned_to") and not db.get(User, d["assigned_to"]): raise HTTPException(404, "Assignee not found")
    for k, v in d.items(): setattr(m, k, v)
    if d.get("status") == "COMPLETED": m.completed_at = utcnow()
    db.commit(); audit(db, u, "MAINT_UPDATED", str(id), d); return out(m)
