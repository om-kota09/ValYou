"""User CSV import for salary records: preview/validate, then an explicit commit.

Schema (header row required):
    player_name, season, amount, basis, team
      season : "2019-20" style id
      amount : USD, positive number
      basis  : cash_salary | cap_hit | reported_annual_salary
      team   : full team name (used to disambiguate players who share a name)
Optional: nba_person_id (links directly when present).

Only CSV text is accepted (parsed with pandas' C parser; no pickle, no remote URLs).
"""

from __future__ import annotations

import io
import json
import re
import secrets
from datetime import datetime

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.db.upsert import upsert
from valyou.ingest.normalize import name_key

REQUIRED = ["player_name", "season", "amount", "basis", "team"]
BASES = {"cash_salary", "cap_hit", "reported_annual_salary"}
SEASON_RE = re.compile(r"^\d{4}-\d{2}$")


class ImportError_(ValueError):
    pass


def preview(session: Session, content: bytes, filename: str) -> dict:
    settings = get_settings()
    if len(content) > settings.max_upload_bytes:
        raise ImportError_(f"file exceeds {settings.max_upload_bytes} bytes")
    if not filename.lower().endswith(".csv"):
        raise ImportError_("only .csv files are accepted")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportError_("file must be UTF-8 text") from exc
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, nrows=50000)
    except Exception as exc:
        raise ImportError_(f"could not parse CSV: {exc}") from exc
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ImportError_(f"missing required columns: {', '.join(missing)}")
    players = pd.DataFrame(
        session.execute(select(m.Player.id, m.Player.name_key, m.Player.nba_person_id)).all(),
        columns=["id", "key", "nba"],
    )
    seasons = {r[0] for r in session.execute(select(m.Season.id)).all()}
    ok, bad = [], []
    for i, r in df.iterrows():
        reasons = []
        season = str(r.get("season", "")).strip()
        if not SEASON_RE.match(season) or season not in seasons:
            reasons.append("unknown season")
        try:
            amount = float(str(r.get("amount", "")).replace(",", "").replace("$", ""))
            if amount <= 0 or amount > 1e9:
                reasons.append("amount out of range")
        except ValueError:
            amount = None
            reasons.append("amount not numeric")
        basis = str(r.get("basis", "")).strip()
        if basis not in BASES:
            reasons.append(f"basis must be one of {sorted(BASES)}")
        pid = None
        if "nba_person_id" in df.columns and pd.notna(r.get("nba_person_id")):
            hit = players[players.nba == int(float(r["nba_person_id"]))]
            pid = int(hit.id.iloc[0]) if len(hit) == 1 else None
        if pid is None:
            hit = players[players.key == name_key(str(r.get("player_name", "")))]
            if len(hit) == 1:
                pid = int(hit.id.iloc[0])
            elif len(hit) > 1:
                reasons.append("ambiguous player name; add nba_person_id")
            else:
                reasons.append("player not found")
        row = {
            "line": int(i) + 2,
            "player_name": r.get("player_name"),
            "season": season,
            "amount": amount,
            "basis": basis,
            "team": r.get("team"),
            "player_id": pid,
        }
        (bad if reasons else ok).append({**row, "reasons": reasons} if reasons else row)
    import_id = secrets.token_hex(8)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    (settings.upload_dir / f"{import_id}.json").write_text(
        json.dumps(
            {"filename": filename, "created": datetime.utcnow().isoformat(), "valid": ok, "invalid": bad},
            default=str,
        )
    )
    return {
        "import_id": import_id,
        "rows": int(len(df)),
        "valid": len(ok),
        "invalid": len(bad),
        "sample_valid": ok[:10],
        "invalid_rows": bad[:50],
    }


def commit(session: Session, import_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{16}", import_id):
        raise ImportError_("bad import id")
    path = get_settings().upload_dir / f"{import_id}.json"
    if not path.exists():
        raise ImportError_("import preview not found or expired")
    data = json.loads(path.read_text())
    rows = [
        {
            "player_id": r["player_id"],
            "season_id": r["season"],
            "amount": r["amount"],
            "currency": "USD",
            "basis": r["basis"],
            "team_label": r["team"],
            "source_key": f"user_import:{import_id}",
            "source_player_name": r["player_name"],
            "link_method": "user_import",
            "quality_flag": None,
        }
        for r in data["valid"]
    ]
    n = upsert(session, m.SalaryRecord.__table__, rows, ["player_id", "season_id", "source_key", "basis"])
    session.commit()
    return {"import_id": import_id, "committed": n, "skipped_invalid": len(data["invalid"])}
