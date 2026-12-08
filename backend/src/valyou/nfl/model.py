"""NFL valuation model.

Performance value (QB, RB, WR, TE): a player's EPA per credited play is shrunk toward his
position's average, with the amount of shrinkage fitted from how well odd weeks predict even
weeks. Points above a replacement-level player, at full-season pace, then split what the league
paid the position's players that season. Every position also gets a market estimate: a LightGBM
model of cap share from the previous season's evidence, scored on held-out seasons.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from valyou.nfl.reference import MIN_PLAYS, NFL_SALARY_CAP, STARTERS, VALUED_POSITIONS, scheduled_games

Z80 = 1.2816  # two-sided 80% normal interval


@dataclass(frozen=True)
class Shrinkage:
    k: float  # pseudo-plays of the position average added to every player
    reliability_half: float  # odd-week vs even-week correlation of EPA per play
    n_half: float  # median plays per half-season in the fit
    sigma: float  # standard deviation of EPA on a single play
    pairs: int


def fit_shrinkage(weekly: pd.DataFrame, position: str, seasons: list[int]) -> Shrinkage:
    """Fit k from split-half reliability: r = n / (n + k) for a half of n plays."""
    w = weekly[(weekly.position == position) & weekly.season.isin(seasons) & (weekly.plays > 0)]
    w = w.assign(half=np.where(w.week % 2 == 1, "odd", "even"))
    h = w.groupby(["gsis_id", "season", "half"])[["plays", "epa"]].sum().unstack("half")
    h = h.dropna()
    floor = MIN_PLAYS[position] / 2
    h = h[(h[("plays", "odd")] >= floor) & (h[("plays", "even")] >= floor)]
    odd = h[("epa", "odd")] / h[("plays", "odd")]
    even = h[("epa", "even")] / h[("plays", "even")]
    r = float(np.corrcoef(odd, even)[0, 1]) if len(h) > 10 else 0.0
    n_half = float(np.median(np.r_[h[("plays", "odd")], h[("plays", "even")]])) if len(h) else 100.0
    r = max(r, 0.02)  # a reliability near zero would mean infinite shrinkage
    k = n_half * (1 - r) / r
    # Per-play spread from week-to-week scatter around each player's season rate.
    season_rate = w.groupby(["gsis_id", "season"]).apply(
        lambda g: g.epa.sum() / g.plays.sum(), include_groups=False
    )
    w2 = w.join(season_rate.rename("rate_s"), on=["gsis_id", "season"])
    resid = w2.plays * (w2.epa / w2.plays - w2.rate_s) ** 2
    sigma = float(np.sqrt(resid.sum() / max(len(w2) - len(season_rate), 1)))
    return Shrinkage(k=float(k), reliability_half=r, n_half=n_half, sigma=sigma, pairs=int(len(h)))


def team_games_played(weekly: pd.DataFrame, season: int) -> float:
    w = weekly[weekly.season == season]
    if w.empty:
        return float(scheduled_games(season))
    return float(w.groupby("team").week.nunique().median())


def value_position(
    season_rows: pd.DataFrame, position: str, shrink: Shrinkage, team_games: float, season: int
) -> pd.DataFrame:
    """Points above replacement and dollar value for one position in one season.

    The budget is what the league paid (cap numbers) the position's pool players that season;
    it is split as a floor per player plus the rest in proportion to points above replacement.
    """
    df = season_rows[(season_rows.position == position) & (season_rows.plays >= MIN_PLAYS[position])].copy()
    if df.empty:
        return df
    mu = float(df.epa.sum() / df.plays.sum())
    df["epa_per_play"] = df.epa / df.plays
    df["shrunk_epa_per_play"] = (df.epa + shrink.k * mu) / (df.plays + shrink.k)
    sd = shrink.sigma / np.sqrt(df.plays + shrink.k)
    # Replacement: what teams got from players outside the starter count, pooled over all their
    # plays. (Averaging each backup's shrunk rate would pull every backup to the position mean.)
    all_pos = season_rows[(season_rows.position == position) & (season_rows.plays > 0)]
    ranked = all_pos.sort_values("plays", ascending=False)
    bench = ranked.iloc[STARTERS[position] :]
    if bench.plays.sum() >= 100:
        replacement = float(bench.epa.sum() / bench.plays.sum())
    else:
        replacement = float(df.shrunk_epa_per_play.quantile(0.1))
    pace = scheduled_games(season) / max(team_games, 1.0)
    plays_pace = df.plays * min(pace, scheduled_games(season))
    df["par"] = (df.shrunk_epa_per_play - replacement) * plays_pace
    df["par_lo"] = (df.shrunk_epa_per_play - Z80 * sd - replacement) * plays_pace
    df["par_hi"] = (df.shrunk_epa_per_play + Z80 * sd - replacement) * plays_pace

    capped = df.cap_number.dropna()
    budget = float(capped.sum()) * len(df) / max(len(capped), 1)
    floor = float(capped.quantile(0.1)) if len(capped) else 0.0
    residual = max(budget - floor * len(df), 0.0)
    pos_par = np.maximum(df.par, 0)
    total = float(pos_par.sum()) or 1.0
    df["value"] = floor + residual * pos_par / total
    df["value_lo"] = floor + residual * np.maximum(df.par_lo, 0) / total
    df["value_hi"] = floor + residual * np.maximum(df.par_hi, 0) / total
    df.attrs.update(
        position=position,
        season=season,
        mean_epa_per_play=mu,
        replacement_epa_per_play=replacement,
        budget=budget,
        floor=floor,
        pool=int(len(df)),
        with_cap=int(len(capped)),
        team_games=team_games,
    )
    return df


# --- market model -------------------------------------------------------------------------------

MARKET_POSITIONS = ["QB", "RB", "WR", "TE", "OL", "DL", "LB", "DB", "ST"]
_POS_TO_GROUP = {
    "QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE",
    "T": "OL", "G": "OL", "C": "OL", "OL": "OL", "OT": "OL", "OG": "OL",
    "DE": "DL", "DT": "DL", "NT": "DL", "DL": "DL", "ED": "DL", "IDL": "DL",
    "LB": "LB", "ILB": "LB", "OLB": "LB", "MLB": "LB",
    "CB": "DB", "S": "DB", "FS": "DB", "SS": "DB", "DB": "DB", "SAF": "DB",
    "K": "ST", "P": "ST", "LS": "ST",
}  # fmt: skip
_PREV = ["games", "plays", "epa", "offense_share", "defense_share", "st_snaps", "passing_yards", "passing_tds",
         "rushing_yards", "rushing_tds", "receiving_yards", "receiving_tds", "def_tackles_solo", "def_sacks",
         "def_qb_hits", "def_interceptions", "def_pass_defended", "def_tackles_for_loss", "fg_made", "pt_att"]  # fmt: skip


def position_group(pos: pd.Series) -> pd.Series:
    return pos.map(_POS_TO_GROUP)


def market_frame(ps: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """One row per player-season: target cap share, features from that player's previous season."""
    cur = ps[["gsis_id", "season", "position", "cap_number"]].copy()
    prev = ps[["gsis_id", "season", *_PREV]].copy()
    prev["season"] += 1
    prev = prev.rename(columns={c: f"prev_{c}" for c in _PREV})
    prev2 = ps[["gsis_id", "season", "games", "offense_share", "defense_share"]].copy()
    prev2["season"] += 2
    prev2 = prev2.rename(
        columns={
            "games": "prev2_games",
            "offense_share": "prev2_offense_share",
            "defense_share": "prev2_defense_share",
        }
    )
    df = cur.merge(prev, on=["gsis_id", "season"], how="left").merge(
        prev2, on=["gsis_id", "season"], how="left"
    )
    bio = players.set_index("gsis_id")
    birth = pd.to_datetime(df.gsis_id.map(bio.birth_date), errors="coerce")
    df["age"] = df.season - birth.dt.year
    df["draft_pick"] = pd.to_numeric(df.gsis_id.map(bio.draft_pick), errors="coerce").fillna(300)
    df["years_since_draft"] = df.season - pd.to_numeric(df.gsis_id.map(bio.draft_year), errors="coerce")
    df["group"] = position_group(df.position.fillna(df.gsis_id.map(bio.position)))
    df["cap"] = df.season.map(NFL_SALARY_CAP)
    df["cap_share"] = df.cap_number / df.cap
    return df[df.group.notna()]


