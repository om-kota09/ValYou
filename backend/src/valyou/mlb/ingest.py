"""Turn Retrosheet season files, the Chadwick register and the salary file into MLB tables.

Run value comes from run expectancy (RE24): for every base-out state, the average number of
runs scored from that state to the end of the half-inning, measured on the season itself. A
plate appearance is worth the runs it scored plus the change in run expectancy it caused. The
batter is credited with that value and the pitcher with its negative.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from valyou.mlb.reference import TEAM_CODES

PLAY_COLUMNS = ["gid", "inning", "top_bot", "batter", "pitcher", "pa", "outs_pre", "outs_post",
                "br1_pre", "br2_pre", "br3_pre", "br1_post", "br2_post", "br3_post", "runs", "gametype"]  # fmt: skip
BAT_STATS = {"b_pa": "pa", "b_ab": "ab", "b_h": "h", "b_d": "doubles", "b_t": "triples", "b_hr": "hr",
             "b_r": "r", "b_rbi": "rbi", "b_w": "bb", "b_k": "so", "b_hbp": "hbp", "b_sb": "sb", "b_cs": "cs"}  # fmt: skip
PIT_STATS = {"p_ipouts": "ip_outs", "p_bfp": "bf", "p_h": "h_allowed", "p_hr": "hr_allowed", "p_r": "r_allowed",
             "p_er": "er", "p_w": "bb_allowed", "p_k": "k", "p_hbp": "hbp_allowed", "p_gs": "gs", "save": "sv"}  # fmt: skip
STAT_COLUMNS = list(BAT_STATS.values()) + list(PIT_STATS.values())
FIELD_GAMES = [
    "g",
    "g_p",
    "g_sp",
    "g_rp",
    "g_c",
    "g_1b",
    "g_2b",
    "g_3b",
    "g_ss",
    "g_lf",
    "g_cf",
    "g_rf",
    "g_dh",
]


def _read(zf: zipfile.ZipFile, suffix: str, usecols=None) -> pd.DataFrame:
    name = next(n for n in zf.namelist() if n.endswith(suffix))
    with zf.open(name) as fh:
        return pd.read_csv(fh, usecols=usecols, low_memory=False)


def run_expectancy(plays: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Return plays with an `re24` column, and the season's 24-state run expectancy table.

    Half-innings that end before three outs (walk-offs, shortened games) are left out of the
    table, since their remaining runs are cut short, but their plays are still credited.
    """
    p = plays.copy()
    p["half"] = p.gid + "_" + p.inning.astype(str) + "_" + p.top_bot.astype(str)
    p["bases_pre"] = p.br1_pre.notna() * 1 + p.br2_pre.notna() * 2 + p.br3_pre.notna() * 4
    p["bases_post"] = p.br1_post.notna() * 1 + p.br2_post.notna() * 2 + p.br3_post.notna() * 4
    p["runs"] = p.runs.fillna(0)
    total = p.groupby("half").runs.transform("sum")
    before = p.groupby("half").runs.cumsum() - p.runs
    p["runs_rest"] = total - before
    complete = p.groupby("half").outs_post.transform("max") >= 3
    table = p[complete].groupby(["outs_pre", "bases_pre"]).runs_rest.mean()
    re_pre = pd.Series(
        table.reindex(pd.MultiIndex.from_arrays([p.outs_pre, p.bases_pre])).to_numpy(), index=p.index
    )
    post_idx = pd.MultiIndex.from_arrays([p.outs_post.clip(upper=2), p.bases_post])
    re_post = pd.Series(table.reindex(post_idx).to_numpy(), index=p.index).where(p.outs_post < 3, 0.0)
    p["re24"] = p.runs + re_post.fillna(0.0) - re_pre.fillna(0.0)
    return p, table


