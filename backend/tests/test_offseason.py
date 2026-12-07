"""Off-season parsing (Wikipedia tables) and the display-only endpoints."""

from __future__ import annotations

from datetime import date

TX_HTML = """
<table><tr><th>June</th><th></th><th></th><th></th></tr>
<tr><td rowspan="2">June 29</td>
    <td>To Portland Trail Blazers<ul><li><a>Ja Morant</a></li><li>2027 MEM second-round pick</li></ul></td>
    <td>To Memphis Grizzlies<ul><li><a>Jerami Grant</a></li><li>Draft rights to <a>Kris Murray</a> (No. 23)</li></ul></td>
    <td>[1]</td></tr>
<tr><td>To Atlanta Hawks<ul><li><a>Devin Carter</a></li></ul></td>
    <td>To Sacramento Kings<ul><li>Cash considerations</li></ul></td><td>[2]</td></tr>
</table>
<table><tr><th>Player</th><th>Date signed</th><th>New team</th><th>Former team</th><th>Ref</th></tr>
<tr><td>Nikola Vučević</td><td>July 1</td><td>Orlando Magic</td><td>Boston Celtics</td><td>[3]</td></tr>
<tr><td>Chucky Hepburn (RFA)</td><td>July 2</td><td>Toronto Raptors</td><td>Toronto Raptors (Previously on a two-way contract)</td><td>[4]</td></tr>
</table>
<table><tr><th>Player</th><th>Date waived</th><th>Former team</th><th>Ref</th></tr>
<tr><td>Leaky Black †</td><td>July 1</td><td>Washington Wizards</td><td>[5]</td></tr>
</table>
"""

ROSTER_HTML = """
<table><tr><th>Pos.</th><th>No.</th><th>Player</th><th>Height</th><th>Weight</th><th>DOB</th><th>From</th></tr>
<tr><td>C</td><td>15</td><td>Nikola Jokić (C)</td><td>6 ft 11 in</td><td>284 lb</td><td>1995-02-19</td><td>Serbia</td></tr>
<tr><td>G</td><td>0</td><td>Christian Braun</td><td>6 ft 6 in</td><td>220 lb</td><td>2001-04-17</td><td>Kansas</td></tr>
</table>
"""


def test_parse_transactions_reads_trades_signings_and_waivers():
    from valyou.ingest.offseason import parse_transactions

    tx = parse_transactions(TX_HTML, "2026-27", "https://en.wikipedia.org/wiki/x")
    got = {(r.kind, r.player_name, r.from_team, r.to_team, r.happened_on) for r in tx.itertuples()}
    d = date(2026, 6, 29)
    assert ("trade", "Ja Morant", "Memphis Grizzlies", "Portland Trail Blazers", d) in got
    assert ("trade", "Jerami Grant", "Portland Trail Blazers", "Memphis Grizzlies", d) in got
    assert ("trade", "Kris Murray", "Portland Trail Blazers", "Memphis Grizzlies", d) in got
    # the date cell spans the next trade's row; picks and cash are assets, not players
    assert ("trade", "Devin Carter", "Sacramento Kings", "Atlanta Hawks", d) in got
    assert not any("pick" in name.lower() or "cash" in name.lower() for _, name, *_ in got)
    assert ("signing", "Nikola Vučević", "Boston Celtics", "Orlando Magic", date(2026, 7, 1)) in got
    assert ("signing", "Chucky Hepburn", "Toronto Raptors", "Toronto Raptors", date(2026, 7, 2)) in got
    assert ("waived", "Leaky Black", "Washington Wizards", None, date(2026, 7, 1)) in got


def test_parse_roster_cleans_names_and_reads_birth_dates():
    from valyou.ingest.offseason import parse_roster

    r = parse_roster(ROSTER_HTML).set_index("player_name")
    assert list(r.index) == ["Nikola Jokić", "Christian Braun"]
    assert r.loc["Nikola Jokić", "birth_date"] == date(1995, 2, 19)


def test_dates_after_new_year_belong_to_the_next_calendar_year():
    from valyou.ingest.offseason import parse_date, team_id_for

    assert parse_date("January 15", "2026-27", today=date(2027, 2, 1)) == date(2027, 1, 15)
    assert parse_date("September 27", "2026-27", today=date(2027, 2, 1)) == date(2026, 9, 27)
    # A spring date before the off-season stays in the season's first year until it can be the next
    assert parse_date("May 19", "2026-27", today=date(2026, 10, 2)) == date(2026, 5, 19)
    assert parse_date("May 19", "2026-27", today=date(2027, 6, 1)) == date(2027, 5, 19)
    assert parse_date("not a date", "2026-27") is None
    assert team_id_for("L.A. Clippers") == team_id_for("Los Angeles Clippers") == 1610612746
    assert team_id_for("Anadolu Efes") is None
