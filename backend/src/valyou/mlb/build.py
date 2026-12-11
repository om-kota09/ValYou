"""`valyou mlb-build`: fetch Retrosheet, Chadwick and salary files, fit the MLB models, store valuations."""

from __future__ import annotations

import hashlib
import logging
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.ingest.sources import FetchError, fetch_source
from valyou.mlb import model as mm
from valyou.mlb.ingest import FIELD_GAMES, STAT_COLUMNS, build_tables, read_salaries
from valyou.mlb.reference import FIRST_SEASON, STATS_FIRST_SEASON, VALUED_POSITIONS, current_season
from valyou.mlb.sources import mlb_sources

log = logging.getLogger(__name__)
SKILLS = ("BAT", "SP", "RP")


def _fetch_all(last_season: int, refresh: bool):
    files = []
    for key, spec in mlb_sources(last_season).items():
        files += fetch_source(key, spec=spec, refresh=refresh)
    return files


def fetch(refresh: bool = False) -> tuple[int, list]:
    """Fetch through the newest season Retrosheet has published (it publishes after the season)."""
    season = current_season()
    for s in (season, season - 1):
        try:
            return s, _fetch_all(s, refresh)
        except FetchError as exc:
            if s == season - 1:
                raise
            log.warning("MLB %s files unavailable (%s); building through %s", s, exc, s - 1)
    raise AssertionError("unreachable")


def _none(v):
    if v is None or v is pd.NA:
        return None
    if isinstance(v, (float, np.floating)):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, np.integer):
        return int(v)
    return v


