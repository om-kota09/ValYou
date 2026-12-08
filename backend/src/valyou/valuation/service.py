"""Single-player valuation for an explicit cutoff and observation window.

Everything numeric returned here is computed in Python from stored data, the promoted models
and the stored reference pool; the frontend only formats it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.explain.drivers import attribute
from valyou.features.accolades import with_accolades
from valyou.features.build import UNAVAILABLE_CONCEPTS, features_as_of, season_bounds
from valyou.features.store import current_data_version, load_accolades, load_logs, load_salaries, load_seasons
from valyou.features.windows import WindowError, resolve_window
from valyou.modeling.registry import get_or_fit_shrinkage, load_champion, predict
from valyou.valuation.mapping import (
    CONCAVE_EXPONENTS,
    MappingAssumptions,
    allocation_weight,
    points_above_replacement,
    sensitivity,
    value_given_pool,
)
from valyou.valuation.snapshots import latest_pool


class ValuationUnavailable(Exception):
    def __init__(self, reason: str, code: str = "unavailable"):
        super().__init__(reason)
        self.reason = reason
        self.code = code


@dataclass
class Context:
    data_version: str
    logs: pd.DataFrame
    params: object
    crun: m.ModelRun
    cart: dict
    mrun: m.ModelRun | None
    mart: dict | None
    bounds: pd.DataFrame
    caps: dict
    salaries: pd.DataFrame
    accolades: pd.DataFrame


def get_context(session: Session) -> Context:
    dv = current_data_version(session)
    if not dv:
        raise ValuationUnavailable("No data has been ingested yet.", "no_data")
    logs = load_logs(session, dv)
    params = get_or_fit_shrinkage(logs, dv)
    c = load_champion(session, "contribution")
    if c is None:
        raise ValuationUnavailable("No promoted contribution model. Run training.", "no_model")
    mk = load_champion(session, "market")
    seasons = load_seasons(session)
    return Context(
        data_version=dv,
        logs=logs,
        params=params,
        crun=c[0],
        cart=c[1],
        mrun=mk[0] if mk else None,
        mart=mk[1] if mk else None,
        bounds=_bounds_cached(dv, logs),
        caps=dict(zip(seasons.season_id, seasons.salary_cap, strict=True)),
        salaries=load_salaries(session),
        accolades=load_accolades(session),
    )


_bounds_memo: dict[str, pd.DataFrame] = {}


def _bounds_cached(dv: str, logs: pd.DataFrame) -> pd.DataFrame:
    if dv not in _bounds_memo:
        _bounds_memo[dv] = season_bounds(logs)
    return _bounds_memo[dv]


def resolve_season(bounds: pd.DataFrame, as_of: date, season_id: str | None) -> tuple[str, date, list[str]]:
    """Pick the valued season and clamp the cutoff to the data coverage. Returns warnings."""
    warns: list[str] = []
    first, last = bounds["start"].min().date(), bounds["end"].max().date()
    if as_of > last:
        warns.append(
            f"Requested cutoff {as_of} is after the latest available game ({last}); using {last}. Data is a historical snapshot, not current."
        )
        as_of = last
    if as_of < first:
        raise ValuationUnavailable(
            f"Cutoff {as_of} is before data coverage begins ({first}).", "out_of_range"
        )
    if season_id:
        if season_id not in bounds.index:
            raise ValuationUnavailable(f"Season {season_id} is not in the dataset.", "out_of_range")
        s_end = bounds.loc[season_id, "end"].date()
        s_start = bounds.loc[season_id, "start"].date()
        if as_of < s_start:
            raise ValuationUnavailable(
                f"Cutoff {as_of} is before season {season_id} began ({s_start}).", "out_of_range"
            )
        return season_id, min(as_of, s_end), warns
    # season containing as_of, else the most recently completed one
    for sid in reversed(bounds.index):
        if bounds.loc[sid, "start"].date() <= as_of:
            return sid, min(as_of, bounds.loc[sid, "end"].date()), warns
    raise ValuationUnavailable("No season found for cutoff.", "out_of_range")


def playoff_summary(logs: pd.DataFrame, player_id: int, season_id: str) -> dict:
    """The player's playoff line for the season (empty when the team did not play in the playoffs)."""
    po = logs[(logs.season_id == season_id) & (logs.game_type == "playoff") & (logs.player_id == player_id)]
    played = po[po.played == 1]
    if played.empty:
        return {
            "games": 0,
            "minutes": 0.0,
            "pts_per_game": None,
            "plus_minus_per_game": None,
            "last_date": None,
        }
    g = len(played)
    return {
        "games": g,
        "minutes": round(float(played.minutes.sum()), 1),
        "pts_per_game": round(float(played.pts.sum()) / g, 1),
        "plus_minus_per_game": round(float(played.plus_minus.sum()) / g, 1),
        "last_date": played.game_date.max().date(),
    }


