"""Accolade features for the market (salary) model.

Every feature is measured strictly before the salary season it describes: a salary for season
S is set by contracts signed with honors through S-1 known (All-NBA teams are announced in May,
before free agency). The same definition is used in training (salary in S from features of S-1)
and in serving (market estimate for S), so neither sees honors from the season being priced.
Contribution models never receive these columns.
"""

from __future__ import annotations

import pandas as pd

ACCOLADE_FEATURE_DEFINITIONS: dict[str, tuple[str, str, str]] = {
    "all_star_last": ("All-Star selection in the season before", "flag", "measured"),
    "all_star_3y": ("All-Star selections in the three seasons before", "count", "measured"),
    "all_star_career": ("Career All-Star selections before this season", "count", "measured"),
    "all_nba_last": ("All-NBA team in the season before (3 = 1st, 2 = 2nd, 1 = 3rd)", "points", "measured"),
    "all_nba_3y": ("All-NBA selections in the three seasons before", "count", "measured"),
    "all_defense_3y": ("All-Defensive selections in the three seasons before", "count", "measured"),
    "mvp_share_last": ("MVP vote share in the season before", "share", "measured"),
    "award_wins_3y": (
        "MVP, Defensive Player, Rookie, Sixth Man or Most Improved wins in the three seasons before",
        "count",
        "measured",
    ),
    "supermax_eligible": (
        "All-NBA in the season before, or in two of the three before (the designated-veteran honor "
        "test; years-of-service rules are not checked)",
        "flag",
        "measured",
    ),
}
ACCOLADE_FEATURES = list(ACCOLADE_FEATURE_DEFINITIONS)
_TEAM_POINTS = {"1st": 3, "2nd": 2, "3rd": 1}
_MAJOR_AWARDS = {"mvp", "dpoy", "roy", "smoy", "mip"}


def _start_year(season_id: str) -> int:
    return int(season_id[:4])


def accolade_features(acc: pd.DataFrame, player_ids, salary_season: str) -> pd.DataFrame:
    """Accolade features per player for the salary season `salary_season` (honors before it only)."""
    ids = pd.Index(pd.unique(pd.Series(list(player_ids), dtype="int64")), name="player_id")
    out = pd.DataFrame(0.0, index=ids, columns=ACCOLADE_FEATURES)
    if acc is None or acc.empty or ids.empty:
        return out
    y = _start_year(salary_season)
    a = acc[acc.player_id.isin(ids)].copy()
    a["y"] = a.season_id.map(_start_year)
    a = a[a.y < y]
    if a.empty:
        return out
    last, last3 = a.y == y - 1, a.y >= y - 3

    def count(mask) -> pd.Series:
        return a[mask].groupby("player_id").size()

    star = a.kind == "all_star"
    nba = a.kind == "all_nba"
    out["all_star_last"] = count(star & last)
    out["all_star_3y"] = count(star & last3)
    out["all_star_career"] = count(star)
    out["all_nba_last"] = (
        a[nba & last].assign(p=lambda d: d.detail.map(_TEAM_POINTS)).groupby("player_id").p.max()
    )
    out["all_nba_3y"] = count(nba & last3)
    out["all_defense_3y"] = count((a.kind == "all_defense") & last3)
    mvp = a[(a.kind == "award") & (a.detail == "mvp") & last]
    out["mvp_share_last"] = mvp.groupby("player_id").vote_share.max()
    out["award_wins_3y"] = count((a.kind == "award") & a.detail.isin(_MAJOR_AWARDS) & a.won & last3)
    out = out.fillna(0.0)
    out["supermax_eligible"] = ((out.all_nba_last > 0) | (out.all_nba_3y >= 2)).astype(float)
    return out


def with_accolades(feats: pd.DataFrame, acc: pd.DataFrame, salary_season: str) -> pd.DataFrame:
    """Return `feats` (indexed or keyed by player_id) with the accolade columns for that season."""
    keyed = "player_id" in feats.columns
    ids = feats["player_id"] if keyed else feats.index
    af = accolade_features(acc, ids, salary_season)
    if keyed:
        return feats.drop(columns=ACCOLADE_FEATURES, errors="ignore").merge(
            af, left_on="player_id", right_index=True, how="left"
        )
    return feats.drop(columns=ACCOLADE_FEATURES, errors="ignore").join(af, how="left")
