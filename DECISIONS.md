# Decisions

Each entry: what was decided, why, and what would change it.

## Architecture

**D1. Python backend (FastAPI, SQLAlchemy, Alembic) plus React SPA, in one repo.** The modeling stack
is Python; the UI needs rich interaction. `backend/` holds one installable package (`valyou`) instead of
separate `services/` and `packages/` folders because the API, worker and analytics share almost all
code. Revisit if the worker needs a different dependency set.

**D2. SQLite locally, PostgreSQL in Docker.** SQLite (WAL mode) gives a zero-service local run; every
query and upsert is dialect-aware, and the full test suite passes on both. Use PostgreSQL for more than
one worker.

**D3. Database-backed job queue instead of Celery/Redis.** Claims use a conditional UPDATE, workers send
heartbeats, stale jobs are requeued or failed on worker start, cancellation is cooperative, and job
ownership is a random token stored only as a SHA-256 hash. One fewer service, durable across restarts,
and adequate for bounded simulations. Revisit for high job volume.

**D4. Artifacts via joblib, loaded only after SHA-256 verification.** Pickle-based formats execute code
on load, so only files whose hash matches the database record (written by this system) are loaded.

**D5. Snapshots are precomputed per season at the 15th of each month plus season end.** League tables,
history and overview read stored rows, so they are fast and consistent. Arbitrary cutoffs and custom
windows are computed on demand for a single player against the nearest stored pool.

## Data

**D6. Sources: NocturneBear box scores, FiveThirtyEight RAPTOR, erikgregorywebb salaries.** Official NBA
stats and Basketball-Reference could not be reached for automated download; these are the most complete public
files reachable on an allowlisted host. They are downloaded at ingestion and never committed because
redistribution rights are unclear.

**D7. Quarantine, never guess, on identity.** Suffixes are kept by default (Gary Payton ≠ Gary Payton
II). Fallbacks (suffix-less, known renames, adjacent season, last name + initial + team) apply only when
the match is unique. Everything else goes to `validation_issues` with a reason.

**D8. Suspicious salaries are flagged, not deleted.** 447 rows repeat the prior season's amount (above
$1.5M), clustered in seasons where the source looks copy-forwarded. They stay visible with a marker and
are excluded from market-model training.

**D9. Missing is NULL.** A coach's-decision or injury DNP has NULL minutes and stats; only played games
contribute to rates. Availability keeps the reported category only; body-part text is discarded.

**D10. User-imported salaries take precedence** over the bundled source for the same player-season,
because an import is an explicit correction.

## Modeling

**D11. Contribution target = next-season RAPTOR total.** It is the best public, player-level,
possession-scaled impact estimate with long coverage. It is a model output, not truth, and ends in
2021-22, which fixes the test season.

**D12. Features are pooled per-possession box-score rates with pseudo-count shrinkage fitted on early
seasons only (2011-12 to 2015-16).** Prevents small windows from swinging estimates and keeps later
seasons clean for evaluation.

**D13. Chronological splits by target season with separate validation, calibration and test seasons;
tuning inside training seasons only.** Tested by recording every fit call.

**D14. Keep the simplest model within 0.5% of the best validation MAE.** Ridge won contribution
outright; LightGBM won market by about 16% over ridge, so it serves there. The PyTorch MLP is trained and
reported but did not win either.

**D15. 80% split-conformal intervals by minutes bucket.** Distribution-free and honest about
heteroskedasticity by role. Test coverage was 0.85 (contribution) and 0.82 (market).

**D16. Salary is never a contribution feature.** Enforced by a test on the model's feature list and by
checking that changing a salary moves only surplus.

## Valuation and product

**D17. Dollar value = baseline plus share of the residual league budget by positive points above
replacement (R = −2.0).** Conserves the budget exactly, is monotone, and keeps each piece explainable.
The budget is estimated league payroll where salaries exist, extrapolated by cap ratio after 2019-20.
Linear allocation overstates superstars relative to max-contract markets; that is stated in the UI.

**D18. Four outputs stay separate** (contribution, value, market estimate, surplus). Surplus appears only
with a salary for that season.

