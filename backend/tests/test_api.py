"""API behaviour against the synthetic demo league: user flows, contracts and boundaries."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from conftest import ADMIN_TOKEN

API = "/api/v1"
TS_API = Path(__file__).resolve().parents[2] / "apps" / "web" / "src" / "lib" / "api.ts"


def _ts_interface(name: str) -> tuple[set[str], dict[str, set[str]]]:
    """Required top-level keys of a TypeScript interface, plus required keys of one-line nested objects."""
    src = TS_API.read_text()
    body = re.search(rf"export interface {name} {{\n(.*?)\n}}", src, re.S).group(1)
    top, nested = set(), {}
    for line in body.splitlines():
        mt = re.match(r"^  (\w+)(\?)?: (.*)$", line)
        if not mt:
            continue
        if not mt.group(2):
            top.add(mt.group(1))
        inner = re.match(r"^(?:null \| )?\{ (.*) \}$", mt.group(3))
        if inner and "{" not in inner.group(1):
            nested[mt.group(1)] = {k for k, opt in re.findall(r"(\w+)(\??): ", inner.group(1)) if not opt}
    return top, nested


@pytest.fixture(scope="module")
def season_player(client):
    meta = client.get(f"{API}/meta").json()
    season = next(s["id"] for s in meta["seasons"] if s["has_salary"] and s["id"] == "2018-19")
    rows = client.get(f"{API}/players", params={"season": season, "sort": "value", "page_size": 5}).json()[
        "items"
    ]
    top = next(r for r in rows if r["salary"] is not None)
    return season, top


# ------------------------------------------------------------------ user flows
def test_health_meta_and_demo_labelling(client):
    assert client.get(f"{API}/health/live").status_code == 200
    ready = client.get(f"{API}/health/ready").json()
    assert ready["ready"] is True
    meta = client.get(f"{API}/meta").json()
    assert meta["product"] == "ValYou" and meta["descriptor"] == "Player valuation for the NBA, NFL and MLB"
    assert meta["data_mode"] == "demo" and "fictional" in meta["data_mode_label"].lower()


def test_search_profile_valuation_history_compare(client, season_player):
    season, top = season_player
    hits = client.get(f"{API}/players/search", params={"q": top["name"][:6]}).json()
    assert any(h["id"] == top["player_id"] for h in hits)
    assert all(h["is_synthetic"] for h in hits)
    pid = top["player_id"]
    v = client.get(
        f"{API}/players/{pid}/valuation", params={"season": season, "window": "season_to_date"}
    ).json()
    assert v["player"]["id"] == pid and v["season"] == season
    assert v["value"]["lo"] <= v["value"]["estimate"] <= v["value"]["hi"]
    assert v["contribution"]["drivers"]["reconciles"] is True
    hist = client.get(f"{API}/players/{pid}/history").json()["points"]
    assert len(hist) >= 3 and all(h["value_lo"] <= h["value"] <= h["value_hi"] for h in hist)
    other = client.get(f"{API}/players", params={"season": season, "sort": "value", "page_size": 5}).json()[
        "items"
    ][1]["player_id"]
    cmp_ = client.get(
        f"{API}/comparisons", params={"ids": f"{pid},{other}", "season": season, "window": "season_to_date"}
    ).json()
    assert cmp_["aligned_model_versions"] is True and all(p["ok"] for p in cmp_["players"])


def test_every_window_is_served(client, season_player):
    season, top = season_player
    for w in ("latest_game", "last_7_days", "last_30_days", "season_to_date", "season", "career"):
        r = client.get(f"{API}/players/{top['player_id']}/valuation", params={"season": season, "window": w})
        assert r.status_code == 200, (w, r.text)


def test_bad_inputs_are_rejected_cleanly(client):
    assert client.get(f"{API}/players/999999999/valuation").status_code == 404
    assert client.get(f"{API}/players", params={"season": "not-a-season"}).status_code == 422
    assert client.get(f"{API}/comparisons", params={"ids": "1"}).status_code == 422


def test_api_docs_are_served_under_the_proxied_prefix_without_admin_routes(client):
    schema = client.get(f"{API}/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    assert f"{API}/players" in paths
    assert not [p for p in paths if p.startswith(f"{API}/admin")]
    docs = client.get(f"{API}/docs")
    assert docs.status_code == 200
    assert docs.headers["content-type"].startswith("text/html")
    assert f"{API}/openapi.json" in docs.text


# ------------------------------------------------------------------ contract alignment
def test_valuation_matches_frontend_contract(client, season_player):
    season, top = season_player
    v = client.get(f"{API}/players/{top['player_id']}/valuation", params={"season": season}).json()
    top_keys, nested = _ts_interface("Valuation")
    assert top_keys <= set(v), top_keys - set(v)
    for key, sub in nested.items():
        if v.get(key) is not None:
            assert sub <= set(v[key]), (key, sub - set(v[key]))


def test_valuation_payload_rebuilds_its_dollar_figure(client, season_player):
    """The profile's step-by-step breakdown rebuilds worth from the payload alone; pin that identity."""
    season, top = season_player
    v = client.get(f"{API}/players/{top['player_id']}/valuation", params={"season": season}).json()
    a = v["assumptions"]
    assert a["total_positive_par"] > 0 and a["pool_size"] > 0
    par = v["value"]["points_above_replacement"]
    rebuilt = (
        a["baseline_salary"]
        + (a["budget"] - a["pool_size"] * a["baseline_salary"]) * max(par, 0) / a["total_positive_par"]
    )
    assert rebuilt == pytest.approx(v["value"]["estimate"], abs=1)
    # PAR itself follows from the impact, the expected role and the declared assumptions.
    poss = v["value"]["expected_mpg"] * a["team_games"] * v["value"]["expected_availability"] * a["pace"] / 48
    assert (v["contribution"]["estimate"] - a["replacement_level"]) * poss / 100 == pytest.approx(
        par, rel=1e-9
    )


