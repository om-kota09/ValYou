"""MLB valuation model.

Value: a hitter's runs added per plate appearance (RE24), or a pitcher's runs prevented per batter
faced, is shrunk toward the league average with an amount fitted from how well a player's odd
plate appearances predict his even ones. Runs above a replacement level, set by the players
beyond each position's regulars, then split what that position's players were paid that season.
Hitters are pooled by fielding position and pitchers by role, so each pool's pay is split only
among players doing the same job. Every player also gets a market estimate: a LightGBM model of
his share of league payroll from the previous season's evidence, scored on held-out seasons.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from valyou.mlb.reference import HITTER_POSITIONS, MIN_BF, MIN_PA, PITCHER_ROLES, starters

Z80 = 1.2816  # two-sided 80% normal interval
SKILLS = {"BAT": "bat", "SP": "pit", "RP": "pit"}  # shrinkage is fitted per skill


@dataclass(frozen=True)
class Shrinkage:
    k: float  # pseudo plate appearances of the league average added to every player
    reliability_half: float  # odd- vs even-plate-appearance correlation of runs per PA
    n_half: float  # median plate appearances per half in the fit
    sigma: float  # standard deviation of run value on a single plate appearance
    pairs: int


def _skill_rows(ps: pd.DataFrame, skill: str) -> pd.Series:
    if skill == "BAT":
        return ps.position.notna() & (ps.pa_credited >= MIN_PA)
    return (ps.role == skill) & (ps.bf_credited >= MIN_BF[skill])


def fit_shrinkage(halves: pd.DataFrame, ps: pd.DataFrame, skill: str, seasons: list[int]) -> Shrinkage:
    """Fit k from split-half reliability: r = n / (n + k) for a half of n plate appearances."""
    side = "bat" if skill == "BAT" else "pit"
    keep = ps[_skill_rows(ps, skill) & ps.season.isin(seasons)][["retro_id", "season"]]
    h = halves[(halves.side == side) & halves.season.isin(seasons)].merge(keep, on=["retro_id", "season"])
    w = h.pivot_table(
        index=["retro_id", "season"], columns="half", values=["n", "re24", "re24_sq"], aggfunc="sum"
    )
    w = w.dropna()
    odd = w[("re24", "odd")] / w[("n", "odd")]
    even = w[("re24", "even")] / w[("n", "even")]
    r = float(np.corrcoef(odd, even)[0, 1]) if len(w) > 10 else 0.0
    n_half = float(np.median(np.r_[w[("n", "odd")], w[("n", "even")]])) if len(w) else 100.0
    r = max(r, 0.02)  # a reliability near zero would mean infinite shrinkage
    k = n_half * (1 - r) / r
    # Per-PA spread around each player's own season rate, pooled over players.
    n = w[("n", "odd")] + w[("n", "even")]
    s = w[("re24", "odd")] + w[("re24", "even")]
    ss = w[("re24_sq", "odd")] + w[("re24_sq", "even")]
    sigma = float(np.sqrt((ss - s**2 / n).sum() / max((n - 1).sum(), 1)))
    return Shrinkage(k=float(k), reliability_half=r, n_half=n_half, sigma=sigma, pairs=int(len(w)))


def pool_columns(position: str) -> tuple[str, str]:
    """(opportunities, runs) columns for a pool: plate appearances or batters faced."""
    return ("pa_credited", "re24_bat") if position in HITTER_POSITIONS else ("bf_credited", "re24_pit")


def pool_rows(season_rows: pd.DataFrame, position: str) -> pd.Series:
    if position in HITTER_POSITIONS:
        return (season_rows.position == position) & (season_rows.pa_credited >= MIN_PA)
    return (season_rows.role == position) & (season_rows.bf_credited >= MIN_BF[position])


def primary_job(ps: pd.DataFrame) -> pd.Series:
    """'bat' or 'pit': which job a player's salary pays for (the one with more opportunities)."""
    return pd.Series(np.where(ps.bf_credited > ps.pa_credited, "pit", "bat"), index=ps.index)