def _salary_for(ctx: Context, player_id: int, season_id: str) -> dict:
    s = ctx.salaries[(ctx.salaries.player_id == player_id) & (ctx.salaries.season_id == season_id)]
    if s.empty:
        has_any = season_id in set(ctx.salaries.season_id)
        return {
            "amount": None,
            "basis": None,
            "reason": "No salary record for this player-season in the bundled source."
            if has_any
            else f"No salary source loaded for this deployment covers {season_id}.",
            "quality_flag": None,
        }
    r = s.iloc[0]
    return {
        "amount": float(r.amount),
        "basis": r.basis,
        "basis_label": "Reported annual salary (source does not distinguish cash salary from cap hit)",
        "team_label": r.team_label,
        "source": r.source_key,
        # pandas string columns hold a missing flag as NaN, which is truthy: normalise to None.
        "quality_flag": r.quality_flag if pd.notna(r.quality_flag) else None,
        "reason": None,
    }


def valuation(
    session: Session,
    player_id: int,
    *,
    as_of: date,
    window: str = "season_to_date",
    start: date | None = None,
    end: date | None = None,
    season_id: str | None = None,
    include_playoffs: bool = False,
) -> dict:
    ctx = get_context(session)
    player = session.get(m.Player, player_id)
    if player is None:
        raise ValuationUnavailable("Player not found.", "not_found")
    season_id, as_of, warnings = resolve_season(ctx.bounds, as_of, season_id)
    s_start = ctx.bounds.loc[season_id, "start"].date()
    s_end = ctx.bounds.loc[season_id, "end"].date()
    playoffs = playoff_summary(ctx.logs, player_id, season_id)
    game_types: tuple[str, ...] = ("regular",)
    if include_playoffs:
        # Playoff games extend the evidence past the regular season; the league reference pool
        # (and so the dollar scale) stays the regular-season one.
        game_types = ("regular", "playoff")
        if playoffs["last_date"] is not None and as_of >= s_end:
            as_of = playoffs["last_date"]  # the cutoff moves to the end of their playoff run
            s_end = as_of
    plogs = ctx.logs[
        (ctx.logs.player_id == player_id)
        & (ctx.logs.game_date <= pd.Timestamp(as_of))
        & (ctx.logs.game_type == "regular")
    ]
    played = plogs[plogs.played == 1]
    latest_game_date = played.game_date.max().date() if not played.empty else None
    try:
        w = resolve_window(
            window,
            as_of,
            season_start=s_start,
            season_end=s_end,
            start=start,
            end=end,
            latest_game_date=latest_game_date,
        )
    except WindowError as exc:
        raise ValuationUnavailable(str(exc), "bad_window") from exc

    feats = features_as_of(
        ctx.logs,
        as_of=as_of,
        window_start=w.start,
        window_end=w.end,
        params=ctx.params,
        player_ids=[player_id],
        game_types=game_types,
    )
    if player_id not in feats.index:
        raise ValuationUnavailable(
            "No games for this player in the window or the prior 365 days; there is no evidence to value.",
            "no_evidence",
        )
    frow = with_accolades(feats.loc[[player_id]], ctx.accolades, season_id)

    pool = latest_pool(
        session, season_id, min(as_of, ctx.bounds.loc[season_id, "end"].date()), ctx.crun.id, ctx.data_version
    )
    pool_note = None
    if pool is None:
        prev = ctx.bounds.index[max(0, list(ctx.bounds.index).index(season_id) - 1)]
        pool = latest_pool(session, prev, ctx.bounds.loc[prev, "end"].date(), ctx.crun.id, ctx.data_version)
        pool_note = f"No in-season reference pool yet; using the {prev} final pool."
        if pool is None:
            raise ValuationUnavailable(
                "Valuation snapshots have not been built for this season. Run the snapshot job.",
                "no_snapshots",
            )
    a = MappingAssumptions(
        replacement_level=pool.replacement_level,
        budget=pool.budget,
        budget_basis=pool.budget_basis,
        baseline_salary=pool.baseline_salary,
        pace=pool.pace,
        team_games=pool.team_games,
    )
    p, lo, hi = predict(ctx.cart, frow)
    mpg, avail = float(frow.mpg.iloc[0]), float(frow.availability.iloc[0])
    par = points_above_replacement(p, mpg, avail, a)
    v = float(value_given_pool(par, a, pool.pool_size, pool.total_positive_par)[0])
    v_lo = float(
        value_given_pool(
            points_above_replacement(lo, mpg, avail, a), a, pool.pool_size, pool.total_positive_par
        )[0]
    )
    v_hi = float(
        value_given_pool(
            points_above_replacement(hi, mpg, avail, a), a, pool.pool_size, pool.total_positive_par
        )[0]
    )
    cap = ctx.caps.get(season_id)
    market = None
    if ctx.mart is not None and cap:
        mp, mlo, mhi = predict(ctx.mart, frow)
        market = {
            "estimate": float(np.clip(mp[0], 0, 0.35) * cap),
            "lo": float(np.clip(mlo[0], 0, 0.35) * cap),
            "hi": float(np.clip(mhi[0], 0, 0.35) * cap),
            "cap_share": float(mp[0]),
            "cap": cap,
            "model_version": ctx.mrun.version,
            "definition": "Comparable-salary estimate: predicted salary as a share of cap for a player with this evidence, times this season's cap. Trained on annual salary snapshots (2011-12 to 2016-17), not signing events.",
            "drivers": _drivers(ctx.mart, frow, "share of cap"),
        }
    salary = _salary_for(ctx, player_id, season_id)
    surplus = None
    if salary["amount"] is not None:
        surplus = {
            "estimate": v - salary["amount"],
            "lo": v_lo - salary["amount"],
            "hi": v_hi - salary["amount"],
            "definition": "Model-estimated surplus = estimated annual basketball value for this season minus reported salary for the same season. Not a market mispricing claim.",
        }
    else:
        surplus = {"estimate": None, "reason": salary["reason"]}
    if salary.get("quality_flag"):
        warnings.append(
            "This salary figure equals the prior season's amount in the source, a pattern that often indicates a copy error. Treat it with caution."
        )

    win_games = int(frow.win_games.iloc[0])
    evidence = {
        "window": {"kind": w.kind, "label": w.label, "start": w.start, "end": w.end},
        "games": win_games,
        "minutes": float(frow.win_minutes.iloc[0]),
        "rostered_games": int(frow.win_rostered.iloc[0]),
        "unavailable_games": int(frow.win_out.iloc[0]),
        "coach_dnp_games": int(frow.win_dnp_coach.iloc[0]),
        "prior_games": int(frow.prior_games.iloc[0]),
        "prior_minutes": float(frow.prior_minutes.iloc[0]),
        "no_new_evidence": win_games == 0,
        "message": "No completed games in this period. The estimate below reflects prior evidence only."
        if win_games == 0
        else None,
        "observed": {
            k.replace("obs_", ""): _f(frow[k].iloc[0]) for k in frow.columns if k.startswith("obs_")
        },
        "blended": {
            k: _f(frow[k].iloc[0])
            for k in ("pts_100", "ts_pct", "ast_100", "tov_100", "pm_100", "usage_100", "mpg", "availability")
        },
        "shrinkage": {
            "k_box_possessions": ctx.params.k_box,
            "k_plus_minus_possessions": ctx.params.k_pm,
            "source": ctx.params.source,
        },
    }
    if 0 < win_games < 10:
        warnings.append(
            f"Small sample: {win_games} game(s) in this window. Recent evidence is heavily blended with the prior."
        )

    latest = None
    if w.kind == "latest_game" and latest_game_date is not None:
        latest = _latest_game_effect(ctx, player_id, latest_game_date, a, pool)

    # Sensitivity, including replacement level recomputed over the stored pool.
    sens = sensitivity(float(p[0]), mpg, avail, a, pool.pool_size, pool.total_positive_par)
    sens += _replacement_sensitivity(session, pool, float(p[0]), mpg, avail, a, v)

    return {
        "player": {"id": player.id, "name": player.name, "is_synthetic": player.is_synthetic},
        "season": season_id,
        "as_of": as_of,
        "includes_playoffs": bool(include_playoffs),
        "playoffs": {k: v for k, v in playoffs.items() if k != "last_date"},
        "team_id": None if pd.isna(frow.team_id.iloc[0]) else int(frow.team_id.iloc[0]),
        "observation_window": evidence["window"],
        "forecast_horizon": f"Annual value for the {season_id} season (regular season, {a.team_games} team games)",
        "game_type": "regular",
        "currency": "USD",
        "data_version": ctx.data_version,
        "model_versions": {
            "contribution": ctx.crun.version,
            "market": ctx.mrun.version if ctx.mrun else None,
        },
        "salary": salary,
        "contribution": {
            "estimate": float(p[0]),
            "lo": float(lo[0]),
            "hi": float(hi[0]),
            "units": "points per 100 possessions vs league average (RAPTOR scale)",
            "interval_type": f"{int(ctx.cart['level'] * 100)}% split-conformal predictive interval (calibrated on 2020-21 by minutes bucket)",
            "drivers": _drivers(ctx.cart, frow, "points per 100 possessions"),
            "basis": "Box-score-proxy forecast of next-season RAPTOR-scale impact; not causal wins.",
        },
        "value": {
            "estimate": v,
            "lo": v_lo,
            "hi": v_hi,
            "interval_type": "Contribution interval propagated through the dollar mapping with the league pool held fixed",
            "points_above_replacement": float(par[0]),
            "expected_mpg": mpg,
            "expected_availability": avail,
            "label": "Estimated annual basketball value (proxy-based)",
        },
        "market": market,
        "surplus": surplus,
        "assumptions": {
            **a.to_dict(),
            "pool_size": pool.pool_size,
            "pool_as_of": pool.as_of,
            "total_positive_par": pool.total_positive_par,
            "pool_note": pool_note,
            "budget_detail": pool.assumptions.get("budget_detail"),
            "learned": [
                "contribution forecast",
                "shrinkage strength",
                "market cap-share model",
                "interval widths",
            ],
            "declared": [
                "replacement level",
                "budget basis",
                "baseline per player",
                "availability prior",
                "team games",
            ],
        },
        "sensitivity": sens,
        "evidence": evidence,
        "latest_game": latest,
        "comparables": comparables(session, ctx, player_id, frow, season_id),
        "missing_signals": [{"concept": c, "reason": r} for c, r in UNAVAILABLE_CONCEPTS],
        "warnings": warnings,
    }


