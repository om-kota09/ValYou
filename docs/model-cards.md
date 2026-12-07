# Model cards

Machine-readable cards (every metric, tuning trial, slice and backtest) are written next to each
artifact in `models/metadata/<version>.json` and served by `GET /api/v1/models`. The numbers below
are copied from the current champions, trained 2026-09-29 on `data_version 9bb06c9de494`,
feature version `fv1`.

## Contribution champion: `contribution-ridge-9bb06c9de494-fv1-20260929070301`

| | |
|---|---|
| Task | Forecast next-season RAPTOR total (points per 100 possessions vs league average) |
| Algorithm | Ridge regression (median impute + missing indicators + standardize), alpha 0.1 |
| Why this one | Lowest validation MAE (1.641). LightGBM and the PyTorch MLP were close but not better, so the simpler model serves. |
| Training rows | 2,073 train, 352 validation, 367 calibration, 371 test |
| Served fit | Train + validation seasons (target seasons 2013-14 to 2019-20) |
| Interval | Split-conformal 80% by minutes bucket, calibrated on 2020-21 |
| Inputs | 21 box-score, role and availability features. No salary. |
| Intended use | Ranking and valuing NBA players' on-court contribution from box-score evidence, 2010-11 to 2023-24 |
| Not for | Individual contract negotiation, injury assessment, anything outside the NBA |

Known weaknesses: box-score features measure defence poorly (no lineup or tracking data); low-minute
players have wider errors (MAE 2.19 under 15 mpg vs 1.56 at 25+); the target itself is an estimate;
2019-20 and 2020-21 were disrupted seasons.

## Market champion: `market-lightgbm-9bb06c9de494-fv1-20260929070427`

| | |
|---|---|
| Task | Salary ÷ cap in season *s* from evidence through *s − 1* |
| Algorithm | LightGBM, 7 leaves, 200 trees, learning rate 0.03, min 20 samples per leaf |
| Why this one | Lowest validation MAE (0.0315 of cap); ridge was about 16% worse, outside the 0.5% simplicity margin. |
| Training rows | 2,276 train, 363 validation, 289 calibration, 377 test |
| Served fit | Train + validation seasons (2011-12 to 2017-18) |
| Interval | Split-conformal 80% by minutes bucket, calibrated on 2018-19 |
| Intended use | A reference for what a profile is typically paid, next to (never inside) the value estimate |

Known weaknesses: no contract type (rookie scale, minimum, max, extensions), so it cannot know that a
star on a rookie deal is paid little by rule; stale multi-year deals repeat across seasons; salary
data ends 2019-20, so later market estimates extrapolate cap shares.

## Shrinkage parameters: `shrinkage-9bb06c9de494`

Grid search over pseudo-possession counts, fit on seasons 2011-12 to 2015-16 by predicting each
player's rest-of-season rates from early-season windows. Result: `k_box = 1000`, `k_pm = 2000`.

## Promotion and rollback

Training registers every candidate; promotion writes an append-only row in `model_promotions`
naming the previous champion, and rollback re-promotes that previous run. Artifacts are loaded only
after their SHA-256 matches the database record, so a swapped or corrupted file is refused.