def _features(df: pd.DataFrame) -> pd.DataFrame:
    x = df[
        [c for c in df.columns if c.startswith(("prev_", "prev2_"))]
        + ["age", "draft_pick", "years_since_draft"]
    ].copy()
    for g in MARKET_POSITIONS:
        x[f"is_{g}"] = (df.group == g).astype(float)
    return x


def train_market(frame: pd.DataFrame, train_seasons: list[int], test_seasons: list[int], seed: int = 7):
    """Fit median, 10th and 90th percentile models; return them with a held-out evaluation."""
    import lightgbm as lgb

    labelled = frame[frame.cap_share.notna() & (frame.cap_share > 0)]
    tr = labelled[labelled.season.isin(train_seasons)]
    te = labelled[labelled.season.isin(test_seasons)]
    params = dict(n_estimators=400, learning_rate=0.04, num_leaves=31, min_child_samples=40,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=seed, verbose=-1)  # fmt: skip
    models = {
        q: lgb.LGBMRegressor(objective="quantile", alpha=q, **params).fit(_features(tr), tr.cap_share)
        for q in (0.1, 0.5, 0.9)
    }
    pred = models[0.5].predict(_features(te))
    base = te.group.map(tr.groupby("group").cap_share.mean())
    mae = float(np.mean(np.abs(pred - te.cap_share)))
    mae_base = float(np.mean(np.abs(base - te.cap_share)))
    lo, hi = models[0.1].predict(_features(te)), models[0.9].predict(_features(te))
    coverage = float(np.mean((te.cap_share >= lo) & (te.cap_share <= hi)))
    by_group = {
        g: {
            "n": int((te.group == g).sum()),
            "mae_cap_share": float(np.mean(np.abs(pred[te.group == g] - te.cap_share[te.group == g]))),
            "baseline_mae_cap_share": float(
                np.mean(np.abs(base[te.group == g] - te.cap_share[te.group == g]))
            ),
        }
        for g in MARKET_POSITIONS
        if (te.group == g).any()
    }
    evaluation = {
        "train_seasons": [min(train_seasons), max(train_seasons)],
        "test_seasons": [min(test_seasons), max(test_seasons)],
        "n_train": int(len(tr)),
        "n_test": int(len(te)),
        "mae_cap_share": mae,
        "baseline_mae_cap_share": mae_base,
        "improvement_vs_baseline": 1 - mae / mae_base if mae_base else None,
        "interval_80_coverage": coverage,
        "baseline": "mean cap share of the position group in the training seasons",
        "by_group": by_group,
    }
    return models, evaluation


def predict_market(models, frame: pd.DataFrame) -> pd.DataFrame:
    x = _features(frame)
    out = pd.DataFrame(index=frame.index)
    for q, col in ((0.5, "market_estimate"), (0.1, "market_lo"), (0.9, "market_hi")):
        out[col] = np.clip(models[q].predict(x), 0.0, 0.3) * frame.cap
    # Quantile models are fitted separately and can cross; keep the interval ordered.
    out["market_lo"] = np.minimum(out.market_lo, out.market_estimate)
    out["market_hi"] = np.maximum(out.market_hi, out.market_estimate)
    return out


VALUED = VALUED_POSITIONS