def read_season(zip_path: Path, season: int) -> dict[str, pd.DataFrame]:
    """Regular-season plays with RE24, per-player box totals and games by position."""
    with zipfile.ZipFile(zip_path) as zf:
        plays = _read(zf, "plays.csv", PLAY_COLUMNS)
        bat = _read(zf, "batting.csv")
        pit = _read(zf, "pitching.csv")
        allp = _read(zf, "allplayers.csv")
    plays = plays[plays.gametype == "regular"]
    plays, table = run_expectancy(plays)
    pa = plays[plays.pa == 1].copy()
    pa["season"] = season
    pa["seq"] = np.arange(len(pa))  # play order, for odd/even plate-appearance halves

    bat = bat[(bat.gametype == "regular") & (bat.stattype == "value")]
    pit = pit[(pit.gametype == "regular") & (pit.stattype == "value")]
    bat_tot = bat.groupby("id")[list(BAT_STATS)].sum().rename(columns=BAT_STATS)
    bat_tot["games_bat"] = bat.groupby("id").gid.nunique()
    pit = pit.assign(save=pit.save.notna().astype(int)) if "save" in pit else pit
    pit_tot = pit.groupby("id")[list(PIT_STATS)].sum(numeric_only=True).rename(columns=PIT_STATS)
    allp = allp[allp.team.isin(set(TEAM_CODES.values()) | {"FLO", "ATH"})]
    games = allp.groupby("id")[FIELD_GAMES].sum()
    team = allp.sort_values("g").groupby("id").team.last()  # the team he played most for
    names = allp.groupby("id")[["first", "last"]].first()
    teams = allp.groupby("id").team.apply(lambda s: sorted(set(s)))

    re_bat = pa.groupby("batter").agg(pa_credited=("re24", "size"), re24_bat=("re24", "sum"))
    re_pit = pa.groupby("pitcher").agg(bf_credited=("re24", "size"), re24_pit=("re24", lambda s: -s.sum()))
    ps = (
        games.join(team.rename("team"))
        .join(teams.rename("teams"))
        .join(names)
        .join(bat_tot)
        .join(pit_tot)
        .join(re_bat)
        .join(re_pit)
    )
    ps.index.name = "retro_id"
    ps = ps.reset_index()
    ps["season"] = season
    halves = pd.concat(
        [
            pa[["batter", "seq", "re24"]].rename(columns={"batter": "retro_id"}).assign(side="bat"),
            pa[["pitcher", "seq"]]
            .assign(re24=-pa.re24)
            .rename(columns={"pitcher": "retro_id"})
            .assign(side="pit"),
        ],
        ignore_index=True,
    )
    halves["n"] = halves.groupby(["retro_id", "side"]).cumcount()
    halves["half"] = np.where(halves.n % 2 == 0, "odd", "even")
    halves = halves.groupby(["retro_id", "side", "half"]).re24.agg(["size", "sum", lambda s: (s**2).sum()])
    halves.columns = ["n", "re24", "re24_sq"]
    halves = halves.reset_index().assign(season=season)
    return {"player_seasons": ps, "halves": halves, "re_table": table.reset_index().assign(season=season)}


def primary_position(ps: pd.DataFrame) -> pd.Series:
    """Main non-pitching position by games: C, 1B, 2B, 3B, SS, OF or DH."""
    g = pd.DataFrame(
        {
            "C": ps.g_c,
            "1B": ps.g_1b,
            "2B": ps.g_2b,
            "3B": ps.g_3b,
            "SS": ps.g_ss,
            "OF": ps.g_lf + ps.g_cf + ps.g_rf,
            "DH": ps.g_dh,
        }  # fmt: skip
    ).fillna(0)
    pos = g.idxmax(axis=1)
    return pos.where(g.max(axis=1) > 0)


def pitcher_role(ps: pd.DataFrame) -> pd.Series:
    role = np.where(ps.g_sp.fillna(0) * 2 >= ps.g_p.fillna(0), "SP", "RP")
    return pd.Series(role, index=ps.index).where(ps.g_p.fillna(0) > 0)


def chadwick_people(raw: Path) -> pd.DataFrame:
    cols = ["key_retro", "key_mlbam", "key_bbref", "name_first", "name_last", "birth_year", "birth_month",
            "birth_day", "mlb_played_first", "mlb_played_last"]  # fmt: skip
    people = pd.concat(
        [pd.read_csv(f, usecols=cols, low_memory=False) for f in sorted(raw.glob("people-*.csv"))],
        ignore_index=True,
    )
    return people[people.key_retro.notna()].drop_duplicates("key_retro").set_index("key_retro")


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s.lower())
    return re.sub(r"[^a-z]", "", s)


def read_salaries(path: Path) -> pd.DataFrame:
    sal = pd.read_csv(path, encoding="latin-1")
    sal = sal.rename(columns={"Year": "season", "Team": "team", "Name": "name", "Salary": "salary"})
    sal["name"] = sal.name.astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    sal["salary"] = pd.to_numeric(
        sal.salary.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce"
    )
    sal["team"] = sal.team.map(TEAM_CODES)
    sal = sal[sal.salary.notna() & (sal.salary > 0) & sal.team.notna()]
    # A player listed twice in one season (traded) was paid by both teams: add the amounts.
    return sal.groupby(["season", "name"], as_index=False).agg(
        salary=("salary", "sum"), team=("team", "first")
    )


