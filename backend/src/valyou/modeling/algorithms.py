"""Model families compared on identical chronological splits.

Every estimator is a scikit-learn compatible object whose preprocessing (imputation, missing
indicators, scaling) lives inside the pipeline, so it is fit only on the rows passed to fit().
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


class WeightedMeanBaseline(BaseEstimator, RegressorMixin):
    """Predicts the exposure-weighted training mean (the 'know nothing' baseline)."""

    def fit(self, X, y, sample_weight=None):
        self.mean_ = float(np.average(y, weights=sample_weight))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_)


class PlusMinusBaseline(BaseEstimator, RegressorMixin):
    """Prior-performance baseline: shrunk on-court plus-minus per 100, linearly rescaled.

    A single-feature regression on the blended pm_100 feature; transparent and hard to overfit.
    """

    def __init__(self, column_index: int = 0):
        self.column_index = column_index

    def fit(self, X, y, sample_weight=None):
        x = np.nan_to_num(np.asarray(X)[:, self.column_index])
        w = sample_weight if sample_weight is not None else np.ones(len(y))
        xm, ym = np.average(x, weights=w), np.average(y, weights=w)
        self.slope_ = float(np.sum(w * (x - xm) * (y - ym)) / max(np.sum(w * (x - xm) ** 2), 1e-9))
        self.intercept_ = float(ym - self.slope_ * xm)
        return self

    def predict(self, X):
        return self.intercept_ + self.slope_ * np.nan_to_num(np.asarray(X)[:, self.column_index])


def make_ridge(alpha: float = 10.0) -> Pipeline:
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
            ("scale", StandardScaler()),
            ("model", Ridge(alpha=alpha)),
        ]
    )


def make_lgbm(**params) -> Pipeline:
    try:
        from lightgbm import LGBMRegressor

        est = LGBMRegressor(
            n_estimators=params.get("n_estimators", 300),
            learning_rate=params.get("learning_rate", 0.03),
            num_leaves=params.get("num_leaves", 15),
            min_child_samples=params.get("min_child_samples", 30),
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            reg_lambda=params.get("reg_lambda", 1.0),
            random_state=params.get("random_state", 0),
            n_jobs=2,
            verbose=-1,
        )
    except Exception:  # pragma: no cover - platform fallback documented in DECISIONS.md
        from sklearn.ensemble import HistGradientBoostingRegressor

        est = HistGradientBoostingRegressor(
            max_leaf_nodes=params.get("num_leaves", 15),
            learning_rate=params.get("learning_rate", 0.03),
            max_iter=params.get("n_estimators", 300),
            random_state=0,
        )
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
            ("model", est),
        ]
    )


@dataclass
class AlgorithmSpec:
    name: str
    description: str
    grid: list[dict]
    build: callable
    servable: bool = True
    tags: dict = field(default_factory=dict)


def fit_pipeline(est, X, y, w):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if isinstance(est, Pipeline):
            est.fit(X, y, model__sample_weight=w)
        else:
            est.fit(X, y, sample_weight=w)
    return est


def algorithm_specs(feature_names: list[str], max_trials: int = 20) -> list[AlgorithmSpec]:
    pm_idx = feature_names.index("pm_100") if "pm_100" in feature_names else 0
    lgbm_grid = [
        {"num_leaves": nl, "min_child_samples": mcs, "n_estimators": ne, "learning_rate": 0.03}
        for nl in (7, 15)
        for mcs in (20, 50)
        for ne in (200, 400)
    ][:max_trials]
    return [
        AlgorithmSpec("mean", "Exposure-weighted training mean", [{}], lambda **_: WeightedMeanBaseline()),
        AlgorithmSpec(
            "pm_baseline",
            "Single-feature rescaled shrunk plus-minus",
            [{}],
            lambda **_: PlusMinusBaseline(pm_idx),
        ),
        AlgorithmSpec(
            "ridge",
            "Regularized linear regression (impute + indicators + scale + ridge)",
            [{"alpha": a} for a in (0.1, 0.3, 1, 3, 10, 30, 100, 300)],
            lambda **p: make_ridge(**p),
        ),
        AlgorithmSpec(
            "lightgbm", "Gradient-boosted trees (LightGBM) challenger", lgbm_grid, lambda **p: make_lgbm(**p)
        ),
    ]
