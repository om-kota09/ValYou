"""Scenario simulation: propagate model uncertainty through a role/team scenario.

What it does:
- Builds the destination team's rotation from real games before the cutoff (minutes per
  team game over the last 30 days, or season to date if fewer than 5 games), normalized to
  240 regulation player-minutes (overtime excluded).
- Inserts the selected player at the projected minutes. Those minutes are taken from the
  existing rotation (proportionally, or from the lowest-rated players first), so gaining a
  player always costs someone else's playing time.
- Each draw samples calibration-season residual rows *jointly* (contribution, minutes,
  availability move together as they did for real players), for the selected player and
  for every displaced player.
- Reports the player's annual value (dollar mapping with the stored league pool held fixed)
  and the team's season point-margin change.

What it does not do: discover new basketball facts, estimate lineup synergy, or produce a
calibrated confidence interval. Percentiles are a Monte Carlo scenario range.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

from valyou.features.build import features_as_of
from valyou.modeling.registry import predict
from valyou.valuation.mapping import MappingAssumptions, points_above_replacement, value_given_pool

REGULATION_MINUTES = 240.0
PREFERENCES = {
    "contending": ("P25 of team margin change", 25),
    "balanced": ("Mean of team margin change", None),
    "development": ("P75 of team margin change", 75),
}


class SimulationCancelled(Exception):
    pass


class SimulationError(ValueError):
    pass


@dataclass
class ScenarioInput:
    player_id: int
    team_id: int | None
    projected_mpg: float
    availability: float | None  # None -> model expectation
    draws: int
    seed: int
    displacement: str = "proportional"  # proportional | lowest_rated_first
    preference: str = "balanced"
    replacement_level: float | None = None
    max_runtime_s: float = 60.0
    extra: dict = field(default_factory=dict)

    def validate(self, max_draws: int) -> None:
        if not (0 <= self.projected_mpg <= 48):
            raise SimulationError("projected minutes must be between 0 and 48")
        if self.availability is not None and not (0 <= self.availability <= 1):
            raise SimulationError("availability must be between 0 and 1")
        if not (100 <= self.draws <= max_draws):
            raise SimulationError(f"draws must be between 100 and {max_draws}")
        if self.displacement not in ("proportional", "lowest_rated_first"):
            raise SimulationError("unknown displacement rule")
        if self.preference not in PREFERENCES:
            raise SimulationError("unknown decision preference")


def team_rotation(logs: pd.DataFrame, team_id: int, as_of, season_start) -> tuple[pd.DataFrame, dict]:
    """Minutes per team game for each player on the team's box scores before the cutoff."""
    t = logs[
        (logs.team_id == team_id)
        & (logs.game_type == "regular")
        & (logs.game_date <= pd.Timestamp(as_of))
        & (logs.game_date >= pd.Timestamp(season_start))
    ]
    if t.empty:
        raise SimulationError("the destination team has no games before this cutoff in this season")
    recent = t[t.game_date > pd.Timestamp(as_of) - timedelta(days=30)]
    basis = "last 30 days"
    if recent.game_id.nunique() < 5:
        recent, basis = t, "season to date"
    n_games = recent.game_id.nunique()
    mins = recent.groupby("player_id")["minutes"].sum() / n_games
    mins = mins[mins > 0]
    total = float(mins.sum())
    rot = pd.DataFrame({"mpg": mins * (REGULATION_MINUTES / total)})
    return rot, {
        "basis": basis,
        "team_games": int(n_games),
        "raw_minutes_per_game": round(total, 2),
        "normalized_to": REGULATION_MINUTES,
    }


def displace(rot: pd.DataFrame, need: float, rule: str, ratings: pd.Series) -> pd.Series:
    """Minutes removed from each existing player to make room for `need` minutes."""
    avail = rot["mpg"].clip(lower=0)
    need = min(need, float(avail.sum()))
    if rule == "proportional":
        return avail * (need / avail.sum()) if avail.sum() > 0 else avail * 0
    out = pd.Series(0.0, index=rot.index)
    for pid in ratings.reindex(rot.index).sort_values().index:
        take = min(avail[pid], need)
        out[pid] = take
        need -= take
        if need <= 1e-9:
            break
    return out


