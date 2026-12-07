"""Off-season moves and upcoming rosters from Wikipedia (CC BY-SA 4.0, attribution required).

Pages are fetched through the MediaWiki parse API (only en.wikipedia.org is contacted), cached
under data/raw/wikipedia_offseason/<season>/, and parsed into:
  * transactions: trades, free-agent signings, two-way contracts, waivers, departures abroad and
    draft-pick signings from "List of <season> NBA season transactions";
  * roster entries (with birth dates) from each team's "<season> <team> season" page.
Contract amounts are not on these pages; contracted salaries come from the Kaggle contracts table.
"""

from __future__ import annotations

import io
import logging
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

import httpx
import pandas as pd

from valyou.config import get_settings

log = logging.getLogger(__name__)

WIKI_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "ValYou/0.1 (https://github.com/om-kota09/ValYou; NBA valuation research)"
LICENSE_NOTE = "Wikipedia, CC BY-SA 4.0. Text and tables by Wikipedia contributors; see each page's history."

# Wikipedia article names of the 30 franchises, keyed by NBA team id.
TEAM_WIKI_NAMES = {
    1610612737: "Atlanta Hawks", 1610612738: "Boston Celtics", 1610612739: "Cleveland Cavaliers",
    1610612740: "New Orleans Pelicans", 1610612741: "Chicago Bulls", 1610612742: "Dallas Mavericks",
    1610612743: "Denver Nuggets", 1610612744: "Golden State Warriors", 1610612745: "Houston Rockets",
    1610612746: "Los Angeles Clippers", 1610612747: "Los Angeles Lakers", 1610612748: "Miami Heat",
    1610612749: "Milwaukee Bucks", 1610612750: "Minnesota Timberwolves", 1610612751: "Brooklyn Nets",
    1610612752: "New York Knicks", 1610612753: "Orlando Magic", 1610612754: "Indiana Pacers",
    1610612755: "Philadelphia 76ers", 1610612756: "Phoenix Suns", 1610612757: "Portland Trail Blazers",
    1610612758: "Sacramento Kings", 1610612759: "San Antonio Spurs", 1610612760: "Oklahoma City Thunder",
    1610612761: "Toronto Raptors", 1610612762: "Utah Jazz", 1610612763: "Memphis Grizzlies",
    1610612764: "Washington Wizards", 1610612765: "Detroit Pistons", 1610612766: "Charlotte Hornets",
}  # fmt: skip
_NAME_TO_TEAM = {v.lower(): k for k, v in TEAM_WIKI_NAMES.items()}
_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], start=1)}  # fmt: skip


def season_title(season_id: str) -> str:
    """'2026-27' -> '2026–27' (Wikipedia uses an en dash)."""
    return season_id.replace("-", "–")


def page_url(title: str) -> str:
    return "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))


@dataclass
class WikiPage:
    title: str
    path: Path
    retrieved_at: datetime
    from_cache: bool