def _f(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) or pd.isna(x) else float(x)


def _drivers(art: dict, frow: pd.DataFrame, units: str) -> dict | None:
    at = attribute(art, frow)
    if at is None:
        return None
    at["units"] = units
    at["top_positive"] = [i for i in at["items"] if i["effect"] > 0][:4]
    at["top_negative"] = [i for i in at["items"] if i["effect"] < 0][:4]
    return at


def _replacement_sensitivity(
    session: Session,
    pool: m.ValuationPool,
    c: float,
    mpg: float,
    avail: float,
    a: MappingAssumptions,
    base: float,
) -> list[dict]:
    rows = session.execute(
        select(
            m.ValuationSnapshot.contribution,
            m.ValuationSnapshot.expected_minutes,
            m.ValuationSnapshot.expected_availability,
        ).where(
            m.ValuationSnapshot.as_of == pool.as_of,
            m.ValuationSnapshot.model_run_id == pool.model_run_id,
            m.ValuationSnapshot.data_version == pool.data_version,
        )
    ).all()
    if not rows:
        return []
    arr = np.array(rows, dtype=float)
    out = []
    for r in (a.replacement_level - 1.0, a.replacement_level + 1.0):
        a2 = MappingAssumptions(**{**a.to_dict(), "replacement_level": r})
        tot = float(np.maximum(points_above_replacement(arr[:, 0], arr[:, 1], arr[:, 2], a2), 0).sum())
        v = float(value_given_pool(points_above_replacement(c, mpg, avail, a2), a2, pool.pool_size, tot)[()])
        out.append(
            {"assumption": "Replacement level", "change": f"{r:+.1f} per 100", "value": v, "delta": v - base}
        )
    pool_par = points_above_replacement(arr[:, 0], arr[:, 1], arr[:, 2], a)
    par = points_above_replacement(c, mpg, avail, a)
    for g in CONCAVE_EXPONENTS:
        tot = float(allocation_weight(pool_par, g).sum())
        v = float(value_given_pool(par, a, pool.pool_size, tot, exponent=g)[()])
        out.append(
            {"assumption": "Allocation shape", "change": f"concave, PAR^{g:g}", "value": v, "delta": v - base}
        )
    return out


