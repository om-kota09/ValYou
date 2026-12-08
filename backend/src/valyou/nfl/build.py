"""`valyou nfl-build`: fetch nflverse files, fit the NFL rules and models, store valuations."""

from __future__ import annotations

import hashlib
import logging

import numpy as np
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.ingest.sources import FetchError, fetch_source
from valyou.nfl import model as nm
from valyou.nfl.ingest import STAT_COLUMNS, build_tables
from valyou.nfl.reference import FIRST_SEASON, VALUED_POSITIONS, current_season
from valyou.nfl.sources import nfl_sources

log = logging.getLogger(__name__)


def _fetch_all(last_season: int, refresh: bool):
    files = []
    for key, spec in nfl_sources(last_season).items():
        files += fetch_source(key, spec=spec, refresh=refresh)
    return files


def fetch(refresh: bool = False) -> tuple[int, list]:
    """Fetch through the current season; before its first game, through the previous one."""
    season = current_season()
    try:
        return season, _fetch_all(season, refresh)
    except FetchError as exc:
        log.warning("NFL %s files unavailable (%s); building through %s", season, exc, season - 1)
        return season - 1, _fetch_all(season - 1, refresh)


def _none(v):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) or v is pd.NA else v


def build(session: Session, *, refresh: bool = False, progress=lambda p, msg: None) -> dict:
    progress(0.0, "fetching nflverse files")
    last_season, files = fetch(refresh)
    data_version = hashlib.sha256("".join(sorted(f.sha256 for f in files)).encode()).hexdigest()[:12]
    progress(0.2, "building player seasons")
    players, ps, weekly = build_tables(get_settings().raw_dir, last_season)
    latest_week = (
        int(weekly[weekly.season == last_season].week.max()) if (weekly.season == last_season).any() else None
    )

    progress(0.35, "fitting shrinkage")
    complete = [s for s in range(FIRST_SEASON, last_season) if s >= 2016]
    shrink = {p: nm.fit_shrinkage(weekly, p, complete) for p in VALUED_POSITIONS}

    progress(0.45, "valuing positions")
    vals, position_fits = [], []
    for season in range(FIRST_SEASON, last_season + 1):
        rows = ps[ps.season == season]
        tg = nm.team_games_played(weekly, season)
        for p in VALUED_POSITIONS:
            v = nm.value_position(rows, p, shrink[p], tg, season)
            if v.empty:
                continue
            position_fits.append(dict(v.attrs))
            vals.append(
                v[
                    [
                        "gsis_id",
                        "season",
                        "position",
                        "epa_per_play",
                        "shrunk_epa_per_play",
                        "par",
                        "par_lo",
                        "par_hi",
                        "value",
                        "value_lo",
                        "value_hi",
                    ]
                ]
            )
    valued = pd.concat(vals, ignore_index=True) if vals else pd.DataFrame()

    progress(0.6, "training the market model")
    frame = nm.market_frame(ps, players)
    labelled_seasons = sorted(frame[frame.cap_share.notna()].season.unique())
    complete_labelled = [s for s in labelled_seasons if FIRST_SEASON < s < last_season]
    test = complete_labelled[-2:]
    train = [s for s in complete_labelled if s not in test]
    _, evaluation = nm.train_market(frame, train, test)
    serving, _ = nm.train_market(frame, complete_labelled, test)  # refit on every complete season
    frame = frame.join(nm.predict_market(serving, frame))

    progress(0.8, "writing")
    for t in (m.NflValuation, m.NflPlayerSeason, m.NflPlayer):
        session.execute(delete(t))
    session.flush()
    session.add_all(
        m.NflPlayer(
            gsis_id=r.gsis_id,
            name=r.name,
            position=_none(r.position),
            position_group=_none(r.position_group),
            birth_date=pd.to_datetime(r.birth_date, errors="coerce").date()
            if isinstance(r.birth_date, str)
            else None,
            draft_year=int(r.draft_year) if pd.notna(r.draft_year) else None,
            draft_round=int(r.draft_round) if pd.notna(r.draft_round) else None,
            draft_pick=int(r.draft_pick) if pd.notna(r.draft_pick) else None,
            latest_team=_none(r.latest_team),
            contract=r.contract if isinstance(r.contract, dict) else None,
        )
        for r in players.itertuples()
    )
    session.flush()
    for r in ps.itertuples():
        session.add(
            m.NflPlayerSeason(
                gsis_id=r.gsis_id,
                season=int(r.season),
                team=_none(r.team),
                position=_none(r.position),
                games=int(r.games),
                plays=float(r.plays),
                epa=_none(float(r.epa)) if pd.notna(r.epa) else None,
                offense_snaps=_none(r.offense_snaps),
                defense_snaps=_none(r.defense_snaps),
                st_snaps=_none(r.st_snaps),
                offense_share=_none(r.offense_share),
                defense_share=_none(r.defense_share),
                cap_number=_none(r.cap_number),
                stats={c: _none(getattr(r, c)) for c in STAT_COLUMNS if pd.notna(getattr(r, c))},
            )
        )
    build_row = m.NflBuild(
        data_version=data_version,
        latest_season=last_season,
        latest_week=latest_week,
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
            "shrinkage": {p: s.__dict__ for p, s in shrink.items()},
            "shrinkage_fit_seasons": [min(complete), max(complete)],
            "positions": position_fits,
            "market": evaluation,
        },
    )
    session.add(build_row)
    session.flush()
    v_idx = valued.set_index(["gsis_id", "season"]) if len(valued) else None
    mk = frame.set_index(["gsis_id", "season"])
    keys = set(mk.index) | (set(v_idx.index) if v_idx is not None else set())
    for gsis_id, season in keys:
        v = v_idx.loc[(gsis_id, season)] if v_idx is not None and (gsis_id, season) in v_idx.index else None
        k = mk.loc[(gsis_id, season)] if (gsis_id, season) in mk.index else None
        if isinstance(k, pd.DataFrame):
            k = k.iloc[0]
        session.add(
            m.NflValuation(
                build_id=build_row.id,
                gsis_id=gsis_id,
                season=int(season),
                position=_none(v.position)
                if v is not None
                else (_none(k.position) if k is not None else None),
                in_pool=v is not None,
                **{
                    c: (_none(float(v[c])) if v is not None else None)
                    for c in (
                        "epa_per_play",
                        "shrunk_epa_per_play",
                        "par",
                        "par_lo",
                        "par_hi",
                        "value",
                        "value_lo",
                        "value_hi",
                    )
                },
                **{
                    c: (_none(float(k[c])) if k is not None else None)
                    for c in ("market_estimate", "market_lo", "market_hi")
                },
            )
        )
    session.commit()
    progress(1.0, "done")
    return {
        "data_version": data_version,
        "latest_season": last_season,
        "latest_week": latest_week,
        "players": int(len(players)),
        "player_seasons": int(len(ps)),
        "valued": int(len(valued)),
        "market_mae_cap_share": evaluation["mae_cap_share"],
        "market_baseline_mae_cap_share": evaluation["baseline_mae_cap_share"],
    }
