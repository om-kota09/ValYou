"""Optional Kaggle sources: guarded download, layout mapping and season boundaries."""

from __future__ import annotations

import httpx
import pandas as pd
import pytest

STORAGE = "https://storage.googleapis.com/kagglesdsdata/datasets/1/2/file.csv?X-Goog-Signature=abc"


@pytest.fixture
def kaggle_env(tmp_path, monkeypatch):
    from valyou.config import get_settings

    monkeypatch.setenv("VALYOU_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VALYOU_DATA_MODE", "historical")
    monkeypatch.setenv("VALYOU_HTTP_MAX_RETRIES", "1")
    monkeypatch.setenv("VALYOU_KAGGLE_API_TOKEN", "test-token")
    get_settings.cache_clear()
    yield tmp_path
    monkeypatch.undo()
    get_settings.cache_clear()


def _kaggle_transport(location: str, seen: list[httpx.Request]):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "api.kaggle.com":
            return httpx.Response(302, headers={"location": location})
        return httpx.Response(200, content=b"a,b\n1,2\n")

    return httpx.MockTransport(handler)


def test_kaggle_fetch_sends_token_only_to_kaggle_and_follows_only_its_storage(kaggle_env):
    from valyou.ingest import sources

    seen: list[httpx.Request] = []
    client = httpx.Client(transport=_kaggle_transport(STORAGE, seen))
    out = sources.fetch_source("deocheng_salaries", refresh=True, client=client, sleep=lambda s: None)
    assert [f.path.read_bytes() for f in out] == [b"a,b\n1,2\n"] * 2
    api = [r for r in seen if r.url.host == "api.kaggle.com"]
    storage = [r for r in seen if r.url.host == "storage.googleapis.com"]
    assert api and all(r.headers["authorization"] == "Bearer test-token" for r in api)
    assert storage and all("authorization" not in r.headers for r in storage)
    assert out[0].url.startswith("https://www.kaggle.com/datasets/deocheng/")

    for f in out:
        f.path.unlink()
    evil = httpx.Client(transport=_kaggle_transport("https://evil.example.com/kagglesdsdata/x", []))
    with pytest.raises(sources.FetchError, match="outside Kaggle storage"):
        sources.fetch_source("deocheng_salaries", refresh=True, client=evil, sleep=lambda s: None)


def test_kaggle_sources_are_skipped_without_token_or_cache(tmp_path, monkeypatch):
    from valyou.config import get_settings
    from valyou.ingest import sources

    monkeypatch.setenv("VALYOU_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VALYOU_DATA_MODE", "historical")
    monkeypatch.setenv("VALYOU_KAGGLE_API_TOKEN", "")
    get_settings.cache_clear()
    try:
        assert not sources.source_available("eoinamoore_box_scores")
        assert sources.source_available("nocturnebear_box_scores")
        spec = sources.SOURCES["eoinamoore_box_scores"]
        for f in spec.files:
            p = tmp_path / "raw" / spec.key / f.name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x\n")
        assert sources.source_available("eoinamoore_box_scores")  # a cached copy is enough
        monkeypatch.setenv("VALYOU_DATA_MODE", "demo")
        get_settings.cache_clear()
        assert not sources.source_available("eoinamoore_box_scores")  # demo mode stays offline
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def _player_row(**kw):
    row = {
        "firstName": "Test",
        "lastName": "Player",
        "personId": 1,
        "gameId": 22400001,
        "gameDateTimeEst": "2024-10-22 19:30:00",
        "playerteamCity": "Boston",
        "playerteamName": "Celtics",
        "playerteamId": 1610612738,
        "numMinutes": 30.5,
        "comment": None,
        "startingPosition": "G",
    }
    from valyou.ingest.normalize import BOX_COLUMNS

    row.update({c: 1 for c in BOX_COLUMNS})
    row.update(kw)
    return row


def test_eoin_player_box_keeps_nba_games_from_the_first_season(tmp_path):
    from valyou.ingest import normalize as N

    rows = [
        _player_row(),
        _player_row(personId=2, numMinutes=None, comment="DNP - Coach's Decision", startingPosition=None),
        _player_row(personId=3, gameId=42500405, gameDateTimeEst="2026-06-13 20:30:00"),  # 2025-26 playoffs
        _player_row(personId=4, gameId=12400001),  # preseason
        _player_row(personId=5, gameId=52400001),  # play-in
        _player_row(personId=6, gameId=22300001),  # 2023-24, before the first season
        _player_row(personId=7, playerteamId=1610616859),  # All-Star team
        _player_row(personId=8, gameId=25100001),  # 1951-52: the id only carries "51"
        _player_row(personId=9, gameId=29900001),  # 1999-00
    ]
    path = tmp_path / "PlayerStatistics.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    raw = N.read_eoin_csv(path, N.EOIN_PLAYER_COLUMNS, "playerteamId", N.EOIN_FIRST_SEASON)
    out = N.normalize_eoin_player_box(raw, path.name).frame.set_index("person_id")
    assert sorted(out.index) == [1, 2, 3]
    assert out.loc[1, "season_id"] == "2024-25" and out.loc[3, "season_id"] == "2025-26"
    assert out.loc[1, "team_tricode"] == "BOS" and out.loc[1, "minutes"] == 30.5
    assert out.loc[1, "started"] and out.loc[1, "game_type"] == "regular"
    assert out.loc[2, "status"] == "dnp_coach" and pd.isna(out.loc[2, "pts"])
    assert out.loc[3, "game_type"] == "playoff"