**D19. Scenario ranges are labeled Monte Carlo scenario ranges, not confidence intervals.** Draws
jointly resample calibration residuals of contribution, minutes and availability. Decision preferences
are explicit weightings of one distribution.

**D20. Demo mode is a separate synthetic league with invented names**, generated in the real file
formats, offline, and blocked from writing into a historical database. It exists for tests, CI and
offline demos, never mixed with real players.

**D22. Concave allocation is a sensitivity, not the served value.** Shares by PAR^0.75 and PAR^0.5
conserve the budget and stay monotone, and they compress stars toward max-contract levels. They are
shown next to the other assumptions so the reader sees how much of a star's value rides on the linear
choice. Switching the served value would need an argument for one exponent over another, which the
data here cannot settle (there is no observed "fair salary" to fit it to).

**D23. No early-season interval widening.** Coverage at monthly cutoffs of the held-out seasons stays
within about one standard error of 80% (lowest 0.77 at n = 339). Revisit if a later season shows
early-cutoff coverage below 0.75.

**D24. No unlicensed salary scrapes.** Public GitHub repositories with 2020-21 onward salaries exist,
but the ones found are unlicensed scrapes of HoopsHype or Basketball-Reference. Later salaries come in
through the admin CSV import instead.

**D25. No new contribution features from box-score history (2026-09-29).** Tested on the same splits:
on/off plus-minus (player's on-court margin minus the team's margin without the player, shrunk), team net
rating, experience squared, and year-over-year plus-minus and minutes trends. The best set improved
test MAE by 0.7% and validation MAE by under 0.1%, well inside the test MAE's 90% interval
(1.56 to 1.82), so feature version fv1 stays. The remaining error needs lineup or tracking data, not
more box-score transforms.

**D26. Overview compares with the market estimate when salaries are missing.** From 2020-21 there are
no reported salaries, which left the Overview chart empty for the four most recent seasons. Those
seasons now plot estimated value against the market model's estimate and rank "value minus market
estimate". It is labeled as that gap and never called surplus, so the four outputs stay separate.

**D27. Warm caches in a background thread at API start.** The first valuation request used to load
the box-score cache, shrinkage parameters and both model artifacts (3.4 s). The API now loads them
right after startup without blocking readiness. `backend/benchmarks/first_profile_load.py` measures
this on the 2010-11 to 2023-24 snapshot: on a Windows laptop the first profile load in a fresh process
took 6.8 s without warm-up and 1.1 s with it (median of 5; valuation request 6.3 s and 0.86 s), and a
repeat valuation takes 0.68 s, so the first visitor no longer waits longer than later ones. Results:
`docs/benchmarks/first-profile-load.json`. (The 3.4 s and about 0.2 s first noted here were measured on
a different machine and are not reproduced by the script.)
Failures are logged and ignored (for example before the first ingestion). Tests turn it off with
`VALYOU_WARM_CACHES=false`.

**D28. Accessibility is a test, not a review.** `e2e/a11y.spec.ts` runs axe with the WCAG 2.1 A/AA
rule sets on every page in light and dark themes and fails on serious or critical findings, so a
regression shows up in CI like any other failing test.

**D29. Kaggle sources extend coverage, optionally.** Box scores for 2024-25 and 2025-26 come from a
CC0 Kaggle dataset and salaries from 2020-21 from an Apache-2.0 Kaggle dataset, both downloaded with a
Kaggle token at ingestion. They are optional so tests, CI and demo mode stay offline and reproducible,
and each fills only seasons the original sources lack, so existing seasons and model splits are
unchanged. Both agreed exactly with the original sources on overlapping seasons before adoption
(DATA_SOURCES.md). The market model keeps its 2011-12 to 2019-20 training window for now;
retraining it on the new salaries is a separate, measured change.

**D30. Accolades inform the salary model only.** All-Star selections, All-NBA/All-Defensive teams
and award voting (MVP, DPOY, ROY, Sixth Man, MIP) feed the market (salary) model, because contracts
are priced on them: the designated-veteran ("supermax") rule keys on All-NBA teams. They never
reach the contribution model, which estimates on-court impact. Each feature counts only honors
from seasons before the salary season it describes, in training and in serving alike, so no
model sees an honor announced after the salary was set (tests/test_accolades.py).

