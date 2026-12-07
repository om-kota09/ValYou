# Data dictionary

Generated from the code (`valyou.features.build.FEATURE_DEFINITIONS` and `valyou.db.models`).
Time-window semantics and the dollar mapping are in `docs/methodology.md`.

## Model features (feature version `fv1`)

All rates are pooled over the window plus pseudo-count prior (see methodology). "measured" means
directly observed in box scores; "estimated_proxy" means it depends on the box-score possession
estimate or is an indirect proxy for the concept.

| Feature | Definition | Units | Kind |
|---|---|---|---|
| `pts_100` | Points per 100 on-court possessions | points/100 poss | estimated_proxy |
| `usage_100` | FGA + 0.44*FTA + TOV per 100 on-court possessions (scoring/creation burden proxy) | plays/100 poss | estimated_proxy |
| `ts_pct` | True shooting: PTS / (2*(FGA+0.44*FTA)), pooled | ratio | measured |
| `fg3a_rate` | Share of field-goal attempts that are threes, pooled | ratio | measured |
| `fg3_pct` | Three-point percentage, pooled; limited proxy for shooting threat, not 'gravity' | ratio | measured |
| `ft_rate` | FTA / FGA, pooled (free-throw generation) | ratio | measured |
| `ast_100` | Assists per 100 on-court possessions | ast/100 poss | estimated_proxy |
| `tov_100` | Turnovers per 100 on-court possessions | tov/100 poss | estimated_proxy |
| `oreb_100` | Offensive rebounds per 100 on-court possessions | reb/100 poss | estimated_proxy |
| `dreb_100` | Defensive rebounds per 100 on-court possessions | reb/100 poss | estimated_proxy |
| `stl_100` | Steals per 100 on-court possessions (limited defensive signal) | stl/100 poss | estimated_proxy |
| `blk_100` | Blocks per 100 on-court possessions (limited defensive signal) | blk/100 poss | estimated_proxy |
| `pf_100` | Personal fouls per 100 on-court possessions | pf/100 poss | estimated_proxy |
| `pm_100` | Raw on-court plus-minus per 100 possessions (not adjusted for teammates/opponents) | points/100 poss | estimated_proxy |
| `mpg` | Minutes per game played | minutes | measured |
| `start_share` | Share of played games started | ratio | measured |
| `availability` | (Played + coach DNP) / games on the box score (rostered), blended with a league prior | ratio | measured |
| `experience` | Prior seasons with a game in the dataset (left-censored at 2010-11) | seasons | measured |
| `experience_censored` | 1 if the player already appeared in 2010-11, the first season in the dataset | flag | measured |
| `no_prior` | 1 if the player had no games in the 365 days before the window | flag | measured |
| `shot_missing` | 1 if no shot attempts in blended evidence (shooting features unavailable) | flag | measured |

## Concepts the model cannot see

| Concept | Why |
|---|---|
| Lineup/stint adjusted plus-minus (RAPM) | No play-by-play or stint data in the bundled sources. |
| Rim protection, contests, matchup difficulty | Requires player-tracking data, not available. |
| Shot creation / off-ball spacing | Requires tracking or play-type data; only 3PA rate and 3P% proxies exist. |
| Age | Birth dates are not present in the bundled sources; experience-in-dataset is used instead. |
| Leadership, locker-room presence | Unmeasured by design. |
| Contract terms (signing date, options, guarantees) | No permitted contract-level source is bundled. |

## Tables

### `ingestion_runs`

One ingestion attempt with status, stats and the resulting data_version.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `started_at` | datetime | no |
| `finished_at` | datetime | yes |
| `status` | varchar | no |
| `data_version` | varchar | yes |
| `stats` | json | no |
| `error` | text | yes |

### `jobs`