def test_league_rows_and_meta_match_frontend_contract(client, season_player):
    season, _ = season_player
    res = client.get(f"{API}/players", params={"season": season}).json()
    for name, obj in (
        ("PlayersResponse", res),
        ("LeagueRow", res["items"][0]),
        ("Meta", client.get(f"{API}/meta").json()),
    ):
        keys, _ = _ts_interface(name)
        assert keys <= set(obj), (name, keys - set(obj))


def test_salary_shown_is_for_the_valued_season(client, db, season_player):
    from sqlalchemy import select

    from valyou.db import models as m

    season, top = season_player
    v = client.get(f"{API}/players/{top['player_id']}/valuation", params={"season": season}).json()
    rec = (
        db.execute(
            select(m.SalaryRecord).where(
                m.SalaryRecord.player_id == top["player_id"], m.SalaryRecord.season_id == season
            )
        )
        .scalars()
        .first()
    )
    assert v["salary"]["amount"] == pytest.approx(rec.amount)
    assert v["surplus"]["estimate"] == pytest.approx(v["value"]["estimate"] - rec.amount, abs=1)


# ------------------------------------------------------------------ missingness
def test_seasons_without_salary_report_why(client):
    rows = client.get(f"{API}/players", params={"season": "2022-23", "page_size": 3}).json()["items"]
    pid = rows[0]["player_id"]
    v = client.get(f"{API}/players/{pid}/valuation", params={"season": "2022-23"}).json()
    assert v["salary"]["amount"] is None and "2022-23" in v["salary"]["reason"]
    assert v["surplus"]["estimate"] is None and v["surplus"]["reason"]
    assert v["value"]["estimate"] > 0  # value does not need a salary


def test_non_playing_games_have_null_stats_not_zero(client, db):
    from sqlalchemy import select

    from valyou.db import models as m

    row = (
        db.execute(select(m.PlayerGameLog).where(m.PlayerGameLog.status != "played").limit(1))
        .scalars()
        .first()
    )
    assert row is not None
    assert row.minutes is None and row.pts is None and row.plus_minus is None


# ------------------------------------------------------------------ salary independence
def test_changing_a_salary_moves_surplus_but_not_value(client, season_player):
    season, top = season_player
    pid = top["player_id"]
    before = client.get(f"{API}/players/{pid}/valuation", params={"season": season}).json()
    team = before["salary"]["team_label"]
    new_amount = int(before["salary"]["amount"]) + 1_000_000
    csv = f"player_name,season,amount,basis,team\n{top['name']},{season},{new_amount},cap_hit,{team}\n"
    h = {"X-Admin-Token": ADMIN_TOKEN}
    prev = client.post(
        f"{API}/admin/imports/salaries/preview",
        headers=h,
        files={"file": ("s.csv", io.BytesIO(csv.encode()), "text/csv")},
    )
    assert prev.status_code == 200, prev.text
    assert prev.json()["valid"] == 1, prev.json()
    assert (
        client.post(f"{API}/admin/imports/salaries/{prev.json()['import_id']}/commit", headers=h).status_code
        == 200
    )
    after = client.get(f"{API}/players/{pid}/valuation", params={"season": season}).json()
    assert after["salary"]["amount"] == new_amount
    assert after["value"] == before["value"]
    assert after["contribution"]["estimate"] == before["contribution"]["estimate"]
    assert after["surplus"]["estimate"] != before["surplus"]["estimate"]


