"""Time the first player-profile load after the API starts, with and without cache warm-up.

The valuation endpoint needs the box-score cache, shrinkage parameters and both model artifacts.
They are loaded once per process, so the first profile request after a restart pays for that.
With VALYOU_WARM_CACHES=true the API loads them in a background thread at startup instead.

Each trial runs in a fresh Python process, because the caches live in process memory. A trial
starts the app in-process (FastAPI TestClient, no network), optionally waits for
/health/warm, then sends the same requests the profile page sends on first load, one after
another, and times them.

Run it against a database that has been bootstrapped (``valyou bootstrap`` or ``make demo``),
using the same VALYOU_* environment variables as the API:

    cd backend
    uv run python benchmarks/first_profile_load.py --trials 5 --out ../docs/benchmarks/first-profile-load.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime

API = "/api/v1"


def _client(warm: bool):
    os.environ["VALYOU_WARM_CACHES"] = "true" if warm else "false"
    from fastapi.testclient import TestClient

    from valyou.api.app import create_app

    return TestClient(create_app())


def _get(client, path: str, params: dict | None = None) -> float:
    t = time.perf_counter()
    r = client.get(API + path, params=params)
    elapsed = time.perf_counter() - t
    r.raise_for_status()
    return elapsed


def pick_target() -> dict:
    """Choose the player at the top of the latest season's table, in its own process."""
    with _client(warm=False) as c:
        meta = c.get(f"{API}/meta").json()
        season = meta["default_season"]
        end = next(s["end"] for s in meta["seasons"] if s["id"] == season)
        top = c.get(f"{API}/players", params={"season": season, "page_size": 1}).json()["items"][0]
        return {
            "player_id": top["player_id"],
            "name": top["name"],
            "season": season,
            "as_of": end,
            "data_version": meta["data_version"],
        }


def run_trial(target: dict, warm: bool) -> dict:
    start = time.perf_counter()
    with _client(warm) as c:
        startup = time.perf_counter() - start
        warmup = 0.0
        if warm:
            t = time.perf_counter()
            while c.get(f"{API}/health/warm").status_code != 200:
                time.sleep(0.05)
            warmup = time.perf_counter() - t
        pid = target["player_id"]
        timings = {
            "meta": _get(c, "/meta"),
            "player": _get(c, f"/players/{pid}"),
            "valuation": _get(
                c,
                f"/players/{pid}/valuation",
                {"season": target["season"], "window": "season_to_date", "as_of": target["as_of"]},
            ),
            "history": _get(c, f"/players/{pid}/history"),
            "game_logs": _get(c, f"/players/{pid}/game-logs", {"season": target["season"], "page_size": 15}),
        }
        # The same valuation again in the same process: what every later visitor waits for.
        repeat = _get(
            c,
            f"/players/{pid}/valuation",
            {"season": target["season"], "window": "season_to_date", "as_of": target["as_of"]},
        )
    return {
        "startup_s": startup,
        "warmup_s": warmup,
        "requests_s": timings,
        "profile_total_s": sum(timings.values()),
        "repeat_valuation_s": repeat,
    }


def _child(args: list[str]) -> dict:
    out = subprocess.run(
        [sys.executable, __file__, *args], capture_output=True, text=True, env=os.environ.copy()
    )
    if out.returncode != 0:
        sys.exit(f"benchmark step {args[1]} failed:\n{out.stderr[-3000:]}")
    return json.loads(out.stdout.strip().splitlines()[-1])


def _median(trials: list[dict], key: str) -> float:
    return round(statistics.median(t[key] for t in trials), 3)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--trials", type=int, default=5)
    p.add_argument("--out", help="write the results as JSON to this file")
    p.add_argument("--child", choices=["pick", "cold", "warm"], help=argparse.SUPPRESS)
    p.add_argument("--target", help=argparse.SUPPRESS)
    a = p.parse_args()

    if a.child == "pick":
        print(json.dumps(pick_target()))
        return
    if a.child:
        print(json.dumps(run_trial(json.loads(a.target), warm=a.child == "warm")))
        return

    target = _child(["--child", "pick"])
    results = {}
    for mode in ("cold", "warm"):
        trials = [_child(["--child", mode, "--target", json.dumps(target)]) for _ in range(a.trials)]
        results[mode] = {
            "median_valuation_s": round(statistics.median(t["requests_s"]["valuation"] for t in trials), 3),
            "median_profile_total_s": _median(trials, "profile_total_s"),
            "median_warmup_s": _median(trials, "warmup_s"),
            "median_repeat_valuation_s": _median(trials, "repeat_valuation_s"),
            "trials": trials,
        }
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "what": "First player-profile load in a fresh API process: the five requests the profile page "
        "sends, timed one after another in-process (no network). 'cold' starts with "
        "VALYOU_WARM_CACHES=false; 'warm' starts with it on and waits for /health/warm first.",
        "target": target,
        "trials_per_mode": a.trials,
        "machine": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
        },
        "results": results,
    }
    for mode in ("cold", "warm"):
        r = results[mode]
        print(
            f"{mode:5}  valuation {r['median_valuation_s']:.3f} s   whole profile {r['median_profile_total_s']:.3f} s"
            f"   repeat valuation {r['median_repeat_valuation_s']:.3f} s"
            + (f"   (startup warm-up took {r['median_warmup_s']:.3f} s)" if mode == "warm" else "")
        )
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
        print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
