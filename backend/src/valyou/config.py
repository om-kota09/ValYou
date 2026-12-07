"""Runtime settings. Every value can be overridden with a VALYOU_* environment variable."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VALYOU_", env_file=str(REPO_ROOT / ".env"), extra="ignore")

    # Persistence. SQLite is the local single-worker mode; PostgreSQL is the standard deployment.
    database_url: str = f"sqlite:///{REPO_ROOT / 'data' / 'valyou.db'}"
    data_dir: Path = REPO_ROOT / "data"
    artifact_dir: Path = REPO_ROOT / "models" / "artifacts"
    metadata_dir: Path = REPO_ROOT / "models" / "metadata"

    # "historical" (dated real snapshot) or "demo" (synthetic fixtures, fictional players).
    data_mode: str = "historical"

    # Administrative token for ingestion, import, training and promotion routes.
    # Empty means admin routes are disabled entirely (fail closed).
    admin_token: str = ""
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Ingestion
    http_connect_timeout_s: float = 10.0
    http_read_timeout_s: float = 60.0
    http_max_retries: int = 3
    # Kaggle API token for the optional Kaggle-hosted sources (2024-25 onward box scores, later
    # salaries). Empty means those sources are skipped and coverage ends with the GitHub sources.
    kaggle_api_token: str = ""
    # Off-season moves and rosters (Wikipedia) and player photos (Wikimedia Commons). Display-only
    # extras, fetched at ingestion in historical mode; set false for fully offline builds.
    fetch_wiki: bool = True
    max_upload_bytes: int = 20 * 1024 * 1024

    # Jobs and simulations
    sim_default_draws: int = 1000
    sim_max_draws: int = 20000
    sim_max_runtime_s: float = 60.0
    job_poll_interval_s: float = 1.0

    # Training bounds
    max_tuning_trials: int = 20
    # The optional PyTorch challenger; tests and small demos can switch it off for speed.
    enable_torch: bool = True
    # Load logs, models and the comparables matrix in the background when the API starts, so the
    # first profile a user opens does not pay the cold-cache cost.
    warm_caches: bool = True
    random_seed: int = 20240601

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