def value_position(
    season_rows: pd.DataFrame,
    position: str,
    shrink: Shrinkage,
    season: int,
    budget_per_player: float | None = None,
    floor_override: float | None = None,
) -> pd.DataFrame:
    """Runs above replacement and dollar value for one position or pitching role in one season.

    The budget is what the league paid the pool's players that season (only salaries for the
    job a player mainly did); it is split as a floor per player plus the rest in proportion to
    runs above replacement. Seasons past the salary file use the last known budget per player.
    """
    opp, runs = pool_columns(position)
    df = season_rows[pool_rows(season_rows, position)].copy()
    if df.empty:
        return df
    df["opportunities"] = df[opp]
    df["runs"] = df[runs]
    mu = float(df.runs.sum() / df.opportunities.sum())
    df["runs_per_pa"] = df.runs / df.opportunities
    df["shrunk_runs_per_pa"] = (df.runs + shrink.k * mu) / (df.opportunities + shrink.k)
    sd = shrink.sigma / np.sqrt(df.opportunities + shrink.k)
    # Replacement: what teams got from players beyond the regulars, pooled over all their plate
    # appearances (averaging each backup's shrunk rate would pull every backup to the mean).
    if position in HITTER_POSITIONS:
        everyone = season_rows[(season_rows.position == position) & (season_rows.pa_credited > 0)]
    else:
        everyone = season_rows[(season_rows.role == position) & (season_rows.bf_credited > 0)]
    bench = everyone.sort_values(opp, ascending=False).iloc[starters(position, season) :]
    if bench[opp].sum() >= 500:
        replacement = float(bench[runs].sum() / bench[opp].sum())
    else:
        replacement = float(df.shrunk_runs_per_pa.quantile(0.1))
    df["rar"] = (df.shrunk_runs_per_pa - replacement) * df.opportunities
    df["rar_lo"] = (df.shrunk_runs_per_pa - Z80 * sd - replacement) * df.opportunities
    df["rar_hi"] = (df.shrunk_runs_per_pa + Z80 * sd - replacement) * df.opportunities

    job = "bat" if position in HITTER_POSITIONS else "pit"
    paid = df.salary.where(primary_job(df) == job).dropna()
    if budget_per_player is None:
        budget = float(paid.sum()) * len(df) / max(len(paid), 1)
        floor = float(paid.quantile(0.1)) if len(paid) else 0.0
        basis = "salaries"
    else:
        budget = budget_per_player * len(df)
        floor = floor_override or 0.0
        basis = "carried"
    residual = max(budget - floor * len(df), 0.0)
    pos_rar = np.maximum(df.rar, 0)
    total = float(pos_rar.sum()) or 1.0
    df["value"] = floor + residual * pos_rar / total
    df["value_lo"] = floor + residual * np.maximum(df.rar_lo, 0) / total
    df["value_hi"] = floor + residual * np.maximum(df.rar_hi, 0) / total
    df["valued_as"] = position
    df.attrs.update(
        position=position,
        season=season,
        mean_runs_per_pa=mu,
        replacement_runs_per_pa=replacement,
        budget=budget,
        floor=floor,
        pool=int(len(df)),
        with_salary=int(len(paid)),
        budget_basis=basis,
    )
    return df


# --- market model -------------------------------------------------------------------------------

MARKET_GROUPS = list(HITTER_POSITIONS) + list(PITCHER_ROLES)
_PREV = ["g", "pa_credited", "bf_credited", "re24_bat", "re24_pit", "hr", "h", "bb", "so", "sb", "ip_outs",
         "k", "er", "gs", "sv", "g_c", "g_ss", "g_dh"]  # fmt: skip


def market_group(ps: pd.DataFrame) -> pd.Series:
    """The job a player-season is priced as: his role if he mainly pitched, else his position."""
    return pd.Series(np.where(primary_job(ps) == "pit", ps.role, ps.position), index=ps.index)


def market_frame(ps: pd.DataFrame, players: pd.DataFrame, payroll: dict[int, float]) -> pd.DataFrame:
    """One row per player-season: target payroll share, features from the two previous seasons."""
    cur = ps[["retro_id", "season", "salary"]].copy()
    cur["group"] = market_group(ps)
    prev = ps[["retro_id", "season", *_PREV]].copy()
    prev["season"] += 1
    prev = prev.rename(columns={c: f"prev_{c}" for c in _PREV})
    prev2 = ps[["retro_id", "season", "pa_credited", "bf_credited", "re24_bat", "re24_pit"]].copy()
    prev2["season"] += 2
    prev2 = prev2.rename(
        columns={c: f"prev2_{c}" for c in ("pa_credited", "bf_credited", "re24_bat", "re24_pit")}
    )
    df = cur.merge(prev, on=["retro_id", "season"], how="left").merge(
        prev2, on=["retro_id", "season"], how="left"
    )
    bio = players.set_index("retro_id")
    df["age"] = df.season - pd.to_numeric(df.retro_id.map(bio.birth_year), errors="coerce")
    df["years_since_debut"] = df.season - pd.to_numeric(
        df.retro_id.map(bio.mlb_played_first), errors="coerce"
    )
    df["payroll"] = df.season.map(payroll)
    df["share"] = df.salary / df.payroll
    return df[df.group.notna()]


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df[[c for c in df.columns if c.startswith(("prev_", "prev2_"))] + ["age", "years_since_debut"]].copy()
    for g in MARKET_GROUPS:
        x[f"is_{g}"] = (df.group == g).astype(float)
    return x


MIN_SHARE = 1e-5  # floor for predicted payroll shares, far below any real salary