**D31. Playoffs are opt-in evidence.** By default a season's value uses regular-season games,
the period salaries pay for and the only one every player has. "Include playoff games" adds the
player's playoff games to the evidence and moves the cutoff to the end of their run; the league
reference pool and budget stay regular-season, so the dollar scale is unchanged. Every valuation
reports the player's playoff line either way.

**D32. Keep the free deployment warm.** Cold starts took 26-32 s (two Python start-ups plus
scikit-learn imports). Startup no longer runs migrations (the database is built into the image),
the API defers scikit-learn/LightGBM until models load in the background, raw downloads are
removed from the image, and a Cloud Scheduler job pings the service every 5 minutes so it
rarely scales to zero. Requests are billed only while handled, so this stays in the free tier;
a `--min-instances 1` setting would remove cold starts entirely but is billed continuously.

**D33. Off-season moves and photos are display-only.** Trades, signings, waivers and rosters for
the upcoming season come from Wikipedia's transaction list and team pages (CC BY-SA 4.0); they
are shown on the Off-season page with each player's value from the season just played, and never
feed a model. Contract amounts are not on those pages, so upcoming salaries come from the June
contract table and miss later deals. Player photos come from Wikimedia Commons through Wikidata's
NBA.com id, with author and license shown, because NBA.com headshots are not licensed for reuse.
Both fetches are best effort: a failure is logged as a warning and never fails a data build.

**D34. The data refreshes itself daily.** A Cloud Scheduler job starts a Cloud Build at 11:00 UTC
that rebuilds the image from the last deployed code with fresh source data (games, salaries,
honors, moves, photos) and redeploys. Using the deployed code, not the latest commit, means a
refresh never ships unreviewed changes. The sidebar and Models & Data show when each source was
last retrieved, how far games and moves reach, and when the data was last refreshed.

**D35. The NFL is a second league with its own, simpler model.** NFL pages live under `/nfl`
with their own tables (`nfl_players`, `nfl_player_seasons`, `nfl_valuations`, `nfl_builds`) and a
league switch in the header; the NBA pipeline is untouched. Value uses expected points added
(EPA) from nflverse, which credits only the passer, the ball carrier and the target, so only
quarterbacks, running backs, wide receivers and tight ends get a value; linemen, defenders and
specialists get a market estimate and a cap hit but no value, and the page says why. EPA per play
is shrunk toward the position mean with k fitted from odd-week against even-week reliability
(the same idea as D12 for the NBA). Replacement level is the pooled raw EPA per play of
the players beyond each position's starter count; using the shrunk backups put replacement at
the position mean and gave a $78M receiver. A position's budget is what the league paid the
players in its pool that season: each gets the position's 10th-percentile cap hit and the rest
is split by positive points above replacement, so value is a re-split of real position pay, not
a guess at a market. In-season values are scaled to a full-season pace. The market estimate is a
LightGBM quantile model of cap share from the previous season's snaps and stats, position group,
age and draft slot, tested on the last two complete seasons and then refit on all of them.

**D36. MLB is a third league, valued from run expectancy.** MLB pages live under `/mlb` with their
own tables (`mlb_players`, `mlb_player_seasons`, `mlb_valuations`, `mlb_market`, `mlb_builds`) and
their own build, `valyou mlb-build`. Play-by-play comes from Retrosheet's per-season CSV files and ids
from the Chadwick register. The MLB Stats API was ruled out: its terms allow only individual,
non-commercial, non-bulk use. Each plate appearance is worth its RE24: runs scored plus the change in
run expectancy, using a 24-state table built from that season's own plays. Half-innings that end
before three outs are left out of the table. The batter gets the RE24 and the pitcher its negative,
so pitching value includes the fielders behind him; there is no fielding or baserunning credit.
Runs per plate appearance (per batter faced for pitchers) is shrunk toward the pool mean, with k
fitted from odd against even plate appearances for hitters, starters and relievers. 2020 is left
out of the fit. Pools: hitters by main fielding position (C, 1B, 2B, 3B, SS, OF, DH; at least 100
PA) and pitchers by role (SP when at least half his games were starts; at least 150 or 80 batters
faced). Replacement is the pooled rate of the players beyond each pool's starter count (30 per
infield spot, 90 OF, 150 SP, 240 RP; 15 DH before the universal DH in 2022, 30 after). Each pool's
budget is what its players were paid, counting a salary only for the job a player mainly did. Like
D35, every player in a pool gets the 10th-percentile salary and the rest is split by positive runs
above replacement. A two-way player gets one value per job and the API adds them up. Salaries come
from a Spotrac-derived Kaggle file (2011-2024, no stated licence, downloaded at build time and never
committed); 95.8% of its rows match a Retrosheet player-season. The largest misses are players who
missed the whole season. Seasons after the salary file keep the last season's budget per player and
floor, and are compared with the market estimate instead of a salary. The market estimate is a
LightGBM quantile model of payroll share from the previous two seasons, age, years since debut and
position group. Its 80% range is calibrated (D38). Tested on 2023-2024 after training on 2012-2020
and calibrating on 2021-2022, its mean error is $2.02M against $4.40M for the group average, and 79%
of test salaries fall inside its 80% range.

