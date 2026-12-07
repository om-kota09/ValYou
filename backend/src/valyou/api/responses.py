"""JSON helpers shared by the API routes."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


def clean(obj):
    """JSON-safe: NaN/inf -> None, numpy scalars -> Python."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if obj is pd.NaT:
        return None
    if isinstance(obj, pd.Timestamp):
        return obj.date().isoformat()
    return obj


def ok(payload) -> JSONResponse:
    return JSONResponse(jsonable_encoder(clean(payload)))


def records(df: pd.DataFrame) -> list[dict]:
    return clean(df.replace({np.nan: None}).to_dict("records"))
