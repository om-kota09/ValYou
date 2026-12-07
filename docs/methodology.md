# Methodology

ValYou keeps four outputs separate and never blends them:

| Output | Question it answers | Units | Uses salary? |
|---|---|---|---|
| **A. Contribution** | How much does this player add per 100 possessions, forward-looking? | points / 100 possessions vs league average (RAPTOR scale) | No |
| **B. Estimated annual value** | What is that contribution worth over a season, given minutes and availability? | USD for the selected season | Only to size the league budget and baseline (aggregate), never per player |
| **C. Market estimate** | What would this profile typically be paid? | share of cap, shown in USD | Yes, it is the training target |
| **D. Team context and surplus** | Value minus this season's reported salary; team rotation effects in Scenario Lab | USD, points of margin | Surplus only |

## 1. Evidence and time windows

All features are computed **as of a cutoff date** from games on or before that date. Nothing after the
cutoff is read (enforced in `features_as_of` and tested in `tests/test_leakage.py`).

Windows choose which games count as *window evidence*:

| Window | Games used |
|---|---|
| `latest_game` | the player's last game on or before the cutoff |
| `last_7_days`, `last_30_days` | league dates in the last 7 or 30 days, inclusive |
| `season_to_date` (default) | season start to cutoff |
| `season` | the whole regular season (the cutoff is moved to season end) |
| `custom` | any start/end inside the season, end capped at the cutoff |
| `career` | first dataset game to cutoff |

Window evidence is **blended** with a prior: the player's own games in the 365 days before the window,
which are themselves shrunk toward the league average of that period. Blending uses pseudo-counts:

```
rate = (window_count + prior_rate · k) / (window_possessions + k)
```

`k` is fitted by maximizing out-of-sample prediction of the rest of the season from early-season
evidence (seasons 2011-12 to 2015-16 only): **k_box = 1,000 possessions, k_pm = 2,000 possessions**
(`models/metadata/shrinkage-*.json`). Small windows therefore move the estimate only a
little, and a single hot game cannot swing it.

Rates are always **pooled** (sum of counts ÷ sum of on-court possessions), never averages of
per-game rates. On-court possessions = team possession estimate × player minutes ÷ game minutes.

