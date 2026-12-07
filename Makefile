# ValYou developer commands. Run `make help`.
SHELL := /bin/bash
BACKEND := cd backend &&
WEB := cd apps/web &&
DEMO_ENV := VALYOU_DATA_MODE=demo VALYOU_DATA_DIR=$(CURDIR)/data/demo \
	VALYOU_DATABASE_URL=sqlite:///$(CURDIR)/data/demo/valyou.db \
	VALYOU_ARTIFACT_DIR=$(CURDIR)/data/demo/artifacts VALYOU_METADATA_DIR=$(CURDIR)/data/demo/metadata

.PHONY: help setup bootstrap ingest train snapshots api worker web demo demo-api demo-worker test e2e lint fmt build

help:  ## List commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup:  ## Install backend (uv) and web (npm) dependencies
	$(BACKEND) uv sync --extra ml
	$(WEB) npm ci

bootstrap:  ## Migrate, download public data, train, promote and build snapshots (historical mode)
	$(BACKEND) uv run valyou bootstrap

ingest:  ## Re-run ingestion from the raw cache
	$(BACKEND) uv run valyou ingest

train:  ## Train, compare and promote models
	$(BACKEND) uv run valyou train

snapshots:  ## Rebuild point-in-time valuation snapshots
	$(BACKEND) uv run valyou snapshots

api:  ## Run the API on :8000
	$(BACKEND) uv run valyou serve --port 8000

worker:  ## Run the background job worker (simulations, admin jobs)
	$(BACKEND) uv run valyou worker

web:  ## Run the web app on :5173 (proxies /api to :8000)
	$(WEB) npm run dev

demo:  ## Build the synthetic demo league into data/demo (offline, fictional players)
	mkdir -p data/demo
	$(BACKEND) $(DEMO_ENV) uv run valyou init-db
	$(BACKEND) $(DEMO_ENV) VALYOU_ENABLE_TORCH=false uv run valyou demo-seed

demo-api:  ## Run the API against the demo league
	$(BACKEND) $(DEMO_ENV) uv run valyou serve --port 8000

demo-worker:  ## Run the worker against the demo league
	$(BACKEND) $(DEMO_ENV) uv run valyou worker

test:  ## Backend tests (seeds a temporary demo league)
	$(BACKEND) uv run pytest -q

e2e:  ## Playwright flows; needs API, worker and web running
	$(WEB) npx playwright test

lint:  ## Lint and type-check
	$(BACKEND) uv run ruff check src tests && uv run ruff format --check src tests
	$(WEB) npm run lint && npm run typecheck

fmt:  ## Format backend code
	$(BACKEND) uv run ruff format src tests && uv run ruff check --fix src tests

build:  ## Production web build
	$(WEB) npm run build