def run_simulation(
    ctx,
    pool,
    inp: ScenarioInput,
    *,
    as_of,
    season_id,
    should_cancel=lambda: False,
    progress=lambda p, msg: None,
) -> dict:
    t0 = time.time()
    logs = ctx.logs
    s_start = ctx.bounds.loc[season_id, "start"].date()
    feats_p = features_as_of(
        logs, as_of=as_of, window_start=s_start, params=ctx.params, player_ids=[inp.player_id]
    )
    if inp.player_id not in feats_p.index:
        raise SimulationError("no evidence for this player before the cutoff")
    frow = feats_p.loc[[inp.player_id]]
    current_team = None if pd.isna(frow.team_id.iloc[0]) else int(frow.team_id.iloc[0])
    team_id = inp.team_id or current_team
    if team_id is None:
        raise SimulationError("no destination team")
    rot, rot_info = team_rotation(logs, team_id, as_of, s_start)
    same_team = inp.player_id in rot.index
    others = rot.drop(index=inp.player_id, errors="ignore")
    # Ratings for teammates from the same model and cutoff
    feats_o = features_as_of(
        logs, as_of=as_of, window_start=s_start, params=ctx.params, player_ids=list(others.index)
    )
    feats_o = feats_o.reindex(others.index)
    c_o, _, _ = predict(ctx.cart, feats_o.fillna(feats_o.median(numeric_only=True)))
    ratings = pd.Series(c_o, index=others.index)
    # Minutes the player needs from others: in a role change on the same team, only the delta.
    base_player_mpg = float(rot.loc[inp.player_id, "mpg"]) if same_team else 0.0
    need = max(0.0, inp.projected_mpg - base_player_mpg)
    give_back = max(0.0, base_player_mpg - inp.projected_mpg)
    taken = displace(others, need, inp.displacement, ratings)
    if give_back > 0:
        # Minutes the player gives up go to the rest of the rotation proportionally.
        taken = -others["mpg"] * (give_back / others["mpg"].sum())
    new_minutes = others["mpg"] - taken
    team_total_after = float(new_minutes.sum() + inp.projected_mpg)
    if abs(team_total_after - REGULATION_MINUTES) > 0.5:
        raise SimulationError(
            f"minute allocation does not reconcile to 240 ({team_total_after:.1f}); the rotation cannot absorb {need:.1f} minutes"
        )
    planned_delta = inp.projected_mpg - base_player_mpg
    # Share of each teammate in absorbing a one-minute change of the player's minutes.
    if planned_delta > 0:
        shares = taken / planned_delta
    elif planned_delta < 0:
        shares = taken / planned_delta  # taken is negative here, so shares are positive
    else:
        shares = others["mpg"] / others["mpg"].sum()

    c_p, _, _ = predict(ctx.cart, frow)
    c_point = float(c_p[0])
    avail_model = float(frow.availability.iloc[0])
    avail_base = inp.availability if inp.availability is not None else avail_model
    a = MappingAssumptions(
        replacement_level=inp.replacement_level
        if inp.replacement_level is not None
        else pool.replacement_level,
        budget=pool.budget,
        budget_basis=pool.budget_basis,
        baseline_salary=pool.baseline_salary,
        pace=pool.pace,
        team_games=pool.team_games,
    )
    res = ctx.cart.get("calibration_residuals")
    if not res or "resid_mpg" not in res:
        raise SimulationError(
            "the promoted model has no stored calibration residuals; retrain to enable simulations"
        )
    R = pd.DataFrame(res)
    rng = np.random.default_rng(inp.seed)
    n = inp.draws
    chunk = 500
    player_values, team_margin, player_c, player_av = [], [], [], []
    sh_idx = shares[shares.abs() > 1e-12].index
    sh = shares[sh_idx].values
    sh_c = ratings[sh_idx].values
    running = []
    for start in range(0, n, chunk):
        if should_cancel():
            raise SimulationCancelled()
        if time.time() - t0 > inp.max_runtime_s:
            raise SimulationError(f"exceeded maximum runtime of {inp.max_runtime_s:.0f}s after {start} draws")
        k = min(chunk, n - start)
        rows = R.iloc[rng.integers(0, len(R), size=k)]
        c = c_point + rows["resid"].values
        av = np.clip(avail_base + rows["resid_avail"].values, 0.0, 1.0)
        # Role uncertainty: half the calibration minutes residual (the user fixes the plan).
        mpg = np.clip(inp.projected_mpg + rows["resid_mpg"].values * 0.5, 0.0, 48.0)
        mpg = np.minimum(mpg, base_player_mpg + float(others["mpg"].sum()))
        par = points_above_replacement(c, mpg, av, a)
        val = value_given_pool(par, a, pool.pool_size, pool.total_positive_par)
        delta = mpg - base_player_mpg  # player's change in minutes per game
        if len(sh_idx):
            cj = sh_c + R["resid"].values[rng.integers(0, len(R), size=(k, len(sh_idx)))]
            others_pts = (cj * sh).sum(axis=1) * delta  # minutes-weighted rating of absorbed minutes
        else:
            others_pts = np.zeros(k)
        # Margin per game: rating (pts/100 poss) x on-court possessions (minutes * pace / 48) / 100
        per_game = (delta * c - others_pts) * (a.pace / 48.0) / 100.0
        season_margin = per_game * a.team_games * av
        player_values.append(val)
        team_margin.append(season_margin)
        player_c.append(c)
        player_av.append(av)
        running.append(float(np.mean(np.concatenate(player_values))))
        progress(min(0.99, (start + k) / n), f"{start + k} of {n} draws")
    vals = np.concatenate(player_values)
    tm = np.concatenate(team_margin)
    if not (np.all(np.isfinite(vals)) and np.all(np.isfinite(tm))):
        raise SimulationError("non-finite simulation output")

    def summ(x):
        return {
            "mean": float(np.mean(x)),
            "p10": float(np.percentile(x, 10)),
            "p25": float(np.percentile(x, 25)),
            "p50": float(np.percentile(x, 50)),
            "p75": float(np.percentile(x, 75)),
            "p90": float(np.percentile(x, 90)),
            "std": float(np.std(x)),
            "mc_standard_error": float(np.std(x) / np.sqrt(len(x))),
        }

    hist_counts, hist_edges = np.histogram(vals, bins=30)
    tm_counts, tm_edges = np.histogram(tm, bins=30)
    label, pct = PREFERENCES[inp.preference]
    decision_score = float(np.mean(tm)) if pct is None else float(np.percentile(tm, pct))

    # Deterministic sensitivity (expected-value inputs, no sampling)
    def det(mpg_, av_):
        par = points_above_replacement(c_point, mpg_, av_, a)
        return float(value_given_pool(par, a, pool.pool_size, pool.total_positive_par)[()])

    sens = [
        {
            "control": "Projected minutes",
            "setting": f"{max(0, inp.projected_mpg - 4):.0f} mpg",
            "value": det(max(0, inp.projected_mpg - 4), avail_base),
        },
        {
            "control": "Projected minutes",
            "setting": f"{min(48, inp.projected_mpg + 4):.0f} mpg",
            "value": det(min(48, inp.projected_mpg + 4), avail_base),
        },
        {
            "control": "Availability",
            "setting": f"{max(0, avail_base - 0.1):.0%}",
            "value": det(inp.projected_mpg, max(0, avail_base - 0.1)),
        },
        {
            "control": "Availability",
            "setting": f"{min(1, avail_base + 0.1):.0%}",
            "value": det(inp.projected_mpg, min(1, avail_base + 0.1)),
        },
    ]
    base_det = det(inp.projected_mpg, avail_base)
    for s in sens:
        s["delta"] = s["value"] - base_det

    rotation_out = []
    for pid in others.index:
        rotation_out.append(
            {
                "player_id": int(pid),
                "mpg_before": float(others.loc[pid, "mpg"]),
                "mpg_after": float(new_minutes.loc[pid]),
                "contribution": float(ratings.loc[pid]),
            }
        )
    return {
        "player_value": summ(vals),
        "team_margin_points": summ(tm),
        "player_contribution": summ(np.concatenate(player_c)),
        "player_availability": summ(np.concatenate(player_av)),
        "histogram_value": {"counts": hist_counts.tolist(), "edges": hist_edges.tolist()},
        "histogram_team_margin": {"counts": tm_counts.tolist(), "edges": tm_edges.tolist()},
        "downside_base_upside": {
            "downside_p10": float(np.percentile(vals, 10)),
            "base_p50": float(np.percentile(vals, 50)),
            "upside_p90": float(np.percentile(vals, 90)),
        },
        "decision": {
            "preference": inp.preference,
            "score_basis": label,
            "team_margin_score": decision_score,
            "note": "Decision preference is an explicit user weighting of the same distribution, not a learned team-strategy model.",
        },
        "sensitivity": sens,
        "deterministic_value": base_det,
        "convergence": {"running_mean_by_chunk": running, "chunk_size": chunk},
        "rotation": {
            "team_id": team_id,
            "same_team_role_change": same_team,
            "player_mpg_before": base_player_mpg,
            "player_mpg_after": inp.projected_mpg,
            "displacement_rule": inp.displacement,
            "players": rotation_out,
            **rot_info,
            "total_after": team_total_after,
        },
        "assumptions": {
            **a.to_dict(),
            "pool_size": pool.pool_size,
            "pool_as_of": pool.as_of,
            "availability_used": avail_base,
            "availability_source": "user" if inp.availability is not None else "model expectation",
            "contribution_point": c_point,
            "residual_sampling": f"joint bootstrap of {len(R)} calibration-season rows (contribution, minutes, availability)",
            "overtime": "excluded; 240 regulation player-minutes",
            "wins_note": "No win conversion is applied. Points of margin are the model's native units.",
        },
        "interval_note": "Percentiles are a Monte Carlo scenario range under these assumptions, not a calibrated confidence interval.",
        "seed": inp.seed,
        "draws": n,
        "runtime_s": round(time.time() - t0, 3),
    }