# Retrosheet codes for the same club under an older name.
_ALIASES = {"MIA": {"MIA", "FLO"}, "OAK": {"OAK", "ATH"}}


def _on_team(teams: list[str], team: str) -> bool:
    return bool(_ALIASES.get(team, {team}) & set(teams))


def match_salaries(ps: pd.DataFrame, sal: pd.DataFrame) -> tuple[pd.Series, dict]:
    """Attach each salary row to a Retrosheet player-season; return salaries by row and match stats.

    Exact normalized name within the season first (unique), then name and team, then the most
    similar name among that team's players that season (names in the salary file sometimes lose
    accented letters entirely, e.g. "Acu?a").
    """
    ps = ps.assign(key=(ps["first"].astype(str) + ps["last"].astype(str)).map(_norm))
    sal = sal.assign(key=sal.name.map(_norm))
    out = pd.Series(np.nan, index=ps.index)
    matched = {"exact": 0, "team": 0, "similar": 0, "unmatched": 0}
    by_season = {s: g for s, g in ps.groupby("season")}
    for r in sal.itertuples():
        cand = by_season.get(r.season)
        if cand is None:
            matched["unmatched"] += 1
            continue
        hit = cand[cand.key == r.key]
        how = "exact"
        if len(hit) > 1:
            hit = hit[hit.teams.map(lambda t, team=r.team: _on_team(t, team))]
            how = "team"
        if len(hit) == 0:
            on_team = cand[cand.teams.map(lambda t, team=r.team: _on_team(t, team))]
            scores = on_team.key.map(lambda k, key=r.key: difflib.SequenceMatcher(None, k, key).ratio())
            if len(scores) and scores.max() >= 0.85 and (scores >= scores.max() - 1e-9).sum() == 1:
                hit = on_team.loc[[scores.idxmax()]]
                how = "similar"
        if len(hit) == 1:
            i = hit.index[0]
            out[i] = (0 if np.isnan(out[i]) else out[i]) + r.salary
            matched[how] += 1
        else:
            matched["unmatched"] += 1
    total = sum(matched.values())
    stats = {
        **matched,
        "rows": total,
        "match_rate": (total - matched["unmatched"]) / total if total else None,
    }
    return out, stats


def build_tables(raw: Path, last_season: int, first_season: int) -> dict[str, pd.DataFrame | dict]:
    seasons, halves, tables = [], [], []
    for y in range(first_season, last_season + 1):
        d = read_season(raw / "retrosheet_csvs" / f"{y}csvs.zip", y)
        seasons.append(d["player_seasons"])
        halves.append(d["halves"])
        tables.append(d["re_table"])
    ps = pd.concat(seasons, ignore_index=True)
    ps["position"] = primary_position(ps)
    ps["role"] = pitcher_role(ps)
    for c in ("pa_credited", "bf_credited", "re24_bat", "re24_pit"):
        ps[c] = ps[c].fillna(0.0)
    sal_path = raw / "mlb_salaries" / "mlb_salary_data.csv"
    if sal_path.exists():
        ps["salary"], match = match_salaries(ps, read_salaries(sal_path))
    else:
        ps["salary"], match = np.nan, {"rows": 0, "match_rate": None}
    people = chadwick_people(raw / "chadwick_register")
    ps["name"] = (ps["first"].astype(str) + " " + ps["last"].astype(str)).str.strip()
    latest = ps.sort_values("season").groupby("retro_id").last()
    players = pd.DataFrame(
        {
            "retro_id": latest.index,
            "name": latest.name.to_numpy(),
            "latest_team": latest.team.to_numpy(),
            "position": latest.position.to_numpy(),
            "role": latest.role.to_numpy(),
        }
    ).set_index("retro_id")
    players = players.join(people[["key_mlbam", "key_bbref", "birth_year", "birth_month", "birth_day",
                                   "mlb_played_first"]])  # fmt: skip
    return {
        "players": players.reset_index(),
        "player_seasons": ps,
        "halves": pd.concat(halves, ignore_index=True),
        "re_tables": pd.concat(tables, ignore_index=True),
        "salary_match": match,
    }
