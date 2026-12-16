"""NFL valuation: credited plays, shrinkage, budget conservation, the fetch allow-list and the API."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from valyou.ingest.sources import FetchError, _check_allowed, _check_github_asset
from valyou.nfl import model as nm
from valyou.nfl.ingest import credited_plays_and_epa, season_cap_numbers, snap_totals

API = "/api/v1/nfl"


def test_credited_plays_follow_the_position():
    df = pd.DataFrame(
        {
            "position": ["QB", "RB", "WR", "CB"],
            "attempts": [30, 0, 0, 0],
            "sacks_suffered": [2, 0, 0, 0],
            "carries": [4, 15, 1, 0],
            "targets": [0, 3, 8, 0],
            "passing_epa": [6.0, 0, 0, 0],
            "rushing_epa": [1.0, -2.0, 0.5, 0],
            "receiving_epa": [0, 1.5, 4.0, 0],
        }
    )
    plays, epa = credited_plays_and_epa(df)
    assert plays.tolist() == [36, 18, 9, 0]
    assert epa[:3].tolist() == [7.0, -0.5, 4.5]
    assert np.isnan(epa[3])  # no credited plays: no EPA, not zero EPA


def test_split_half_shrinkage_recovers_the_signal_to_noise_ratio():
    # 150 receivers, true EPA per play ~ N(0.15, 0.1), single-play sd 1.3: k should be near
    # sigma^2 / tau^2 = 169.
    rng = np.random.default_rng(3)
    rows = []
    for season in (2018, 2019):
        for i in range(150):
            true = rng.normal(0.15, 0.1)
            for week in range(1, 18):
                n = 8
                rows.append((f"p{i}", season, week, "WR", n, float(rng.normal(true, 1.3, n).sum())))
    weekly = pd.DataFrame(rows, columns=["gsis_id", "season", "week", "position", "plays", "epa"])
    fit = nm.fit_shrinkage(weekly, "WR", [2018, 2019])
    assert 80 < fit.k < 340
    assert 1.1 < fit.sigma < 1.5


def _pool(position="WR", n=40, seed=1):
    rng = np.random.default_rng(seed)
    plays = rng.integers(30, 160, n).astype(float)
    return pd.DataFrame(
        {
            "gsis_id": [f"g{i}" for i in range(n)],
            "position": position,
            "plays": plays,
            "epa": plays * rng.normal(0.15, 0.12, n),
            "cap_number": rng.uniform(0.9e6, 20e6, n),
        }
    )


def test_position_value_conserves_what_the_position_was_paid():
    rows = _pool()
    shrink = nm.Shrinkage(k=200, reliability_half=0.13, n_half=34, sigma=1.4, pairs=500)
    v = nm.value_position(rows, "WR", shrink, team_games=17, season=2025)
    assert v.value.sum() == pytest.approx(rows.cap_number.sum(), rel=1e-9)
    assert (v.value_lo <= v.value + 1e-6).all() and (v.value <= v.value_hi + 1e-6).all()
    # More points above replacement never means less money.
    order = v.sort_values("par")
    assert order.value.is_monotonic_increasing


def test_in_season_values_use_full_season_pace():
    rows = _pool()
    shrink = nm.Shrinkage(k=200, reliability_half=0.13, n_half=34, sigma=1.4, pairs=500)
    full = nm.value_position(rows, "WR", shrink, team_games=17, season=2025)
    half = nm.value_position(rows, "WR", shrink, team_games=8.5, season=2025)
    assert half.par.abs().sum() == pytest.approx(2 * full.par.abs().sum())


def test_cap_numbers_are_one_per_player_season():
    hist = [
        {"year": "2024", "cap_number": 10.0},
        {"year": "2025", "cap_number": 12.5},
        {"year": "Total", "cap_number": 22.5},
    ]
    contracts = pd.DataFrame({"gsis_id": ["00-1", "00-1", None], "season_history": [hist, hist, hist]})
    caps = season_cap_numbers(contracts)
    assert caps.to_dict("records") == [
        {"gsis_id": "00-1", "season": 2024, "cap_number": 10e6},
        {"gsis_id": "00-1", "season": 2025, "cap_number": 12.5e6},
    ]


def test_snap_totals_count_every_game_played():
    # A lineman: snaps in three games, no snaps in a fourth (inactive).
    snaps = pd.DataFrame(
        {
            "game_type": ["REG"] * 4,
            "season": [2025] * 4,
            "team": ["PHI"] * 4,
            "game_id": ["g1", "g2", "g3", "g4"],
            "pfr_player_id": ["JohnLa00"] * 4,
            "offense_snaps": [60.0, 65.0, 0.0, 0.0],
            "defense_snaps": [0.0] * 4,
            "st_snaps": [3.0, 0.0, 2.0, 0.0],
        }
    )
    players = pd.DataFrame({"gsis_id": ["00-1"], "pfr_id": ["JohnLa00"]})
    t = snap_totals(snaps, players).iloc[0]
    assert t.gsis_id == "00-1"
    assert t.snap_games == 3
    assert t.offense_snaps == 125


def test_only_nflverse_release_files_are_fetchable():
    _check_allowed("https://github.com/nflverse/nflverse-data/releases/download/players/players.parquet")
    with pytest.raises(FetchError):
        _check_allowed("https://github.com/someone/else/releases/download/x/y.parquet")
    with pytest.raises(FetchError):
        _check_allowed("http://github.com/nflverse/nflverse-data/releases/download/players/players.parquet")
    _check_github_asset("https://release-assets.githubusercontent.com/github-production-release-asset/1/2")
    with pytest.raises(FetchError):
        _check_github_asset("https://evil.example/github-production-release-asset/1/2")


# --- API ----------------------------------------------------------------------------------------


def test_nfl_meta_reports_missing_data(client):
    from valyou.db import models as m
    from valyou.db.session import session_scope

    with session_scope() as s:
        if s.query(m.NflBuild).count():
            pytest.skip("an NFL build already exists in this database")
    body = client.get(f"{API}/meta").json()
    assert body["available"] is False
    assert client.get(f"{API}/overview").status_code == 409


@pytest.fixture
def nfl_seeded(client):
    from valyou.db import models as m
    from valyou.db.session import session_scope

    with session_scope() as s:
        s.add_all(
            [
                m.NflPlayer(gsis_id="00-T1", name="Test Passer", position="QB"),
                m.NflPlayer(gsis_id="00-T2", name="Test Guard", position="G"),
            ]
        )
        s.flush()
        s.add_all(
            [
                m.NflPlayerSeason(
                    gsis_id="00-T1",
                    season=2025,
                    team="AAA",
                    position="QB",
                    games=17,
                    plays=600,
                    epa=60,
                    cap_number=30e6,
                    stats={"passing_yards": 4100},
                ),
                m.NflPlayerSeason(
                    gsis_id="00-T2",
                    season=2025,
                    team="AAA",
                    position="G",
                    games=17,
                    plays=0,
                    offense_share=0.98,
                    cap_number=12e6,
                    stats={},
                ),
            ]
        )
        b = m.NflBuild(data_version="test", latest_season=2025, latest_week=18, sources=[], metrics={"positions": [
            {"position": "QB", "season": 2025, "pool": 1, "budget": 30e6, "floor": 1e6, "mean_epa_per_play": 0.1, "replacement_epa_per_play": -0.08}
        ]})  # fmt: skip
        s.add(b)
        s.flush()
        s.add_all(
            [
                m.NflValuation(build_id=b.id, gsis_id="00-T1", season=2025, position="QB", in_pool=True, par=108, value=41e6, value_lo=33e6, value_hi=49e6, market_estimate=35e6, market_lo=25e6, market_hi=45e6),
                m.NflValuation(build_id=b.id, gsis_id="00-T2", season=2025, position="G", in_pool=False, market_estimate=9e6, market_lo=5e6, market_hi=13e6),
            ]
        )  # fmt: skip
        s.commit()
        build_id = b.id
    yield build_id
    with session_scope() as s:
        for t in (m.NflValuation, m.NflPlayerSeason, m.NflBuild, m.NflPlayer):
            s.query(t).delete()
        s.commit()


def test_nfl_overview_players_and_profile(client, nfl_seeded):
    meta = client.get(f"{API}/meta").json()
    assert meta["available"] and meta["latest_season"] == 2025
    ov = client.get(f"{API}/overview", params={"season": 2025}).json()
    assert ov["valued"] == 1 and ov["favorable"][0]["surplus"] == pytest.approx(11e6)
    rows = client.get(f"{API}/players", params={"season": 2025}).json()["items"]
    assert [r["name"] for r in rows] == ["Test Passer", "Test Guard"]  # the guard sorts by market estimate
    assert rows[1]["value"] is None and rows[1]["market_estimate"] == 9e6
    qb = client.get(f"{API}/players/00-T1").json()
    assert qb["valued_position"] and qb["seasons"][0]["surplus"] == pytest.approx(11e6)
    g = client.get(f"{API}/players/00-T2").json()
    assert not g["valued_position"] and "credits a play" in g["not_valued_reason"]
    assert client.get(f"{API}/players/nope").status_code == 404
    assert client.get(f"{API}/search", params={"q": "Test"}).json()[0]["name"] in (
        "Test Guard",
        "Test Passer",
    )


def test_nfl_name_filter_folds_accents_periods_and_hyphens(client, nfl_seeded):
    from valyou.api.routes import nfl as routes
    from valyou.db import models as m
    from valyou.db.session import session_scope

    with session_scope() as s:
        s.add(m.NflPlayer(gsis_id="00-T3", name="A.J. Tester", position="WR"))
        s.flush()
        s.add(
            m.NflPlayerSeason(
                gsis_id="00-T3", season=2025, team="AAA", position="WR", games=5, plays=40, stats={}
            )
        )
        s.commit()
    routes._season_frame.cache_clear()

    def names(q):
        body = client.get(f"{API}/players", params={"season": 2025, "q": q}).json()
        assert all("name_key" not in r for r in body["items"])
        return [r["name"] for r in body["items"]]

    assert names("tést-pässer") == ["Test Passer"]
    assert names("aj tester") == ["A.J. Tester"]
    assert names("A.J.") == ["A.J. Tester"]
    routes._season_frame.cache_clear()
