"""Train + evaluate on the PRIVATE Hackathon CSV (local only).
  python -m app.ml.train --csv ../private_data/<file>.csv
  python -m app.ml.train --promote <version>      # human promotion TRAINED -> VALIDATED
Refuses to run if schema.json is not configured. Never fabricates metrics."""
import argparse, json, sys, uuid
from datetime import datetime, timezone
import joblib, numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support, confusion_matrix, average_precision_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from app.core.config import settings
from app.database.session import SessionLocal, init_db
from app.ml.features import load_schema, build_features, feature_columns
from app.models import ModelRegistry, ModelEvaluation


def fail(db, version, msg):
    db.merge(ModelRegistry(version=version, name="n/a", status="FAILED", training_meta={"error": msg}))
    db.commit(); print("FAILED:", msg); sys.exit(1)


def metrics(y, pred, proba, classes):
    avg = "binary" if len(classes) == 2 else "macro"
    kw = dict(pos_label=classes[1]) if avg == "binary" else {}
    p, r, f, _ = precision_recall_fscore_support(y, pred, average=avg, zero_division=0, **kw)
    m = {"precision": float(p), "recall": float(r), "f1": float(f), "n": int(len(y)),
         "confusion_matrix": confusion_matrix(y, pred, labels=classes).tolist(), "labels": [str(c) for c in classes]}
    if avg == "binary" and proba is not None:
        m["pr_auc"] = float(average_precision_score((y == classes[1]).astype(int), proba[:, 1]))
    return m


def split3(df, s, y):
    tid, ts = s["transformer_id_column"], s["timestamp_column"]
    if s.get("split") == "chronological":
        df = df.sort_values(ts); n = len(df)
        return df.index[: int(n * .6)], df.index[int(n * .6): int(n * .8)], df.index[int(n * .8):]
    gss = GroupShuffleSplit(1, test_size=.2, random_state=42)  # unseen-transformer generalisation
    tr_i, te_i = next(gss.split(df, groups=df[tid]))
    sub = df.iloc[tr_i]
    tr2, va = next(GroupShuffleSplit(1, test_size=.25, random_state=42).split(sub, groups=sub[tid]))
    return sub.index[tr2], sub.index[va], df.index[te_i]


