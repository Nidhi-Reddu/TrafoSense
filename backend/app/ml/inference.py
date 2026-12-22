import joblib, pandas as pd
from app.ml.features import build_features
from app.models import ModelRegistry, HistoricalRecord


def active_model(db):
    return db.query(ModelRegistry).filter_by(is_active=True, status="VALIDATED").first()


def predict_for(db, reg: ModelRegistry, code: str):
    s = reg.feature_config
    rows = (db.query(HistoricalRecord).filter_by(transformer_code=code).order_by(HistoricalRecord.record_timestamp.desc())
            .limit(max(int(s.get("rolling_window", 5)) * 3, 15)).all())
    if len(rows) < 2:
        return {"error": f"Not enough HACKATHON_DATASET records for {code} (found {len(rows)})."}
    df = pd.DataFrame([r.data for r in rows[::-1]])
    missing = [c for c in s["numeric_features"] + s["categorical_features"] if c not in df.columns]
    if missing:
        return {"error": f"Required features missing: {missing}"}
    df[s["timestamp_column"]] = pd.to_datetime(df[s["timestamp_column"]], errors="coerce", utc=True)
    df[s["transformer_id_column"]] = code
    X = build_features(df, s).tail(1)
    bundle = joblib.load(reg.artifact_path)
    pipe, classes = bundle["pipeline"], bundle["classes"]
    raw = pipe.predict(X)[0]
    label = classes[int(raw)] if bundle.get("xgb_binary") else raw
    out = {"predicted_label": str(label), "risk_class": s.get("label_map", {}).get(str(label)),
           "probability": None, "contributing": None, "records_used": len(rows)}
    est = pipe.named_steps["m"]
    if hasattr(est, "feature_importances_"):  # global model importances (not per-prediction SHAP)
        names = pipe.named_steps["pre"].get_feature_names_out()
        top = sorted(zip(names, est.feature_importances_), key=lambda x: -x[1])[:5]
        out["contributing"] = {"type": "GLOBAL_FEATURE_IMPORTANCE", "items": [{"feature": n, "importance": round(float(v), 4)} for n, v in top]}
    return out
