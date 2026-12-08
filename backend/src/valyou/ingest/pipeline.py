"""End-to-end historical ingestion: fetch -> normalize -> link -> idempotent upsert.

Re-running is safe: every table has provider-derived unique keys and uses upserts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.db.upsert import upsert
from valyou.ingest import linking, normalize, offseason, photos
from valyou.ingest.sources import SOURCES, FetchedFile, fetch_source, source_available
from valyou.reference.cap import CAP_SOURCE_NOTE, SALARY_CAP_BY_SEASON

log = logging.getLogger(__name__)


def _record_snapshots(
    session: Session, files: list[FetchedFile], row_counts: dict[str, int]
) -> dict[str, int]:
    ids: dict[str, int] = {}
    for f in files:
        spec = SOURCES[f.source_key]
        existing = session.execute(
            select(m.SourceSnapshot).where(
                m.SourceSnapshot.source_key == f.source_key,
                m.SourceSnapshot.url == f.url,
                m.SourceSnapshot.sha256 == f.sha256,
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = m.SourceSnapshot(
                source_key=f.source_key,
                url=f.url,
                retrieved_at=f.retrieved_at,
                sha256=f.sha256,
                bytes=f.bytes,
                row_count=row_counts.get(f.name),
                license_note=spec.license_note,
            )
            session.add(existing)
            session.flush()
        ids[f.name] = existing.id
    return ids


def _link_names(names: pd.DataFrame, aliases: pd.DataFrame, season_id: str) -> tuple[dict, list[dict]]:
    """Link (player_name, team_label) rows to NBA person ids by name within a recent season,
    disambiguating by team; returns {row index: (person_id, method)} and quarantine records."""
    frame = names.assign(
        name_key=names.player_name.map(normalize.repair_mojibake).map(normalize.name_key), season_id=season_id
    )
    lr = linking.link_salaries(frame, aliases)
    return {int(r.row_index): (int(r.person_id), r.method) for r in lr.links.itertuples()}, lr.quarantine


def _team_label(name) -> str:
    """Nickname used by the name linker (it matches labels ending with the box-score team name)."""
    tid = offseason.team_id_for(name)
    return normalize.BBREF_TEAM_NICKNAMES.get(normalize.NBA_TEAM_TRICODES.get(tid, ""), "") if tid else ""


def _load_offseason(session, upcoming, latest_box, aliases, pid_map, refresh, issues) -> dict:
    pages = offseason.fetch_pages(upcoming, refresh=refresh)
    for p in pages:  # provenance, like every other source file
        _record_snapshots(
            session,
            [
                FetchedFile(
                    "wikipedia_offseason",
                    p.path.name,
                    offseason.page_url(p.title),
                    p.path,
                    hashlib.sha256(p.path.read_bytes()).hexdigest(),
                    p.path.stat().st_size,
                    p.retrieved_at,
                    p.from_cache,
                )
            ],
            {},
        )
    stats: dict = {"offseason_season": upcoming}
    tx_pages = [p for p in pages if p.title.startswith("List of")]
    if tx_pages:
        p = tx_pages[0]
        tx = offseason.parse_transactions(
            p.path.read_text(encoding="utf-8"), upcoming, offseason.page_url(p.title)
        )
        if not tx.empty:
            tx["team_label"] = [_team_label(a or b) for a, b in zip(tx.from_team, tx.to_team, strict=True)]
            links, q = _link_names(tx[["player_name", "team_label"]], aliases, latest_box)
            issues.extend(
                dict(
                    i,
                    source_key="wikipedia_offseason",
                    severity="warning",
                    reason="transaction_player_unmatched",
                )
                for i in q
            )
            stats["transactions"] = upsert(
                session,
                m.Transaction.__table__,
                [
                    {
                        "season_id": upcoming,
                        "happened_on": r.happened_on,
                        "kind": r.kind,
                        "player_name": r.player_name,
                        "player_id": pid_map.get(links[i][0]) if i in links else None,
                        "from_team": r.from_team,
                        "to_team": r.to_team,
                        "detail": r.detail,
                        "source_url": r.source_url,
                        "link_method": links[i][1] if i in links else None,
                    }
                    for i, r in enumerate(tx.itertuples())
                ],
                ["season_id", "kind", "player_name", "happened_on", "to_team"],
            )
    roster_rows = []
    for p in pages:
        tid = next((t for t, n in offseason.TEAM_WIKI_NAMES.items() if p.title.endswith(f"{n} season")), None)
        if tid is None or session.get(m.Team, tid) is None:
            continue
        r = offseason.parse_roster(p.path.read_text(encoding="utf-8"))
        r["team_label"] = _team_label(offseason.TEAM_WIKI_NAMES[tid])
        links, _ = _link_names(r[["player_name", "team_label"]], aliases, latest_box)
        roster_rows += [
            {
                "season_id": upcoming,
                "team_id": tid,
                "player_name": row.player_name,
                "player_id": pid_map.get(links[i][0]) if i in links else None,
                "position": row.position,
                "birth_date": None if pd.isna(row.birth_date) else row.birth_date,
                "source_url": offseason.page_url(p.title),
            }
            for i, row in enumerate(r.itertuples())
        ]
    stats["roster_entries"] = upsert(
        session, m.RosterEntry.__table__, roster_rows, ["season_id", "team_id", "player_name"]
    )
    return stats


def _load_photos(session, pid_map, refresh) -> int:
    path = photos.fetch_photos(set(pid_map), refresh=refresh)
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = [
        {
            "player_id": pid_map[int(nid)],
            "thumb_url": v["thumb_url"].split("?", 1)[0],  # drop tracking parameters
            "file_page": v["file_page"],
            "artist": v.get("artist"),
            "license": v.get("license"),
            "license_url": v.get("license_url"),
        }
        for nid, v in data.items()
        if int(nid) in pid_map
    ]
    return upsert(session, m.PlayerPhoto.__table__, rows, ["player_id"])


def _load_future_salaries(session, files, aliases, pid_map, latest) -> int:
    """Contracted amounts for the seasons after the latest one, from the Kaggle contracts table."""
    by_name = {f.name: f for f in files}
    c = pd.read_csv(by_name["public.player_contracts.csv"].path)
    c["player_name"] = c["player_name"].map(normalize.repair_mojibake)
    c["team_label"] = c["team_abbr"].map(normalize.BBREF_TEAM_NICKNAMES).fillna("")
    links, _ = _link_names(c[["player_name", "team_label"]], aliases, latest)
    rows = []
    for i, r in enumerate(c.to_dict("records")):
        if i not in links:
            continue
        for col in [k for k in c.columns if re.fullmatch(r"salary_\d{4}_\d{2}", k)]:
            y = col[7:11]
            season = f"{y}-{col[12:14]}"
            amt = pd.to_numeric(r[col], errors="coerce")
            if season <= latest or pd.isna(amt) or amt <= 0:
                continue
            opt = r.get("opt_" + col[7:])
            rows.append(
                {
                    "player_id": pid_map[links[i][0]],
                    "season_id": season,
                    "amount": float(amt),
                    "option": None if pd.isna(opt) or not opt else str(opt),
                    "source_key": "deocheng_salaries",
                }
            )
    return upsert(session, m.FutureSalary.__table__, rows, ["player_id", "season_id", "source_key"])


def data_version_for(files: list[FetchedFile]) -> str:
    h = hashlib.sha256()
    for f in sorted(files, key=lambda x: x.url):
        h.update(f.url.encode())
        h.update(f.sha256.encode())
    return h.hexdigest()[:12]


def run_ingestion(session: Session, *, refresh: bool = False, progress=lambda p, msg: None) -> m.IngestionRun:
    run = m.IngestionRun(status="running", stats={})
    session.add(run)
    session.flush()
    try:
        stats = _ingest(session, run, refresh=refresh, progress=progress)
        run.stats = stats
        run.status = "succeeded"
        run.data_version = stats["data_version"]
    except Exception as exc:  # recorded, then re-raised for the caller/job
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        run.finished_at = datetime.utcnow()
        session.commit()
        raise
    run.finished_at = datetime.utcnow()
    session.commit()
    return run


def _ingest(session: Session, run: m.IngestionRun, *, refresh: bool, progress) -> dict:
    stats: dict = {}
    progress(0.02, "fetching sources")
    box_files = fetch_source("nocturnebear_box_scores", refresh=refresh)
    raptor_files = fetch_source("fivethirtyeight_raptor", refresh=refresh)
    salary_files = fetch_source("erikgregorywebb_salaries", refresh=refresh)
    # Optional Kaggle sources extend coverage (box scores from 2024-25, salaries from 2020-21).
    # Without a Kaggle token or a cached copy they are skipped and coverage ends as before.
    later_box_files, later_salary_files = [], []
    if source_available("eoinamoore_box_scores"):
        later_box_files = fetch_source("eoinamoore_box_scores", refresh=refresh)
    if source_available("deocheng_salaries"):
        later_salary_files = fetch_source("deocheng_salaries", refresh=refresh)
    accolade_files = []
    if source_available("deocheng_accolades"):
        accolade_files = fetch_source("deocheng_accolades", refresh=refresh)
    stats["optional_sources"] = sorted(
        {f.source_key for f in later_box_files + later_salary_files + accolade_files}
    )
    all_files = (
        box_files + raptor_files + salary_files + later_box_files + later_salary_files + accolade_files
    )
    data_version = data_version_for(all_files)
    stats["data_version"] = data_version
    issues: list[dict] = []

    progress(0.08, "normalizing box scores")
    player_frames, team_frames, row_counts = [], [], {}
    for f in box_files:
        raw = pd.read_csv(f.path, low_memory=False)
        row_counts[f.name] = len(raw)
        if "totals" in f.name:
            n = normalize.normalize_team_totals(raw, f.name)
            team_frames.append(n.frame.assign(src_file=f.name))
        else:
            n = normalize.normalize_player_box(raw, f.name)
            player_frames.append(n.frame.assign(src_file=f.name))
        issues += [dict(i, source_key=f.source_key) for i in n.quarantine]
    covered = set(pd.concat(player_frames, ignore_index=True).season_id)
    for f in later_box_files:
        is_team = f.name.startswith("Team")
        raw = normalize.read_eoin_csv(
            f.path,
            normalize.EOIN_TEAM_COLUMNS if is_team else normalize.EOIN_PLAYER_COLUMNS,
            "teamId" if is_team else "playerteamId",
            normalize.EOIN_FIRST_SEASON,
        )
        row_counts[f.name] = len(raw)
        if is_team:
            n = normalize.normalize_eoin_team_totals(raw, f.name)
            frames = team_frames
        else:
            n = normalize.normalize_eoin_player_box(raw, f.name)
            frames = player_frames
        # Never let the newer source overwrite a season the original files already cover.
        frames.append(n.frame[~n.frame.season_id.isin(covered)].assign(src_file=f.name))
        issues += [dict(i, source_key=f.source_key) for i in n.quarantine]
    pbox = pd.concat(player_frames, ignore_index=True)
    tbox = pd.concat(team_frames, ignore_index=True)
    # A game can appear in more than one file only by provider error; keep the first.
    pbox = pbox.drop_duplicates(["game_id", "person_id"])
    tbox = tbox.drop_duplicates(["game_id", "team_id"])
    snap_ids = _record_snapshots(session, all_files, row_counts)

    progress(0.2, "seasons and teams")
    games_dates = pbox[pbox.game_type == "regular"].groupby("season_id")["game_date"].agg(["min", "max"])
    season_rows = []
    for sid in sorted(set(pbox.season_id) | set(SALARY_CAP_BY_SEASON)):
        end_year = int(sid[:4]) + 1
        season_rows.append(
            {
                "id": sid,
                "end_year": end_year,
                "salary_cap": SALARY_CAP_BY_SEASON.get(sid),
                "cap_source": CAP_SOURCE_NOTE if sid in SALARY_CAP_BY_SEASON else "",
                "regular_season_start": games_dates["min"].get(sid),
                "regular_season_end": games_dates["max"].get(sid),
            }
        )
    upsert(session, m.Season.__table__, season_rows, ["id"])

    ts = pbox.sort_values("game_date").drop_duplicates(["team_id", "season_id"], keep="last")
    latest_team = ts.sort_values("game_date").drop_duplicates("team_id", keep="last")
    upsert(
        session,
        m.Team.__table__,
        [
            {"id": int(r.team_id), "tricode": r.team_tricode, "city": r.team_city, "name": r.team_name}
            for r in latest_team.itertuples()
        ],
        ["id"],
    )
    upsert(
        session,
        m.TeamSeason.__table__,
        [
            {
                "team_id": int(r.team_id),
                "season_id": r.season_id,
                "tricode": r.team_tricode,
                "city": r.team_city,
                "name": r.team_name,
            }
            for r in ts.itertuples()
        ],
        ["team_id", "season_id"],
    )

    progress(0.25, "players")
    latest = (
        pbox.sort_values("game_date")
        .groupby("person_id")
        .agg(
            player_name=("person_name", "last"),
            first_season=("season_id", "min"),
            last_season=("season_id", "max"),
        )
    )
    pos = (
        pbox.dropna(subset=["position"])
        .groupby("person_id")["position"]
        .agg(lambda s: s.value_counts().index[0])
    )
    latest["position"] = pos
    upsert(
        session,
        m.Player.__table__,
        [
            {
                "nba_person_id": int(pid),
                "name": r.player_name,
                "name_key": normalize.name_key(r.player_name),
                "is_synthetic": get_settings().data_mode == "demo",
                "first_season": r.first_season,
                "last_season": r.last_season,
                "position": None if pd.isna(r.position) else r.position,
            }
            for pid, r in latest.iterrows()
        ],
        ["nba_person_id"],
    )
    session.flush()
    pid_map = dict(session.execute(select(m.Player.nba_person_id, m.Player.id)).all())

    progress(0.3, "games")
    home = tbox[tbox.is_home][["game_id", "team_id"]].rename(columns={"team_id": "home_team_id"})
    away = tbox[~tbox.is_home][["game_id", "team_id"]].rename(columns={"team_id": "away_team_id"})
    g = pbox.drop_duplicates("game_id")[["game_id", "season_id", "game_date", "game_type", "src_file"]]
    g = g.merge(home, on="game_id", how="left").merge(away, on="game_id", how="left")
    upsert(
        session,
        m.Game.__table__,
        [
            {
                "id": int(r.game_id),
                "season_id": r.season_id,
                "game_date": r.game_date,
                "game_type": r.game_type,
                "home_team_id": None if pd.isna(r.home_team_id) else int(r.home_team_id),
                "away_team_id": None if pd.isna(r.away_team_id) else int(r.away_team_id),
                "status": "final",
                "source_snapshot_id": snap_ids.get(r.src_file),
            }
            for r in g.itertuples()
        ],
        ["id"],
    )
    tbox = tbox[tbox.game_id.isin(set(g.game_id))]
    upsert(
        session,
        m.TeamGameLog.__table__,
        [
            {
                "game_id": int(r.game_id),
                "team_id": int(r.team_id),
                "opponent_team_id": int(r.opponent_team_id),
                "is_home": bool(r.is_home),
                "won": None if pd.isna(r.won) else bool(r.won),
                "minutes": r.minutes,
                "pts": r.pts,
                "opp_pts": r.opp_pts,
                "fga": r.fga,
                "fta": r.fta,
                "oreb": r.oreb,
                "dreb": r.dreb,
                "tov": r.tov,
                "possessions_est": r.possessions_est,
            }
            for r in tbox.itertuples()
        ],
        ["game_id", "team_id"],
    )
    stats["games"] = int(g.shape[0])
    stats["team_game_logs"] = int(tbox.shape[0])

    progress(0.4, "player game logs")
    stat_cols = [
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
    ]
    recs = pbox[
        [
            "game_id",
            "person_id",
            "team_id",
            "game_date",
            "season_id",
            "game_type",
            "status",
            "started",
            "src_file",
            *stat_cols,
        ]
    ]

    def _rows():
        for r in recs.itertuples(index=False):
            d = r._asdict()
            f = d.pop("src_file")
            d["player_id"] = pid_map[d.pop("person_id")]
            d["source_snapshot_id"] = snap_ids.get(f)
            d["started"] = (
                None
                if d["started"] is None or (isinstance(d["started"], float) and np.isnan(d["started"]))
                else bool(d["started"])
            )
            yield d

    stats["player_game_logs"] = upsert(session, m.PlayerGameLog.__table__, _rows(), ["game_id", "player_id"])
    stats["players"] = len(pid_map)

    progress(0.7, "RAPTOR impact ratings")
    aliases = linking.build_alias_table(pbox)
    raptor_parts = []
    for f in raptor_files:
        raw = pd.read_csv(f.path)
        src = "raptor_modern" if f.name.startswith("modern") else "raptor_historical"
        df = normalize.normalize_raptor(raw, src).assign(snap=snap_ids.get(f.name))
        raptor_parts.append(df)
    rap = pd.concat(raptor_parts, ignore_index=True)
    rap = rap[rap.season_id >= "2010-11"]
    # modern RAPTOR where available (2014+); historical otherwise
    rap = rap.sort_values("source").drop_duplicates(
        ["bbref_id", "season_id"], keep="last"
    )  # 'raptor_modern' sorts after 'raptor_historical'
    lr = linking.link_raptor(rap, aliases)
    issues += [dict(i, source_key="fivethirtyeight_raptor") for i in lr.quarantine]
    upsert(
        session,
        m.PlayerIdentityLink.__table__,
        [
            {
                "player_id": pid_map[int(r.person_id)],
                "provider": "bbref",
                "provider_key": r.provider_key,
                "method": r.method,
            }
            for r in lr.links.itertuples()
        ],
        ["provider", "provider_key"],
    )
    bb = dict(zip(lr.links.provider_key, lr.links.person_id, strict=True))
    rap = rap[rap.bbref_id.isin(bb)]
    stats["impact_ratings"] = upsert(
        session,
        m.ImpactRating.__table__,
        [
            {
                "player_id": pid_map[bb[r.bbref_id]],
                "season_id": r.season_id,
                "source": r.source,
                "minutes": r.minutes,
                "possessions": r.possessions,
                "offense": r.offense,
                "defense": r.defense,
                "total": r.total,
                "war_reg_season": r.war_reg_season,
                "source_snapshot_id": r.snap,
            }
            for r in rap.itertuples()
            if r.season_id in {s["id"] for s in season_rows}
        ],
        ["player_id", "season_id", "source"],
    )

    progress(0.85, "salaries")
    season_ids = {r["id"] for r in season_rows}

    def _load_salaries(sal: pd.DataFrame, source_key: str, snap_id: int | None) -> int:
        nonlocal issues
        ls = linking.link_salaries(sal, aliases)
        issues += [dict(i, source_key=source_key) for i in ls.quarantine]
        linked = sal.loc[ls.links.row_index].assign(
            person_id=ls.links.person_id.values, link_method=ls.links.method.values
        )
        # Two rows for the same person-season with different amounts cannot both be right.
        dup = linked.duplicated(["person_id", "season_id"], keep=False)
        for _, r in linked[dup].iterrows():
            issues.append(
                {
                    "source_key": source_key,
                    "reason": "salary_conflicting_duplicate",
                    "row_ref": f"{r.player_name}|{r.season_id}",
                    "payload": {"amount": float(r.amount)},
                }
            )
        linked = linked[~dup]
        # Warning (kept): identical amount in consecutive seasons can indicate a copy error at the source.
        lk = linked.sort_values(["person_id", "season_id"])
        prev_amt = lk.groupby("person_id")["amount"].shift(1)
        prev_season = lk.groupby("person_id")["season_id"].shift(1)
        consecutive = prev_season.notna() & (
            prev_season.fillna("0000").str[:4].astype(int) + 1 == lk.season_id.str[:4].astype(int)
        )
        suspect = lk[consecutive & (prev_amt == lk.amount) & (lk.amount > 1_500_000)]
        linked["quality_flag"] = None
        linked.loc[suspect.index, "quality_flag"] = "repeated_prior_season"
        for _, r in suspect.iterrows():
            issues.append(
                {
                    "source_key": source_key,
                    "severity": "warning",
                    "reason": "salary_repeated_prior_season",
                    "row_ref": f"{r.player_name}|{r.season_id}",
                    "payload": {"amount": float(r.amount)},
                }
            )
        return upsert(
            session,
            m.SalaryRecord.__table__,
            [
                {
                    "player_id": pid_map[int(r.person_id)],
                    "season_id": r.season_id,
                    "amount": float(r.amount),
                    "currency": "USD",
                    "basis": "reported_annual_salary",
                    "team_label": r.team_label,
                    "source_key": source_key,
                    "source_player_name": r.player_name,
                    "link_method": r.link_method,
                    "quality_flag": r.quality_flag,
                    "source_snapshot_id": snap_id,
                }
                for r in linked.itertuples()
                if r.season_id in season_ids
            ],
            ["player_id", "season_id", "source_key", "basis"],
        )

    sal_raw = pd.read_csv(salary_files[0].path)
    ns = normalize.normalize_salaries(sal_raw, salary_files[0].name)
    issues += [dict(i, source_key="erikgregorywebb_salaries") for i in ns.quarantine]
    sal = ns.frame
    stats["salary_records"] = _load_salaries(
        sal, "erikgregorywebb_salaries", snap_ids.get(salary_files[0].name)
    )
    if later_salary_files:
        by_name = {f.name: f for f in later_salary_files}
        hist, contracts = (
            by_name["public.player_salaries_historical.csv"],
            by_name["public.player_contracts.csv"],
        )
        nk = normalize.normalize_kaggle_salaries(
            pd.read_csv(hist.path), pd.read_csv(contracts.path), hist.name, last_season=pbox.season_id.max()
        )
        issues += [dict(i, source_key="deocheng_salaries") for i in nk.quarantine]
        stats["salary_records"] += _load_salaries(nk.frame, "deocheng_salaries", snap_ids.get(hist.name))
        sal = pd.concat([sal, nk.frame], ignore_index=True)
    stats["salary_rows_in_box_coverage"] = int(sal.season_id.isin(set(pbox.season_id)).sum())

    if accolade_files:
        progress(0.9, "accolades")
        by_name = {f.name: f for f in accolade_files}
        acc = normalize.normalize_accolades(
            pd.read_csv(by_name["public.all_star_selections.csv"].path),
            pd.read_csv(by_name["public.end_of_season_teams.csv"].path),
            pd.read_csv(by_name["public.player_award_shares.csv"].path),
        )
        # Basketball-Reference ids already linked through RAPTOR come first; players who arrived
        # after RAPTOR ended are linked by name and season, quarantining anything ambiguous.
        acc["person_id"] = acc.bbref_id.map(bb)
        acc["link_method"] = np.where(acc.person_id.notna(), "bbref_id", None)
        todo = acc[acc.person_id.isna() & acc.season_id.isin(set(pbox.season_id))]
        by_id = todo.drop_duplicates("bbref_id").assign(team_label="")
        la = linking.link_salaries(by_id, aliases)
        issues += [
            dict(i, source_key="deocheng_accolades", reason=i["reason"].replace("salary", "accolade"))
            for i in la.quarantine
        ]
        named = dict(zip(by_id.loc[la.links.row_index].bbref_id, la.links.person_id, strict=True))
        fill = acc.person_id.isna() & acc.bbref_id.isin(named)
        acc.loc[fill, "person_id"] = acc.loc[fill, "bbref_id"].map(named)
        acc.loc[fill, "link_method"] = "name+season"
        acc = acc[acc.person_id.notna()]
        acc = acc[acc.person_id.astype("int64").isin(pid_map)]
        stats["accolades"] = upsert(
            session,
            m.PlayerAccolade.__table__,
            [
                {
                    "player_id": pid_map[int(r.person_id)],
                    "season_id": r.season_id,
                    "kind": r.kind,
                    "detail": r.detail,
                    "vote_share": None if pd.isna(r.vote_share) else float(r.vote_share),
                    "won": bool(r.won),
                    "source_key": "deocheng_accolades",
                    "link_method": r.link_method,
                }
                for r in acc.itertuples()
            ],
            ["player_id", "season_id", "kind", "detail"],
        )

    settings = get_settings()
    if settings.fetch_wiki and settings.data_mode != "demo":
        progress(0.92, "off-season moves, rosters and photos")
        latest_box = max(pbox.season_id)
        upcoming = f"{int(latest_box[:4]) + 1}-{str(int(latest_box[:4]) + 2)[-2:]}"
        try:
            stats.update(_load_offseason(session, upcoming, latest_box, aliases, pid_map, refresh, issues))
        except Exception as exc:  # noqa: BLE001 - display-only extra; never fails ingestion
            log.warning("off-season pages skipped: %s", exc)
            issues.append(
                {
                    "source_key": "wikipedia_offseason",
                    "severity": "warning",
                    "reason": "fetch_failed",
                    "row_ref": upcoming,
                    "payload": {"error": str(exc)[:200]},
                }
            )
        try:
            stats["photos"] = _load_photos(session, pid_map, refresh)
        except Exception as exc:  # noqa: BLE001
            log.warning("photos skipped: %s", exc)
            issues.append(
                {
                    "source_key": "wikimedia_photos",
                    "severity": "warning",
                    "reason": "fetch_failed",
                    "row_ref": "photos",
                    "payload": {"error": str(exc)[:200]},
                }
            )
    if later_salary_files:
        stats["future_salaries"] = _load_future_salaries(
            session, later_salary_files, aliases, pid_map, max(pbox.season_id)
        )

    progress(0.95, "validation report")
    for i in issues:
        session.add(
            m.ValidationIssue(
                run_id=run.id,
                source_key=i.get("source_key", ""),
                severity=i.get("severity", "quarantined"),
                reason=i["reason"],
                row_ref=i["row_ref"],
                payload=i.get("payload", {}),
            )
        )
    stats["issues"] = pd.Series([i["reason"] for i in issues]).value_counts().to_dict() if issues else {}
    progress(1.0, "done")
    return stats
