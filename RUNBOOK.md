# Runbook

All backend commands run from `backend/` with `uv run valyou <command>`; `make` targets wrap them.

## 1. Setup

```bash
make setup                 # backend: uv sync --extra ml (torch for the MLP challenger); web: npm ci
cp .env.example .env       # optional for local SQLite runs; required for Docker
```

Optional extras: `uv sync --extra postgres` (PostgreSQL driver), `--extra ml` (PyTorch).

### Windows without `make`

The Makefile needs bash and `make`. On Windows, run the commands it wraps directly. Verified on
Windows 11 with only Python 3.14 and Node installed:

```powershell
pip install --user uv            # uv is then available as `python -m uv` (its script dir is not on PATH)
cd backend; python -m uv sync    # uv downloads Python 3.11 itself (.python-version); 3.13+ is not supported
cd ..\apps\web; npm ci
```

Demo league in PowerShell (the `make demo` equivalent). Set these in every terminal that runs the
API or worker:

```powershell
$d = "$PWD\data\demo" -replace '\\','/'     # run from the repo root; forward slashes for SQLite URLs
New-Item -ItemType Directory -Force data\demo | Out-Null
$env:VALYOU_DATA_MODE = 'demo'; $env:VALYOU_DATA_DIR = $d
$env:VALYOU_DATABASE_URL = "sqlite:///$d/valyou.db"
$env:VALYOU_ARTIFACT_DIR = "$d/artifacts"; $env:VALYOU_METADATA_DIR = "$d/metadata"
$env:VALYOU_ENABLE_TORCH = 'false'
cd backend; python -m uv run valyou init-db; python -m uv run valyou demo-seed
python -m uv run valyou serve --port 8000    # other terminals: `valyou worker`, and `npm run dev` in apps/web
```

The dev server listens on `localhost`, which can resolve to IPv6 only: open http://localhost:5173,
not http://127.0.0.1:5173. Add `-- --host` to `npm run dev` to reach it from another device on the
network. If `npm ci` fails with "operation was rejected by your operating system", a previous
`vite` process still holds files in `node_modules`; stop it and retry.

## 2. Environment variables

All are prefixed `VALYOU_` and can live in `.env` at the repo root.

| Variable | Default | Effect |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/valyou.db` | Any SQLAlchemy URL. PostgreSQL: `postgresql+psycopg://user:pass@host/db` |
| `DATA_DIR` | `data/` | Raw cache (`raw/`), parquet caches (`processed/`), CSV import previews (`uploads/`) |
| `ARTIFACT_DIR` | `models/artifacts/` | Model binaries (not committed) |
| `METADATA_DIR` | `models/metadata/` | Model cards and shrinkage fits |
| `DATA_MODE` | `historical` | `demo` switches to the offline synthetic league and shows a banner |
| `ADMIN_TOKEN` | empty | Enables admin routes and the admin panel. Empty = admin disabled (403) |
| `CORS_ORIGINS` | localhost:5173 | JSON list of allowed browser origins |
| `HTTP_CONNECT_TIMEOUT_S`, `HTTP_READ_TIMEOUT_S`, `HTTP_MAX_RETRIES` | 10, 60, 3 | Source downloads |
| `KAGGLE_API_TOKEN` | empty | Kaggle API token (Settings → API on kaggle.com). Adds 2024-25 and 2025-26 box scores and 2020-21 onward salaries at ingestion. Empty = those sources are skipped |
| `MAX_UPLOAD_BYTES` | 20 MB | Salary CSV import limit |
| `SIM_DEFAULT_DRAWS`, `SIM_MAX_DRAWS`, `SIM_MAX_RUNTIME_S` | 1000, 20000, 60 | Scenario Lab bounds |
| `JOB_POLL_INTERVAL_S` | 1.0 | Worker polling |
| `MAX_TUNING_TRIALS` | 20 | Hyperparameter grid cap per algorithm |
| `ENABLE_TORCH` | true | Train the PyTorch MLP challenger when torch is installed |
| `RANDOM_SEED` | 20240601 | Training seed |

The web dev server reads `VALYOU_API_URL` (default `http://127.0.0.1:8000`) for its `/api` proxy.
Playwright reads `VALYOU_WEB_URL` and, optionally, `PW_CHROMIUM_PATH`.

## 3. Data, training and snapshots

```bash
uv run valyou init-db                # alembic upgrade head (safe to repeat)
uv run valyou ingest                 # parse raw cache (downloads missing files); --refresh re-downloads
uv run valyou train                  # train all candidates, compare, promote the selected champions
uv run valyou train --no-promote     # train and register only
uv run valyou snapshots              # rebuild point-in-time valuation snapshots + comparables matrix
uv run valyou bootstrap              # all of the above in order
uv run valyou promote <run_id>       # make a registered run the champion (then rebuild snapshots)
uv run valyou rollback contribution  # restore the previous champion (or: market)
```

The same actions are available in Models & Data → Admin when `VALYOU_ADMIN_TOKEN` is set; they run
as background jobs, so a worker must be running.

Salary import: Models & Data → Admin → upload a CSV with `player_name, season, amount, basis, team`
(optional `nba_person_id`), review the preview, then commit. Rebuild snapshots so league tables pick
it up (single-player pages use it immediately).

## 4. Serving

```bash
uv run valyou serve --port 8000      # API; docs at http://127.0.0.1:8000/docs
uv run valyou worker                 # job worker; run one per machine (SQLite) or several (PostgreSQL)
cd apps/web && npm run dev           # web on :5173
cd apps/web && npm run build         # static build in apps/web/dist (serve behind a proxy for /api)
```

