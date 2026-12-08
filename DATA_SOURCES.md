# Data sources

ValYou runs on a **dated historical snapshot** of public data. Nothing is live. Raw files are
downloaded at ingestion time into `data/raw/<source>/` and are **not committed** (see `.gitignore`).
Every file's URL, retrieval time, byte size, SHA-256 and row count is stored in the
`source_snapshots` table, and `data_version` (shown in the app footer and on Models & Data) is a
hash over those file hashes. Only the allowlisted host `raw.githubusercontent.com` can be fetched;
there is no route that accepts an arbitrary URL.

The live site rebuilds its data in each deploy; the footer shows when it was last refreshed and the
current `data_version`. The coverage and quality counts below are from the 2026-09-29 snapshot
(`data_version = 9bb06c9de494`) built from the three bundled sources.

| Source key | What | Coverage used | Rights / terms |
|---|---|---|---|
| `nocturnebear_box_scores` | Player and team box scores, regular season and playoffs ([NocturneBear/NBA-Data-2010-2024](https://github.com/NocturneBear/NBA-Data-2010-2024)) | 2010-11 through 2023-24; games 2010-10-26 to 2024-06-17 (16,658 regular-season and 1,170 playoff games; 455,359 player-game rows after ingestion) | Repository is MIT-licensed by its author. The statistics originate from NBA stats endpoints, whose terms may restrict redistribution, so files are fetched at ingestion and never committed. |
| `fivethirtyeight_raptor` | FiveThirtyEight RAPTOR player ratings, modern and historical files ([fivethirtyeight/data](https://github.com/fivethirtyeight/data/tree/master/nba-raptor)) | Modern: 2013-14 to 2021-22 (4,672 linked player-seasons). Historical: 2010-11 to 2012-13 (1,393). | CC BY 4.0, attribution to FiveThirtyEight required (shown on Models & Data). |
| `erikgregorywebb_salaries` | Community-compiled annual salaries ([erikgregorywebb/datasets](https://github.com/erikgregorywebb/datasets)) | 2010-11 to 2019-20 (5,051 linked player-seasons) | No explicit license. Salary figures are facts compiled from public reporting. Not redistributed. |
| `eoinamoore_box_scores` (optional) | Player and team box scores, 1947 to today ([Kaggle: eoinamoore/historical-nba-data-and-player-box-scores](https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores)) | 2024-25 to the current season (regular season and playoffs), updated daily by its author; earlier seasons stay with NocturneBear | CC0 (public domain) as declared on Kaggle; statistics originate from NBA stats endpoints. Needs `VALYOU_KAGGLE_API_TOKEN`. Not committed. |
| `deocheng_salaries` (optional) | Salary history and current contracts ([Kaggle: deocheng/nba-data-1946-2026](https://www.kaggle.com/datasets/deocheng/nba-data-1946-2026), snapshot 2026-08-18) | 2020-21 to 2024-25 from `player_salaries_historical`; 2025-26 and the current season from the `player_contracts.salary_YYYY_YY` columns (contracted amounts; players who signed after the dataset snapshot are missing), later columns as future commitments | Apache 2.0 as declared on Kaggle; figures compiled from public reporting (contracts cite Basketball-Reference). Needs `VALYOU_KAGGLE_API_TOKEN`. Not redistributed. |
| `deocheng_accolades` (optional) | All-Star selections, All-NBA/All-Defensive/All-Rookie teams and award voting (same Kaggle dataset) | NBA honors 1950-51 to 2025-26 (career totals use every season) | Apache 2.0 as declared on Kaggle; public league records compiled from Basketball-Reference. Salary-model inputs only. Needs `VALYOU_KAGGLE_API_TOKEN`. |
| `wikipedia_offseason` (display only) | "List of <season> NBA season transactions" and the 30 "<season> <team> season" pages on English Wikipedia, via the MediaWiki API | The upcoming season (2026-27): trades, signings, two-way deals, waivers, departures abroad, draft-pick signings, rosters and birth dates | CC BY-SA 4.0, Wikipedia contributors; credited on the Off-season page. Never a model input. |
| `wikimedia_photos` (display only) | Player photos on Wikimedia Commons, matched through Wikidata's NBA.com player id (P3647) and image (P18) | About 2,600 of the players since 2010 | Each photo's own free license (CC BY, CC BY-SA or public domain); author and license shown with the photo. NBA.com headshots are copyrighted and not used. |
| `user_import:<id>` | Salary CSVs uploaded by an admin through Models & Data | Whatever the admin uploads | The uploader is responsible for rights. Imported rows take precedence over the bundled source for the same player-season. |

## NFL sources

Fetched by `valyou nfl-build` from nflverse's GitHub release assets (the fetcher allows only
`github.com/nflverse/nflverse-data/releases/download/` and its asset host). Seasons 2013 to the
current one; a season whose files are not published yet falls back to the previous season.

| Source key | What | Coverage used | Rights / terms |
|---|---|---|---|
| `nflverse_players` | Player directory: gsis and PFR ids, position, birth date, draft ([nflverse players](https://github.com/nflverse/nflverse-data/releases/tag/players)) | Every player with a stat, a snap or a cap number since 2013 | CC BY 4.0, nflverse. |
| `nflverse_player_stats` | Regular-season and weekly player stats with passing, rushing and receiving EPA (nflfastR) | 2013 to the current week | CC BY 4.0, nflverse. |
| `nflverse_snap_counts` | Offensive, defensive and special-teams snaps by game (Pro Football Reference via nflverse), linked through the PFR id | 2013 to the current week | CC BY 4.0, nflverse. |
| `otc_contracts` | OverTheCap contract history with a cap number per season (via nflverse) | Cap numbers 2013 to the current season | OverTheCap data redistributed by nflverse with no licence stated: downloaded at build time, never committed or redistributed. |

Salary caps per team are the league-announced figures (2013: $123.0M to 2026: $301.2M), kept in
`backend/src/valyou/nfl/reference.py`; OverTheCap's adjusted caps run 1-4% higher because of
carry-over. The stats file lists a lineman only in games where he records a stat, so games played
is the larger of the stats count and the games with at least one snap.

## MLB sources

Fetched by `valyou mlb-build` (the fetcher allows `www.retrosheet.org` for this). Seasons 2011 to the
latest one Retrosheet has published (2010 is read too, for the market model's lagged features). A
season whose files are not published yet falls back to the previous season.

| Source key | What | Coverage used | Rights / terms |
|---|---|---|---|
| `retrosheet_csvs` | Retrosheet's per-season CSV files: every play with base-out state before and after, box-score batting and pitching, and games by position ([downloads](https://www.retrosheet.org/downloads/othercsvs.html)) | Regular seasons 2010 to 2025 | Free to use with the notice below, which the MLB Models page also shows. |
| `chadwick_register` | Chadwick Bureau register: Retrosheet, MLBAM and Baseball-Reference ids, names and birth dates ([register](https://github.com/chadwickbureau/register)) | Every player in the Retrosheet files | ODC-By 1.0, Chadwick Baseball Bureau. |
| `mlb_salaries` | MLB player salaries by season and team, compiled from Spotrac ([Kaggle](https://www.kaggle.com/datasets/christophertreasure/mlb-player-salaries-2011-2024)) | 2011 to 2024 | No licence stated: downloaded at build time with a Kaggle token, never committed or redistributed. |

> The information used here was obtained free of charge from and is copyrighted by Retrosheet.
> Interested parties may contact Retrosheet at www.retrosheet.org.

The salary file names players without accents and sometimes drops an accented letter outright
("Acu?a"). Rows are matched by exact normalized name within the season, then name and team, then the
most similar name on that team (at least 0.85, and only when one name clearly wins). 95.8% of
13,895 rows match. The largest unmatched salaries belong to players who missed the whole season
(Justin Verlander in 2021, Stephen Strasburg in 2023 and 2024), who have no plate appearances or
batters faced to attach them to. The MLB Stats API is not used: its terms allow only individual,
non-commercial, non-bulk use.

## Units and conventions

- Box-score minutes are `MM:SS` strings, parsed to decimal minutes. Team totals report game
  minutes (48, or more with overtime), not player-minutes.
- Possessions are **estimated** from box scores: `FGA + 0.44·FTA − OREB + TOV`, averaged over both
  teams in a game. They are not tracked possessions.
- RAPTOR `season` is the season end year (2022 = 2021-22). RAPTOR is points per 100 possessions
  relative to league average and is itself a model estimate, not ground truth.
- Salary `season` is the season end year (2020 = 2019-20), verified against known contracts. One
  figure per player-season; the source does not distinguish cash salary from cap hit.
- Salary caps by season (`backend/src/valyou/reference/cap.py`) are from published NBA cap figures.

## Identity

Box scores carry stable NBA person ids, which define players. RAPTOR (Basketball-Reference ids) and
salaries (names only) are linked by name and season, then disambiguated by minutes (ratings) or
team (salaries). Suffixes (Jr., II) are kept by default because they distinguish real people and
are only dropped as a fallback when the result is still unique. A small table of known renames
(`KNOWN_ALIASES`, for example Enes Kanter → Enes Freedom) handles players whose box-score name
changed. Anything ambiguous is quarantined in `validation_issues` with a reason, never guessed.

## Quality issues found in the current snapshot

| Reason | Rows | Handling |
|---|---:|---|
| `salary_unmatched` | 508 | Mostly two-way, 10-day and G-League names with no box-score row that season. Quarantined. |
| `salary_repeated_prior_season` (flag) | 447 | Amount equals the prior season's and exceeds $1.5M. Concentrated in 2011-13 and 2017-18, consistent with source copy errors. Kept visible with a warning marker, excluded from market-model training. |
| `duplicate_player_game` | 304 | Exact duplicate rows in the source. First kept. |
| `duplicate_team_game` | 22 | Same. |
| `identity_unmatched` (RAPTOR) | 10 | Quarantined. |
| `salary_conflicting_duplicate` | 6 | Two different amounts for one player-season. Both quarantined. |

The Models & Data page lists these counts and lets you drill into each reason.

## What is not available

- **Contracts**: no contract-level data (length, guarantees, options, signing type). A `contracts`
  table and adapter path exist but are empty. Surplus is therefore value minus *this season's
  reported salary*, never a contract valuation.
- **Salaries after 2019-20** (resolved when the optional Kaggle sources are enabled, see below):
  without a Kaggle token, surplus shows "n/a" with the reason for 2020-21 onward. The league
  budget for those seasons is extrapolated (see `docs/methodology.md`). A search on 2026-09-29 found
  only unlicensed scrapes (for example aclao89/NBA_Salaries_Performance, from HoopsHype), so none was
  added. Import a CSV through Models & Data instead. A second search the same day found one
  MIT-licensed candidate, [AggieSportsAnalytics/NBASalaryAnalysis](https://github.com/AggieSportsAnalytics/NBASalaryAnalysis):
  30 per-team `Data/*Salary.csv` files in Basketball-Reference's contracts layout, captured February
  2024, with 485 non-empty 2023-24 salaries plus future-year amounts and a guaranteed total. It covers
  2023-24 only (2020-21 to 2022-23 stay empty) and, like the box-score repository, is an MIT-licensed
  repository of figures that originate elsewhere. Superseded by the Kaggle salary source below.
- **Optional Kaggle sources (added 2026-09-30).** With `VALYOU_KAGGLE_API_TOKEN` set, ingestion adds
  box scores from 2024-25 through the season in progress and salaries from 2020-21 through the
  season in progress (2026-27 since 2026-12-07; its salaries are contracted amounts). Cross-checks on overlapping
  data before adoption: all 2,460 team-games of 2023-24 match NocturneBear (points, free throws,
  turnovers and minutes identical; field-goal attempts and offensive rebounds differ by one in a
  handful of games), and all 2,744 overlapping 2015-16 to 2019-20 salaries equal the
  erikgregorywebb figures exactly. The newer box-score source never overwrites a season the
  original files cover. The 2025-26 salaries come from end-of-season contract rosters, so
  players waived during the season are missing. While a season is in progress, dollar values
  scale to the scheduled games (82), not the games played so far.
  The Kaggle box scores yield 1,225 of 1,230 regular-season games for 2024-25 (the five missing are
  most likely NBA Cup knockout games the source files under a separate game type) and all 1,230 for
  2025-26.
- **Play-by-play, lineups, tracking, injuries detail**: not used. Official NBA and
  Basketball-Reference endpoints could not be reached for automated download, and no permitted bulk
  lineup source was found. Availability uses only the box-score status category (coach's decision,
  injury/illness, rest, personal, suspension). Body-part or diagnosis text is never stored.
- **Age**: no reliable birth dates in these sources; experience-in-dataset is used instead and is
  left-censored at 2010-11.

## Synthetic demo data

`valyou demo-seed` (with `VALYOU_DATA_MODE=demo`) writes a deterministic fictional league (8 teams,
266 players, 14 seasons of 40 games) in the same file layouts, so the whole pipeline runs offline
for tests and CI. Every player and team name is invented, `players.is_synthetic` is true, and the
UI shows a persistent "Demo mode" banner. Demo mode refuses to run against a non-demo database and
never touches the network.
