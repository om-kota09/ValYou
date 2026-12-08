"""Provider registry and a bounded, cached fetcher.

Only allowlisted source URLs defined here can be fetched; there is no route that accepts an
arbitrary remote URL, which avoids SSRF exposure. Files are cached under data/raw/<source>/
and re-used when present, so re-running ingestion does not re-download unchanged data.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

from valyou.config import get_settings

log = logging.getLogger(__name__)

ALLOWED_HOSTS = {"raw.githubusercontent.com", "www.retrosheet.org"}
# nflverse publishes its files as GitHub release assets: github.com answers with a redirect to
# GitHub's release-asset storage. Only that one repository's releases, and only that storage, are allowed.
GITHUB_RELEASE_PREFIX = "/nflverse/nflverse-data/releases/download/"
GITHUB_ASSET_HOST = "release-assets.githubusercontent.com"
# Kaggle files are requested from the Kaggle API, which answers with a short-lived signed link
# to Kaggle's own storage bucket; only that bucket is followed.
KAGGLE_DOWNLOAD_API = "https://api.kaggle.com/v1/datasets.DatasetApiService/DownloadDataset"
KAGGLE_STORAGE_HOST = "storage.googleapis.com"
KAGGLE_STORAGE_PREFIX = "/kagglesdsdata/"


@dataclass(frozen=True)
class SourceFile:
    name: str
    url: str  # fetched directly, or (Kaggle) the dataset page recorded as provenance
    kaggle: tuple[str, str, str] | None = None  # (owner, dataset, file path inside the dataset)


@dataclass(frozen=True)
class SourceSpec:
    key: str
    title: str
    homepage: str
    license_note: str
    files: tuple[SourceFile, ...]
    notes: tuple[str, ...] = field(default_factory=tuple)
    requires_kaggle: bool = False  # optional source: skipped unless a Kaggle token or a cache exists


def _kaggle(owner: str, dataset: str, remote: str) -> SourceFile:
    return SourceFile(
        remote.rsplit("/", 1)[-1],
        f"https://www.kaggle.com/datasets/{owner}/{dataset}?select={remote}",
        (owner, dataset, remote),
    )


_NB = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/"
_538 = "https://raw.githubusercontent.com/fivethirtyeight/data/master/nba-raptor/"

SOURCES: dict[str, SourceSpec] = {
    "nocturnebear_box_scores": SourceSpec(
        key="nocturnebear_box_scores",
        title="NBA-Data-2010-2024 (player and team box scores, regular season and playoffs)",
        homepage="https://github.com/NocturneBear/NBA-Data-2010-2024",
        license_note=(
            "Repository is MIT-licensed by its author. The underlying statistics originate from "
            "NBA stats endpoints; NBA terms may restrict redistribution, so ValYou downloads the "
            "files at ingestion time and does not commit them."
        ),
        files=tuple(
            SourceFile(n, _NB + n)
            for n in (
                "regular_season_box_scores_2010_2024_part_1.csv",
                "regular_season_box_scores_2010_2024_part_2.csv",
                "regular_season_box_scores_2010_2024_part_3.csv",
                "regular_season_totals_2010_2024.csv",
                "play_off_box_scores_2010_2024.csv",
                "play_off_totals_2010_2024.csv",
            )
        ),
    ),
    "fivethirtyeight_raptor": SourceSpec(
        key="fivethirtyeight_raptor",
        title="FiveThirtyEight RAPTOR player ratings",
        homepage="https://github.com/fivethirtyeight/data/tree/master/nba-raptor",
        license_note="Creative Commons Attribution 4.0 (CC BY 4.0), FiveThirtyEight. Attribution required.",
        files=(
            SourceFile("modern_RAPTOR_by_player.csv", _538 + "modern_RAPTOR_by_player.csv"),
            SourceFile("historical_RAPTOR_by_player.csv", _538 + "historical_RAPTOR_by_player.csv"),
        ),
        notes=(
            "Seasons 2014-2022 use full tracking-era RAPTOR; 2001-2013 mix box score and single-year RPM.",
        ),
    ),
    "erikgregorywebb_salaries": SourceSpec(
        key="erikgregorywebb_salaries",
        title="NBA player salaries 2000-2020 (community-compiled)",
        homepage="https://github.com/erikgregorywebb/datasets",
        license_note=(
            "No explicit license in the repository. Figures are salary facts compiled from public "
            "reporting. Downloaded at ingestion time and not redistributed in Git."
        ),
        files=(
            SourceFile(
                "nba-salaries.csv",
                "https://raw.githubusercontent.com/erikgregorywebb/datasets/master/nba-salaries.csv",
            ),
        ),
        notes=(
            "Season column is the season end year (2020 = 2019-20), verified against known contracts.",
            "Single salary figure per player-season; cash salary versus cap hit is not distinguished.",
        ),
    ),
    "eoinamoore_box_scores": SourceSpec(
        key="eoinamoore_box_scores",
        title="NBA Dataset: Box Scores and Stats, 1947 to today (player and team box scores)",
        homepage="https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores",
        license_note=(
            "CC0: Public Domain, as declared by its author on Kaggle. The statistics originate from "
            "NBA stats endpoints. Used for seasons from 2024-25 on; earlier seasons keep the "
            "NocturneBear files. Downloaded at ingestion time and not committed."
        ),
        files=(
            _kaggle("eoinamoore", "historical-nba-data-and-player-box-scores", "PlayerStatistics.csv"),
            _kaggle("eoinamoore", "historical-nba-data-and-player-box-scores", "TeamStatistics.csv"),
        ),
        notes=("Regular-season and playoff games only; play-in, NBA Cup final and exhibitions are skipped.",),
        requires_kaggle=True,
    ),
    "deocheng_salaries": SourceSpec(
        key="deocheng_salaries",
        title="NBA Historical Database 1946-2026: player salaries and 2025-26 contracts",
        homepage="https://www.kaggle.com/datasets/deocheng/nba-data-1946-2026",
        license_note=(
            "Apache 2.0, as declared by its author on Kaggle. Figures are compiled from public "
            "reporting (the contracts table cites Basketball-Reference). Used for 2020-21 onward. "
            "Downloaded at ingestion time and not redistributed in Git."
        ),
        files=(
            _kaggle("deocheng", "nba-data-1946-2026", "csv/public.player_salaries_historical.csv"),
            _kaggle("deocheng", "nba-data-1946-2026", "csv/public.player_contracts.csv"),
        ),
        notes=(
            "Historical table: season is the end year (2025 = 2024-25), one figure per player-season.",
            "Seasons after the history table come from the contracts table's salary_YYYY_YY columns, up to "
            "the latest season with box scores; later columns are future commitments.",
        ),
        requires_kaggle=True,
    ),
    "deocheng_accolades": SourceSpec(
        key="deocheng_accolades",
        title="NBA Historical Database 1946-2026: All-Star, All-League teams and award voting",
        homepage="https://www.kaggle.com/datasets/deocheng/nba-data-1946-2026",
        license_note=(
            "Apache 2.0, as declared by its author on Kaggle. Honors are public league records "
            "(compiled from Basketball-Reference). Used only as salary-model inputs."
        ),
        files=(
            _kaggle("deocheng", "nba-data-1946-2026", "csv/public.all_star_selections.csv"),
            _kaggle("deocheng", "nba-data-1946-2026", "csv/public.end_of_season_teams.csv"),
            _kaggle("deocheng", "nba-data-1946-2026", "csv/public.player_award_shares.csv"),
        ),
        notes=(
            "Season is the end year; only NBA honors are kept, and only named teams (not other vote-getters).",
        ),
        requires_kaggle=True,
    ),
    # Display-only sources, fetched by valyou.ingest.offseason and valyou.ingest.photos (their pages
    # are not fixed files). Listed here for provenance records and the Models & Data page.
    "wikipedia_offseason": SourceSpec(
        key="wikipedia_offseason",
        title="Wikipedia: season transaction list and team season pages (moves, rosters, birth dates)",
        homepage="https://en.wikipedia.org/wiki/List_of_2026%E2%80%9327_NBA_season_transactions",
        license_note="CC BY-SA 4.0, Wikipedia contributors. Attribution shown on the Off-season page.",
        files=(),
    ),
    "wikimedia_photos": SourceSpec(
        key="wikimedia_photos",
        title="Wikimedia Commons player photos, matched through Wikidata's NBA.com player id",
        homepage="https://commons.wikimedia.org/",
        license_note="Each photo keeps its own free license (CC BY, CC BY-SA or public domain); author and license shown with the photo.",
        files=(),
    ),
}


def source_available(source_key: str) -> bool:
    """Optional Kaggle sources run only with a token or an existing raw cache (never in demo mode)."""
    spec = SOURCES[source_key]
    if not spec.requires_kaggle:
        return True
    settings = get_settings()
    if settings.data_mode == "demo":
        return False
    cached = all((settings.raw_dir / source_key / f.name).exists() for f in spec.files)
    return bool(settings.kaggle_api_token) or cached


class FetchError(RuntimeError):
    pass


@dataclass
class FetchedFile:
    source_key: str
    name: str
    url: str
    path: Path
    sha256: str
    bytes: int
    retrieved_at: datetime
    from_cache: bool


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_github_release(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.hostname == "github.com" and parsed.path.startswith(GITHUB_RELEASE_PREFIX)


def _check_allowed(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname not in ALLOWED_HOSTS and not _is_github_release(url)):
        raise FetchError(f"URL not in allowlist: {url}")


def _check_github_asset(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != GITHUB_ASSET_HOST:
        raise FetchError(
            f"GitHub release link outside release-asset storage: {parsed.scheme}://{parsed.hostname}"
        )


def _check_kaggle_storage(url: str) -> None:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != KAGGLE_STORAGE_HOST
        or not parsed.path.startswith(KAGGLE_STORAGE_PREFIX)
    ):
        raise FetchError(f"Kaggle download link outside Kaggle storage: {parsed.scheme}://{parsed.hostname}")


def _download(client: httpx.Client, f: SourceFile, tmp: Path) -> None:
    """Download one file to `tmp`, raising FetchError ("retryable ..." for transient failures)."""
    if f.kaggle is None:
        resp = client.get(f.url)
        if _is_github_release(f.url) and resp.status_code in (301, 302, 303, 307, 308):
            link = resp.headers.get("location", "")
            _check_github_asset(link)
            resp = client.get(link)
        if resp.status_code in (429, 500, 502, 503, 504):
            raise FetchError(f"retryable HTTP {resp.status_code}")
        if resp.status_code != 200:
            raise FetchError(f"HTTP {resp.status_code} for {f.url}")
        tmp.write_bytes(resp.content)
        return
    token = get_settings().kaggle_api_token
    if not token:
        raise FetchError("VALYOU_KAGGLE_API_TOKEN is not set")
    owner, dataset, remote = f.kaggle
    resp = client.post(
        KAGGLE_DOWNLOAD_API,
        json={"ownerSlug": owner, "datasetSlug": dataset, "fileName": remote},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code in (429, 500, 502, 503, 504):
        raise FetchError(f"retryable HTTP {resp.status_code}")
    if resp.status_code not in (301, 302, 303, 307, 308):
        raise FetchError(f"Kaggle HTTP {resp.status_code} for {owner}/{dataset}/{remote}")
    link = resp.headers.get("location", "")
    _check_kaggle_storage(link)
    with client.stream("GET", link) as r:
        if r.status_code in (429, 500, 502, 503, 504):
            raise FetchError(f"retryable HTTP {r.status_code}")
        if r.status_code != 200:
            raise FetchError(f"HTTP {r.status_code} downloading {owner}/{dataset}/{remote}")
        with tmp.open("wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)


def fetch_source(
    source_key: str,
    *,
    spec: SourceSpec | None = None,
    refresh: bool = False,
    client: httpx.Client | None = None,
    sleep=time.sleep,
) -> list[FetchedFile]:
    """Fetch every file of a source into the raw cache with timeouts and bounded retries."""
    settings = get_settings()
    spec = spec or SOURCES[source_key]
    out_dir = settings.raw_dir / source_key
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "_retrieved_at.txt"
    results: list[FetchedFile] = []
    timeout = httpx.Timeout(settings.http_read_timeout_s, connect=settings.http_connect_timeout_s)
    own_client = client is None
    client = client or httpx.Client(timeout=timeout, follow_redirects=False)
    try:
        for f in spec.files:
            if f.kaggle is None:
                _check_allowed(f.url)
            path = out_dir / f.name
            if settings.data_mode == "demo":
                # Demo mode is offline by construction: only the synthetic fixtures are read.
                if not path.exists():
                    raise FetchError(f"demo mode: {path} is missing; run `valyou demo-seed` first")
                refresh = False
            if path.exists() and not refresh:
                retrieved = (
                    datetime.fromisoformat(meta_path.read_text().strip())
                    if meta_path.exists()
                    else datetime.utcfromtimestamp(path.stat().st_mtime)
                )
                results.append(
                    FetchedFile(
                        source_key, f.name, f.url, path, _sha256(path), path.stat().st_size, retrieved, True
                    )
                )
                continue
            last_exc: Exception | None = None
            for attempt in range(settings.http_max_retries):
                try:
                    tmp = path.with_suffix(path.suffix + ".part")
                    _download(client, f, tmp)
                    tmp.replace(path)
                    now = datetime.utcnow()
                    meta_path.write_text(now.isoformat())
                    results.append(
                        FetchedFile(
                            source_key, f.name, f.url, path, _sha256(path), path.stat().st_size, now, False
                        )
                    )
                    last_exc = None
                    break
                except (httpx.HTTPError, FetchError) as exc:
                    last_exc = exc
                    if isinstance(exc, FetchError) and "retryable" not in str(exc):
                        break
                    log.warning("fetch %s attempt %d failed: %s", f.url, attempt + 1, exc)
                    sleep(min(2**attempt, 8))
            if last_exc is not None:
                if path.exists():
                    log.warning("using previously cached %s after fetch failure", path)
                    results.append(
                        FetchedFile(
                            source_key,
                            f.name,
                            f.url,
                            path,
                            _sha256(path),
                            path.stat().st_size,
                            datetime.utcfromtimestamp(path.stat().st_mtime),
                            True,
                        )
                    )
                else:
                    raise FetchError(f"{source_key}/{f.name}: {last_exc}") from last_exc
    finally:
        if own_client:
            client.close()
    return results
