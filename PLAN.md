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
