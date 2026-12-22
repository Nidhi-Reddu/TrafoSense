import csv, io
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.core.deps import ANY
from app.database.session import get_db
from app.models import Transformer, SensorReading, Prediction, MaintenanceRecord, Alert, utcnow
from app.services.common import health_indicator, latest_reading
from app.api.transformers import summary

router = APIRouter(prefix="/reports", tags=["reports"])


def window(start, end, period):
    end = end or utcnow()
    if not start:
        start = end - timedelta(days={"daily": 1, "weekly": 7, "monthly": 30}.get(period or "", 7))
    return start, end


def _tr(db, code):
    if not code: return None
    t = db.query(Transformer).filter_by(code=code).first()
    if not t: raise HTTPException(404, "Transformer not found")
    return t


def health(db, code=None, start=None, end=None, period=None):
    start, end = window(start, end, period); t = _tr(db, code)
    ts = [t] if t else db.query(Transformer).all(); rows = []
    for x in ts:
        q = db.query(SensorReading).filter(SensorReading.transformer_id == x.id, SensorReading.device_timestamp >= start, SensorReading.device_timestamp <= end)
        rs = q.all(); temps = [r.temperature for r in rs if r.temperature is not None]; load = [r.loading_pct for r in rs if r.loading_pct is not None]
        s = summary(db, x)
        rows.append({"transformer_id": x.code, "location": x.location, "capacity_kva": x.capacity_kva, "data_source": "DEMO_SAMPLE" if x.is_demo else "ESP32_LIVE",
                     "readings": len(rs), "temp_min": min(temps) if temps else None, "temp_avg": round(sum(temps) / len(temps), 2) if temps else None,
                     "temp_max": max(temps) if temps else None, "loading_avg_pct": round(sum(load) / len(load), 2) if load else None,
                     "health_score": s["health"]["score"], "health_status": s["health"]["status"], "health_method": "RULE_BASED_V1",
                     "comm_status": s["communication"]["status"]})
    return {"report": "Transformer Health Report", "range": {"start": start, "end": end}, "generated_at": utcnow(), "rows": rows}


def predictions(db, code=None, start=None, end=None, period=None):
    start, end = window(start, end, period); t = _tr(db, code)
    q = db.query(Prediction).filter(Prediction.created_at >= start, Prediction.created_at <= end)
    if t: q = q.filter_by(transformer_id=t.id)
    rows = [{"prediction_id": p.id, "transformer_id": db.get(Transformer, p.transformer_id).code, "status": p.status, "risk_class": p.risk_class,
             "predicted_label": p.predicted_label, "model_id": p.model_id, "data_source": p.data_source, "created_at": p.created_at} for p in q.order_by(Prediction.created_at.desc())]
    return {"report": "AI Prediction Report", "range": {"start": start, "end": end}, "generated_at": utcnow(), "rows": rows}


def maintenance(db, code=None, start=None, end=None, period=None):
    start, end = window(start, end, period); t = _tr(db, code)
    q = db.query(MaintenanceRecord).filter(MaintenanceRecord.created_at >= start, MaintenanceRecord.created_at <= end)
    if t: q = q.filter_by(transformer_id=t.id)
    rows = [{"id": m.id, "transformer_id": m.transformer.code, "priority": m.priority, "status": m.status, "reason": m.reason, "reason_source": m.reason_source,
             "assigned_engineer": m.assignee.full_name if m.assignee else None, "created_at": m.created_at, "completed_at": m.completed_at, "is_demo": m.is_demo} for m in q]
    return {"report": "Maintenance History Report", "range": {"start": start, "end": end}, "generated_at": utcnow(), "rows": rows}


def alerts(db, code=None, start=None, end=None, period=None):
    start, end = window(start, end, period); t = _tr(db, code)
    q = db.query(Alert).filter(Alert.created_at >= start, Alert.created_at <= end)
    if t: q = q.filter_by(transformer_id=t.id)
    rows = [{"id": a.id, "transformer_id": a.transformer.code, "type": a.alert_type, "severity": a.severity, "status": a.status, "created_at": a.created_at,
             "data_source": a.data_source, "is_demo": a.is_demo, "description": a.description} for a in q]
    by = {}
    for r in rows: by[r["type"]] = by.get(r["type"], 0) + 1
    return {"report": "Alerts Summary", "range": {"start": start, "end": end}, "generated_at": utcnow(), "summary_by_type": by, "rows": rows}


REG = {"health": health, "predictions": predictions, "maintenance": maintenance, "alerts": alerts}


def make(kind):
    def ep(transformer_id: Optional[str] = None, start: Optional[datetime] = None, end: Optional[datetime] = None,
           period: Optional[str] = None, _=Depends(ANY), db: Session = Depends(get_db)):
        return REG[kind](db, transformer_id, start, end, period)
    return ep


for k in REG:
    router.add_api_route(f"/{k}", make(k), methods=["GET"])


def _flat(r):
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()}


@router.get("/export/csv")
def export_csv(type: str = "health", transformer_id: Optional[str] = None, start: Optional[datetime] = None, end: Optional[datetime] = None,
               period: Optional[str] = None, _=Depends(ANY), db: Session = Depends(get_db)):
    if type not in REG: raise HTTPException(400, "type must be one of " + ", ".join(REG))
    rep = REG[type](db, transformer_id, start, end, period); rows = [_flat(r) for r in rep["rows"]]
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    else:
        buf.write("no_records\n")
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="trafosense_{type}.csv"'})


@router.get("/export/pdf")
def export_pdf(type: str = "health", transformer_id: Optional[str] = None, start: Optional[datetime] = None, end: Optional[datetime] = None,
               period: Optional[str] = None, _=Depends(ANY), db: Session = Depends(get_db)):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    if type not in REG: raise HTTPException(400, "bad type")
    rep = REG[type](db, transformer_id, start, end, period); rows = [_flat(r) for r in rep["rows"]]
    buf = io.BytesIO(); st = getSampleStyleSheet()
    el = [Paragraph("TrafoSense – " + rep["report"], st["Title"]), Paragraph("Predict Early. Protect Smarter.", st["Italic"]),
          Paragraph(f"Range: {rep['range']['start']:%Y-%m-%d %H:%M} to {rep['range']['end']:%Y-%m-%d %H:%M} UTC &nbsp; Generated: {rep['generated_at']:%Y-%m-%d %H:%M} UTC", st["Normal"]), Spacer(1, 12)]
    if rows:
        cols = list(rows[0].keys())[:9]
        data = [cols] + [[Paragraph(str(r.get(c, ""))[:80], st["BodyText"]) for c in cols] for r in rows[:300]]
        tb = Table(data, repeatRows=1); tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1730")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                                              ("GRID", (0, 0), (-1, -1), .25, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7)]))
        el.append(tb)
    else:
        el.append(Paragraph("No stored records in this range.", st["Normal"]))
    SimpleDocTemplate(buf, pagesize=landscape(A4)).build(el); buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="trafosense_{type}.pdf"'})