def test_season_from_game_id_spans_both_centuries():
    from valyou.ingest.normalize import season_from_game_id

    assert season_from_game_id(24600001) == "1946-47"
    assert season_from_game_id("0029900001") == "1999-00"
    assert season_from_game_id(20000001) == "2000-01"
    assert season_from_game_id(42500405) == "2025-26"


def test_eoin_team_totals_use_game_minutes_and_pair_opponents():
    from valyou.ingest import normalize as N

    base = {
        "gameId": 22400001,
        "gameDateTimeEst": "2024-10-22 19:30:00",
        "numMinutes": 240.0,
        "fieldGoalsAttempted": 90,
        "freeThrowsAttempted": 20,
        "reboundsOffensive": 10,
        "reboundsDefensive": 30,
        "turnovers": 12,
        "plusMinusPoints": 5,
    }
    raw = pd.DataFrame(
        [
            dict(base, teamId=1610612738, home=1, win=1, teamScore=110),
            dict(base, teamId=1610612752, home=0, win=0, teamScore=105, plusMinusPoints=-5),
        ]
    )
    out = N.normalize_eoin_team_totals(raw, "TeamStatistics.csv").frame.set_index("team_id")
    assert out.loc[1610612738, "minutes"] == 48.0
    assert out.loc[1610612738, "opponent_team_id"] == 1610612752
    assert out.loc[1610612738, "opp_pts"] == 105 and bool(out.loc[1610612738, "is_home"])
    assert out.loc[1610612738, "possessions_est"] == pytest.approx(90 + 0.44 * 20 - 10 + 12)


def test_kaggle_salaries_cover_2020_21_onward_with_matchable_team_labels():
    from valyou.ingest import normalize as N

    hist = pd.DataFrame(
        {
            "player_name": ["Old Timer", "Tyson Test", "Tyson Test"],
            "salary": [5_000_000, 11_700_000, 12_000_000],
            "season": [2019, 2021, 2025],
            "team_abbr": ["LAL", "CHO", "BRK"],
            "position": ["C", "C", None],
        }
    )
    contracts = pd.DataFrame(
        {
            "player_name": ["Ty Jerome", "Ty Jerome", "Two Way", "Waived Guy", "Nikola JokiÄ"],
            "team_abbr": ["MEM", "MEM", "LAC", "PHO", "DEN"],
            "salary_2025_26": [8_781_000, 8_781_000, 131_970, None, 55_224_526],
        }
    )
    out = N.normalize_kaggle_salaries(hist, contracts, "public.player_salaries_historical.csv").frame
    got = {(r.player_name, r.season_id): (r.amount, r.team_label) for r in out.itertuples()}
    assert got == {
        ("Tyson Test", "2020-21"): (11_700_000, "Hornets"),
        ("Tyson Test", "2024-25"): (12_000_000, "Nets"),
        ("Ty Jerome", "2025-26"): (8_781_000, "Grizzlies"),
        ("Two Way", "2025-26"): (131_970, "Clippers"),
        ("Nikola Jokić", "2025-26"): (55_224_526, "Nuggets"),
    }
    assert N.repair_mojibake("Danté Exum") == "Danté Exum"  # correct names are left alone


def test_contract_columns_up_to_the_latest_played_season_become_salaries():
    from valyou.ingest import normalize as N

    hist = pd.DataFrame(
        {
            "player_name": ["Vet Guard"],
            "salary": [20_000_000],
            "season": [2026],
            "team_abbr": ["BOS"],
            "position": ["G"],
        }
    )
    contracts = pd.DataFrame(
        {
            "player_name": ["Vet Guard", "Young Wing"],
            "team_abbr": ["BOS", "OKC"],
            "salary_2025_26": [19_000_000, 4_000_000],
            "salary_2026_27": [21_000_000, 4_300_000],
            "salary_2027_28": [22_000_000, None],
        }
    )
    out = N.normalize_kaggle_salaries(hist, contracts, "h.csv", last_season="2026-27").frame
    got = {(r.player_name, r.season_id): r.amount for r in out.itertuples()}
    assert got == {
        ("Vet Guard", "2025-26"): 20_000_000,  # the history table wins over the contract column
        ("Young Wing", "2025-26"): 4_000_000,
        ("Vet Guard", "2026-27"): 21_000_000,
        ("Young Wing", "2026-27"): 4_300_000,
    }  # 2027-28 is a future commitment, loaded separately
