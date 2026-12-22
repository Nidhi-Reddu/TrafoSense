from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.deps import ANY, OPS
from app.database.session import get_db
from app.models import Prediction, ModelRegistry, ModelEvaluation
from app.schemas import PredictionRun
from app.services.common import health_indicator, latest_reading, rule_recommendations, audit
from app.api.transformers import get_tr
from app.ml.inference import active_model, predict_for

router = APIRouter(tags=["predictions"])


def pout(p, code):
    return {"prediction_id": p.id, "transformer_id": code, "prediction_status": p.status, "model_version": p.model.version if hasattr(p, "model") and p.model else None,
            "risk_class": p.risk_class, "predicted_label": p.predicted_label, "failure_probability": p.failure_probability,
            "health_score": p.health_score, "health_score_method": "RULE_BASED_V1" if p.health_score is not None else None,
            "prediction_horizon": p.prediction_horizon, "contributing_parameters": p.contributing,
            "recommendations": p.recommendations, "data_source": p.data_source, "created_at": p.created_at, "message": p.message}


@router.post("/predictions/run")
def run(b: PredictionRun, u=Depends(OPS), db: Session = Depends(get_db)):
    t = get_tr(db, b.transformer_id)
    hs = health_indicator(db, t, latest_reading(db, t.id))["score"]  # rule-based, labelled separately
    recs = rule_recommendations(db, t)
    reg = active_model(db)
    base = dict(transformer_id=t.id, data_source="HACKATHON_DATASET", health_score=hs, recommendations=recs, created_by=u.id)
    if not reg:
        p = Prediction(**base, status="DEMO", message="Demo Prediction – Validated ML model not connected.")
    else:
        res = predict_for(db, reg, t.code)
        if "error" in res:
            p = Prediction(**base, model_id=reg.id, status="FAILED", message=res["error"])
        else:
            p = Prediction(**base, model_id=reg.id, status="PREDICTED", predicted_label=res["predicted_label"], risk_class=res["risk_class"],
                           failure_probability=res["probability"] if reg.calibrated else None, prediction_horizon=reg.prediction_horizon,
                           contributing=res["contributing"], message=None)
    db.add(p); db.commit(); audit(db, u, "PREDICTION_RUN", t.code, {"status": p.status})
    p.model = reg if reg else None
    return pout(p, t.code) | {"model_name": reg.name if reg else None, "model_status": reg.status if reg else "NOT_TRAINED"}


@router.get("/predictions/history/{code}")
def hist(code: str, limit: int = Query(50, le=200), _=Depends(ANY), db: Session = Depends(get_db)):
    t = get_tr(db, code)
    rows = db.query(Prediction).filter_by(transformer_id=t.id).order_by(Prediction.created_at.desc()).limit(limit).all()
    for p in rows: p.model = db.get(ModelRegistry, p.model_id) if p.model_id else None
    return [pout(p, code) for p in rows]


@router.get("/models/status")
def mstatus(_=Depends(ANY), db: Session = Depends(get_db)):
    act = active_model(db); last = db.query(ModelRegistry).order_by(ModelRegistry.created_at.desc()).first()
    m = act or last
    return {"status": m.status if m else "NOT_TRAINED", "active": bool(act), "model_name": m.name if m else None, "version": m.version if m else None,
            "calibrated": m.calibrated if m else None, "prediction_horizon": m.prediction_horizon if m else None,
            "probability_supported": bool(act and act.calibrated),
            "message": None if act else "No validated model is currently available."}


@router.get("/models/evaluation")
def meval(_=Depends(ANY), db: Session = Depends(get_db)):
    m = db.query(ModelRegistry).filter_by(is_active=True).first()
    if not m: return {"available": False, "message": "No validated model; no evaluation metrics exist.", "evaluations": []}
    ev = db.query(ModelEvaluation).filter_by(model_id=m.id).all()
    return {"available": True, "version": m.version, "evaluations": [{"split": e.split, "metrics": e.metrics} for e in ev]}