def build(session: Session, *, refresh: bool = False, progress=lambda p, msg: None) -> dict:
    progress(0.0, "fetching Retrosheet, Chadwick and salary files")
    last_season, files = fetch(refresh)
    data_version = hashlib.sha256("".join(sorted(f.sha256 for f in files)).encode()).hexdigest()[:12]
    raw = get_settings().raw_dir

    progress(0.15, "reading seasons and computing run expectancy")
    t = build_tables(raw, last_season, STATS_FIRST_SEASON)
    players, ps, halves = t["players"], t["player_seasons"], t["halves"]
    sal = read_salaries(raw / "mlb_salaries" / "mlb_salary_data.csv")
    payroll = sal.groupby("season").salary.sum().to_dict()
    last_salary_season = int(max(payroll))
    for s in range(last_salary_season + 1, last_season + 1):
        payroll[s] = payroll[last_salary_season]  # carried forward until the salary file catches up

    progress(0.35, "fitting shrinkage")
    complete = list(range(FIRST_SEASON, last_season + 1))
    complete = [s for s in complete if s != 2020]  # a 60-game season gives halves too short to compare
    shrink = {sk: mm.fit_shrinkage(halves, ps, sk, complete) for sk in SKILLS}

    progress(0.45, "valuing positions")
    vals, fits = [], []
    carry: dict[str, tuple[float, float]] = {}
    for season in range(FIRST_SEASON, last_season + 1):
        rows = ps[ps.season == season]
        for p in VALUED_POSITIONS:
            sk = "BAT" if p not in ("SP", "RP") else p
            if season <= last_salary_season:
                v = mm.value_position(rows, p, shrink[sk], season)
                if not v.empty:
                    carry[p] = (v.attrs["budget"] / max(v.attrs["pool"], 1), v.attrs["floor"])
            else:
                per, floor = carry.get(p, (0.0, 0.0))
                v = mm.value_position(
                    rows, p, shrink[sk], season, budget_per_player=per, floor_override=floor
                )
            if v.empty:
                continue
            fits.append(dict(v.attrs))
            vals.append(v)
    valued = pd.concat(vals, ignore_index=True)

    progress(0.6, "training the market model")
    frame = mm.market_frame(ps[ps.season >= FIRST_SEASON], players, payroll)
    labelled = sorted(frame[frame.share.notna()].season.unique())
    test = labelled[-2:]
    train = [s for s in labelled if s not in test and s > FIRST_SEASON]
    evaluated, evaluation = mm.train_market(frame, train, test)
    # Serving refits on every labelled season; its band is calibrated the same way, on the last
    # two labelled seasons held out from a fit on the ones before them.
    serving_seasons = [s for s in labelled if s > FIRST_SEASON]
    calibrated, _ = mm.train_market(frame, serving_seasons, test)
    serving = mm._fit_quantiles(
        frame[frame.share.notna() & (frame.share > 0) & frame.season.isin(serving_seasons)], 7
    )
    serving["scale"] = calibrated["scale"]
    frame = frame.join(mm.predict_market(serving, frame))

    progress(0.8, "writing")
    for tbl in (m.MlbMarket, m.MlbValuation, m.MlbPlayerSeason, m.MlbPlayer):
        session.execute(delete(tbl))
    session.flush()
    keep_ids = set(ps[ps.season >= FIRST_SEASON].retro_id)
    for r in players[players.retro_id.isin(keep_ids)].itertuples():
        try:
            born = date(int(r.birth_year), int(r.birth_month), int(r.birth_day))
        except (TypeError, ValueError):
            born = None
        session.add(
            m.MlbPlayer(
                retro_id=r.retro_id,
                mlbam_id=int(r.key_mlbam) if pd.notna(r.key_mlbam) else None,
                bbref_id=_none(r.key_bbref) if isinstance(r.key_bbref, str) else None,
                name=r.name,
                position=_none(r.position) if isinstance(r.position, str) else None,
                role=_none(r.role) if isinstance(r.role, str) else None,
                birth_date=born,
                debut_season=int(r.mlb_played_first) if pd.notna(r.mlb_played_first) else None,
                latest_team=r.latest_team if isinstance(r.latest_team, str) else None,
            )
        )
    session.flush()
    for r in ps[ps.season >= FIRST_SEASON].to_dict("records"):
        session.add(
            m.MlbPlayerSeason(
                retro_id=r["retro_id"],
                season=int(r["season"]),
                team=r["team"] if isinstance(r["team"], str) else None,
                teams=list(r["teams"]) if isinstance(r["teams"], list) else [],
                position=r["position"] if isinstance(r["position"], str) else None,
                role=r["role"] if isinstance(r["role"], str) else None,
                games=int(r["g"]) if pd.notna(r["g"]) else 0,
                pa=float(r["pa_credited"]),
                bf=float(r["bf_credited"]),
                runs_bat=float(r["re24_bat"]),
                runs_pit=float(r["re24_pit"]),
                salary=_none(r["salary"]) if pd.notna(r["salary"]) else None,
                games_by_position={c: int(r[c]) for c in FIELD_GAMES[1:] if pd.notna(r[c]) and r[c] > 0},
                stats={c: _none(r[c]) for c in STAT_COLUMNS if c in r and pd.notna(r[c])},
            )
        )
    build_row = m.MlbBuild(
        data_version=data_version,
        latest_season=last_season,
        last_salary_season=last_salary_season,
        sources=[
            {
                "source": f.source_key,
                "file": f.name,
                "sha256": f.sha256,
                "retrieved_at": f.retrieved_at.isoformat(),
            }
            for f in files
        ],
        metrics={
            "shrinkage": {sk: s.__dict__ for sk, s in shrink.items()},
            "shrinkage_fit_seasons": [min(complete), max(complete)],
            "positions": fits,
            "market": evaluation,
            "salary_match": t["salary_match"],
            "payroll": {str(k): v for k, v in sorted(payroll.items())},
        },
    )
    session.add(build_row)
    session.flush()
    cols = ("runs_per_pa", "shrunk_runs_per_pa", "rar", "rar_lo", "rar_hi", "value", "value_lo", "value_hi")
    for r in valued.to_dict("records"):
        session.add(
            m.MlbValuation(
                build_id=build_row.id,
                retro_id=r["retro_id"],
                season=int(r["season"]),
                valued_as=r["valued_as"],
                opportunities=float(r["opportunities"]),
                **{c: _none(r[c]) for c in cols},
            )
        )
    for r in frame.to_dict("records"):
        session.add(
            m.MlbMarket(
                build_id=build_row.id,
                retro_id=r["retro_id"],
                season=int(r["season"]),
                market_group=r["group"],
                market_estimate=_none(r["market_estimate"]),
                market_lo=_none(r["market_lo"]),
                market_hi=_none(r["market_hi"]),
            )
        )
    session.commit()
    progress(1.0, "done")
    return {
        "data_version": data_version,
        "latest_season": last_season,
        "last_salary_season": last_salary_season,
        "players": int(len(keep_ids)),
        "player_seasons": int((ps.season >= FIRST_SEASON).sum()),
        "valued": int(len(valued)),
        "salary_match_rate": t["salary_match"]["match_rate"],
        "market_mae": evaluation["mae"],
        "market_baseline_mae": evaluation["baseline_mae"],
    }
