"""Chronological training, selection, calibration and evaluation.

Split discipline (by target season):
  train  -> hyperparameters tuned by rolling-origin CV *inside* train only
  val    -> algorithm selection (champion = lowest weighted MAE among servable models)
  calib  -> split-conformal residual quantiles for predictive intervals
  test   -> untouched until the comparison above is fixed; reported once
The served model is fit on train+val. Preprocessing is inside each pipeline and therefore
fit only on the rows passed to fit().
"""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import time
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from valyou.config import get_settings
from valyou.db.models import json_safe
from valyou.features.build import FEATURE_DEFINITIONS, FEATURE_VERSION
from valyou.modeling import evaluate as ev
from valyou.modeling.algorithms import AlgorithmSpec, algorithm_specs, fit_pipeline
from valyou.modeling.splits import Splits
from valyou.modeling.torch_mlp import TorchMLPRegressor, torch_available

log = logging.getLogger(__name__)

INTERVAL_LEVEL = 0.8
MPG_BUCKETS = [(0, 15, "<15 mpg"), (15, 25, "15-25 mpg"), (25, 99, "25+ mpg")]


def mpg_bucket(mpg: pd.Series) -> pd.Series:
    out = pd.Series("<15 mpg", index=mpg.index)
    for lo, hi, lab in MPG_BUCKETS:
        out[(mpg >= lo) & (mpg < hi)] = lab
    return out


def conformal_quantiles(resid: np.ndarray, buckets: pd.Series, level: float = INTERVAL_LEVEL) -> dict:
    out = {}
    for lab in [b[2] for b in MPG_BUCKETS] + ["all"]:
        r = np.abs(resid) if lab == "all" else np.abs(resid[(buckets == lab).values])
        n = len(r)
        if n < 20:
            continue
        q = min(1.0, np.ceil((n + 1) * level) / n)
        out[lab] = {"q": float(np.quantile(r, q)), "n": int(n)}
    return out


def apply_intervals(pred: np.ndarray, mpg: pd.Series, quant: dict) -> tuple[np.ndarray, np.ndarray]:
    b = mpg_bucket(mpg)
    q = np.array([quant.get(x, quant["all"])["q"] for x in b])
    return pred - q, pred + q


def _algos(features: list[str]) -> list[AlgorithmSpec]:
    specs = algorithm_specs(features, get_settings().max_tuning_trials)
    if get_settings().enable_torch and torch_available():
        specs.append(
            AlgorithmSpec(
                "torch_mlp",
                "PyTorch tabular MLP (2 hidden layers, early stopping)",
                [{"hidden": (64, 32), "dropout": 0.1}, {"hidden": (32,), "dropout": 0.0}],
                lambda **p: TorchMLPRegressor(seed=get_settings().random_seed % 10000, **p),
            )
        )
    return specs


def _tune(
    spec: AlgorithmSpec, df: pd.DataFrame, features: list[str], seasons: list[str]
) -> tuple[dict, list]:
    if len(spec.grid) == 1:
        return spec.grid[0], []
    folds = seasons[-3:] if len(seasons) >= 4 else seasons[-1:]
    scores = []
    for params in spec.grid:
        maes = []
        for fs in folds:
            tr = df[df.target_season < fs]
            te = df[df.target_season == fs]
            if tr.empty or te.empty:
                continue
            est = fit_pipeline(spec.build(**params), tr[features].values, tr.target.values, tr.weight.values)
            maes.append(ev.weighted_mae(te.target, est.predict(te[features].values), te.weight))
        scores.append((float(np.mean(maes)) if maes else float("inf"), params))
    scores.sort(key=lambda t: t[0])
    return scores[0][1], [{"params": _jsonable(p), "cv_mae": round(s, 4)} for s, p in scores]


def _jsonable(p: dict) -> dict:
    return {k: (list(v) if isinstance(v, tuple) else v) for k, v in p.items()}


