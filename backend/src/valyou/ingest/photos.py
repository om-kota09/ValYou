"""Freely licensed player photos from Wikimedia Commons.

Wikidata links players to their NBA.com id (property P3647) and to a Commons image (P18). Only
query.wikidata.org and commons.wikimedia.org are contacted. For each image the Commons API gives
a 320-px thumbnail, the file page, the author and the license; the app shows the author and
license with every photo, as Creative Commons licenses require. NBA.com headshots are not used:
they are copyrighted and not licensed for reuse.
"""

from __future__ import annotations

import json
import logging
import re
import time
from html import unescape
from pathlib import Path
from urllib.parse import unquote

import httpx

from valyou.config import get_settings
from valyou.ingest.offseason import USER_AGENT

log = logging.getLogger(__name__)

SPARQL = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
QUERY = "SELECT ?nba ?img WHERE { ?p wdt:P3647 ?nba . ?p wdt:P18 ?img }"


def _file_title(commons_url: str) -> str:
    """'.../Special:FilePath/Nikola%20Jokic.jpg' -> 'File:Nikola Jokic.jpg'."""
    return "File:" + unquote(commons_url.rsplit("/", 1)[-1])


def _plain(html_text: str | None) -> str | None:
    if not html_text:
        return None
    s = re.sub(r"<[^>]+>", "", unescape(html_text))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:250] or None


def fetch_photos(nba_ids: set[int], *, refresh: bool = False, client: httpx.Client | None = None) -> Path:
    """Write data/raw/wikimedia_photos/photos.json: {nba_id: {thumb_url, file_page, artist, license,
    license_url}} for the given NBA person ids. Reuses the cached file unless refresh."""
    out = get_settings().raw_dir / "wikimedia_photos" / "photos.json"
    if out.exists() and not refresh:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    own = client is None
    client = client or httpx.Client(timeout=120, headers={"User-Agent": USER_AGENT}, follow_redirects=False)
    try:
        r = client.get(
            SPARQL,
            params={"query": QUERY, "format": "json"},
            headers={"Accept": "application/sparql-results+json"},
        )
        r.raise_for_status()
        images: dict[int, str] = {}
        for b in r.json()["results"]["bindings"]:
            try:
                nid = int(b["nba"]["value"])
            except ValueError:
                continue
            if nid in nba_ids and nid not in images:
                images[nid] = _file_title(b["img"]["value"])
        by_title: dict[str, dict] = {}
        titles = sorted(set(images.values()))
        for i in range(0, len(titles), 50):
            r = client.get(
                COMMONS_API,
                params={
                    "action": "query",
                    "titles": "|".join(titles[i : i + 50]),
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": 320,
                    "format": "json",
                    "formatversion": 2,
                },
            )
            r.raise_for_status()
            norm = {n["to"]: n["from"] for n in r.json()["query"].get("normalized", [])}
            for page in r.json()["query"]["pages"]:
                info = (page.get("imageinfo") or [None])[0]
                if not info or not info.get("thumburl"):
                    continue
                meta = info.get("extmetadata", {})
                by_title[norm.get(page["title"], page["title"])] = {
                    "thumb_url": info["thumburl"],
                    "file_page": info.get("descriptionurl") or "",
                    "artist": _plain(meta.get("Artist", {}).get("value")),
                    "license": _plain(meta.get("LicenseShortName", {}).get("value")),
                    "license_url": (meta.get("LicenseUrl", {}).get("value") or None),
                }
            time.sleep(0.2)
    finally:
        if own:
            client.close()
    photos = {str(nid): by_title[t] for nid, t in images.items() if t in by_title}
    out.write_text(json.dumps(photos, indent=1, sort_keys=True), encoding="utf-8")
    log.info("photos: %d of %d players matched", len(photos), len(nba_ids))
    return out