def _fit_quantiles(tr: pd.DataFrame, seed: int) -> dict:
    import lightgbm as lgb

    params = dict(n_estimators=500, learning_rate=0.04, num_leaves=31, min_child_samples=30,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=seed, verbose=-1)  # fmt: skip
    return {
        q: lgb.LGBMRegressor(objective="quantile", alpha=q, **params).fit(_features(tr), tr.share)
        for q in (0.1, 0.5, 0.9)
    }


def _raw_bounds(models: dict, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    x = _features(df)
    lo = np.clip(models[0.1].predict(x), MIN_SHARE, 0.05)
    hi = np.clip(models[0.9].predict(x), MIN_SHARE, 0.05)
    return np.minimum(lo, hi), np.maximum(lo, hi)


def conformal_scale(models: dict, cal: pd.DataFrame, coverage: float = 0.8) -> float:
    """How far, in log share, to widen the 10th-90th percentile band so it covers `coverage` of `cal`.

    Conformalized quantile regression (Romano et al., 2019) on a log scale: each calibration
    salary scores max(log lo - log y, log y - log hi), its distance outside the band (negative
    inside). The band is moved out by the finite-sample `coverage` quantile of those scores, so
    a band that was too narrow widens and one that was too wide narrows.
    """
    lo, hi = _raw_bounds(models, cal)
    y = np.log(cal.share.to_numpy())
    scores = np.maximum(np.log(lo) - y, y - np.log(hi))
    n = len(scores)
    level = min(1.0, np.ceil((n + 1) * coverage) / n)
    return float(np.quantile(scores, level, method="higher"))


def _bounds(models: dict, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = _raw_bounds(models, df)
    k = models.get("scale", 0.0)
    return lo * np.exp(-k), hi * np.exp(k)


def train_market(
    frame: pd.DataFrame,
    train_seasons: list[int],
    test_seasons: list[int],
    calib_seasons: int = 2,
    seed: int = 7,
):
    """Fit median, 10th and 90th percentile models, calibrate the band, and evaluate on held-out seasons.

    The last `calib_seasons` of the training seasons are held back to calibrate the 80% band
    (see `conformal_scale`); the models used for evaluation never see the test seasons, and the
    calibration never sees them either.
    """
    labelled = frame[frame.share.notna() & (frame.share > 0)]
    fit_seasons = sorted(train_seasons)[:-calib_seasons]
    cal_seasons = sorted(train_seasons)[-calib_seasons:]
    tr = labelled[labelled.season.isin(fit_seasons)]
    cal = labelled[labelled.season.isin(cal_seasons)]
    te = labelled[labelled.season.isin(test_seasons)]
    models = _fit_quantiles(tr, seed)
    models["scale"] = conformal_scale(models, cal)
    pred = models[0.5].predict(_features(te)) * te.payroll
    base = te.group.map(tr.groupby("group").share.mean()) * te.payroll
    err = np.abs(pred - te.salary)
    err_base = np.abs(base - te.salary)
    raw_lo, raw_hi = _raw_bounds(models, te)
    lo, hi = _bounds(models, te)
    inside = (te.share >= lo) & (te.share <= hi)
    raw_inside = (te.share >= raw_lo) & (te.share <= raw_hi)
    by_group = {
        g: {
            "n": int((te.group == g).sum()),
            "mae": float(err[te.group == g].mean()),
            "baseline_mae": float(err_base[te.group == g].mean()),
            "interval_80_coverage": float(inside[te.group == g].mean()),
        }
        for g in MARKET_GROUPS
        if (te.group == g).any()
    }
    evaluation = {
        "train_seasons": [min(fit_seasons), max(fit_seasons)],
        "calibration_seasons": [min(cal_seasons), max(cal_seasons)],
        "test_seasons": [min(test_seasons), max(test_seasons)],
        "n_train": int(len(tr)),
        "n_calibration": int(len(cal)),
        "n_test": int(len(te)),
        "mae": float(err.mean()),
        "baseline_mae": float(err_base.mean()),
        "median_salary_test": float(te.salary.median()),
        "improvement_vs_baseline": 1 - float(err.mean()) / float(err_base.mean())
        if err_base.mean()
        else None,
        "interval_80_coverage": float(inside.mean()),
        "interval_80_coverage_uncalibrated": float(raw_inside.mean()),
        "interval_scale": float(np.exp(models["scale"])),
        "baseline": "mean payroll share of the position or pitching role in the training seasons",
        "by_group": by_group,
    }
    return models, evaluation


def predict_market(models: dict, frame: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    out["market_estimate"] = np.clip(models[0.5].predict(_features(frame)), 0.0, 0.05) * frame.payroll
    lo, hi = _bounds(models, frame)
    # Quantile models are fitted separately and can cross the median; keep the band around it.
    out["market_lo"] = np.minimum(lo * frame.payroll, out.market_estimate)
    out["market_hi"] = np.maximum(hi * frame.payroll, out.market_estimate)
    return out
