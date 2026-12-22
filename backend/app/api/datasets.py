import uuid, io
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.deps import STAFF, ANY
from app.core.security import sha256
from app.database.session import get_db
from app.models import DatasetFile, HistoricalRecord, ModelRegistry
from app.schemas import DatasetValidate
from app.ml.features import load_schema
from app.services.common import audit
import hashlib

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _path(f): return settings.PRIVATE_DATA_DIR / f.stored_name


@router.post("/upload", status_code=201)
async def upload(file: UploadFile = File(...), u=Depends(STAFF), db: Session = Depends(get_db)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(415, "Only .csv files are accepted")
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024: raise HTTPException(413, f"File exceeds {settings.MAX_UPLOAD_MB} MB")
    try:
        prev = pd.read_csv(io.BytesIO(data), nrows=20)
    except Exception as e:
        raise HTTPException(422, f"Not a readable CSV: {e}")
    settings.PRIVATE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ".csv"  # random name; never exposed via static/public URL
    (settings.PRIVATE_DATA_DIR / name).write_bytes(data)
    f = DatasetFile(original_name=(file.filename or "")[:255], stored_name=name, sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), uploaded_by=u.id)
    db.add(f); db.commit(); audit(db, u, "DATASET_UPLOADED", str(f.id), {"name": f.original_name})
    return {"dataset_id": f.id, "columns": list(prev.columns), "preview": prev.head(10).where(prev.head(10).notna(), None).to_dict("records")}


@router.post("/validate")
def validate(b: DatasetValidate, u=Depends(STAFF), db: Session = Depends(get_db)):
    f = db.get(DatasetFile, b.dataset_id)
    if not f: raise HTTPException(404, "Dataset not found")
    s = load_schema(); df = pd.read_csv(_path(f)); errors = []
    if not s.get("configured"):
        errors.append("ml/schema.json is not configured from the official data dictionary; column/type/label validation cannot run.")
    else:
        need = list(dict.fromkeys(s["required_columns"] + [s["transformer_id_column"], s["timestamp_column"], s["target_column"]]))
        errors += [f"Missing column: {c}" for c in need if c not in df.columns]
        if not errors:
            bad_ts = int(pd.to_datetime(df[s["timestamp_column"]], errors="coerce", utc=True).isna().sum())
            if bad_ts: errors.append(f"{bad_ts} unparseable timestamps")
            for c in s["numeric_features"]:
                if c in df.columns:
                    n = int(pd.to_numeric(df[c], errors="coerce").isna().sum() - df[c].isna().sum())
                    if n: errors.append(f"Column {c}: {n} non-numeric values")
            if df[s["target_column"]].isna().all(): errors.append("Target column is entirely empty")
    rep = {"rows": int(len(df)), "columns": list(df.columns), "dtypes": {c: str(t) for c, t in df.dtypes.items()},
           "missing_values": {c: int(v) for c, v in df.isna().sum().items() if v}, "duplicate_rows": int(df.duplicated().sum()),
           "target_distribution": ({str(k): int(v) for k, v in df[s["target_column"]].value_counts(dropna=False).items()}
                                   if s.get("configured") and s["target_column"] in df.columns else None), "errors": errors}
    f.validation = rep; f.status = "INVALID" if errors else "VALID"
    if b.import_records:
        if errors: raise HTTPException(422, {"message": "Dataset invalid; not imported", "errors": errors})
        ts = pd.to_datetime(df[s["timestamp_column"]], errors="coerce", utc=True)
        db.query(HistoricalRecord).filter_by(dataset_id=f.id).delete()
        batch = [HistoricalRecord(dataset_id=f.id, transformer_code=str(r[s["transformer_id_column"]]), record_timestamp=ts.iloc[i].to_pydatetime(),
                                  data={k: (None if pd.isna(v) else (v if isinstance(v, (int, float, str)) else str(v))) for k, v in r.items()})
                 for i, r in enumerate(df.to_dict("records"))]
        db.bulk_save_objects(batch); f.status = "IMPORTED"; rep["imported_rows"] = len(batch)
    db.commit(); audit(db, u, "DATASET_VALIDATED", str(f.id), {"status": f.status})
    return {"dataset_id": f.id, "status": f.status, **rep}


@router.get("/status")
def status(_=Depends(STAFF), db: Session = Depends(get_db)):
    fs = db.query(DatasetFile).order_by(DatasetFile.created_at.desc()).limit(10).all()
    m = db.query(ModelRegistry).order_by(ModelRegistry.created_at.desc()).first()
    return {"schema_configured": load_schema().get("configured", False),
            "datasets": [{"id": f.id, "name": f.original_name, "status": f.status, "size_bytes": f.size_bytes, "uploaded_at": f.created_at} for f in fs],
            "historical_records": db.query(HistoricalRecord).count(),
            "model": {"status": m.status if m else "NOT_TRAINED", "version": m.version if m else None},
            "training_note": "Training is run locally: python -m app.ml.train --csv <path>. It is never sent to external services."}
