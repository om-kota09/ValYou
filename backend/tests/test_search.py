"""Player-name search ranking (valyou.api.search) and the three search endpoints."""

from __future__ import annotations

from test_mlb import mlb_seeded  # noqa: F401
from test_nfl import nfl_seeded  # noqa: F401

from valyou.api.search import match_rank, rank_hits
from valyou.ingest.normalize import name_key


def _cands(rows):
    return [(name_key(n), season, n, n) for n, season in rows]


def test_whole_name_and_prefixes_rank_above_substrings():
    # "o'ne" used to put Bones Hyland first: the apostrophe folds away and "one" is inside "Bones".
    rows = _cands(
        [("Bones Hyland", "2026-27"), ("Royce O'Neale", "2026-27"), ("Shaquille O'Neal", "2010-11")]
    )
    assert rank_hits("o'ne", rows, 3) == ["Royce O'Neale", "Shaquille O'Neal", "Bones Hyland"]
    assert match_rank("curry", "curry") == 0
    assert match_rank("steph", "stephen curry") == 1
    assert match_rank("cur", "stephen curry") == 2
    assert match_rank("urr", "stephen curry") == 3
    assert match_rank("zzz", "stephen curry") is None


def test_recent_players_come_first_within_a_rank():
    # NFL "smith" used to list the first twelve Smiths alphabetically, all retired.
    rows = _cands(
        [("Aldon Smith", 2016), ("Alex Smith", 2020), ("DeVonta Smith", 2026), ("Geno Smith", 2026)]
    )
    assert rank_hits("smith", rows, 2) == ["DeVonta Smith", "Geno Smith"]
    assert rank_hits("smith", _cands([("Old Smith", None), ("New Smith", 2025)]), 2) == [
        "New Smith",
        "Old Smith",
    ]


def test_accents_apostrophes_and_wildcards_are_plain_text():
    rows = _cands([("José Ramírez", 2025), ("De'Aaron Fox", 2026), ("Ann_Example", 2020)])
    assert rank_hits("jose ram", rows, 5) == ["José Ramírez"]
    assert rank_hits("deaaron", rows, 5) == ["De'Aaron Fox"]
    assert rank_hits("%", rows, 5) == []
    assert rank_hits("__", rows, 5) == []


def test_mlb_and_nfl_search_endpoints(client, mlb_seeded, nfl_seeded):  # noqa: F811
    r = client.get("/api/v1/mlb/search", params={"q": "twoway"})
    assert [h["id"] for h in r.json()] == ["testa001"]
    # SQL wildcards used to match every player.
    assert client.get("/api/v1/mlb/search", params={"q": "%%"}).json() == []
    assert client.get("/api/v1/nfl/search", params={"q": "__"}).json() == []
    r = client.get("/api/v1/nfl/search", params={"q": "test"})
    assert {h["name"] for h in r.json()} == {"Test Passer", "Test Guard"}


def test_nba_search_ranks_prefix_matches_first(client):
    players = client.get("/api/v1/players", params={"page_size": 1}).json()["items"]
    name = players[0]["name"]
    last = name.split()[-1]
    hits = client.get("/api/v1/players/search", params={"q": last}).json()
    assert hits, last
    keys = [name_key(h["name"]) for h in hits]
    ranks = [match_rank(name_key(last), k) for k in keys]
    assert ranks == sorted(ranks)
    assert client.get("/api/v1/players/search", params={"q": "%"}).json() == []
