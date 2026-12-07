"""Training orchestration, model registry, and atomic promotion/rollback."""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.features.accolades import ACCOLADE_FEATURES
from valyou.features.build import FEATURE_VERSION, MODEL_FEATURES, ShrinkageParams
from valyou.features.shrinkage import fit_shrinkage
from valyou.features.store import (
    current_data_version,
    load_accolades,
    load_impact,
    load_logs,
    load_salaries,
    load_seasons,
)
from valyou.modeling.datasets import build_contribution_dataset, build_market_dataset
from valyou.modeling.splits import Splits

log = logging.getLogger(__name__)


def _train():
    """The training module pulls in scikit-learn and LightGBM; import it only when needed so the
    API process starts quickly and loads models in the background."""
    from valyou.modeling import train

    return train


SHRINKAGE_FIT_SEASONS = ["2011-12", "2012-13", "2013-14", "2014-15", "2015-16"]

CONTRIBUTION_SPLITS = Splits(
    train=["2013-14", "2014-15", "2015-16", "2016-17", "2017-18", "2018-19"],
    val="2019-20",
    calib="2020-21",
    test="2021-22",
)
MARKET_SPLITS = Splits(
    train=["2011-12", "2012-13", "2013-14", "2014-15", "2015-16", "2016-17"],
    val="2017-18",
    calib="2018-19",
    test="2019-20",
)

CONTRIBUTION_TARGET = (
    "Next-season FiveThirtyEight RAPTOR total (points per 100 possessions relative to league average), "
    "players with >= 250 target-season minutes, weighted by min(target minutes, 2500)/2500. "
    "RAPTOR is itself an estimate combining box-score and on/off data; it is used as the best available "
    "public impact target, not as ground truth."
)
MARKET_TARGET = (
    "Reported salary in season s divided by that season's salary cap, from box-score evidence through "
    "season s-1. Annual salary snapshots, not contract signing events: a salary-comparison model."
)


def shrinkage_path(data_version: str):
    return get_settings().metadata_dir / f"shrinkage-{data_version}.json"


def get_or_fit_shrinkage(logs: pd.DataFrame, data_version: str) -> ShrinkageParams:
    p = shrinkage_path(data_version)
    if p.exists():
        d = json.loads(p.read_text())
        return ShrinkageParams(**d)
    params = fit_shrinkage(logs, SHRINKAGE_FIT_SEASONS)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(params.to_dict(), indent=2))
    return params


def salary_band(share: pd.Series) -> pd.Series:
    return (
        pd.cut(share, [-1, 0.03, 0.10, 0.20, 1.0], labels=["<3% cap", "3-10% cap", "10-20% cap", "20%+ cap"])
        .astype(str)
        .where(share.notna(), "no salary record")
    )


def train_all(
    session: Session, *, kinds=("contribution", "market"), promote: bool = True, progress=lambda p, msg: None
) -> list[m.ModelRun]:
    data_version = current_data_version(session)
    if not data_version:
        raise RuntimeError("No successful ingestion run; run ingestion first.")
    progress(0.05, "loading logs")
    logs = load_logs(session, data_version)
    progress(0.1, "fitting shrinkage on early seasons")
    params = get_or_fit_shrinkage(logs, data_version)
    impact = load_impact(session)
    salaries = load_salaries(session)
    seasons = load_seasons(session)
    runs = []
    if "contribution" in kinds:
        progress(0.2, "building contribution dataset")
        df = build_contribution_dataset(logs, impact, params)
        cur = impact[impact.source == "raptor_modern"][["player_id", "season_id", "total"]].rename(
            columns={"season_id": "feature_season", "total": "ref_current_raptor"}
        )
        df = df.merge(cur, on=["player_id", "feature_season"], how="left")
        caps = dict(zip(seasons.season_id, seasons.salary_cap, strict=True))
        sal = salaries.rename(columns={"season_id": "target_season"})[
            ["player_id", "target_season", "amount"]
        ]
        df = df.merge(
            sal.drop_duplicates(["player_id", "target_season"]), on=["player_id", "target_season"], how="left"
        )
        df["salary_band"] = salary_band(df.amount / df.target_season.map(caps))
        progress(0.3, "training contribution models")
        res = _train().run_suite(
            "contribution",
            df,
            MODEL_FEATURES,
            CONTRIBUTION_SPLITS,
            target_def=CONTRIBUTION_TARGET,
            units="points per 100 possessions vs league average (RAPTOR scale)",
            data_version=data_version,
            shrinkage=params.to_dict(),
            limitations=[
                "Box-score features only; no lineup/stint data, so defensive impact is weakly measured.",
                "Target is an external estimate (RAPTOR), available only through 2021-22.",
                "2019-20 (bubble) and 2020-21 (72 games, limited crowds) are shifted seasons used for validation/calibration.",
                "Age is unavailable; experience-in-dataset is left-censored at 2010-11.",
                "Salary is not an input.",
            ],
            reference_cols={"current_raptor_carry_forward (not servable after 2022)": "ref_current_raptor"},
            backtest_origins=["2016-17", "2017-18", "2018-19", "2019-20", "2020-21", "2021-22"],
        )
        runs.append(_register(session, "contribution", res, data_version, promote))
    if "market" in kinds:
        progress(0.6, "building market dataset")
        df = build_market_dataset(logs, salaries, seasons, params, load_accolades(session))
        progress(0.7, "training market models")
        res = _train().run_suite(
            "market",
            df,
            MODEL_FEATURES + ACCOLADE_FEATURES,
            MARKET_SPLITS,
            target_def=MARKET_TARGET,
            units="share of season salary cap",
            data_version=data_version,
            shrinkage=params.to_dict(),
            limitations=[
                "Trained on annual salary snapshots, not signing events; multi-year deals repeat across seasons.",
                "Contract type (rookie scale, minimum, max, extension, RFA/UFA) is unknown, so structural pricing rules are not modeled.",
                "Rows flagged as repeated prior-season amounts (likely source copy errors) are excluded.",
                "Trained on salaries through 2019-20 (split fixed for comparability); later seasons apply cap-share pricing to each season's cap.",
            ],
            backtest_origins=["2014-15", "2015-16", "2016-17", "2017-18", "2018-19", "2019-20"],
        )
        runs.append(_register(session, "market", res, data_version, promote))
    progress(1.0, "done")
    return runs


