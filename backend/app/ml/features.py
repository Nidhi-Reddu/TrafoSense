"""Feature building shared by training and inference (prevents train/serve skew).
Uses only columns declared in schema.json. Rolling stats use PAST+current rows only (no future leakage)."""
import json
from pathlib import Path
import numpy as np
import pandas as pd

SCHEMA_PATH = Path(__file__).with_name("schema.json")


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def build_features(df: pd.DataFrame, schema: dict) -> pd.DataFrame:
    tid, ts = schema["transformer_id_column"], schema["timestamp_column"]
    num, cat, w = schema["numeric_features"], schema["categorical_features"], int(schema.get("rolling_window", 5))
    df = df.sort_values([tid, ts]).copy()
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    g = df.groupby(tid)
    feats = df[num + cat].copy()
    for c in num:
        feats[f"{c}__rmean{w}"] = g[c].transform(lambda s: s.rolling(w, min_periods=1).mean())
        feats[f"{c}__rstd{w}"] = g[c].transform(lambda s: s.rolling(w, min_periods=2).std())
        feats[f"{c}__diff1"] = g[c].diff()
    feats.index = df.index
    return feats


def feature_columns(schema):
    w = int(schema.get("rolling_window", 5))
    num = schema["numeric_features"]
    return (num + [f"{c}__{s}" for c in num for s in (f"rmean{w}", f"rstd{w}", "diff1")], schema["categorical_features"])
