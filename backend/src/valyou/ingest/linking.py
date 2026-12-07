"""Cross-source identity resolution.

Box scores carry stable NBA person ids, so those define players. Other sources identify
players by name (salaries) or Basketball-Reference id (RAPTOR). Links are made only when a
candidate is unique after season and team (or minutes) disambiguation; anything else is
quarantined with a reason so two different people who share a name are never merged.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from valyou.ingest.normalize import name_key


@dataclass
class LinkResult:
    links: pd.DataFrame  # columns: provider_key, person_id, method
    quarantine: list[dict]


def build_alias_table(player_box: pd.DataFrame) -> pd.DataFrame:
    """Every (person_id, season, name_key, team) combination observed in box scores."""
    played = player_box
    aliases = played[["person_id", "person_name", "season_id", "team_name", "minutes"]].copy()
    aliases["minutes"] = aliases["minutes"].fillna(0.0)
    agg = aliases.groupby(["person_id", "person_name", "season_id", "team_name"], as_index=False)[
        "minutes"
    ].sum()
    agg["key"] = agg["person_name"].map(name_key)
    agg["key_nosfx"] = agg["person_name"].map(lambda n: name_key(n, drop_suffix=True))
    return agg


def link_raptor(raptor: pd.DataFrame, aliases: pd.DataFrame) -> LinkResult:
    q: list[dict] = []
    rows = []
    season_minutes = aliases.groupby(["person_id", "season_id", "key", "key_nosfx"], as_index=False)[
        "minutes"
    ].sum()
    for bbref_id, grp in raptor.groupby("bbref_id"):
        votes: dict[int, int] = {}
        for _, r in grp.iterrows():
            cands = season_minutes[
                (season_minutes.season_id == r.season_id) & (season_minutes.key == r.name_key)
            ]
            if cands.empty:
                nk = name_key(r.player_name, drop_suffix=True)
                cands = season_minutes[
                    (season_minutes.season_id == r.season_id) & (season_minutes.key_nosfx == nk)
                ]
            ids = cands.person_id.unique()
            if len(ids) > 1 and pd.notna(r.minutes):
                # disambiguate by minutes played in that season (within 10% or 50 minutes)
                c = cands.groupby("person_id")["minutes"].sum()
                close = c[(c - r.minutes).abs() <= max(50.0, 0.1 * r.minutes)]
                ids = close.index.values
            if len(ids) == 1:
                votes[int(ids[0])] = votes.get(int(ids[0]), 0) + 1
        if len(votes) == 1:
            rows.append(
                {"provider_key": bbref_id, "person_id": next(iter(votes)), "method": "name+season(+minutes)"}
            )
        elif len(votes) > 1:
            q.append(
                {
                    "reason": "identity_conflict",
                    "row_ref": f"bbref={bbref_id}",
                    "payload": {"candidates": list(votes)},
                }
            )
        else:
            seasons = sorted(grp.season_id.unique())
            if seasons and seasons[-1] >= "2010-11":
                q.append(
                    {
                        "reason": "identity_unmatched",
                        "row_ref": f"bbref={bbref_id}",
                        "payload": {"name": grp.player_name.iloc[0], "seasons": seasons},
                    }
                )
    return LinkResult(pd.DataFrame(rows, columns=["provider_key", "person_id", "method"]), q)


# Documented name changes where the box-score provider uses a player's current name for all
# seasons but other sources use the name at the time. Keys and values are name_key() forms.
KNOWN_ALIASES = {
    "enes kanter": "enes freedom",
    "guillermo hernangomez": "willy hernangomez",
    "juan hernangomez": "juancho hernangomez",
    "ron artest": "metta world peace",
    "nene hilario": "nene",
    "jeff taylor": "jeffery taylor",
    "mo harkless": "maurice harkless",
    "taurean waller prince": "taurean prince",
    "james ennis": "james ennis iii",
    "wes iwundu": "wesley iwundu",
}


def _lastname_initial(key: str) -> tuple[str, str]:
    parts = key.split()
    return (parts[-1] if parts else "", parts[0][:1] if parts else "")


def _team_matches(team_label: str, team_name: str) -> bool:
    return (
        isinstance(team_label, str)
        and isinstance(team_name, str)
        and team_label.lower().endswith(team_name.lower())
    )


def link_salaries(salaries: pd.DataFrame, aliases: pd.DataFrame) -> LinkResult:
    """Link each salary row (name, team label, season) to exactly one NBA person id."""
    q: list[dict] = []
    rows = []
    by_key = aliases.groupby("key")
    by_key_nosfx = aliases.groupby("key_nosfx")
    seasons_sorted = sorted(aliases.season_id.unique())
    season_idx = {s: i for i, s in enumerate(seasons_sorted)}
    for idx, r in salaries.iterrows():
        if r.season_id not in season_idx:
            continue  # outside box-score coverage; cannot be linked reliably
        cands = None
        via = "name"
        for label, k, grp in (
            ("name", r.name_key, by_key),
            ("alias", KNOWN_ALIASES.get(r.name_key), by_key),
            ("name_nosuffix", name_key(r.player_name, drop_suffix=True), by_key_nosfx),
        ):
            if k is None:
                continue
            try:
                cands = grp.get_group(k)
                via = label
                break
            except KeyError:
                continue
        if cands is None:
            # Last resort: same season, same team, same last name and first initial, unique.
            last, init = _lastname_initial(r.name_key)
            pool = aliases[(aliases.season_id == r.season_id) & aliases.key_nosfx.str.endswith(" " + last)]
            pool = pool[
                pool.key_nosfx.str[:1].eq(init).values
                & np.array([_team_matches(r.team_label, tn) for tn in pool.team_name], dtype=bool)
            ]
            if last and pool.person_id.nunique() == 1:
                rows.append(
                    {
                        "row_index": idx,
                        "person_id": int(pool.person_id.iloc[0]),
                        "method": "lastname+initial+team+season",
                    }
                )
            else:
                q.append(
                    {
                        "reason": "salary_unmatched",
                        "row_ref": f"{r.player_name}|{r.season_id}",
                        "payload": {"team": r.team_label},
                    }
                )
            continue
        same = cands[cands.season_id == r.season_id]
        ids = same.person_id.unique()
        method = f"{via}+season"
        if len(ids) > 1:
            t = same[[_team_matches(r.team_label, tn) for tn in same.team_name]]
            ids = t.person_id.unique()
            method = f"{via}+season+team"
        if len(ids) == 0:
            # Salaried but no box-score row that season (e.g. out all year): allow an adjacent
            # season only if the name is unique in the whole dataset.
            i = season_idx[r.season_id]
            near = cands[cands.season_id.map(lambda s, i=i: abs(season_idx.get(s, -99) - i) <= 1)]
            if near.person_id.nunique() == 1 and cands.person_id.nunique() == 1:
                ids = near.person_id.unique()
                method = f"{via}+adjacent_season(unique)"
        if len(ids) == 1:
            rows.append({"row_index": idx, "person_id": int(ids[0]), "method": method})
        elif len(ids) > 1:
            q.append(
                {
                    "reason": "salary_ambiguous_identity",
                    "row_ref": f"{r.player_name}|{r.season_id}",
                    "payload": {"team": r.team_label, "candidates": [int(x) for x in ids]},
                }
            )
        else:
            q.append(
                {
                    "reason": "salary_unmatched",
                    "row_ref": f"{r.player_name}|{r.season_id}",
                    "payload": {"team": r.team_label},
                }
            )
    return LinkResult(pd.DataFrame(rows, columns=["row_index", "person_id", "method"]), q)
