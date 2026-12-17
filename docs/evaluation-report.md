# Evaluation report

All numbers are measured on held-out **later** seasons that no model saw during fitting or tuning.
MAE is exposure-weighted. "CI" is a 90% player-blocked bootstrap interval. Coverage is the share of
test rows inside the 80% interval (target 0.80).

## Contribution (target: next-season RAPTOR total, points per 100 possessions)

Test season 2021-22 (371 players), validation 2019-20 (352).
The live champion (trained 2026-10-21) reproduces these numbers exactly; the PyTorch row is from an
earlier local run, because the deployed image does not train it.

| Model | Val MAE | Test MAE | Test MAE 90% CI | Spearman | 80% coverage | Mean width |
|---|---:|---:|---|---:|---:|---:|
| Weighted mean | 2.155 | 2.234 | 2.07 to 2.41 | n/a | 0.83 | 7.64 |
| Shrunk plus-minus | 2.016 | 2.042 | 1.89 to 2.21 | 0.32 | 0.88 | 7.67 |
| **Ridge (champion)** | **1.641** | **1.689** | **1.56 to 1.82** | **0.55** | **0.85** | **6.17** |
| LightGBM | 1.673 | 1.720 | 1.59 to 1.85 | 0.54 | 0.85 | 6.15 |
| PyTorch MLP (earlier run) | 1.665 | 1.738 | 1.61 to 1.87 | 0.53 | 0.80 | 6.01 |

**Reference, not servable**: carrying forward the player's *current* RAPTOR (rescaled on training
data) scores test MAE 1.763. The champion, which sees only box scores, beats it by about 4%, and
beats the mean baseline by 24%.

Rolling-origin backtest (each origin re-tuned on earlier seasons only), test MAE by target season:

| Origin | Mean | Plus-minus | Ridge | LightGBM | MLP |
|---|---:|---:|---:|---:|---:|
| 2016-17 | 2.22 | 2.05 | 1.59 | 1.57 | 1.61 |
| 2017-18 | 2.18 | 2.07 | 1.68 | 1.70 | 1.73 |
| 2018-19 | 2.36 | 2.12 | 1.67 | 1.71 | 1.71 |
| 2019-20 | 2.16 | 2.02 | 1.64 | 1.67 | 1.66 |
| 2020-21 | 2.29 | 2.17 | 1.77 | 1.79 | 1.76 |
| 2021-22 | 2.23 | 2.04 | 1.69 | 1.72 | 1.74 |

The three learned models are close at every origin; ridge wins or ties most often. The ordering against
the baselines is stable.

Test slices (ridge): under 15 mpg 2.19 (44), 15-25 mpg 1.79 (163), 25+ mpg 1.56 (164); no prior-season
evidence 1.82 (56) vs 1.67 with a prior season (315).

## Market (target: salary ÷ cap)

Test season 2019-20 (377 players), validation 2017-18 (363). These are the live champion's numbers
(trained 2026-10-21 with the accolade features); the PyTorch row is from the earlier run without them.

| Model | Val MAE | Test MAE | Test MAE 90% CI | Spearman | 80% coverage | Mean width |
|---|---:|---:|---|---:|---:|---:|
| Weighted mean | 0.0638 | 0.0656 | 0.061 to 0.070 | n/a | 0.78 | 0.198 |
| Shrunk plus-minus | 0.0579 | 0.0594 | 0.055 to 0.063 | 0.31 | 0.77 | 0.193 |
| Ridge | 0.0369 | 0.0368 | 0.034 to 0.039 | 0.71 | 0.84 | 0.129 |
| **LightGBM (champion)** | **0.0319** | **0.0344** | **0.031 to 0.037** | **0.73** | **0.82** | **0.107** |
| PyTorch MLP (earlier run) | 0.0343 | 0.0364 | 0.033 to 0.039 | 0.72 | 0.83 | 0.118 |

Adding accolades changed the champion only slightly on these splits: test MAE 0.0352 before,
0.0344 after, and a narrower interval (mean width 0.112 to 0.107).

At the 2019-20 cap ($109.1M), a test MAE of 0.034 of cap is about $3.8M. Errors are much larger for
25+ mpg players (0.050 of cap) than for bench players (0.013 under 15 mpg), mostly because rookie-scale stars and
max contracts follow rules the model cannot see.

