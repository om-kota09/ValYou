"""Deterministic synthetic league for demo mode and tests.

Every player, team and number produced here is fictional. The files are written in the same
formats as the real public sources so the whole pipeline (ingestion, identity linking,
features, training, dollar mapping, simulation) runs unchanged against them. Demo mode never
touches the network: `fetch_source` reads these files from the raw cache and refuses to
download when `data_mode == "demo"`.

The generator has a latent per-player skill (points per 100 possessions versus average) that
evolves with age. Box-score rates, plus-minus and the RAPTOR-style rating are noisy functions
of that skill, and salaries follow prior-season skill, so models have real signal to learn
without any real player's data.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.reference.cap import SALARY_CAP_BY_SEASON

log = logging.getLogger(__name__)

DEMO_SEED = 20240601
DEMO_TEAM_GAMES = 40  # games per team per season in the synthetic league
FIRST_START_YEAR = 2010
LAST_START_YEAR = 2023
SALARY_LAST_END_YEAR = 2020  # mirrors the real salary source, which ends in 2019-20
ROSTER = 13
MPG_BY_RANK = [34, 33, 31, 29, 27, 24, 21, 17, 12, 8, 4, 0, 0]

TEAMS = [
    (1990000001, "HCH", "Harbor City", "Herons"),
    (1990000002, "RVR", "Riverton", "Rapids"),
    (1990000003, "MSA", "Mesa Alta", "Condors"),
    (1990000004, "NPT", "Northport", "Lanterns"),
    (1990000005, "SLK", "Silver Lake", "Otters"),
    (1990000006, "GRV", "Granite Valley", "Rams"),
    (1990000007, "CDB", "Cedar Bay", "Tides"),
    (1990000008, "FXH", "Foxhollow", "Comets"),
]

_FIRST = [
    "Arlo",
    "Bram",
    "Cato",
    "Dax",
    "Emrys",
    "Fitz",
    "Gideon",
    "Hollis",
    "Idris",
    "Jory",
    "Kellan",
    "Lowen",
    "Marek",
    "Nico",
    "Orrin",
    "Pax",
    "Quill",
    "Rafe",
    "Soren",
    "Tobin",
    "Ulric",
    "Vance",
    "Wren",
    "Xavi",
    "Yates",
    "Zeke",
    "Anselm",
    "Brecken",
    "Corwin",
    "Dorian",
    "Evander",
    "Fenwick",
]
_SYL_A = [
    "Brax",
    "Corv",
    "Dell",
    "Fenn",
    "Garr",
    "Holl",
    "Jasp",
    "Kell",
    "Lorr",
    "Marr",
    "Norr",
    "Pell",
    "Quinn",
    "Ross",
    "Sall",
    "Torr",
    "Vall",
    "Wess",
    "Ashb",
    "Thorn",
]
_SYL_B = [
    "enby",
    "ford",
    "ingley",
    "amont",
    "wick",
    "overton",
    "aby",
    "erick",
    "oway",
    "iston",
    "ecott",
    "undale",
]

POSITIONS = ["G", "G", "F", "F", "C"]


@dataclass
class _Player:
    pid: int
    name: str
    bbref: str
    birth_year: int
    off: float
    dfn: float
    position: str
    injury_prone: float
    team: int
    seasons: list[int] = field(default_factory=list)

    @property
    def skill(self) -> float:
        return self.off + self.dfn


class _Names:
    def __init__(self, rng: np.random.Generator):
        self.rng = rng
        self.used: set[str] = set()

    def new(self) -> str:
        while True:
            n = f"{self.rng.choice(_FIRST)} {self.rng.choice(_SYL_A)}{self.rng.choice(_SYL_B)}"
            if n not in self.used:
                self.used.add(n)
                return n


def _season_id(y: int) -> str:
    return f"{y}-{str(y + 1)[-2:]}"


def _mmss(minutes: float) -> str:
    s = int(round(minutes * 60))
    return f"{s // 60}:{s % 60:02d}"


def generate(rng_seed: int = DEMO_SEED) -> dict[str, pd.DataFrame]:
    """Build the synthetic source tables. Deterministic for a given seed."""
    rng = np.random.default_rng(rng_seed)
    names = _Names(rng)
    next_pid = [9_000_001]
    bbref_counts: dict[str, int] = {}

    def new_player(team: int, year: int, rookie: bool = True) -> _Player:
        age = int(rng.integers(19, 23)) if rookie else int(rng.integers(21, 33))
        base = rng.normal(-1.5 if rookie else 0.0, 2.2)
        off = base * 0.6 + rng.normal(0, 0.6)
        p = _Player(
            pid=next_pid[0],
            name=names.new(),
            bbref="",
            birth_year=year - age,
            off=off,
            dfn=base - off,
            position=str(rng.choice(POSITIONS)),
            injury_prone=float(rng.uniform(0.003, 0.03)),
            team=team,
        )
        stem = (p.name.split()[1][:5] + p.name.split()[0][:2]).lower()
        bbref_counts[stem] = bbref_counts.get(stem, 0) + 1
        p.bbref = f"{stem}{bbref_counts[stem]:02d}"  # provider-style ids: stem plus a running number
        next_pid[0] += 1
        return p

    players: list[_Player] = [
        new_player(t[0], FIRST_START_YEAR, rookie=False) for t in TEAMS for _ in range(ROSTER)
    ]
    # One deliberately suffixed name exercises suffix-insensitive salary linking.
    players[0].name = players[0].name + " Jr."
    everyone = list(players)

    box_rows: list[dict] = []
    team_rows: list[dict] = []
    raptor_rows: list[dict] = []
    salary_rows: list[dict] = []
    prev_salary: dict[int, float] = {}

    for year in range(FIRST_START_YEAR, LAST_START_YEAR + 1):
        sid = _season_id(year)
        if year > FIRST_START_YEAR:
            # Off-season: ageing, departures, rookies and trades.
            for p in players:
                age = year - p.birth_year
                drift = 0.35 if age < 26 else (0.0 if age < 30 else -0.45)
                p.off += drift / 2 + rng.normal(0, 0.45)
                p.dfn += drift / 2 + rng.normal(0, 0.45)
            leaving = [p for p in players if (year - p.birth_year) > 34 or rng.random() < 0.08]
            for p in leaving:
                players.remove(p)
                np_ = new_player(p.team, year)
                players.append(np_)
                everyone.append(np_)
            for _ in range(6):
                a, b = rng.choice(len(players), 2, replace=False)
                players[a].team, players[b].team = players[b].team, players[a].team

        rosters = {
            t[0]: sorted([p for p in players if p.team == t[0]], key=lambda p: -p.skill) for t in TEAMS
        }
        season_minutes: dict[int, float] = {}
        season_poss: dict[int, float] = {}
        season_team: dict[int, int] = {}
        injured_until: dict[int, int] = {}

        start = date(year, 10, 26)
        gnum = 0
        for day in range(DEMO_TEAM_GAMES):
            gdate = start + timedelta(days=4 * day)
            order = rng.permutation(len(TEAMS))
            for k in range(0, len(TEAMS), 2):
                home, away = TEAMS[order[k]], TEAMS[order[k + 1]]
                gnum += 1
                game_id = int(f"2{year % 100:02d}{gnum:05d}")
                pace = float(rng.normal(98 + 0.2 * (year - FIRST_START_YEAR), 3))
                side: dict[int, dict] = {}
                for t in (home, away):
                    roster = rosters[t[0]]
                    status = {}
                    for p in roster:
                        if injured_until.get(p.pid, -1) >= day:
                            status[p.pid] = "DNP - Injury/Illness"
                        elif rng.random() < p.injury_prone:
                            injured_until[p.pid] = day + int(rng.geometric(0.25))
                            status[p.pid] = "DNP - Injury/Illness"
                        elif rng.random() < 0.004:
                            status[p.pid] = "DNP - Rest"
                        else:
                            status[p.pid] = None
                    avail = [p for p in roster if status[p.pid] is None]
                    mins = np.array(
                        [MPG_BY_RANK[i] if i < len(MPG_BY_RANK) else 0 for i in range(len(avail))], float
                    )
                    mins = mins * (1 + rng.normal(0, 0.12, len(mins)))
                    mins = np.clip(mins, 0, 44)
                    mins = mins / mins.sum() * 240 if mins.sum() > 0 else mins
                    side[t[0]] = {"team": t, "roster": roster, "status": status, "avail": avail, "mins": mins}
                for t, o in ((home, away), (away, home)):
                    s, os_ = side[t[0]], side[o[0]]
                    opp_def = sum(p.dfn * m / 240 for p, m in zip(os_["avail"], os_["mins"], strict=True))
                    stats = []
                    for p, m in zip(s["avail"], s["mins"], strict=True):
                        if m < 0.5:
                            stats.append((p, 0.0, None))
                            continue
                        on = pace * m / 48
                        fg3a = rng.poisson(on * 0.12)
                        fg2a = rng.poisson(on * (0.20 + 0.01 * p.off))
                        fg3m = rng.binomial(
                            fg3a, float(np.clip(0.35 + 0.012 * p.off - 0.01 * opp_def, 0.2, 0.5))
                        )
                        fg2m = rng.binomial(
                            fg2a, float(np.clip(0.50 + 0.015 * p.off - 0.012 * opp_def, 0.3, 0.7))
                        )
                        fta = rng.poisson(on * 0.10)
                        ftm = rng.binomial(fta, 0.77)
                        st = {
                            "fieldGoalsMade": fg2m + fg3m,
                            "fieldGoalsAttempted": fg2a + fg3a,
                            "threePointersMade": fg3m,
                            "threePointersAttempted": fg3a,
                            "freeThrowsMade": ftm,
                            "freeThrowsAttempted": fta,
                            "reboundsOffensive": rng.poisson(on * 0.045),
                            "reboundsDefensive": rng.poisson(on * (0.13 + 0.01 * p.dfn)),
                            "assists": rng.poisson(on * max(0.04, 0.09 + 0.012 * p.off)),
                            "steals": rng.poisson(on * 0.03),
                            "blocks": rng.poisson(on * 0.022),
                            "turnovers": rng.poisson(on * 0.055),
                            "foulsPersonal": rng.poisson(on * 0.07),
                            "points": 2 * fg2m + 3 * fg3m + ftm,
                        }
                        stats.append((p, float(m), st))
                    s["stats"] = stats
                    s["pts"] = sum(st["points"] for _, _, st in stats if st)
                if side[home[0]]["pts"] == side[away[0]]["pts"]:
                    # Basketball games cannot end tied: award the home side one extra made free throw.
                    st = next(st for _, _, st in side[home[0]]["stats"] if st)
                    st["freeThrowsMade"] += 1
                    st["freeThrowsAttempted"] += 1
                    st["points"] += 1
                    side[home[0]]["pts"] += 1
                for t, o in ((home, away), (away, home)):
                    s = side[t[0]]
                    margin = s["pts"] - side[o[0]]["pts"]
                    wavg = sum(p.skill * m for p, m, st in s["stats"] if st) / 240
                    starters = {p.pid for p, _, _ in s["stats"][:5]}
                    matchup = f"{t[1]} vs. {o[1]}" if t is home else f"{t[1]} @ {o[1]}"
                    for p in s["roster"]:
                        rec = next(((m, st) for q, m, st in s["stats"] if q.pid == p.pid), None)
                        row = {
                            "season_year": sid,
                            "game_date": gdate.isoformat(),
                            "gameId": game_id,
                            "matchup": matchup,
                            "teamId": t[0],
                            "teamCity": t[2],
                            "teamName": t[3],
                            "teamTricode": t[1],
                            "teamSlug": t[3].lower(),
                            "personId": p.pid,
                            "personName": p.name,
                            "position": p.position if p.pid in starters and rec and rec[1] else None,
                            "comment": s["status"][p.pid],
                            "jerseyNum": None,
                            "minutes": None,
                        }
                        if rec is None or rec[1] is None:
                            if row["comment"] is None:
                                row["comment"] = "DNP - Coach's Decision"
                        else:
                            m, st = rec
                            pm = (
                                margin * m / 48
                                + (p.skill - wavg) * pace / 100 * m / 48
                                + rng.normal(0, 2.5 * np.sqrt(m / 48))
                            )
                            row.update(st)
                            row["minutes"] = _mmss(m)
                            row["plusMinusPoints"] = int(round(pm))
                            season_minutes[p.pid] = season_minutes.get(p.pid, 0.0) + m
                            season_poss[p.pid] = season_poss.get(p.pid, 0.0) + pace * m / 48
                            season_team[p.pid] = t[0]
                        box_rows.append(row)
                    tot = pd.DataFrame([st for _, _, st in s["stats"] if st]).sum()
                    team_rows.append(
                        {
                            "SEASON_YEAR": sid,
                            "TEAM_ID": t[0],
                            "TEAM_ABBREVIATION": t[1],
                            "TEAM_NAME": f"{t[2]} {t[3]}",
                            "GAME_ID": f"00{game_id}",
                            "GAME_DATE": f"{gdate.isoformat()}T00:00:00",
                            "MATCHUP": matchup,
                            "WL": "W" if margin > 0 else "L",
                            "MIN": 48.0,
                            "FGM": tot["fieldGoalsMade"],
                            "FGA": tot["fieldGoalsAttempted"],
                            "FTM": tot["freeThrowsMade"],
                            "FTA": tot["freeThrowsAttempted"],
                            "OREB": tot["reboundsOffensive"],
                            "DREB": tot["reboundsDefensive"],
                            "TOV": tot["turnovers"],
                            "PTS": s["pts"],
                            "PLUS_MINUS": float(margin),
                        }
                    )

        # Season ratings (RAPTOR-style, end-year labelled) and salaries (prior-skill driven).
        end_year = year + 1
        for p in players:
            if season_minutes.get(p.pid, 0) <= 0:
                continue
            mp = season_minutes[p.pid]
            ro = p.off + rng.normal(0, 1.0)
            rd = p.dfn + rng.normal(0, 1.0)
            raptor_rows.append(
                {
                    "player_name": p.name,
                    "player_id": p.bbref,
                    "season": end_year,
                    "poss": round(season_poss[p.pid]),
                    "mp": round(mp),
                    "raptor_offense": ro,
                    "raptor_defense": rd,
                    "raptor_total": ro + rd,
                    "war_reg_season": (ro + rd + 2.5) * mp / 3000,
                    "war_total": (ro + rd + 2.5) * mp / 3000,
                    "war_playoffs": 0.0,
                    "predator_offense": ro,
                    "predator_defense": rd,
                    "predator_total": ro + rd,
                    "pace_impact": 0.0,
                }
            )
        if end_year <= SALARY_LAST_END_YEAR:
            cap = SALARY_CAP_BY_SEASON[sid]
            for p in players:
                team = next(t for t in TEAMS if t[0] == season_team.get(p.pid, p.team))
                exp = year - p.birth_year - 20
                share = (
                    0.015 + 0.028 * max(p.skill + 2.5, 0) + (0.02 if exp > 4 else 0) + rng.normal(0, 0.015)
                )
                amount = float(round(cap * float(np.clip(share, 0.008, 0.33)), -3))
                salary_name = p.name.replace(" Jr.", "")
                salary_rows.append(
                    {
                        "name": salary_name,
                        "position": f" {p.position}",
                        "team": f"{team[2]} {team[3]}",
                        "salary": amount,
                        "season": end_year,
                    }
                )
                prev_salary[p.pid] = amount
            # Messy rows the ingestion must quarantine rather than guess at.
            salary_rows.append(
                {
                    "name": "Unlisted Prospect",
                    "position": " G",
                    "team": "Harbor City Herons",
                    "salary": 900000.0,
                    "season": end_year,
                }
            )
        if end_year == 2016:
            dup = dict(salary_rows[-5])
            dup["salary"] = dup["salary"] + 250000
            salary_rows.append(dup)

    box = pd.DataFrame(box_rows)
    for c in (
        "fieldGoalsMade",
        "fieldGoalsAttempted",
        "threePointersMade",
        "threePointersAttempted",
        "freeThrowsMade",
        "freeThrowsAttempted",
        "reboundsOffensive",
        "reboundsDefensive",
        "assists",
        "steals",
        "blocks",
        "turnovers",
        "foulsPersonal",
        "points",
        "plusMinusPoints",
    ):
        box[c] = box[c].fillna(0).astype(int)
    box["reboundsTotal"] = box["reboundsOffensive"] + box["reboundsDefensive"]
    raptor = pd.DataFrame(raptor_rows)
    salaries = pd.DataFrame(salary_rows)
    salaries.insert(0, "rank", salaries.groupby("season").cumcount() + 1)
    return {
        "box": box,
        "team_totals": pd.DataFrame(team_rows),
        "raptor_modern": raptor[raptor.season >= 2014].reset_index(drop=True),
        "raptor_historical": raptor[raptor.season < 2014][
            [
                "player_name",
                "player_id",
                "season",
                "poss",
                "mp",
                "raptor_offense",
                "raptor_defense",
                "raptor_total",
                "war_total",
                "war_reg_season",
                "war_playoffs",
                "predator_offense",
                "predator_defense",
                "predator_total",
                "pace_impact",
            ]
        ].reset_index(drop=True),
        "salaries": salaries,
        "n_players": pd.DataFrame({"n": [len(everyone)]}),
    }


def write_demo_sources(seed: int = DEMO_SEED) -> dict[str, int]:
    """Write synthetic files into the raw cache in the real sources' layouts."""
    settings = get_settings()
    t = generate(seed)
    box_dir = settings.raw_dir / "nocturnebear_box_scores"
    rap_dir = settings.raw_dir / "fivethirtyeight_raptor"
    sal_dir = settings.raw_dir / "erikgregorywebb_salaries"
    for d in (box_dir, rap_dir, sal_dir):
        d.mkdir(parents=True, exist_ok=True)
        (d / "_retrieved_at.txt").write_text("2024-06-18T00:00:00")
    n = len(t["box"])
    for i in range(3):
        t["box"].iloc[i * n // 3 : (i + 1) * n // 3].to_csv(
            box_dir / f"regular_season_box_scores_2010_2024_part_{i + 1}.csv", index=False
        )
    t["team_totals"].to_csv(box_dir / "regular_season_totals_2010_2024.csv", index=False)
    # The synthetic league has no playoffs; empty files with the right headers keep the layout.
    t["box"].head(0).to_csv(box_dir / "play_off_box_scores_2010_2024.csv", index=False)
    t["team_totals"].head(0).to_csv(box_dir / "play_off_totals_2010_2024.csv", index=False)
    t["raptor_modern"].to_csv(rap_dir / "modern_RAPTOR_by_player.csv", index=False)
    t["raptor_historical"].to_csv(rap_dir / "historical_RAPTOR_by_player.csv", index=False)
    t["salaries"].to_csv(sal_dir / "nba-salaries.csv", index=False)
    return {
        "player_box_rows": len(t["box"]),
        "team_game_rows": len(t["team_totals"]),
        "rating_rows": len(t["raptor_modern"]) + len(t["raptor_historical"]),
        "salary_rows": len(t["salaries"]),
        "players": int(t["n_players"].n.iloc[0]),
    }