**D37. The app is league-neutral, and the NBA moved to `/nba`.** With three leagues, an NBA home
page at `/` and a basketball-coloured brand made the product read as an NBA site. `/` is now a home
page with one card per league and its live coverage. The NBA pages moved to `/nba/...`, and the old
paths (`/players`, `/players/:id`, `/compare`, `/scenario`, `/offseason`, `/models`) redirect so
shared links keep working. The API paths did not change. The accent moved from orange to cobalt
(#2348c4 light, #8ea8ff dark), with ochre for pay in the charts. The wordmark and favicon got a
rising-line mark, and the page title and meta description name all three leagues.

**D38. The MLB market range is calibrated on held-out seasons.** The three LightGBM quantile models
gave a range that was too narrow: 62-66% of test salaries fell inside a band labelled 80%. The last
two training seasons are now held back, and the band is widened (in log payroll share, so it
stretches more on the high side) by the amount that puts 80% of those seasons' salaries inside it.
This is conformalized quantile regression (Romano, Patterson and Candès, 2019). On 2023-2024, which
neither the models nor the calibration see, coverage went from 62% to 79%; the band is 1.34 times
wider on each side in ratio terms. The served model refits on every season with salaries and keeps
the scale from the held-out fit. Coverage is still uneven by group (68% for designated hitters, 88%
for first basemen and starting pitchers): one scale for all groups is a known simplification.

**D39. MLB pages use common team codes and explain deferred salaries.** Retrosheet's club codes
(LAN, SLN, NYN, TBA) confuse readers who know LAD, STL, NYM and TB. The API maps them for display
only; stored rows and salary matching keep Retrosheet's codes, because that is what the source
files and the salary match were built on. Shohei Ohtani's 10-year, $700M contract pays $2M a season
through 2033 and defers $68M a season to 2034-2043, so "Paid $2.0M" is correct but reads like a
bug. A short note on his profile says so (`SALARY_NOTES` in `mlb/reference.py`). The verdict still
uses the $2M actually paid that season.

**D40. Faster feature building instead of precomputed valuations.** Precomputing every player's
valuation during the daily refresh was the first idea for slow profile pages. Measuring first showed
it was not needed: live warm requests take 0.7-1.1 s, and the 15 s cold model load already happens
in the startup warm-up (D27). The real waste was in `features_as_of`, which copied every game up to
the cutoff (534,000 rows) on each request and then used only the window and the 365 days before it.
It now copies just that range, and a player's first season (for experience) is looked up
separately. Outputs are identical to the old code in seven cases, including custom windows and
playoffs. Median of 7 calls, three runs, on a quiet Windows laptop with the full
2010-11 to 2026-27 logs: one player's season-to-date features went from 422-576 ms to 278-340 ms,
and the whole league's (the daily snapshot job's case) from 1.7-3.0 s to 1.0-1.2 s.

**D21. Name and brand:** "ValYou" in text, lowercase "valyou" wordmark beside a small rising-line
mark in the cobalt accent, descriptor "Player valuation for the NBA, NFL and MLB". Each league has
its own navigation; the NBA's is Overview / Players / Off-season / Compare / Scenario Lab / Models &
Data. (Until D37 the wordmark had a teal "you" and the descriptor was "NBA player valuation".)
