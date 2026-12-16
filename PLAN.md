# Plan: December 2026 polish

Three items, in order of value. Each step is tested and committed on its own; decisions are recorded
in [DECISIONS.md](DECISIONS.md).

## 1. Polish what people see first

- [x] README screenshots: retaken at 1440x900 from the current design (home, NBA overview, NBA
      profile, MLB profile, Scenario Lab). The old ones showed the orange NBA-only design.
- [x] MLB team codes: the API shows the common abbreviations (LAD, STL, TB) instead of Retrosheet's
      (LAN, SLN, TBA). Stored data and salary matching keep Retrosheet's codes. (D39)
- [x] Ohtani's 2024-2033 salary: his profile explains that $2M is the cash paid now and the rest is
      deferred, so "Paid $2.0M" does not read as a data error. (D39)

## 2. Speed of player pages

Measured before building anything:

- Live, warm: an NBA player valuation takes 0.7-1.1 s and a three-player Compare 1.0 s.
- Cold: loading the contribution model takes about 15 s, but the API already warms its caches in a
  background thread at startup (D27, D32), so users don't wait for it.

So precomputing every valuation at snapshot time (the original idea) was not worth its memory and
complexity. Instead:

- [x] `features_as_of` copied every game up to the cutoff (534,000 rows) for each request, then
      used only the window and the year before it. It now copies just that range; outputs are
      identical in seven checked cases, including custom windows. One player's features: 422-576 ms
      to 278-340 ms; the whole league (daily snapshot job): 1.7-3.0 s to 1.0-1.2 s. (D40)

## 3. Calibrate the MLB market range

- [x] The "80%" range covered only 62-66% of test salaries. The last two training seasons are now
      held back to calibrate the band (conformalized quantile regression). Test coverage: 79%. (D38)

## Not doing

- A fourth league: data licensing risk and little new to show.
- User accounts or watchlists: needs an auth service and a database, which adds cost.
- MLB fielding and baserunning: days of work for a modest gain; listed under Limitations.
- Per-group calibration of the MLB range: coverage still ranges from 68% (designated hitters) to
  88% (first base and starting pitchers). Worth doing only with more test seasons per group.

## Deploy

Code is pushed to `main` and CI runs on it. Each Cloud Run deploy waits for Om's go-ahead.

## Quality pass (December 11)

- [x] Small phones: at 320px every league page scrolled sideways by 23px (header spacing), and a
      long one-word surname pushed profiles wider than the screen. Ten grids had no base column, so
      a wide table could stretch them. Profile headers now stack the photo above the name on small
      screens. Regression test: `e2e/layout.spec.ts`.
- [x] Summaries lowercased the whole verdict, printing "underpaid by about $59.9m".
      Regression test: `e2e/wording.spec.ts`.
