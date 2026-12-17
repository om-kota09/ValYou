# ValYou

[![CI](https://github.com/om-kota09/ValYou/actions/workflows/ci.yml/badge.svg)](https://github.com/om-kota09/ValYou/actions/workflows/ci.yml)

ValYou puts a dollar figure on what a player's play is worth over a season, and sets it next to
what the player was actually paid and what the market usually pays a player with that profile. It
covers the NBA, the NFL and MLB. It's for anyone who wants to argue about contracts with numbers:
which deals were bargains, which were overpays, and how sure the model is about each call. The NBA
side is the deepest; the NFL and MLB each have a separate, simpler model.

Live: https://valyou-1027048341798.us-central1.run.app

Every number is computed as of a cutoff date, using only games played up to then, and comes with an
80% interval and a breakdown of what drove it.

![NBA overview: who is underpaid and who is overpaid this season](docs/images/overview.png)

<table>
  <tr>
    <td><img src="docs/images/player-profile.png" alt="NBA player profile: worth this season, pay, typical pay and the verdict"></td>
    <td><img src="docs/images/mlb-player.png" alt="MLB player profile for Shohei Ohtani in 2024, with a note on his deferred salary"></td>
  </tr>
  <tr>
    <td>NBA player profile</td>
    <td>MLB player profile</td>
  </tr>
  <tr>
    <td><img src="docs/images/home.png" alt="Home page with one card per league"></td>
    <td><img src="docs/images/scenario-lab.png" alt="Scenario Lab: a player's value in a different role or team"></td>
  </tr>
  <tr>
    <td>Home</td>
    <td>Scenario Lab</td>
  </tr>
</table>

## What's in the app

- Overview: value against salary for a season, the best and worst contracts, and the biggest movers
  since the last snapshot.
- Players: the full player pool, sortable and filterable.
- Player profile: value, salary, market estimate and surplus side by side, the estimate's history
  over the season, evidence for different time windows (last game, last 7 or 30 days, season to
  date, career), the features that drove the estimate, comparable players and the game log.
- Compare: two to four players on the same season, cutoff and model versions.
- Scenario Lab: move a player to another team at a chosen minutes load and get a simulated range for
  the player's value and the team's point margin, with teammates' minutes adjusted to make room.
- Off-season: trades, signings and other moves for the upcoming season, pulled from Wikipedia.
- Models & Data: model metrics, backtests, interval coverage and data-quality issues.
- Home (`/`): one card per league with its coverage. The NBA pages above live under `/nba`.
- NFL (switch leagues in the header): every player since 2013 with his cap hit and a market
  estimate, and a value for quarterbacks, running backs, receivers and tight ends. See
  [NFL](#nfl) below.
- MLB: every player since 2011 with his salary and a market estimate, and a value for hitters
  and pitchers. See [MLB](#mlb) below.

## How it works

The app keeps four numbers apart and never mixes them: contribution, value, market estimate and
surplus. Salary is used only for the last two.

**Evidence.** Features are rebuilt for any cutoff from box scores on or before that date (a test
checks that nothing later leaks in). Rates are pooled over estimated possessions and shrunk toward
the player's previous 365 days, which are in turn shrunk toward the league average. The shrinkage
strengths (1,000 possessions for box-score rates, 2,000 for plus-minus) were fitted on early-season
data from 2011-12 to 2015-16, so one big game barely moves a player's estimate.

**Contribution.** A ridge regression on 21 box-score, role and availability features predicts a
player's next-season RAPTOR (FiveThirtyEight's points-per-100-possessions impact metric). Five
candidates were trained on chronological splits: a weighted mean, a shrunk plus-minus baseline,
ridge, LightGBM and an optional small PyTorch MLP. The simplest model within 0.5% of the best validation error
is served, and ridge won. On the held-out 2021-22 season its MAE is 1.69, against 1.76 for just
carrying a player's current RAPTOR forward. Intervals are split-conformal, calibrated on a separate
season and bucketed by minutes per game.

**Value.** Contribution above a replacement level of −2.0, multiplied by expected possessions played,
gives points above replacement (PAR). Each season's league payroll is then divided across the player
pool: every player gets a baseline amount, and the rest is split in proportion to PAR. The values
always add up to the payroll exactly, so a player's value is a share of the league's money rather
than a free-floating number.

**Market estimate and surplus.** A separate LightGBM model predicts salary as a share of the cap from
the previous season's stats and accolades (All-Star, All-NBA and award voting). Surplus is value
minus the salary actually reported for that season, and is shown only when a salary exists.

**Explanations.** Ridge predictions are broken down into exact per-feature contributions and LightGBM
ones with TreeSHAP; the profile page checks that the pieces add back up to the estimate.

**Scenario Lab.** Simulations run as background jobs on a small queue stored in the database
(no Redis or Celery). Workers claim jobs with a conditional update, send heartbeats, and stale jobs
are requeued on restart.

More detail in [docs/methodology.md](docs/methodology.md), the measured results in
[docs/evaluation-report.md](docs/evaluation-report.md), and the reasoning behind the design choices
in [DECISIONS.md](DECISIONS.md).

## Data

Box scores from NocturneBear/NBA-Data-2010-2024 (2010-11 to 2023-24), RAPTOR ratings from
FiveThirtyEight (CC BY 4.0, through 2021-22) and salaries from erikgregorywebb/datasets (through
2019-20). With a Kaggle API token the app also pulls box scores from 2024-25 through the current
season, salaries from 2020-21 on (contracted amounts for the current season), and accolades. Off-season moves come from Wikipedia and player photos from Wikimedia
Commons. Raw files are downloaded at build time and never committed; every file's hash is recorded,
and the hashes together form the `data_version` shown in the app. The NBA game-log table has
455,359 player-game rows for 2010-11 to 2023-24 and grows with each daily refresh; the row counts
and the seasons each model trains on are in [docs/evaluation-report.md](docs/evaluation-report.md#data-size). See
[DATA_SOURCES.md](DATA_SOURCES.md) for coverage, licenses and known data problems.

## NFL

The NFL side is a separate, smaller pipeline (`backend/src/valyou/nfl`, `valyou nfl-build`) that reads
nflverse's play data and OverTheCap's cap numbers for 2013 to the current week.

- Value: expected points added (EPA) per credited play, shrunk toward the position mean by an
  amount fitted from odd-week against even-week reliability, minus a replacement level set by the
  backups beyond each position's starter count. Each position's real cap spending is then split by
  those points above replacement, with an 80% range from play-to-play noise. EPA only credits the
  passer, the ball carrier and the target, so only QB, RB, WR and TE get a value.
- Market estimate: a LightGBM quantile model of cap share from the previous season's snaps and stats,
  position group, age and draft slot, for every position. Tested on 2024-2025 after training on
  2014-2023, its mean error is 0.52% of the cap against 1.18% for the position-group average, and
  78% of test cap hits fall inside its 80% range.

Play data is CC BY 4.0 from nflverse; OverTheCap's contract file has no stated licence, so it is
downloaded at build time and never committed. See DECISIONS.md D35 and DATA_SOURCES.md.

## MLB

The MLB side (`backend/src/valyou/mlb`, `valyou mlb-build`) reads Retrosheet's play-by-play for 2011
to 2025, the Chadwick register for player ids, and a Spotrac-derived salary file for 2011 to 2024.

- Value: run expectancy (RE24) per plate appearance from that season's own plays, credited to the
  batter and, negated, to the pitcher. It is shrunk toward the pool mean by an amount fitted from
  odd against even plate appearances, minus a replacement level set by the players beyond each
  position's or role's starters. Each pool's real salary spending is then split by runs above
  replacement, with an 80% range. Two-way players are valued for each job.
- Market estimate: a LightGBM quantile model of payroll share from the previous two seasons, age,
  years since debut and position group. Its 80% range is calibrated on two held-out seasons
  (conformalized quantile regression). Tested on 2023-2024 after training on 2012-2020 and
  calibrating on 2021-2022, its mean error is $2.02M against $4.40M for the group average, and 79%
  of test salaries fall inside the 80% range (62% before calibration).
- 2025 has no salaries yet, so its values use 2024's budgets and are compared with the market
  estimate.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at www.retrosheet.org. The salary file has no stated
licence, so it is downloaded at build time with a Kaggle token and never committed. See
DECISIONS.md D36 and DATA_SOURCES.md.

## Stack

- Backend: Python 3.11, FastAPI, SQLAlchemy and Alembic, scikit-learn, LightGBM, optional PyTorch.
  SQLite locally, PostgreSQL in Docker Compose.
- Frontend: React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, Recharts.
- Tests: pytest (on SQLite and PostgreSQL), Playwright with axe accessibility checks on desktop and
  mobile, GitHub Actions.
- Deployment: one container (nginx, API and worker) on Google Cloud Run, rebuilt daily with fresh
  data.

```
apps/web/           React app
backend/src/valyou/
  ingest/           downloads, normalization, player identity linking, CSV import
  features/         point-in-time windows, pooled rates, shrinkage
  modeling/         datasets, chronological training, model registry
  valuation/        dollar mapping, league budget, snapshots
  explain/          per-feature attributions
  simulation/       Scenario Lab engine
  jobs/             database-backed job queue and worker
  api/              FastAPI app; routes/ has one module per area (/api/v1)
backend/tests/      pytest suite
apps/web/e2e/       Playwright tests
deploy/             Cloud Run and container setup
```

## Running it locally

You need Python 3.11, [uv](https://docs.astral.sh/uv/) and Node 22. On Windows without `make`,
[RUNBOOK.md](RUNBOOK.md#windows-without-make) lists the plain commands.

```bash
make setup        # backend and web dependencies
make bootstrap    # download data, train models, build snapshots (about 10 minutes)
make api          # API on http://127.0.0.1:8000, docs at /api/v1/docs
make worker       # background jobs, needed for Scenario Lab
make web          # app on http://localhost:5173
```

For the NFL pages, run `cd backend && uv run valyou nfl-build` after bootstrap (a few minutes;
it downloads about 45 nflverse files). For MLB, run `uv run valyou mlb-build` with
`VALYOU_KAGGLE_API_TOKEN` set (several minutes; it downloads 16 Retrosheet season files and the salary file).

To try it offline, `make demo` builds a fictional league in about two minutes; then run
`make demo-api`, `make demo-worker` and `make web`.

With Docker: copy `.env.example` to `.env`, fill in the two secrets, then run
`docker compose up -d --build && docker compose run --rm api valyou bootstrap` and open
http://localhost:8080.

## Tests

```bash
make test    # backend tests (seed a temporary demo league)
make lint    # ruff, oxlint and TypeScript
make e2e     # Playwright; needs the API, worker and web app running
```

`backend/benchmarks/first_profile_load.py` times the first player-profile load after the API starts,
with and without the startup cache warm-up. On the 2010-11 to 2023-24 snapshot it went from 6.8 s to
1.1 s on a Windows laptop; the raw timings are in
[docs/benchmarks/first-profile-load.json](docs/benchmarks/first-profile-load.json).

Set `VALYOU_TEST_DATABASE_URL` to run the backend suite against PostgreSQL.

## Limitations

RAPTOR stops after 2021-22, so the contribution model has no newer labels to train on. There's no
play-by-play or lineup data, so impact comes from box scores only. Salaries are one figure per
season, with no contract length, guarantees or options. Values for a season assume the league's
payroll is split linearly by PAR; the app also shows a concave split as a sensitivity check.

For the NFL, EPA does not measure blocking, coverage or pass rush, so linemen, defenders and
specialists have no value, and a receiver's EPA still carries his quarterback's and scheme's
influence. Cap hits include signing-bonus proration, so they are not cash paid that year.

For MLB, RE24 gives a pitcher his fielders' work and gives no one credit for defence or baserunning
outside plate appearances, so a catcher's or shortstop's defensive worth is missing from his value.
Salaries are one figure per season with no deferrals. The market model's 80% range uses one
calibration scale for every position, so it is still too narrow for designated hitters (68% of
test salaries inside) and too wide for first basemen and starting pitchers (88%).