Availability = (played + coach's-decision DNPs) ÷ games the player was on the box score, blended with
a league prior of 0.9 over 20 pseudo-games. "Out" categories (injury/illness, rest, personal,
suspension) reduce availability; coach's decisions do not, because the player was available.

## 2. Contribution model (A)

- **Target**: next-season FiveThirtyEight RAPTOR total, players with at least 250 target-season minutes,
  weighted by `min(minutes, 2500) / 2500`. RAPTOR is the best available public impact estimate, not
  ground truth, and exists only through 2021-22.
- **Features**: 21 box-score, role and availability features (see `docs/data-dictionary.md`). Salary is
  not a feature, and a test enforces that no salary-like feature can enter.
- **Splits by target season**: train 2013-14 to 2018-19, validation 2019-20, calibration 2020-21,
  test 2021-22. Hyperparameters are tuned by rolling-origin CV inside the training seasons only.
- **Candidates**: exposure-weighted mean, shrunk plus-minus baseline, ridge, LightGBM, PyTorch MLP.
  The simplest model within 0.5% of the best validation MAE wins. The served model is refit on
  train + validation.
- **Intervals**: split-conformal 80% predictive intervals from calibration-season residuals,
  conditioned on minutes-per-game bucket.
- **Mid-season use**: the model is trained on full-season features; at a mid-season cutoff it is fed
  the blended season-to-date features. The blending keeps early-season inputs near the prior-year
  scale, but this is an approximation and is stated in the UI.

## 3. From contribution to dollars (B)

For season *s* at cutoff *t*, the **reference pool** is every player with at least one played
regular-season game in *s* through *t*. For each pool player *i*:

```
PAR_i = (c_i − R) · mpg_i · G · avail_i · pace / 48 / 100        points above replacement over a season
V_i   = B + (Budget − N · B) · max(PAR_i, 0) / Σ_j max(PAR_j, 0)
```

| Symbol | Meaning | Current setting |
|---|---|---|
| `c_i` | contribution estimate (A) | model output |
| `R` | replacement level | **−2.0** points / 100 possessions (declared; sensitivity shown) |
| `mpg_i`, `avail_i` | expected minutes per game and availability | blended features |
| `G` | team games in the season | 82 (66 in 2011-12, 72 in 2020-21) |
| `pace` | league possessions per 48 minutes, from the season's box scores | learned |
| `N` | pool size | counted |
| `B` | baseline salary reserved per pool player | 10th percentile salary among players with 20+ games that season |
| `Budget` | league player-payroll budget | see below |

**Conservation**: `Σ V_i = Budget` exactly for every stored pool (tested). Players at or below
replacement receive exactly `B`. Value is monotone in PAR.

**Budget**: for seasons with salary data (2010-11 to 2019-20 from the bundled source, through
2025-26 when the optional Kaggle salaries are loaded) the budget is the *estimated league
payroll*: the sum of reported salaries of pool players divided by the share of league minutes those
players cover (only seasons with at least 60% coverage). For later seasons it is extrapolated as
`30 × cap × median(payroll / (30 × cap))` from the covered seasons, and the baseline as the median
baseline cap share times the cap. The basis is shown with every estimate.

**Value interval**: the contribution interval's endpoints are mapped through the same formula with the
pool total held fixed. It reflects contribution uncertainty only, not minutes or budget uncertainty.

**Custom windows and single players** are valued against the stored pool of the nearest earlier
snapshot with the pool total held fixed, so evaluating one player never changes anyone else, and
values are **not additive** across hypothetical scenarios.

### Main limitations

- The allocation is linear in PAR above replacement. Real markets pay superstars less than linear
  (max contracts) and pay for scarcity, so the top of the scale is where value and salary diverge most.
  The profile's sensitivity table shows a concave alternative, where the share goes by PAR^0.75 or
  PAR^0.5 instead of PAR. It uses the same pool and budget, still sums to the budget exactly, and is
  still monotone. For James Harden at the end of 2018-19 the value moves from $45.6M (linear) to
  $30.1M (PAR^0.75) and $19.1M (PAR^0.5); his reported salary was $30.4M. The linear value stays the
  served number (D17, D22).
- R = −2.0 is a declared assumption. Moving it to −1 or −3 visibly changes values; the profile page
  shows that sensitivity.
- Intervals are calibrated at season end. Replaying the champions at every monthly cutoff of the
  held-out seasons gives 80% coverage between 0.77 and 0.83 (evaluation report, "Coverage at
  in-season cutoffs"), so no early-season widening is applied.
- Seasons without salary data use budgets extrapolated from the cap, not observed payrolls.
- Surplus compares against one season's reported salary. It says nothing about contract length,
  guarantees, or whether the contract was sensible when signed.

## 4. Market estimate (C)

A separate model predicts salary ÷ cap for season *s* from features through season *s − 1* (what a
team could observe before paying). Target rows flagged as repeated prior-season amounts are
excluded. Inputs are the contribution model's 21 box-score features plus nine accolade features
(All-Star, All-NBA and All-Defensive selections, MVP vote share, award wins, supermax eligibility).
Splits: train 2011-12 to 2016-17, validation 2017-18, calibration 2018-19, test 2019-20.
It is trained on annual salary snapshots, not signing events, and knows nothing about rookie-scale,
minimum or max contract rules, so it describes typical pay for a profile rather than a negotiated
price.

## 5. Explanations

Driver bars are exact attributions that reconcile to the prediction: `coef × standardized value`
for the ridge model and TreeSHAP (`pred_contrib`) for LightGBM. The profile shows the baseline, the
top drivers, the remainder, and whether the sum reconciles. They describe the model's arithmetic,
not causes.

## 6. Scenario Lab (D)

A scenario puts a player on a destination team (default: current team) at a chosen minutes load and
availability, as of a cutoff.

1. The destination rotation is each player's minutes per team game over the last 30 days before the
   cutoff, normalized to 240 regulation player-minutes.
2. The player's added minutes are taken from teammates, either proportionally or lowest-rated first.
   Totals are reconciled back to 240 (tested).
3. Draws jointly resample calibration-season residuals of (contribution, minutes, availability), so
   correlated misses stay correlated, and apply them to the player's model expectation.
4. Outputs: P10 / P50 / P90 of player annual value and of the change in team season point margin
   (players' contributions × possessions, before minus after), convergence by chunk, and one-at-a-time
   sensitivity.

Percentiles are a **Monte Carlo scenario range under the stated assumptions, not a calibrated
confidence interval**. The decision preference (contending = P25, balanced = mean, development = P75
of the team-margin distribution) is an explicit user weighting of the same distribution, not a
learned strategy. No win conversion is applied.

Limits: draws 100 to 20,000, runtime 60 s, 20 queued simulations. Same inputs and seed give identical
results (tested).