def test_contribution_model_never_sees_salary(demo, db):
    from valyou.features.build import MODEL_FEATURES
    from valyou.modeling.registry import load_champion

    run, art = load_champion(db, "contribution")
    banned = re.compile(r"salary|cap|amount|contract|market", re.I)
    assert not [f for f in art["features"] if banned.search(f)]
    assert not [f for f in MODEL_FEATURES if banned.search(f)]


# ------------------------------------------------------------------ admin boundaries
@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/admin/check"),
        ("post", "/admin/ingest"),
        ("post", "/admin/snapshots"),
        ("post", "/admin/models/1/promote"),
        ("post", "/admin/models/contribution/rollback"),
        ("post", "/admin/imports/salaries/0123456789abcdef/commit"),
    ],
)
def test_admin_routes_require_the_token(client, method, path):
    for headers in ({}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}):
        r = getattr(client, method)(API + path, headers=headers)
        assert r.status_code in (401, 403), (path, headers, r.status_code)


def test_admin_fails_closed_when_no_token_configured(demo, monkeypatch):
    from fastapi.testclient import TestClient

    from valyou.api.app import create_app
    from valyou.config import get_settings

    monkeypatch.setenv("VALYOU_ADMIN_TOKEN", "")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            assert c.get(f"{API}/admin/check", headers={"X-Admin-Token": ""}).status_code == 403
            assert c.get(f"{API}/admin/check", headers={"X-Admin-Token": "anything"}).status_code == 403
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_upload_path_traversal_and_bad_ids_rejected(client):
    h = {"X-Admin-Token": ADMIN_TOKEN}
    assert client.post(f"{API}/admin/imports/salaries/..%2F..%2Fetc/commit", headers=h).status_code in (
        404,
        422,
    )
    bad = client.post(
        f"{API}/admin/imports/salaries/preview",
        headers=h,
        files={"file": ("x.csv", io.BytesIO(b"nope\n1\n"), "text/csv")},
    )
    assert bad.status_code == 422


# ------------------------------------------------------------------ simulations through the job queue
def _run_worker_once():
    from valyou.jobs.handlers import HANDLERS
    from valyou.jobs.queue import JobRunner

    assert JobRunner(HANDLERS, worker_id="test").run_once()


def _sim_body(client, season_player, **kw):
    season, top = season_player
    meta = client.get(f"{API}/meta").json()
    s = next(x for x in meta["seasons"] if x["id"] == season)
    body = {
        "player_id": top["player_id"],
        "season": season,
        "as_of": s["snapshot_dates"][3],
        "projected_mpg": 30,
        "draws": 400,
        "seed": 11,
    }
    body.update(kw)
    return body


def test_simulation_runs_and_is_reproducible(client, season_player):
    results = []
    for _ in range(2):
        job = client.post(f"{API}/simulations", json=_sim_body(client, season_player)).json()
        _run_worker_once()
        res = client.get(f"{API}/simulations/{job['job_id']}").json()
        assert res["status"] == "succeeded", res
        results.append(res["result"])
    a, b = results
    assert a["player_value"] == b["player_value"]
    pv = a["player_value"]
    assert pv["p10"] <= pv["p50"] <= pv["p90"]
    assert a["rotation"]["total_after"] == pytest.approx(240.0, abs=0.01)
    assert "not a calibrated" in a["interval_note"].lower() or "scenario" in a["interval_note"].lower()


def test_simulation_input_limits(client, season_player):
    assert (
        client.post(f"{API}/simulations", json=_sim_body(client, season_player, projected_mpg=60)).status_code
        == 422
    )
    assert (
        client.post(f"{API}/simulations", json=_sim_body(client, season_player, draws=10)).status_code == 422
    )
    assert (
        client.post(f"{API}/simulations", json=_sim_body(client, season_player, draws=10**7)).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/simulations", json=_sim_body(client, season_player, displacement="random")
        ).status_code
        == 422
    )


def test_cancel_requires_the_job_token(client, season_player):
    job = client.post(f"{API}/simulations", json=_sim_body(client, season_player)).json()
    jid = job["job_id"]
    assert client.post(f"{API}/jobs/{jid}/cancel").status_code == 403
    assert client.post(f"{API}/jobs/{jid}/cancel", headers={"X-Job-Token": "guess"}).status_code == 403
    r = client.post(f"{API}/jobs/{jid}/cancel", headers={"X-Job-Token": job["job_token"]})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert (
        client.post(f"{API}/jobs/{jid}/cancel", headers={"X-Job-Token": job["job_token"]}).status_code == 409
    )