def seed_demo(session: Session, *, train: bool = True, progress=lambda p, msg: None) -> dict:
    """Write fixtures, ingest them, and (optionally) train, promote and build snapshots."""
    settings = get_settings()
    if settings.data_mode != "demo":
        raise RuntimeError(
            "demo-seed only runs with VALYOU_DATA_MODE=demo, so synthetic players can never mix into a "
            "historical database. Point VALYOU_DATA_DIR and VALYOU_DATABASE_URL at a separate location."
        )
    from valyou.db.models import Base
    from valyou.db.session import get_engine
    from valyou.ingest.pipeline import run_ingestion

    Base.metadata.create_all(get_engine())
    out: dict = {"fixtures": write_demo_sources()}
    run = run_ingestion(session, progress=lambda p, msg: progress(0.3 * p, msg))
    out["ingestion"] = {"run_id": run.id, "data_version": run.data_version}
    if train:
        from valyou.modeling.registry import train_all
        from valyou.valuation.snapshots import build_snapshots

        runs = train_all(
            session,
            kinds=("contribution", "market"),
            promote=True,
            progress=lambda p, msg: progress(0.3 + 0.5 * p, msg),
        )
        out["models"] = [r.version for r in runs]
        session.commit()
        out["snapshots"] = build_snapshots(session, progress=lambda p, msg: progress(0.8 + 0.2 * p, msg))
        session.commit()
        from valyou.valuation.service import build_season_matrix

        build_season_matrix(session)
    return out