def train(csv):
    init_db(); db = SessionLocal(); s = load_schema()
    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
    if not s.get("configured"):
        fail(db, version, "ml/schema.json is not configured from the official data dictionary")
    df = pd.read_csv(csv)
    miss = [c for c in s["required_columns"] + [s["target_column"]] if c not in df.columns]
    if miss: fail(db, version, f"missing columns: {miss}")
    df[s["timestamp_column"]] = pd.to_datetime(df[s["timestamp_column"]], errors="coerce", utc=True)
    df = df.dropna(subset=[s["timestamp_column"], s["target_column"]]).drop_duplicates().reset_index(drop=True)
    if len(df) < s["min_rows"]: fail(db, version, f"only {len(df)} usable rows (< min_rows={s['min_rows']})")
    y = df[s["target_column"]]
    if y.nunique() < 2: fail(db, version, "target has a single class")
    X = build_features(df, s); y = y.loc[X.index]
    num, cat = feature_columns(s)
    tri, vai, tei = split3(df.loc[X.index], s, y)
    classes = sorted(y.unique().tolist())
    pre = ColumnTransformer([("n", Pipeline([("i", SimpleImputer(strategy="median")), ("s", StandardScaler())]), num),
                             ("c", Pipeline([("i", SimpleImputer(strategy="most_frequent")), ("o", OneHotEncoder(handle_unknown="ignore"))]), cat)])
    cands = {"baseline_majority": DummyClassifier(strategy="most_frequent"),
             "logistic_regression": LogisticRegression(max_iter=2000, class_weight="balanced"),
             "random_forest": RandomForestClassifier(300, class_weight="balanced", n_jobs=-1, random_state=42)}
    try:
        from xgboost import XGBClassifier
        if len(classes) == 2:
            cands["xgboost"] = XGBClassifier(n_estimators=300, eval_metric="logloss")
    except ImportError:
        pass
    key = "pr_auc" if len(classes) == 2 else "f1"
    res = {}
    for name, est in cands.items():
        pipe = Pipeline([("pre", pre), ("m", est)])
        yy = y.loc[tri]
        if name == "xgboost": yy = (yy == classes[1]).astype(int)
        pipe.fit(X.loc[tri], yy)
        if name == "xgboost":
            pred = np.array(classes)[pipe.predict(X.loc[vai])]
        else:
            pred = pipe.predict(X.loc[vai])
        proba = pipe.predict_proba(X.loc[vai]) if hasattr(pipe, "predict_proba") else None
        res[name] = (pipe, metrics(y.loc[vai], pred, proba, classes))
    best = max((n for n in res if n != "baseline_majority"), key=lambda n: res[n][1].get(key, res[n][1]["f1"]))
    pipe = res[best][0]
    # independent TEST evaluation of the selected model only (never used for selection)
    pred = pipe.predict(X.loc[tei])
    if best == "xgboost": pred = np.array(classes)[pred]
    test_m = metrics(y.loc[tei], pred, pipe.predict_proba(X.loc[tei]), classes)
    pos = int((y.loc[tei].isin(s["positive_labels"])).sum()) if s["positive_labels"] else None
    test_m["test_positive_count"] = pos
    art = settings.MODEL_ARTIFACT_DIR / version; art.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipe, "classes": classes, "xgb_binary": best == "xgboost"}, art / "model.joblib")
    meta = {"trained_at": datetime.now(timezone.utc).isoformat(), "rows": int(len(df)), "split": s.get("split"),
            "train_rows": int(len(tri)), "val_rows": int(len(vai)), "test_rows": int(len(tei)), "selection_metric": key,
            "csv_sha256_source": "not stored", "note": "Metrics are validation/test-split results; training accuracy is not reported."}
    reg = ModelRegistry(version=version, name=best, status="TRAINED", is_active=False, artifact_path=str(art / "model.joblib"),
                        feature_config=s, training_meta=meta, calibrated=False, prediction_horizon=s.get("prediction_horizon"))
    db.add(reg); db.commit()
    for n, (_, m) in res.items(): db.add(ModelEvaluation(model_id=reg.id, split=f"validation:{n}", metrics=m))
    db.add(ModelEvaluation(model_id=reg.id, split="test", metrics=test_m)); db.commit()
    (art / "evaluation.json").write_text(json.dumps({"validation": {n: m for n, (_, m) in res.items()}, "test": test_m}, indent=2))
    print(f"TRAINED {version} model={best} test={json.dumps(test_m)[:300]}")
    gate = test_m["test_positive_count"] is not None and test_m["test_positive_count"] >= s["min_test_positives"]
    print("Eligible for promotion (>= min_test_positives)" if gate else "NOT eligible: too few positive test samples. Stays TRAINED.")
    print(f"Review metrics, then: python -m app.ml.train --promote {version}")


def promote(version):
    init_db(); db = SessionLocal(); m = db.query(ModelRegistry).filter_by(version=version).first()
    if not m or m.status not in ("TRAINED", "VALIDATED"): sys.exit("Model not found or not TRAINED")
    s = m.feature_config; test = db.query(ModelEvaluation).filter_by(model_id=m.id, split="test").first()
    if not test or (test.metrics.get("test_positive_count") or 0) < s["min_test_positives"]:
        sys.exit("Refusing: independent test evaluation missing or too few positives")
    db.query(ModelRegistry).update({ModelRegistry.is_active: False})
    m.status, m.is_active = "VALIDATED", True; db.commit(); print("VALIDATED and activated", version)


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--csv"); a.add_argument("--promote")
    x = a.parse_args()
    promote(x.promote) if x.promote else train(x.csv) if x.csv else a.print_help()