Durable job queue rows (simulations, ingest, train, snapshots) with progress, heartbeat, hashed owner token and result.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `kind` | varchar | no |
| `status` | varchar | no |
| `params` | json | no |
| `progress` | float | no |
| `message` | text | no |
| `result` | json | yes |
| `error` | text | yes |
| `cancel_requested` | boolean | no |
| `attempts` | integer | no |
| `max_attempts` | integer | no |
| `owner` | varchar | yes |
| `worker_id` | varchar | yes |
| `created_at` | datetime | no |
| `started_at` | datetime | yes |
| `heartbeat_at` | datetime | yes |
| `finished_at` | datetime | yes |

### `model_runs`

Every trained candidate: version, algorithm, data/feature versions, artifact path and SHA-256, metrics and card.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `kind` | varchar | no |
| `algorithm` | varchar | no |
| `version` | varchar | no |
| `status` | varchar | no |
| `data_version` | varchar | no |
| `feature_version` | varchar | no |
| `created_at` | datetime | no |
| `artifact_path` | text | yes |
| `artifact_sha256` | varchar | yes |
| `metrics` | json | no |
| `card` | json | no |

### `players`

Internal player id keyed to the NBA person id. is_synthetic marks demo players.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `nba_person_id` | integer | yes |
| `name` | varchar | no |
| `name_key` | varchar | no |
| `is_synthetic` | boolean | no |
| `first_season` | varchar | yes |
| `last_season` | varchar | yes |
| `position` | varchar | yes |

### `seasons`

Season id (2018-19), end year, salary cap and cap source, regular-season date range.

| Column | Type | Null |
|---|---|---|
| `id` | varchar | no |
| `end_year` | integer | no |
| `salary_cap` | float | yes |
| `cap_source` | text | no |
| `regular_season_start` | date | yes |
| `regular_season_end` | date | yes |

### `source_snapshots`

One retrieved source file: URL, retrieval time, SHA-256, bytes, rows. Immutable.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `source_key` | varchar | no |
| `url` | text | no |
| `retrieved_at` | datetime | no |
| `sha256` | varchar | no |
| `bytes` | integer | no |
| `row_count` | integer | yes |
| `coverage_start` | date | yes |
| `coverage_end` | date | yes |
| `license_note` | text | no |

### `teams`

NBA team id with the latest tricode, city and name.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `tricode` | varchar | no |
| `city` | varchar | no |
| `name` | varchar | no |

### `contracts`

Contract-level terms. Empty: no permitted source is bundled.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `player_id` | integer | no |
| `signed_on` | date | yes |
| `contract_type` | varchar | yes |
| `first_season_id` | varchar | yes |
| `years` | integer | yes |
| `total_value` | float | yes |
| `guaranteed_value` | float | yes |
| `options` | json | no |
| `source_key` | varchar | no |

### `games`

One game: season, date, type (regular/playoff), home and away teams.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `season_id` | varchar | no |
| `game_date` | date | no |
| `game_type` | varchar | no |
| `home_team_id` | integer | yes |
| `away_team_id` | integer | yes |
| `status` | varchar | no |
| `source_snapshot_id` | integer | yes |

### `impact_ratings`

RAPTOR ratings per player-season (modern preferred, historical before 2013-14).

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `player_id` | integer | no |
| `season_id` | varchar | no |
| `source` | varchar | no |
| `minutes` | float | yes |
| `possessions` | float | yes |
| `offense` | float | yes |
| `defense` | float | yes |
| `total` | float | yes |
| `war_reg_season` | float | yes |
| `source_snapshot_id` | integer | yes |

### `model_promotions`

Append-only champion history; each row names the previous champion so rollback is exact.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `kind` | varchar | no |
| `model_run_id` | integer | no |
| `previous_model_run_id` | integer | yes |
| `promoted_at` | datetime | no |
| `reason` | text | no |

### `player_identity_links`

How a provider id (e.g. a Basketball-Reference id) was linked to a player, and by which method.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `player_id` | integer | no |
| `provider` | varchar | no |
| `provider_key` | varchar | no |
| `method` | varchar | no |

### `salary_records`