def run_suite(
    kind: str,
    df: pd.DataFrame,
    features: list[str],
    splits: Splits,
    *,
    target_def: str,
    units: str,
    data_version: str,
    shrinkage: dict,
    limitations: list[str],
    reference_cols: dict[str, str] | None = None,
    backtest_origins: list[str] | None = None,
) -> dict:
    t_start = time.time()
    settings = get_settings()
    d = df[df.has_target].sort_values(["target_season", "player_id"]).reset_index(drop=True)
    tr = d[d.target_season.isin(splits.train)]
    va = d[d.target_season == splits.val]
    ca = d[d.target_season == splits.calib]
    te = d[d.target_season == splits.test]
    trva = pd.concat([tr, va])
    results = []
    fitted = {}
    for spec in _algos(features):
        t0 = time.time()
        params, tuning = _tune(spec, tr, features, splits.train)
        est = fit_pipeline(spec.build(**params), tr[features].values, tr.target.values, tr.weight.values)
        val_m = ev.metrics(va.target, est.predict(va[features].values), va.weight)
        # Final (served) fit on train+val, calibrated on calib, evaluated once on test.
        final = fit_pipeline(
            spec.build(**params), trva[features].values, trva.target.values, trva.weight.values
        )
        cal_pred = final.predict(ca[features].values)
        quant = conformal_quantiles(ca.target.values - cal_pred, mpg_bucket(ca.mpg))
        test_pred = final.predict(te[features].values)
        lo, hi = apply_intervals(test_pred, te.mpg, quant)
        test_m = ev.metrics(te.target, test_pred, te.weight, lo, hi)
        te_eval = te.assign(pred=test_pred)
        test_m.update(ev.blocked_bootstrap_mae(te_eval, "pred"))
        info = getattr(final, "training_info_", None)
        results.append(
            {
                "algorithm": spec.name,
                "description": spec.description,
                "servable": spec.servable,
                "params": _jsonable(params),
                "tuning": tuning,
                "validation": val_m,
                "calibration": {"n": int(len(ca)), "conformal": quant},
                "test": test_m,
                "fit_seconds": round(time.time() - t0, 2),
                "training_info": info,
            }
        )
        fitted[spec.name] = (final, quant, te_eval)
        log.info("%s %s val MAE %.3f test MAE %.3f", kind, spec.name, val_m["mae"], test_m["mae"])

    # Reference-only comparisons (not servable, e.g. uses a rating unavailable after 2022)
    references = {}
    for name, col in (reference_cols or {}).items():
        sub_tr = trva[trva[col].notna()]
        slope = (
            float(np.polyfit(sub_tr[col], sub_tr.target, 1, w=sub_tr.weight)[0]) if len(sub_tr) > 10 else 1.0
        )
        icpt = (
            float(np.average(sub_tr.target - slope * sub_tr[col], weights=sub_tr.weight))
            if len(sub_tr) > 10
            else 0.0
        )
        for split_name, part in (("validation", va), ("test", te)):
            p = part[part[col].notna()]
            references.setdefault(name, {})[split_name] = ev.metrics(
                p.target, icpt + slope * p[col], p.weight
            )
        references[name]["fit"] = {"slope": round(slope, 4), "intercept": round(icpt, 4)}

    servable = [r for r in results if r["servable"]]
    champion = min(servable, key=lambda r: r["validation"]["mae"])
    simplest_close = [r for r in servable if r["validation"]["mae"] <= champion["validation"]["mae"] * 1.005]
    order = ["mean", "pm_baseline", "ridge", "lightgbm", "torch_mlp"]
    chosen = sorted(simplest_close, key=lambda r: order.index(r["algorithm"]))[0]
    rationale = (
        f"Lowest validation MAE among servable models was {champion['algorithm']} "
        f"({champion['validation']['mae']}). Selected {chosen['algorithm']}"
        + (" as the simplest model within 0.5% of the best." if chosen is not champion else ".")
    )

    # Rolling-origin backtest (re-tuned inside each origin's past).
    backtest = []
    for origin in backtest_origins or []:
        past = d[d.target_season < origin]
        fut = d[d.target_season == origin]
        past_seasons = sorted(past.target_season.unique())
        if len(past_seasons) < 2 or fut.empty:
            continue
        row = {"origin": origin, "n": int(len(fut))}
        for spec in _algos(features):
            params, _ = _tune(spec, past, features, past_seasons)
            est = fit_pipeline(
                spec.build(**params), past[features].values, past.target.values, past.weight.values
            )
            row[spec.name] = round(
                ev.weighted_mae(fut.target, est.predict(fut[features].values), fut.weight), 4
            )
        backtest.append(row)

    # Slice analysis for the chosen model on the test season
    final, quant, te_eval = fitted[chosen["algorithm"]]
    slices = {
        "minutes": mpg_bucket(te_eval.mpg),
        "experience": pd.cut(
            te_eval.experience, [-1, 1, 4, 8, 99], labels=["0-1", "2-4", "5-8", "9+"]
        ).astype(str),
        "prior_evidence": te_eval.no_prior.map({0: "has prior season", 1: "no prior"}),
        "role": pd.Series(np.where(te_eval.start_share >= 0.5, "starter", "bench"), index=te_eval.index),
    }
    if "salary_band" in te_eval:
        slices["salary_band"] = te_eval["salary_band"]
    sliced = ev.sliced_errors(te_eval, "pred", slices)

    version = (
        f"{kind}-{chosen['algorithm']}-{data_version}-{FEATURE_VERSION}-{datetime.utcnow():%Y%m%d%H%M%S}"
    )
    art_dir = settings.artifact_dir / version
    art_dir.mkdir(parents=True, exist_ok=True)
    art_path = art_dir / "model.joblib"
    # Joint calibration residuals (contribution, minutes, availability) for simulations.
    ca_pred = final.predict(ca[features].values)
    joint = pd.DataFrame({"resid": ca.target.values - ca_pred, "mpg_bucket": mpg_bucket(ca.mpg).values})
    if "next_mpg" in ca:
        joint["resid_mpg"] = (ca["next_mpg"] - ca["mpg"]).values
        joint["resid_avail"] = (ca["next_availability"] - ca["availability"]).values
    joint = joint.dropna()
    joblib.dump(
        {
            "estimator": final,
            "features": features,
            "conformal": quant,
            "level": INTERVAL_LEVEL,
            "calibration_residuals": joint.to_dict("list"),
        },
        art_path,
    )
    sha = hashlib.sha256(art_path.read_bytes()).hexdigest()
    card = {
        "version": version,
        "kind": kind,
        "algorithm": chosen["algorithm"],
        "target": target_def,
        "units": units,
        "features": [
            {
                "name": f,
                "definition": FEATURE_DEFINITIONS.get(f, ("", "", ""))[0],
                "unit": FEATURE_DEFINITIONS.get(f, ("", "", ""))[1],
                "kind": FEATURE_DEFINITIONS.get(f, ("", "", ""))[2],
            }
            for f in features
        ],
        "feature_version": FEATURE_VERSION,
        "data_version": data_version,
        "shrinkage": shrinkage,
        "splits": splits.to_dict(),
        "training_rows": {
            "train": int(len(tr)),
            "validation": int(len(va)),
            "calibration": int(len(ca)),
            "test": int(len(te)),
        },
        "served_model_fit_on": splits.train + [splits.val],
        "interval": {
            "type": "split-conformal empirical predictive interval",
            "level": INTERVAL_LEVEL,
            "calibrated_on": splits.calib,
            "conditioned_on": "minutes-per-game bucket",
        },
        "comparison": results,
        "references": references,
        "backtest": backtest,
        "slices_test": sliced,
        "selection_rationale": rationale,
        "limitations": limitations,
        "environment": {
            "python": platform.python_version(),
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "platform": platform.platform(),
            "seed": settings.random_seed,
        },
        "trained_at": datetime.utcnow().isoformat(),
        "train_seconds": round(time.time() - t_start, 1),
        "artifact_sha256": sha,
    }
    settings.metadata_dir.mkdir(parents=True, exist_ok=True)
    (settings.metadata_dir / f"{version}.json").write_text(json.dumps(json_safe(card), indent=2, default=str))
    return {
        "version": version,
        "card": card,
        "artifact_path": str(art_path),
        "sha256": sha,
        "algorithm": chosen["algorithm"],
    }


class ArtifactIntegrityError(RuntimeError):
    pass


def load_artifact(path: str, expected_sha256: str) -> dict:
    """Load only artifacts this system wrote, after verifying the recorded hash."""
    p = Path(path)
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ArtifactIntegrityError(f"artifact hash mismatch for {path}")
    return joblib.load(p)