- [x] API edge cases (unknown seasons, players and positions, out-of-range pages, `%` and `\`
      in search) all return 404 or an empty list, never a server error. No change needed.
- [x] Checked live after deploying: 2025 MLB profiles (no salary yet) put "Worth $30.1M more than
      typical" on one line, 68-79px past a 320px screen. Verdicts in stat cards now wrap.
      Regression test: the first five real profiles per league at 320px (`e2e/layout.spec.ts`).
- [x] Wider phone sweep: 601 pages at 320px (profiles across every season of all three leagues,
      overviews, player lists, Compare, the search dropdown). No overflow, crashes or "NaN" text.
- [x] Player search ranked badly and treated `%` and `_` as SQL wildcards. NBA "o'ne" put Bones
      Hyland first and Royce O'Neale eighth; NFL "smith" listed twelve retired Smiths
      alphabetically; MLB/NFL "__" matched anyone. All three leagues now share one ranking
      (`valyou/api/search.py`): whole name, then prefix, then word prefix, then substring, recent
      players first, with accents and punctuation folded. Regression tests: `tests/test_search.py`.


## Design pass (December 15)

- [x] Overview tables clipped their verdicts on 1280-1440px laptops ("Underpaid by $60"). Verdicts
      are now short, ranges compact, long names wrap, and every table uses the house style with
      money in the mono face. Regression tests: `e2e/layout.spec.ts`, `e2e/a11y.spec.ts`.
- [x] Chart axes read "$20.0M ... $77.2M" and the scatter card had blank space under it. Axes now
      step in round figures ($0, $20M, $40M), the scatter y axis says "Worth", the card fits its
      chart, and charts no longer add an unnamed tab stop. Regression tests: `e2e/layout.spec.ts`.
- [x] Overview player links opened the player's latest season, so the verdict could disagree with
      the row clicked. They now keep the overview's season (and NBA snapshot date), and the NBA and
      NFL top tables link to the full ranking. Regression test: `e2e/flows.spec.ts`.
- [x] The NFL and MLB name filters missed "aj brown" and "Acuña", and on MLB seasons without
      salaries the Verdict sort did nothing and Salary was a column of dashes. Names are now folded
      as in the NBA search, the verdict sort uses the gap to typical pay, the empty Salary column is
      hidden, Player sorts A to Z on the first click, and the MLB overview links to the full
      ranking. Regression tests: `tests/test_nfl.py`, `tests/test_mlb.py`, `e2e/flows.spec.ts`.
- [x] The Compare chart promised a range line on each worth bar but drew none, dropped a name on
      phones, listed drivers as "pts_100", labelled a player from a profile "Player 822", and both
      Compare and Scenario Lab showed white tooltips in dark mode. Each worth bar now draws its
      range, names fit their slot, drivers and chips use real names, tooltips follow the theme, and
      the Scenario Lab histogram marks baseline worth and salary. Regression test: `e2e/flows.spec.ts`.
- [x] A stale page chunk after a redeploy turned the whole site into a white page, a cold start
      read "Is the backend running?" or "Request failed (502)", and the NFL/MLB empty pages printed
      CLI commands. A route error boundary now reloads once and otherwise shows "This page hit a
      problem" under the header, gateway errors say the site may be waking up, and nginx no longer
      caches index.html. Regression test: `e2e/flows.spec.ts`.
- [x] A bad address showed a lone "Page not found." card, an unknown player offered a Retry that
      could never work, /nba/players/abc printed raw validation JSON, and the Off-season tab was an
      empty box with no heading. These now land on a not-found page with a heading, a player search
      and links onward; Retry shows only for errors that can pass; the Off-season tab hides while
      there are no moves. Regression tests: `e2e/flows.spec.ts`, `e2e/a11y.spec.ts`, `e2e/layout.spec.ts`.
- [x] Opening a player from the bottom of a table landed mid-page, every profile tab read "NBA
      Player · ValYou", and screen readers heard nothing on a page change. New pages now open at
      the top with focus on the content while Back keeps the place, a polite status line reads the
      new title, and profiles and Compare name their players in the tab. Regression test: `e2e/flows.spec.ts`.
- [x] No page linked to the source code or an API reference, and the footer showed an unexplained
      "data 42f9..." hash. Every footer now links to the source, the API docs (now served at
      /api/v1/docs, admin routes hidden) and "How it works", the credit names link to their
      sources, and the hash moved to hover text. Regression tests: `backend/tests/test_api.py`, `e2e/flows.spec.ts`.
- [x] In dark mode the date picker and checkboxes stayed light, a saved dark theme flashed light on
      load, and headers and range bars were still moving half a second in. Native controls now follow
      the theme toggle, an inline script applies the theme before first paint, the browser bar colour
      tracks it, and every entrance finishes within 300 ms. Regression tests: `e2e/layout.spec.ts`, `e2e/a11y.spec.ts`.
- [x] A shared link unfurled as a bare title and iOS bookmarks showed a screenshot. The page now has
      Open Graph and Twitter card tags with absolute URLs filled in at build time, a 1200x630 preview
      image exported from `public/og.svg`, a touch icon and a plain robots.txt. Regression test: `e2e/flows.spec.ts`.
- [x] On a phone the verdict sat two screens down under a 112 px initials circle, a past season
      still read "Worth this season", and a deferred MLB contract with no salary read "Unavailable"
      and "Paid this season; the rest is deferred" at once. The profile hero now shows worth, pay and
      the verdict (in the sans face) above the fold with a 56 px avatar on phones, names the season
      it shows, and the MLB pay copy checks for a missing salary first. Regression tests: `e2e/flows.spec.ts`, `e2e/wording.spec.ts`.
- [x] A fan saw a dollar figure with no way to tell where it came from. NBA profiles now have a
      closed-by-default "How this figure is built" section: five steps from impact against
      replacement to dollars, computed from the valuation payload, whose last row equals the hero
      figure (a pytest pins the same identity on the server). Regression tests: `backend/tests/test_api.py`, `e2e/flows.spec.ts`.
- [x] The home page was prose and three text cards with no figure or verdict. Each loaded league's
      card now names its top player of the season with his worth and verdict (against typical pay
      when the season has no salaries), linking to that season; wide screens show his likely range
      bar, and the eyebrow states leagues, first season and latest NBA game. Regression test: `e2e/flows.spec.ts`.