**What the market model is trained on.** Each training row is one player in one salary season, with
features built from that player's games in the season before. The training salary seasons are 2011-12
to 2016-17 (2,276 player-seasons), so the training features come from the 2010-11 to 2015-16 game
logs: 193,461 player-game rows. Validation (2017-18), calibration (2018-19) and test (2019-20) use
the later seasons' games. The model never sees the full game-log table at once.

## Data size

Measured on 2026-12-16 on a full build of the live data. The `player_game_logs` table holds one row
per player per game, including did-not-play entries (status other than `played`) and playoff games.

| Rows | Player-game rows | Of which played |
|---|---:|---:|
| 2010-11 to 2023-24 (dated before 2024-07-01) | 455,359 | 376,088 |
| 2010-11 to 2015-16 (market model training features) | 193,461 | 159,914 |
| Whole table, through 2026-12-06 | 534,071 | 440,091 |

The table grows with every daily refresh, so the last row changes; the first two are fixed seasons and
stay the same unless a source corrects old box scores. To reproduce against any built database:

```sql
SELECT count(*), sum(status = 'played') FROM player_game_logs WHERE game_date < '2024-07-01';
SELECT count(*), sum(status = 'played') FROM player_game_logs WHERE game_date < '2016-07-01';
SELECT count(*), sum(status = 'played') FROM player_game_logs;
```

## Coverage at in-season cutoffs

Intervals are calibrated on end-of-season features, but the app serves estimates at every monthly
snapshot. `uv run valyou coverage-by-cutoff` replays the champions at each snapshot of the held-out
feature seasons, using only games on or before the cutoff, against the same targets as training.
Results are written to `models/metadata/coverage-by-cutoff.json`. The stored file and the tables below
were measured with the 2026-09-29 champions (`data_version 9bb06c9de494`).

Contribution (ridge), 80% interval:

| Split | Feature season | Cutoff | Players | Coverage | MAE |
|---|---|---|---:|---:|---:|
| calibration | 2019-20 | 2019-11-15 | 339 | 0.77 | 1.85 |
| calibration | 2019-20 | 2020-01-15 | 355 | 0.80 | 1.80 |
| calibration | 2019-20 | 2020-08-14 (end) | 367 | 0.81 | 1.77 |
| test | 2020-21 | 2021-01-15 | 351 | 0.81 | 1.85 |
| test | 2020-21 | 2021-03-15 | 361 | 0.82 | 1.72 |
| test | 2020-21 | 2021-05-16 (end) | 371 | 0.82 | 1.69 |

Market (LightGBM), 80% interval:

| Split | Feature season | Cutoff | Players | Coverage | MAE (share of cap) |
|---|---|---|---:|---:|---:|
| calibration | 2017-18 | 2017-11-15 | 253 | 0.83 | 0.033 |
| calibration | 2017-18 | 2018-04-11 (end) | 289 | 0.81 | 0.033 |
| test | 2018-19 | 2018-11-15 | 340 | 0.79 | 0.036 |
| test | 2018-19 | 2019-04-10 (end) | 377 | 0.82 | 0.035 |

Coverage stays between 0.77 and 0.83 at every cutoff. The lowest value (0.77 one month into
2019-20) is within about one standard error of 0.80 (±0.022 at n = 339), so the intervals are not
widened for early cutoffs. Point error is higher early in a season (contribution MAE 1.85 in
November against 1.69 to 1.77 at season end), which the shrinkage toward the prior season is meant
to limit. The full table has every monthly cutoff. The 2019-20 rows from mid-March to mid-August
repeat because no games were played during the suspension.

## Dollar mapping checks

- Budget conservation: stored pools sum to their budget to within floating-point error (tested).
- Sanity, 2018-19 season end (2019-04-10): the top estimated values are James Harden $45.6M
  (reported salary $30.4M), Giannis Antetokounmpo $36.4M ($24.2M), Stephen Curry $34.5M ($37.5M),
  Anthony Davis $32.2M ($25.4M) and Paul George $31.9M ($30.6M), against a 2018-19 budget of $3.28B
  (estimated league payroll, pool of 530, baseline $1.35M). These are model outputs, not claims
  about fair contracts.

## Reproduce

```bash
cd backend
uv run valyou train          # prints the comparison table and writes the cards
uv run pytest -q             # includes leakage, isolation and conservation tests
```