Health: `GET /api/v1/health/live` (process up) and `GET /api/v1/health/ready` (database, data,
model and snapshots present).

## 5. Tests

```bash
cd backend && uv run pytest -q                                  # seeds a temp demo league (~2 min)
VALYOU_TEST_DEMO_DIR=/tmp/vdemo uv run pytest -q                # reuse a seeded league between runs
VALYOU_TEST_DATABASE_URL=postgresql+psycopg://... uv run pytest -q   # run against an empty PostgreSQL db
cd apps/web && npx playwright test                              # needs API + worker + web running
```

CI (`.github/workflows/ci.yml`) runs lint, both test databases, the web build, and the Playwright
flows against the demo league.

## 6. Docker

```bash
cp .env.example .env          # set VALYOU_ADMIN_TOKEN and POSTGRES_PASSWORD
docker compose up -d --build
docker compose run --rm api valyou bootstrap
open http://localhost:8080
```

Services: `db` (PostgreSQL 16), `api` (runs migrations on start), `worker`, `web` (nginx serving the
build and proxying `/api`). Ports bind to 127.0.0.1 only.

## 7. Resetting safely

| Goal | Command | Loses |
|---|---|---|
| Rebuild caches only | `rm -rf data/processed` | nothing (rebuilt on demand) |
| Re-parse sources | `uv run valyou ingest` | nothing; upserts |
| Fresh local database | `rm data/valyou.db*` then `make bootstrap` | imports, model registry, job history |
| Fresh demo league | `rm -rf data/demo && make demo` | demo only |
| Docker volumes | `docker compose down -v` | everything in Docker |

Never delete `models/metadata/` casually: it holds the cards and shrinkage fits that document past runs.

## 8. Backup

SQLite: `sqlite3 data/valyou.db ".backup data/valyou-backup.db"` (or stop the API and copy the file with
its `-wal`). PostgreSQL: `pg_dump`. Also copy `models/artifacts/` (binaries referenced by SHA-256 in
the database) and `data/raw/` if you want to rebuild without re-downloading.

## 9. Recovery and troubleshooting

| Symptom | Cause and fix |
|---|---|
| `/health/ready` says `data` or `model` missing | Run `make bootstrap` (or `make demo`). |
| Ingestion fails to download | Only `raw.githubusercontent.com` is allowed. If a file was fetched before, ingestion falls back to the cache. Otherwise check network access, or use demo mode. |
| Scenario stays "queued" | No worker is running. Start `make worker`. Jobs whose worker died are requeued or failed on the next worker start (heartbeat recovery). |
| "artifact hash mismatch" | A model file changed on disk. Retrain, or roll back to the previous champion. |
| Admin panel says admin disabled | Set `VALYOU_ADMIN_TOKEN` and restart the API. |
| Values look stale after a salary import or promotion | Run `valyou snapshots`. |
| No Docker | Use the non-Docker quick start; SQLite needs no services. |
| Training says too few rows | Needs RAPTOR seasons 2013-14 to 2021-22 linked; check Models & Data coverage and `validation_issues`. |
| `database is locked` (SQLite) | Run a single worker, or switch to PostgreSQL. |

## 10. Deployment notes

The API and worker need a Python host with about 2 GB RAM (training peaks higher); the web build is
static. A static host alone cannot run ValYou.

**Public deployment (Google Cloud Run).** Live at https://valyou-1027048341798.us-central1.run.app
(region `us-central1`, service `valyou`). Redeploy the committed HEAD with:

```bash
gcloud auth login && gcloud config set project <project-id>
bash deploy/cloudrun/deploy.sh      # ~13 min: Cloud Build downloads data and trains inside the image
```

- One image (`deploy/container/`) runs nginx, the API and the worker on SQLite. Data and models are
  built into the image, so restarts are clean; nothing written at runtime (jobs) survives a restart.
- `--max-instances 1` is required: each instance has its own SQLite database and job queue.
- Scales to zero; the first visit after idle takes a few seconds. CPU is throttled between requests,
  so a Scenario Lab run takes about a minute of wall time while the page polls.
- Public settings: admin disabled (no `VALYOU_ADMIN_TOKEN`), simulations capped at 5,000 draws and
  30 s. A $1 budget alert on the billing account emails at 50 % and 100 % (alerts do not cap spend).
- A Cloud Scheduler job, `valyou-keep-warm`, requests `/api/v1/health/ready` every 5 minutes so the
  instance rarely scales to zero (free tier: 3 jobs per billing account). Remove it with
  `gcloud scheduler jobs delete valyou-keep-warm --location us-central1` if cold starts are acceptable.
- The Kaggle token lives in Secret Manager as `kaggle-api-token` and reaches the build as a Docker
  build secret (never an image layer). Rotate: `printf %s NEW | gcloud secrets versions add kaggle-api-token --data-file=-`.
- A second job, `valyou-daily-refresh`, rebuilds and redeploys at 11:00 UTC from
  `gs://<project-id>_cloudbuild/source/valyou-latest.tgz` (uploaded by each `deploy.sh` run) with fresh
  data. Run it now with `gcloud scheduler jobs run valyou-daily-refresh --location us-central1`;
  pause it with `gcloud scheduler jobs pause ...`. Builds are tagged `valyou-scheduled-refresh`.
- Wikipedia and Wikimedia fetches can be turned off with `VALYOU_FETCH_WIKI=false` (offline builds).
- Artifact Registry keeps the three newest images. The same image also runs on a Hugging Face Docker
  Space (`deploy/huggingface/deploy.py`), which needs a PRO subscription.
