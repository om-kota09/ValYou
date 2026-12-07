"""Tiny hand-built box-score frames for unit tests."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from valyou.features.build import COUNT_COLS, prepare_logs


def make_logs(games: list[dict], team_poss: float = 100.0) -> pd.DataFrame:
    """games: dicts with player_id, day (int offset from 2015-11-01), status, minutes and stat overrides."""
    base = date(2015, 11, 1)
    rows, teams = [], {}
    for g in games:
        gid = g.get("game_id", 21500000 + g["day"])
        played = g.get("status", "played") == "played"
        r = {
            "game_id": gid,
            "team_id": g.get("team_id", 1),
            "player_id": g["player_id"],
            "game_date": base + timedelta(days=g["day"]),
            "season_id": g.get("season_id", "2015-16"),
            "game_type": "regular",
            "status": g.get("status", "played"),
            "started": g.get("started", True) if played else None,
            "minutes": g.get("minutes", 30.0) if played else np.nan,
        }
        for c in COUNT_COLS:
            r[c] = g.get(c, 0.0) if played else np.nan
        rows.append(r)
        teams[(gid, r["team_id"])] = {
            "game_id": gid,
            "team_id": r["team_id"],
            "possessions_est": team_poss,
            "minutes": 48.0,
        }  # source reports game minutes
    return prepare_logs(pd.DataFrame(rows), pd.DataFrame(teams.values()))
