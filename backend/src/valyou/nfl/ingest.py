"""Turn nflverse and OverTheCap files into player and player-season tables (pure pandas)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from valyou.nfl.reference import FIRST_SEASON, OTC_POSITION_GROUP

# Box-score columns kept on each player-season for display and as market-model features.
STAT_COLUMNS = [
    "completions",
    "attempts",
    "passing_yards",
    "passing_tds",
    "passing_interceptions",
    "sacks_suffered",
    "passing_epa",
    "carries",
    "rushing_yards",
    "rushing_tds",
    "rushing_epa",
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_tds",
    "receiving_epa",
    "def_tackles_solo",
    "def_tackle_assists",
    "def_tackles_for_loss",
    "def_sacks",
    "def_qb_hits",
    "def_interceptions",
    "def_pass_defended",
    "def_fumbles_forced",
    "fg_made",
    "fg_att",
    "pt_att",
]


def credited_plays_and_epa(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Plays and EPA public play-by-play credits to one player, by position.

    A quarterback gets his dropbacks (attempts plus sacks) and runs; a running back his carries and
    targets; a receiver or tight end his targets and carries. Other positions get none.
    """
    g = lambda c: pd.to_numeric(df.get(c, 0), errors="coerce").fillna(0.0)  # noqa: E731
    pos = df["position"].fillna("")
    qb = pos.eq("QB")
    rb = pos.isin(["RB", "FB"])
    rec = pos.isin(["WR", "TE"])
    plays = np.where(
        qb,
        g("attempts") + g("sacks_suffered") + g("carries"),
        np.where(rb | rec, g("carries") + g("targets"), 0.0),
    )
    epa = np.where(
        qb,
        g("passing_epa") + g("rushing_epa"),
        np.where(rb | rec, g("rushing_epa") + g("receiving_epa"), np.nan),
    )
    return pd.Series(plays, index=df.index), pd.Series(epa, index=df.index)


def normalize_position(pos: pd.Series) -> pd.Series:
    """Valued positions keep their name (fullbacks count as running backs); others keep theirs."""
    return pos.replace({"FB": "RB"})


def season_cap_numbers(contracts: pd.DataFrame) -> pd.DataFrame:
    """One cap number (dollars) per player and season, from OverTheCap's season histories."""
    rows = []
    for gsis, hist in zip(contracts.gsis_id, contracts.season_history, strict=True):
        if not isinstance(gsis, str) or hist is None:
            continue
        for h in hist:
            cap = h.get("cap_number")
            year = h.get("year")
            if cap is None or year is None or not str(year).isdigit():
                continue
            rows.append((gsis, int(year), float(cap) * 1e6))
    df = pd.DataFrame(rows, columns=["gsis_id", "season", "cap_number"])
    # The same history appears on each of a player's contracts: keep one value per season.
    return df.groupby(["gsis_id", "season"], as_index=False)["cap_number"].max()


def latest_contracts(contracts: pd.DataFrame) -> pd.DataFrame:
    c = contracts[contracts.gsis_id.notna()].sort_values(["gsis_id", "year_signed"])
    c = c.groupby("gsis_id").tail(1)
    out = pd.DataFrame(
        {
            "gsis_id": c.gsis_id,
            "contract": [
                {
                    "team": r.team,
                    "position": r.position,
                    "position_group": OTC_POSITION_GROUP.get(r.position),
                    "year_signed": int(r.year_signed) if pd.notna(r.year_signed) else None,
                    "years": int(r.years) if pd.notna(r.years) else None,
                    "value": float(r.value) * 1e6 if pd.notna(r.value) else None,
                    "apy": float(r.apy) * 1e6 if pd.notna(r.apy) else None,
                    "guaranteed": float(r.guaranteed) * 1e6 if pd.notna(r.guaranteed) else None,
                    "apy_cap_pct": float(r.apy_cap_pct) if pd.notna(r.apy_cap_pct) else None,
                    "is_active": bool(r.is_active) if pd.notna(r.is_active) else None,
                }
                for r in c.itertuples()
            ],
        }
    )
    return out


