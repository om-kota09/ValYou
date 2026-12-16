"""MLB valuation: run expectancy, salary matching, budget conservation, the fetch allow-list and the API."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from valyou.ingest.sources import _check_allowed
from valyou.mlb import model as mm
from valyou.mlb.ingest import match_salaries, run_expectancy
from valyou.mlb.reference import starters

API = "/api/v1/mlb"


def _play(half, outs_pre, outs_post, pre=(None, None, None), post=(None, None, None), runs=0):
    gid, inning, top_bot = half
    return {"gid": gid, "inning": inning, "top_bot": top_bot, "outs_pre": outs_pre, "outs_post": outs_post,
            "br1_pre": pre[0], "br2_pre": pre[1], "br3_pre": pre[2],
            "br1_post": post[0], "br2_post": post[1], "br3_post": post[2], "runs": runs}  # fmt: skip


def test_run_expectancy_credits_runs_and_state_change():
    # Inning A: single, home run (2 runs), three outs. Inning B: three straight outs.
    a, b = ("g1", 1, 0), ("g1", 1, 1)
    plays = pd.DataFrame(
        [
            _play(a, 0, 0, post=("x", None, None)),
            _play(a, 0, 0, pre=("x", None, None), runs=2),
            _play(a, 0, 1),
            _play(a, 1, 2),
            _play(a, 2, 3),
            _play(b, 0, 1),
            _play(b, 1, 2),
            _play(b, 2, 3),
        ]
    )
    p, table = run_expectancy(plays)
    # Empty bases, no outs: inning A had 2 runs still to come at both of its 0-out empty states
    # (before the single, and after the home run), inning B had 0: mean (2 + 0 + 0) / 3.
    assert table.loc[(0, 0)] == pytest.approx(2 / 3)
    assert table.loc[(0, 1)] == pytest.approx(2.0)  # runner on first, no outs
    # The home run: 2 runs, from (0 out, runner on first) to (0 out, empty).
    assert p.re24.iloc[1] == pytest.approx(2 + 2 / 3 - 2.0)
    # The inning-ending out moves to a run expectancy of zero.
    assert p.re24.iloc[4] == pytest.approx(0 - table.loc[(2, 0)])


def test_unfinished_half_innings_are_left_out_of_the_table():
    walkoff = pd.DataFrame(
        [_play(("g2", 9, 1), 0, 0, post=("x", None, None), runs=0), _play(("g2", 9, 1), 0, 0, runs=3)]
    )
    full = pd.DataFrame([_play(("g2", 1, 0), 0, 1), _play(("g2", 1, 0), 1, 2), _play(("g2", 1, 0), 2, 3)])
    _, table = run_expectancy(pd.concat([full, walkoff], ignore_index=True))
    assert table.loc[(0, 0)] == 0  # only the complete inning counts


def test_salary_matching_handles_accents_teams_and_lost_letters():
    ps = pd.DataFrame(
        {
            "season": [2024, 2024, 2024, 2024],
            "first": ["José", "Luis", "Luis", "Ronald"],
            "last": ["Ramírez", "García", "García", "Acuña"],
            "teams": [["CLE"], ["SDN"], ["HOU"], ["ATL"]],
        }
    )
    sal = pd.DataFrame(
        {
            "season": [2024, 2024, 2024, 2024],
            "name": ["Jose Ramirez", "Luis Garcia", "Ronald Acu?a", "Nobody Here"],
            "team": ["CLE", "HOU", "ATL", "ATL"],
            "salary": [17e6, 2e6, 17e6, 1e6],
        }
    )
    out, stats = match_salaries(ps, sal)
    assert out.tolist()[0] == 17e6  # exact once accents are dropped
    assert np.isnan(out[1]) and out[2] == 2e6  # two Luis Garcias: the team decides
    assert out[3] == 17e6  # a lost letter: closest name on the team
    assert stats == {"exact": 1, "team": 1, "similar": 1, "unmatched": 1, "rows": 4, "match_rate": 0.75}


def _hitters(n=60, seed=1):
    rng = np.random.default_rng(seed)
    pa = rng.integers(120, 700, n).astype(float)
    return pd.DataFrame(
        {
            "position": "SS",
            "role": None,
            "pa_credited": pa,
            "re24_bat": pa * rng.normal(0.0, 0.03, n),
            "bf_credited": 0.0,
            "re24_pit": 0.0,
            "salary": rng.uniform(0.74e6, 30e6, n),
        }
    )


def test_position_value_conserves_what_the_position_was_paid():
    rows = _hitters()
    shrink = mm.Shrinkage(k=250, reliability_half=0.3, n_half=150, sigma=0.43, pairs=500)
    v = mm.value_position(rows, "SS", shrink, season=2024)
    assert v.value.sum() == pytest.approx(rows.salary.sum(), rel=1e-9)
    assert v.attrs["budget_basis"] == "salaries"
    assert (v.value >= v.attrs["floor"] - 1e-6).all()
    assert v.value.idxmax() == v.rar.idxmax()


def test_seasons_without_salaries_carry_the_budget_per_player():
    rows = _hitters().assign(salary=np.nan)
    shrink = mm.Shrinkage(k=250, reliability_half=0.3, n_half=150, sigma=0.43, pairs=500)
    v = mm.value_position(rows, "SS", shrink, season=2025, budget_per_player=5e6, floor_override=0.76e6)
    assert v.value.sum() == pytest.approx(5e6 * len(rows))
    assert v.attrs["budget_basis"] == "carried" and v.attrs["floor"] == 0.76e6


def test_dh_starters_follow_the_universal_dh():
    assert starters("DH", 2021) == 15 and starters("DH", 2022) == 30 and starters("OF", 2024) == 90


def test_retrosheet_is_on_the_fetch_allow_list():
    _check_allowed("https://www.retrosheet.org/downloads/2025/2025csvs.zip")


# --- API ----------------------------------------------------------------------------------------


def test_conformal_scale_widens_a_band_that_is_too_narrow():
    class Const:
        def __init__(self, v):
            self.v = v

        def predict(self, x):
            return np.full(len(x), self.v)

    rng = np.random.default_rng(0)
    cal = pd.DataFrame(
        {
            "share": np.exp(rng.normal(np.log(0.002), 1.0, 2000)),
            "group": "SP",
            "age": 28.0,
            "years_since_debut": 4.0,
        }
    )
    # A band of +/-0.3 in log share covers about 24% of draws with a log-sd of 1.
    models = {0.1: Const(0.002 * np.exp(-0.3)), 0.5: Const(0.002), 0.9: Const(0.002 * np.exp(0.3))}
    k = mm.conformal_scale(models, cal)
    assert 0.9 < k < 1.1  # widened to about +/-1.28 sd, the 80% band
    models["scale"] = k
    lo, hi = mm._bounds(models, cal)
    inside = ((cal.share >= lo) & (cal.share <= hi)).mean()
    assert 0.79 <= inside <= 0.82


def test_display_team_uses_common_codes():
    from valyou.mlb.reference import display_team

    assert [display_team(c) for c in ("LAN", "SLN", "TBA", "BOS", None)] == ["LAD", "STL", "TB", "BOS", None]


def test_mlb_meta_reports_missing_data(client):
    from valyou.db import models as m
    from valyou.db.session import session_scope

    with session_scope() as s:
        if s.query(m.MlbBuild).count():
            pytest.skip("an MLB build already exists in this database")
    body = client.get(f"{API}/meta").json()
    assert body["available"] is False
    assert client.get(f"{API}/overview").status_code == 409


@pytest.fixture
def mlb_seeded(client):
    from valyou.api.routes import mlb as routes
    from valyou.db import models as m
    from valyou.db.session import session_scope

    routes._season_frame.cache_clear()
    with session_scope() as s:
        s.add_all(
            [
                m.MlbPlayer(retro_id="testa001", name="Test Twoway", position="DH", role="SP"),
                m.MlbPlayer(retro_id="testb001", name="Test Bench", position="C"),
            ]
        )
        s.flush()
        s.add_all(
            [
                m.MlbPlayerSeason(retro_id="testa001", season=2024, team="AAA", teams=["AAA"], position="DH", role="SP",
                                  games=150, pa=650, bf=400, runs_bat=50, runs_pit=10, salary=30e6, stats={"hr": 40}),
                m.MlbPlayerSeason(retro_id="testb001", season=2024, team="AAA", teams=["AAA"], position="C",
                                  games=20, pa=40, bf=0, salary=0.8e6, stats={}),
            ]
        )  # fmt: skip
        b = m.MlbBuild(data_version="test", latest_season=2024, last_salary_season=2024, sources=[], metrics={
            "positions": [{"position": "DH", "season": 2024, "pool": 1, "budget": 20e6, "floor": 0.7e6,
                           "mean_runs_per_pa": 0.0, "replacement_runs_per_pa": -0.02, "budget_basis": "salaries"}],
            "payroll": {"2024": 4.5e9},
        })  # fmt: skip
        s.add(b)
        s.flush()
        s.add_all(
            [
                m.MlbValuation(build_id=b.id, retro_id="testa001", season=2024, valued_as="DH", opportunities=650,
                               runs_per_pa=0.077, shrunk_runs_per_pa=0.06, rar=60, rar_lo=45, rar_hi=75,
                               value=28e6, value_lo=22e6, value_hi=34e6),
                m.MlbValuation(build_id=b.id, retro_id="testa001", season=2024, valued_as="SP", opportunities=400,
                               runs_per_pa=0.025, shrunk_runs_per_pa=0.02, rar=25, rar_lo=15, rar_hi=35,
                               value=9e6, value_lo=6e6, value_hi=12e6),
                m.MlbMarket(build_id=b.id, retro_id="testb001", season=2024, market_group="C",
                            market_estimate=0.9e6, market_lo=0.7e6, market_hi=1.4e6),
            ]
        )  # fmt: skip
        s.commit()
        build_id = b.id
    yield build_id
    routes._season_frame.cache_clear()
    with session_scope() as s:
        for t in (m.MlbValuation, m.MlbMarket, m.MlbPlayerSeason, m.MlbBuild, m.MlbPlayer):
            s.query(t).delete()
        s.commit()


def test_mlb_overview_players_and_profile(client, mlb_seeded):
    meta = client.get(f"{API}/meta").json()
    assert meta["available"] and meta["latest_season"] == 2024 and meta["last_salary_season"] == 2024
    ov = client.get(f"{API}/overview", params={"season": 2024}).json()
    assert ov["comparison_basis"] == "salary" and ov["valued"] == 1
    assert ov["favorable"][0]["gap"] == pytest.approx(7e6)  # 28 + 9 = 37 against a 30 salary
    rows = client.get(f"{API}/players", params={"season": 2024}).json()["items"]
    assert [r["name"] for r in rows] == ["Test Twoway", "Test Bench"]
    assert rows[0]["valued_as"] == "DH+SP" and rows[0]["value"] == pytest.approx(37e6)
    two = client.get(f"{API}/players/testa001").json()
    season = two["seasons"][0]
    assert [j["valued_as"] for j in season["jobs"]] == ["DH", "SP"]
    assert season["value"] == pytest.approx(37e6) and season["surplus"] == pytest.approx(7e6)
    bench = client.get(f"{API}/players/testb001").json()
    assert bench["seasons"][0]["in_pool"] is False and "too few to value" in bench["not_valued_reason"]
    assert client.get(f"{API}/players/nope").status_code == 404
    assert client.get(f"{API}/overview", params={"season": 1999}).status_code == 404
    assert client.get(f"{API}/search", params={"q": "Test"}).json()


def test_mlb_name_filter_folds_accents(client, mlb_seeded):
    rows = client.get(f"{API}/players", params={"season": 2024, "q": "tést twöway"}).json()["items"]
    assert [r["name"] for r in rows] == ["Test Twoway"]
    assert "name_key" not in rows[0]


def test_mlb_verdict_sort_uses_the_market_gap_without_salaries(client, mlb_seeded):
    from valyou.api.routes import mlb as routes
    from valyou.db import models as m
    from valyou.db.session import session_scope

    with session_scope() as s:
        s.add_all(
            [
                m.MlbPlayer(retro_id="testc001", name="Test Plus", position="1B"),
                m.MlbPlayer(retro_id="testd001", name="Test Minus", position="1B"),
            ]
        )
        s.flush()
        s.add_all(
            [
                m.MlbPlayerSeason(retro_id="testc001", season=2025, team="AAA", teams=["AAA"], position="1B",
                                  games=150, pa=600, stats={}),
                m.MlbPlayerSeason(retro_id="testd001", season=2025, team="AAA", teams=["AAA"], position="1B",
                                  games=150, pa=600, stats={}),
            ]
        )  # fmt: skip
        b = m.MlbBuild(
            data_version="test2", latest_season=2025, last_salary_season=2024, sources=[], metrics={}
        )
        s.add(b)
        s.flush()
        # Plus: worth 6M against a typical 1M (+5M). Minus: worth 20M against a typical 23M (-3M).
        s.add_all(
            [
                m.MlbValuation(build_id=b.id, retro_id="testc001", season=2025, valued_as="1B", opportunities=600,
                               rar=10, value=6e6, value_lo=4e6, value_hi=8e6),
                m.MlbValuation(build_id=b.id, retro_id="testd001", season=2025, valued_as="1B", opportunities=600,
                               rar=30, value=20e6, value_lo=16e6, value_hi=24e6),
                m.MlbMarket(build_id=b.id, retro_id="testc001", season=2025, market_group="1B",
                            market_estimate=1e6, market_lo=0.7e6, market_hi=1.5e6),
                m.MlbMarket(build_id=b.id, retro_id="testd001", season=2025, market_group="1B",
                            market_estimate=23e6, market_lo=18e6, market_hi=28e6),
            ]
        )  # fmt: skip
        s.commit()
    routes._season_frame.cache_clear()

    def order(direction):
        body = client.get(
            f"{API}/players", params={"season": 2025, "sort": "surplus", "order": direction}
        ).json()
        assert body["salary_known"] is False
        return [r["name"] for r in body["items"]]

    assert order("desc") == ["Test Plus", "Test Minus"]
    assert order("asc") == ["Test Minus", "Test Plus"]
    body = client.get(f"{API}/players", params={"season": 2024}).json()
    assert body["salary_known"] is True