def _latest_game_effect(
    ctx: Context, player_id: int, gdate: date, a: MappingAssumptions, pool: m.ValuationPool
) -> dict:
    g = ctx.logs[
        (ctx.logs.player_id == player_id)
        & (ctx.logs.game_date == pd.Timestamp(gdate))
        & (ctx.logs.game_type == "regular")
    ].iloc[0]
    s_start = ctx.bounds.loc[pool.season_id, "start"].date()

    def est(cutoff: date):
        f = features_as_of(
            ctx.logs,
            as_of=cutoff,
            window_start=s_start,
            window_end=cutoff,
            params=ctx.params,
            player_ids=[player_id],
        )
        if player_id not in f.index:
            return None
        fr = f.loc[[player_id]]
        pc, _, _ = predict(ctx.cart, fr)
        par = points_above_replacement(pc, fr.mpg.iloc[0], fr.availability.iloc[0], a)
        return float(pc[0]), float(value_given_pool(par, a, pool.pool_size, pool.total_positive_par)[0])

    before = est(gdate - timedelta(days=1))
    after = est(gdate)
    line = {
        k: (None if pd.isna(g[k]) else float(g[k]))
        for k in (
            "minutes",
            "pts",
            "fgm",
            "fga",
            "fg3m",
            "fg3a",
            "ftm",
            "fta",
            "oreb",
            "dreb",
            "ast",
            "stl",
            "blk",
            "tov",
            "pf",
            "plus_minus",
        )
    }
    return {
        "game_id": int(g.game_id),
        "date": gdate,
        "team_id": int(g.team_id),
        "status": g.status,
        "line": line,
        "season_to_date_estimate_before": None
        if before is None
        else {"contribution": before[0], "value": before[1]},
        "season_to_date_estimate_after": None
        if after is None
        else {"contribution": after[0], "value": after[1]},
        "effect_on_value": None if before is None or after is None else after[1] - before[1],
        "note": "Effect of adding this one game to the season-to-date evidence. A single game moves the blended estimate only slightly by design.",
    }