def fetch_pages(
    season_id: str, *, refresh: bool = False, client: httpx.Client | None = None
) -> list[WikiPage]:
    """Fetch (or reuse cached) HTML for the transactions list and the 30 team season pages."""
    s = season_title(season_id)
    titles = [f"List of {s} NBA season transactions"] + [f"{s} {n} season" for n in TEAM_WIKI_NAMES.values()]
    out_dir = get_settings().raw_dir / "wikipedia_offseason" / season_id
    out_dir.mkdir(parents=True, exist_ok=True)
    own = client is None
    client = client or httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=False)
    pages: list[WikiPage] = []
    try:
        for t in titles:
            path = out_dir / (re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_") + ".html")
            if path.exists() and not refresh:
                pages.append(WikiPage(t, path, datetime.utcfromtimestamp(path.stat().st_mtime), True))
                continue
            r = client.get(
                WIKI_API,
                params={"action": "parse", "page": t, "prop": "text", "format": "json", "formatversion": 2},
            )
            r.raise_for_status()
            body = r.json()
            if "error" in body:  # page does not exist yet (for example a team page not created)
                log.info("wikipedia: %s: %s", t, body["error"].get("info"))
                continue
            path.write_text(body["parse"]["text"], encoding="utf-8")
            pages.append(WikiPage(t, path, datetime.utcnow(), False))
            time.sleep(0.2)  # be polite to the API
    finally:
        if own:
            client.close()
    return pages


# --- parsing ------------------------------------------------------------------------------------

_MARKERS = re.compile(r"\((?:RFA|UFA|TW|C|DP|FA|S|Two-way)\)|\[[^\]]*\]|[*†‡§¶#^~]")


def clean_name(text) -> str:
    """Strip footnote markers, status tags like (RFA) and stray whitespace from a player cell."""
    if not isinstance(text, str):
        return ""
    s = _MARKERS.sub("", text)
    s = re.sub(r"\s+", " ", s).strip(" ,;")
    return s


def clean_team(text) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    s = re.sub(r"\(.*?\)|\[[^\]]*\]", "", text)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def team_id_for(name: str | None) -> int | None:
    if not name:
        return None
    n = name.lower().replace("l.a.", "los angeles").replace("la clippers", "los angeles clippers")
    if n in _NAME_TO_TEAM:
        return _NAME_TO_TEAM[n]
    for full, tid in _NAME_TO_TEAM.items():  # nickname only, e.g. "Knicks"
        if n.endswith(full.split(" ")[-1]) and full.split(" ")[-1] not in ("city",):
            return tid
    return None


def parse_date(text, season_id: str, today: date | None = None) -> date | None:
    """'July 1' -> 2026-07-01 for the 2026-27 list. The page omits years and runs from the spring
    before the season to its end, so the date takes the later of the season's two calendar years
    unless that would be in the future (a listed move has already happened)."""
    if not isinstance(text, str):
        return None
    m = re.match(r"\s*([A-Za-z]+)\s+(\d{1,2})(?:,\s*(\d{4}))?", text)
    if not m or m.group(1).lower() not in _MONTHS:
        return None
    month, day = _MONTHS[m.group(1).lower()], int(m.group(2))
    start = int(season_id[:4])
    today = today or date.today()
    try:
        if m.group(3):
            return date(int(m.group(3)), month, day)
        later = date(start + 1, month, day)
        return later if later <= today and month <= 6 else date(start, month, day)
    except ValueError:
        return None


def _flat(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    t.columns = [
        re.sub(r"\[.*?\]", "", " ".join(map(str, c)) if isinstance(c, tuple) else str(c)).strip()
        for c in t.columns
    ]
    return t


def _has(t: pd.DataFrame, *cols: str) -> bool:
    names = {c.lower() for c in t.columns}
    return all(c.lower() in names for c in cols)


def parse_transactions(html: str, season_id: str, source_url: str) -> pd.DataFrame:
    """Rows: kind, player_name, happened_on, from_team, to_team, detail."""
    rows: list[dict] = []
    tables = [_flat(t) for t in pd.read_html(io.StringIO(html))]
    for t in tables:
        if _has(t, "Player", "Date signed", "New team", "Former team") and not _has(t, "New country"):
            for r in t.itertuples(index=False):
                rows.append(_row("signing", r[0], r[1], clean_team(r[3]), clean_team(r[2]), None, season_id))
        elif _has(t, "Player", "Date signed", "New team", "New country"):
            for r in t.itertuples(index=False):
                rows.append(
                    _row(
                        "abroad",
                        r[0],
                        r[1],
                        clean_team(r[4]),
                        clean_team(r[2]),
                        f"{r[2]} ({r[3]})",
                        season_id,
                    )
                )
        elif _has(t, "Player", "Date signed", "Team", "School / Club team"):
            for r in t.itertuples(index=False):
                rows.append(_row("two_way", r[0], r[1], clean_team(r[3]), clean_team(r[2]), None, season_id))
        elif _has(t, "Player", "Date waived", "Former team"):
            for r in t.itertuples(index=False):
                rows.append(_row("waived", r[0], r[1], clean_team(r[2]), None, None, season_id))
        elif _has(t, "Pick", "Player", "Date signed") and not _has(t, "Draft"):
            team_col = [c for c in t.columns if c.lower().startswith("team")][0]
            for r in t.to_dict("records"):
                if pd.isna(r["Date signed"]):
                    continue  # unsigned pick
                rows.append(
                    _row(
                        "draft_signing",
                        r["Player"],
                        r["Date signed"],
                        None,
                        clean_team(r[team_col]),
                        f"Pick {r['Pick']}",
                        season_id,
                    )
                )
    rows += _parse_trades(html, season_id)
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out = out[out.player_name.str.len() > 1]
    out["source_url"] = source_url
    out = out.drop_duplicates(["kind", "player_name", "happened_on", "to_team"]).reset_index(drop=True)
    return out.astype(object).where(out.notna(), None)  # missing values are None, never NaN


def _row(kind, player, when, from_team, to_team, detail, season_id) -> dict:
    return {
        "kind": kind,
        "player_name": clean_name(player),
        "happened_on": parse_date(when, season_id),
        "from_team": from_team,
        "to_team": to_team,
        "detail": detail,
    }


_ASSET = re.compile(r"\bpick\b|\bcash\b|\bexception\b|\bconsiderations\b|\bswap\b", re.I)


def _parse_trades(html: str, season_id: str) -> list[dict]:
    """Trades are laid out as rows of 'To <team>' cells, each listing what that team received.
    Every player item becomes one row: to_team = the receiving team, from_team = the other team
    in a two-team trade (left empty for three-team trades)."""
    from lxml import html as lh

    doc = lh.fromstring(html)
    rows: list[dict] = []
    last_when: date | None = None
    for tr in doc.xpath("//table//tr"):
        cells = tr.xpath("./td|./th")
        texts = [c.text_content().strip() for c in cells]
        legs = [(i, t) for i, t in enumerate(texts) if t.startswith("To ")]
        if not legs:
            continue
        # A date cell spans every trade made that day (rowspan), so later rows carry it forward.
        when = next((parse_date(t, season_id) for t in texts if parse_date(t, season_id)), None)
        when = last_when = when or last_when
        teams = []
        for i, _ in legs:
            head = cells[i].text_content().strip().split("\n")[0]
            m = re.match(r"To (?:the )?(.+?)(?:\s{2,}|$)", head)
            team = clean_team(m.group(1)) if m else None
            for full in TEAM_WIKI_NAMES.values():  # the first line can run into the first asset
                if team and team.startswith(full):
                    team = full
            teams.append((i, team))
        for i, team in teams:
            others = [tm for j, tm in teams if j != i]
            items = [li.text_content().strip() for li in cells[i].xpath(".//li")]
            if not items:
                items = [s for s in cells[i].itertext() if s.strip()][1:]
            for item in items:
                if _ASSET.search(item) and "rights to" not in item.lower():
                    continue
                name = re.sub(r"^(?:Draft rights to|Rights to)\s+", "", item, flags=re.I)
                name = re.sub(r"\(.*?\)", "", name)
                name = clean_name(name)
                if not name or len(name.split()) > 5:
                    continue
                rows.append(
                    {
                        "kind": "trade",
                        "player_name": name,
                        "happened_on": when,
                        "from_team": others[0] if len(others) == 1 else None,
                        "to_team": team,
                        "detail": "draft rights" if "rights" in item.lower() else None,
                    }
                )
    return rows


def parse_roster(html: str) -> pd.DataFrame:
    """The roster table on a team season page: player_name, position, birth_date."""
    for t in pd.read_html(io.StringIO(html)):
        t = _flat(t)
        if _has(t, "Player", "DOB") and any(c.lower().startswith("pos") for c in t.columns):
            pos = [c for c in t.columns if c.lower().startswith("pos")][0]
            out = pd.DataFrame(
                {
                    "player_name": t["Player"].map(clean_name),
                    "position": t[pos].astype(str).str.strip(),
                    "birth_date": pd.to_datetime(t["DOB"], errors="coerce").dt.date,
                }
            )
            return out[out.player_name.str.len() > 1].drop_duplicates("player_name").reset_index(drop=True)
    return pd.DataFrame(columns=["player_name", "position", "birth_date"])