def test_admin_token_can_cancel_any_job(client, season_player):
    jid = client.post(f"{API}/simulations", json=_sim_body(client, season_player)).json()["job_id"]
    assert client.post(f"{API}/jobs/{jid}/cancel", headers={"X-Admin-Token": "wrong"}).status_code == 403
    r = client.post(f"{API}/jobs/{jid}/cancel", headers={"X-Admin-Token": ADMIN_TOKEN})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_overview_compares_with_salary_or_market_estimate(client):
    meta = client.get("/api/v1/meta").json()
    seen = set()
    for s in meta["seasons"]:
        d = client.get("/api/v1/overview", params={"season": s["id"], "min_games": 0}).json()
        basis = d["comparison_basis"]
        seen.add(basis)
        gap = "surplus" if basis == "salary" else "value_vs_market"
        fav = [r[gap] for r in d["favorable"]]
        assert fav == sorted(fav, reverse=True)
        for r in d["scatter"]:
            if basis == "salary":
                assert r["salary"] is not None
            else:
                assert r["salary"] is None and r["surplus"] is None
                assert r["value_vs_market"] == pytest.approx(r["value"] - r["market_estimate"])
    assert "salary" in seen


def test_cache_warm_up_fills_caches_and_never_raises(demo, monkeypatch):
    from valyou.api.app import warm_caches
    from valyou.valuation import service

    warm_caches()
    assert service._season_matrix.cache_info().currsize >= 1

    def boom(_):
        raise RuntimeError("no data yet")

    monkeypatch.setattr(service, "get_context", boom)
    warm_caches()  # logged, not raised


def test_players_can_sort_by_value_minus_market(client):
    r = client.get("/api/v1/players", params={"sort": "value_vs_market", "order": "desc", "page_size": 50})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["salary_available"], bool)
    gaps = [i["value_vs_market"] for i in body["items"] if i["value_vs_market"] is not None]
    assert gaps == sorted(gaps, reverse=True)
    for i in body["items"]:
        if i["value_vs_market"] is not None:
            assert i["value_vs_market"] == pytest.approx(i["value"] - i["market_estimate"])


def test_include_playoffs_is_a_no_op_without_playoff_games(client, season_player):
    season, top = season_player
    url = f"{API}/players/{top['player_id']}/valuation"
    base = client.get(url, params={"season": season}).json()
    with_po = client.get(url, params={"season": season, "include_playoffs": "true"}).json()
    assert with_po["includes_playoffs"] is True and base["includes_playoffs"] is False
    assert with_po["playoffs"]["games"] == 0  # the synthetic league has no playoffs
    assert with_po["value"] == base["value"] and with_po["as_of"] == base["as_of"]


def test_playoff_summary_counts_only_that_seasons_playoff_games():
    import pandas as pd

    from valyou.valuation.service import playoff_summary

    logs = pd.DataFrame(
        {
            "player_id": [7, 7, 7, 7, 8],
            "season_id": ["2024-25", "2024-25", "2024-25", "2023-24", "2024-25"],
            "game_type": ["regular", "playoff", "playoff", "playoff", "playoff"],
            "played": [1, 1, 1, 1, 1],
            "minutes": [30.0, 40.0, 36.0, 20.0, 10.0],
            "pts": [20, 30, 24, 5, 2],
            "plus_minus": [5, 8, -2, 1, 0],
            "game_date": pd.to_datetime(
                ["2025-03-01", "2025-04-20", "2025-04-23", "2024-04-21", "2025-04-20"]
            ),
        }
    )
    s = playoff_summary(logs, 7, "2024-25")
    assert s["games"] == 2 and s["minutes"] == 76.0 and s["pts_per_game"] == 27.0
    assert s["plus_minus_per_game"] == 3.0 and str(s["last_date"]) == "2025-04-23"
    assert playoff_summary(logs, 7, "2022-23")["games"] == 0


def test_warm_endpoint_reports_ready_after_warm_up(client):
    from valyou.api.app import warm_caches

    warm_caches()  # idempotent; sets the flag even if there is nothing to load
    assert client.get(f"{API}/health/warm").json() == {"warm": True}


def test_offseason_and_player_endpoints_degrade_without_data(client, season_player):
    _, top = season_player
    off = client.get(f"{API}/offseason").json()
    assert off["items"] == [] and off["season"] is None  # demo mode fetches no Wikipedia pages
    info = client.get(f"{API}/players/{top['player_id']}").json()
    assert info["photo"] is None and info["upcoming"] is None
    meta = client.get(f"{API}/meta").json()
    assert "sources" in meta["freshness"]