SIM_FEATURES = [
    "pts_100",
    "usage_100",
    "ts_pct",
    "fg3a_rate",
    "ft_rate",
    "ast_100",
    "tov_100",
    "oreb_100",
    "dreb_100",
    "stl_100",
    "blk_100",
    "mpg",
    "start_share",
]


@lru_cache(maxsize=2)
def _season_matrix(data_version: str) -> pd.DataFrame:
    path = get_settings().processed_dir / f"season_features_{data_version}.parquet"
    if path.exists():
        return pd.read_parquet(path)
    return pd.DataFrame()


def build_season_matrix(session: Session) -> pd.DataFrame:
    """Full-season blended features for every player-season (for comparables)."""
    from valyou.modeling.datasets import season_features

    dv = current_data_version(session)
    logs = load_logs(session, dv)
    params = get_or_fit_shrinkage(logs, dv)
    parts = [season_features(logs, sid, params).reset_index() for sid in season_bounds(logs).index]
    df = pd.concat(parts, ignore_index=True)
    df = df[df.win_minutes >= 300]
    path = get_settings().processed_dir / f"season_features_{dv}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    _season_matrix.cache_clear()
    return df


def comparables(
    session: Session, ctx: Context, player_id: int, frow: pd.DataFrame, season_id: str, k: int = 5
) -> dict:
    mat = _season_matrix(ctx.data_version)
    if mat.empty:
        return {"method": None, "items": [], "reason": "Comparable matrix not built yet."}
    hist = mat[(mat.feature_season < season_id) & (mat.player_id != player_id)].dropna(subset=SIM_FEATURES)
    if hist.empty:
        return {"method": None, "items": [], "reason": "No earlier seasons to compare against."}
    mu, sd = hist[SIM_FEATURES].mean(), hist[SIM_FEATURES].std().replace(0, 1)
    x = ((frow[SIM_FEATURES].iloc[0] - mu) / sd).fillna(0).values
    Z = ((hist[SIM_FEATURES] - mu) / sd).fillna(0).values
    dist = np.sqrt(((Z - x) ** 2).sum(axis=1))
    idx = np.argsort(dist)[:k]
    picks = hist.iloc[idx].assign(distance=dist[idx])
    names = dict(
        session.execute(
            select(m.Player.id, m.Player.name).where(m.Player.id.in_(picks.player_id.tolist()))
        ).all()
    )
    sal = ctx.salaries.set_index(["player_id", "season_id"])["amount"]
    items = []
    for r in picks.itertuples():
        amt = sal.get((r.player_id, r.feature_season))
        cap = ctx.caps.get(r.feature_season)
        items.append(
            {
                "player_id": int(r.player_id),
                "name": names.get(r.player_id),
                "season": r.feature_season,
                "distance": round(float(r.distance), 3),
                "mpg": round(float(r.mpg), 1),
                "pts_100": round(float(r.pts_100), 1),
                "ts_pct": round(float(r.ts_pct), 3),
                "salary": None if amt is None or (isinstance(amt, float) and np.isnan(amt)) else float(amt),
                "salary_cap_share": None
                if amt is None or not cap or (isinstance(amt, float) and np.isnan(amt))
                else float(amt) / cap,
            }
        )
    return {
        "method": "Euclidean distance on standardized full-season blended box-score rates, minutes and start share, over earlier seasons only (players with 300+ minutes).",
        "items": items,
    }