def _register(session: Session, kind: str, res: dict, data_version: str, promote: bool) -> m.ModelRun:
    run = m.ModelRun(
        kind=kind,
        algorithm=res["algorithm"],
        version=res["version"],
        status="trained",
        data_version=data_version,
        feature_version=FEATURE_VERSION,
        artifact_path=res["artifact_path"],
        artifact_sha256=res["sha256"],
        metrics={
            r["algorithm"]: {"validation": r["validation"], "test": r["test"]}
            for r in res["card"]["comparison"]
        },
        card=json.loads(json.dumps(res["card"], default=str)),
    )
    session.add(run)
    session.flush()
    if promote:
        promote_run(session, run.id, reason="initial training: selected on validation season")
    session.commit()
    return run


def champion(session: Session, kind: str) -> m.ModelRun | None:
    p = session.execute(
        select(m.ModelPromotion)
        .where(m.ModelPromotion.kind == kind)
        .order_by(m.ModelPromotion.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return session.get(m.ModelRun, p.model_run_id) if p else None


def promote_run(session: Session, run_id: int, reason: str = "") -> m.ModelPromotion:
    run = session.get(m.ModelRun, run_id)
    if run is None or run.status != "trained":
        raise ValueError("only successfully trained runs can be promoted")
    _train().load_artifact(run.artifact_path, run.artifact_sha256)  # integrity check before promotion
    prev = champion(session, run.kind)
    promo = m.ModelPromotion(
        kind=run.kind, model_run_id=run.id, previous_model_run_id=prev.id if prev else None, reason=reason
    )
    session.add(promo)
    session.flush()
    return promo


def rollback(session: Session, kind: str) -> m.ModelPromotion:
    cur = session.execute(
        select(m.ModelPromotion)
        .where(m.ModelPromotion.kind == kind)
        .order_by(m.ModelPromotion.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if cur is None or cur.previous_model_run_id is None:
        raise ValueError("nothing to roll back to")
    return promote_run(session, cur.previous_model_run_id, reason=f"rollback from run {cur.model_run_id}")


_artifact_cache: dict[tuple[int, str], dict] = {}


def load_champion(session: Session, kind: str) -> tuple[m.ModelRun, dict] | None:
    run = champion(session, kind)
    if run is None:
        return None
    key = (run.id, run.artifact_sha256)
    if key not in _artifact_cache:
        _artifact_cache[key] = _train().load_artifact(run.artifact_path, run.artifact_sha256)
    return run, _artifact_cache[key]


def predict(art: dict, feats: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from valyou.modeling.train import apply_intervals

    X = feats[art["features"]].values
    p = art["estimator"].predict(X)
    lo, hi = apply_intervals(p, feats["mpg"], art["conformal"])
    return p, lo, hi