Reported salary per player-season with basis, source, link method and a quality flag.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `player_id` | integer | no |
| `season_id` | varchar | no |
| `amount` | float | no |
| `currency` | varchar | no |
| `basis` | varchar | no |
| `team_label` | varchar | yes |
| `source_key` | varchar | no |
| `source_player_name` | varchar | yes |
| `link_method` | varchar | yes |
| `quality_flag` | varchar | yes |
| `source_snapshot_id` | integer | yes |

### `team_seasons`

Team identity per season (relocations and renames).

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `team_id` | integer | no |
| `season_id` | varchar | no |
| `tricode` | varchar | no |
| `city` | varchar | no |
| `name` | varchar | no |

### `validation_issues`

Rows quarantined or flagged during ingestion, with a reason and the raw payload.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `run_id` | integer | no |
| `source_key` | varchar | no |
| `severity` | varchar | no |
| `reason` | varchar | no |
| `row_ref` | text | no |
| `payload` | json | no |

### `valuation_pools`

Reference pool per season and snapshot date: size, budget and basis, baseline, replacement level, pace, team games, total positive PAR.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `season_id` | varchar | no |
| `as_of` | date | no |
| `model_run_id` | integer | no |
| `data_version` | varchar | no |
| `pool_size` | integer | no |
| `total_positive_par` | float | no |
| `budget` | float | no |
| `budget_basis` | varchar | no |
| `baseline_salary` | float | no |
| `replacement_level` | float | no |
| `pace` | float | no |
| `team_games` | integer | no |
| `assumptions` | json | no |

### `valuation_snapshots`

Point-in-time estimate per pool player and snapshot date: contribution and interval, expected minutes and availability, value and interval, market estimate, salary.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `player_id` | integer | no |
| `season_id` | varchar | no |
| `as_of` | date | no |
| `model_run_id` | integer | no |
| `data_version` | varchar | no |
| `team_id` | integer | yes |
| `games` | integer | no |
| `minutes` | float | no |
| `contribution` | float | yes |
| `contribution_lo` | float | yes |
| `contribution_hi` | float | yes |
| `expected_minutes` | float | yes |
| `expected_availability` | float | yes |
| `value` | float | yes |
| `value_lo` | float | yes |
| `value_hi` | float | yes |
| `market_estimate` | float | yes |
| `market_lo` | float | yes |
| `market_hi` | float | yes |
| `salary` | float | yes |

### `player_game_logs`

Player box score per game. status is played / dnp_coach / out_injury_illness / out_rest / out_personal / out_suspension / out_other / dnp_unspecified. Stats are NULL (not zero) unless the player played.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `game_id` | integer | no |
| `player_id` | integer | no |
| `team_id` | integer | no |
| `game_date` | date | no |
| `season_id` | varchar | no |
| `game_type` | varchar | no |
| `status` | varchar | no |
| `started` | boolean | yes |
| `minutes` | float | yes |
| `pts` | integer | yes |
| `fgm` | integer | yes |
| `fga` | integer | yes |
| `fg3m` | integer | yes |
| `fg3a` | integer | yes |
| `ftm` | integer | yes |
| `fta` | integer | yes |
| `oreb` | integer | yes |
| `dreb` | integer | yes |
| `ast` | integer | yes |
| `stl` | integer | yes |
| `blk` | integer | yes |
| `tov` | integer | yes |
| `pf` | integer | yes |
| `plus_minus` | float | yes |
| `source_snapshot_id` | integer | yes |

### `team_game_logs`

Team box score per game with opponent and the possession estimate.

| Column | Type | Null |
|---|---|---|
| `id` | integer | no |
| `game_id` | integer | no |
| `team_id` | integer | no |
| `opponent_team_id` | integer | yes |
| `is_home` | boolean | yes |
| `won` | boolean | yes |
| `minutes` | float | yes |
| `pts` | integer | yes |
| `opp_pts` | integer | yes |
| `fga` | integer | yes |
| `fta` | integer | yes |
| `oreb` | integer | yes |
| `dreb` | integer | yes |
| `tov` | integer | yes |
| `possessions_est` | float | yes |