def snap_totals(snaps: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Regular-season snaps per player and season, with each player's share of his team's snaps."""
    s = snaps[snaps.game_type == "REG"].copy()
    s["played"] = (s[["offense_snaps", "defense_snaps", "st_snaps"]].fillna(0).sum(axis=1) > 0).astype(int)
    team = s.groupby(["season", "team", "game_id"], as_index=False)[["offense_snaps", "defense_snaps"]].max()
    team_tot = team.groupby(["season", "team"], as_index=False)[["offense_snaps", "defense_snaps"]].sum()
    per = s.groupby(["season", "pfr_player_id", "team"], as_index=False)[
        ["offense_snaps", "defense_snaps", "st_snaps", "played"]
    ].sum()
    per = per.merge(team_tot, on=["season", "team"], suffixes=("", "_team"))
    per["offense_share"] = per.offense_snaps / per.offense_snaps_team.replace(0, np.nan)
    per["defense_share"] = per.defense_snaps / per.defense_snaps_team.replace(0, np.nan)
    # A player traded mid-season has a row per team: add snaps, keep the larger share.
    agg = per.groupby(["season", "pfr_player_id"], as_index=False).agg(
        offense_snaps=("offense_snaps", "sum"),
        defense_snaps=("defense_snaps", "sum"),
        st_snaps=("st_snaps", "sum"),
        snap_games=("played", "sum"),
        offense_share=("offense_share", "max"),
        defense_share=("defense_share", "max"),
    )
    ids = players[["gsis_id", "pfr_id"]].dropna().drop_duplicates("pfr_id")
    return agg.merge(ids, left_on="pfr_player_id", right_on="pfr_id").drop(
        columns=["pfr_player_id", "pfr_id"]
    )


def build_tables(raw: Path, last_season: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (players, player_seasons, weekly) from the raw nflverse cache."""
    players = pd.read_parquet(raw / "nflverse_players" / "players.parquet")
    contracts = pd.read_parquet(raw / "otc_contracts" / "historical_contracts.parquet")
    seasons, weekly, snaps = [], [], []
    for y in range(FIRST_SEASON, last_season + 1):
        seasons.append(pd.read_parquet(raw / "nflverse_player_stats" / f"stats_player_reg_{y}.parquet"))
        w = pd.read_parquet(raw / "nflverse_player_stats" / f"stats_player_week_{y}.parquet")
        weekly.append(w[w.season_type == "REG"])
        snaps.append(pd.read_parquet(raw / "nflverse_snap_counts" / f"snap_counts_{y}.parquet"))
    st = pd.concat(seasons, ignore_index=True)
    wk = pd.concat(weekly, ignore_index=True)
    sn = pd.concat(snaps, ignore_index=True)
    # A few stat rows have no player id (unidentified players in the source); they cannot be linked.
    st = st[st.player_id.notna()]
    wk = wk[wk.player_id.notna()]
    players = players[players.gsis_id.notna()]

    st["position"] = normalize_position(st.position)
    st["plays"], st["epa"] = credited_plays_and_epa(st)
    wk["position"] = normalize_position(wk.position)
    wk["plays"], wk["epa"] = credited_plays_and_epa(wk)

    ps = st.rename(columns={"player_id": "gsis_id", "recent_team": "team"})
    ps = ps[["gsis_id", "season", "team", "position", "games", "plays", "epa", *STAT_COLUMNS]]
    ps = ps.merge(snap_totals(sn, players), on=["gsis_id", "season"], how="outer")
    ps = ps.merge(season_cap_numbers(contracts), on=["gsis_id", "season"], how="left")
    ps = ps[ps.season.between(FIRST_SEASON, last_season)]
    # Snap-only rows (linemen, most defenders have no stats row in some seasons) take the
    # directory position.
    pos = players.set_index("gsis_id").position
    ps["position"] = ps.position.fillna(ps.gsis_id.map(pos))
    # The stats file lists a lineman only in games where he records a stat; snap counts
    # list every game he played, so take the larger count.
    ps["games"] = np.fmax(ps.games, ps.snap_games).fillna(0).astype(int)
    ps = ps.drop(columns="snap_games")
    ps["plays"] = ps.plays.fillna(0.0)

    pl = players[players.gsis_id.isin(ps.gsis_id)][
        [
            "gsis_id",
            "display_name",
            "position",
            "position_group",
            "birth_date",
            "draft_year",
            "draft_round",
            "draft_pick",
            "latest_team",
        ]
    ].rename(columns={"display_name": "name"})
    pl = pl.drop_duplicates("gsis_id").merge(latest_contracts(contracts), on="gsis_id", how="left")
    # Players in the stats but missing from the directory still need a row.
    missing = sorted(set(ps.gsis_id) - set(pl.gsis_id))
    if missing:
        names = st.drop_duplicates("player_id").set_index("player_id").player_display_name
        pl = pd.concat([pl, pd.DataFrame({"gsis_id": missing, "name": [names.get(m, m) for m in missing]})])
    wk = wk.rename(columns={"player_id": "gsis_id"})[
        ["gsis_id", "season", "week", "team", "position", "plays", "epa"]
    ]
    return pl.reset_index(drop=True), ps.reset_index(drop=True), wk
