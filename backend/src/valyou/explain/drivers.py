"""Player-specific attributions that reconcile exactly to the model's prediction.

Ridge pipeline: prediction = intercept + sum_j coef_j * z_j where z is the imputed,
standardized feature vector; missing-indicator terms are folded into their feature. Because
the scaler centers on the training mean, the intercept is the prediction for a
training-average player and each term is that feature's deviation effect.

LightGBM pipeline: TreeSHAP contributions from LightGBM (pred_contrib=True), which sum to the
raw prediction together with the expected value.

Attributions describe the model's arithmetic, not causal effects.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from valyou.features.accolades import ACCOLADE_FEATURE_DEFINITIONS
from valyou.features.build import FEATURE_DEFINITIONS


def attribute(art: dict, row: pd.DataFrame) -> dict | None:
    est = art["estimator"]
    features: list[str] = art["features"]
    X = row[features].values.astype(float)
    # A scikit-learn Pipeline (checked by shape, so importing this module stays cheap).
    if not hasattr(est, "named_steps"):
        return None
    model = est.named_steps["model"]
    imputer = est.named_steps["impute"]
    Xi = imputer.transform(X)
    names = (
        list(features) + [features[i] for i in getattr(imputer, "indicator_", None).features_]
        if imputer.add_indicator
        else list(features)
    )
    pred = float(est.predict(X)[0])
    if "scale" in est.named_steps and hasattr(model, "coef_"):
        z = est.named_steps["scale"].transform(Xi)[0]
        terms = model.coef_ * z
        base = float(model.intercept_)
    elif hasattr(model, "booster_"):
        contrib = model.booster_.predict(Xi, pred_contrib=True)[0]
        terms, base = contrib[:-1], float(contrib[-1])
    else:
        return None
    agg: dict[str, float] = {}
    for n, t in zip(names, terms, strict=True):
        agg[n] = agg.get(n, 0.0) + float(t)
    items = [
        {
            "feature": k,
            "label": {**FEATURE_DEFINITIONS, **ACCOLADE_FEATURE_DEFINITIONS}.get(k, (k,))[0],
            "value": None if pd.isna(row[k].iloc[0]) else float(row[k].iloc[0]),
            "effect": v,
        }
        for k, v in agg.items()
    ]
    items.sort(key=lambda d: -abs(d["effect"]))
    total = base + sum(i["effect"] for i in items)
    return {
        "method": "linear terms (coef x standardized value)"
        if hasattr(model, "coef_")
        else "LightGBM TreeSHAP",
        "base": base,
        "prediction": pred,
        "reconciles": bool(np.isclose(total, pred, atol=1e-6)),
        "items": items,
    }
