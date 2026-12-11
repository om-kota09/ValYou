import { useQuery } from '@tanstack/react-query'
import { Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { apiGet } from '../../lib/api'
import { date, money, num, pct } from '../../lib/format'
import { JOB_LABEL, useMlbMeta } from '../../lib/mlb'
import { MlbUnavailable } from './MlbOverview'

interface Shrink {
  k: number
  reliability_half: number
  n_half: number
  sigma: number
  pairs: number
}
interface PositionFit {
  position: string
  season: number
  mean_runs_per_pa: number
  replacement_runs_per_pa: number
  budget: number
  floor: number
  pool: number
  with_salary: number
  budget_basis: string
}
interface ModelsResponse {
  data_version: string
  built_at: string
  latest_season: number
  last_salary_season: number
  notice: string
  metrics: {
    shrinkage: Record<string, Shrink>
    shrinkage_fit_seasons: [number, number]
    positions: PositionFit[]
    salary_match: { rows: number; exact: number; team: number; similar: number; unmatched: number; match_rate: number }
    payroll: Record<string, number>
    market: {
      train_seasons: [number, number]
      test_seasons: [number, number]
      n_train: number
      n_test: number
      mae: number
      baseline_mae: number
      median_salary_test: number
      improvement_vs_baseline: number | null
      interval_80_coverage: number
      interval_80_coverage_uncalibrated?: number
      interval_scale?: number
      calibration_seasons?: [number, number]
      n_calibration?: number
      baseline: string
      by_group: Record<string, { n: number; mae: number; baseline_mae: number; interval_80_coverage?: number }>
    }
  }
  rules: { valued_positions: string[]; starters: Record<string, number | string>; min_pa: number; min_bf: Record<string, number> }
  sources: { key: string; title: string; homepage: string; license: string; files: number }[]
}

const SKILL_LABEL: Record<string, string> = { BAT: 'Hitters', SP: 'Starting pitchers', RP: 'Relief pitchers' }
const count = (n: number) => n.toLocaleString('en-US')

export default function MlbModels() {
  const meta = useMlbMeta()
  const q = useQuery({
    queryKey: ['mlb-models'],
    queryFn: ({ signal }) => apiGet<ModelsResponse>('/mlb/models', undefined, signal),
    enabled: meta.data?.available === true,
  })
  if (meta.data && !meta.data.available) return <MlbUnavailable reason={meta.data.reason} />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return <Loading rows={8} />
  const d = q.data
  const m = d.metrics.market
  const fitSeason = d.last_salary_season
  const fits = d.metrics.positions.filter((p) => p.season === fitSeason)
  const sm = d.metrics.salary_match
  return (
    <div className="space-y-5">
      <PageHeader eyebrow="MLB · Models & Data" title="How the MLB numbers are made">
        Two models. Value splits what a position or pitching role was paid by runs above a replacement player, measured from every plate appearance. The market estimate predicts a player&apos;s salary from his previous two seasons.
      </PageHeader>

      <Card title="Value: runs above replacement" subtitle={`Hitters by fielding position, pitchers by role · shrinkage fitted on ${d.metrics.shrinkage_fit_seasons[0]}–${d.metrics.shrinkage_fit_seasons[1]}, leaving out 2020`}>
        <ol className="list-decimal space-y-2 pl-5 text-[14px] leading-relaxed">
          <li>From each season&apos;s Retrosheet play-by-play, measure run expectancy: the average runs scored from each of the 24 base-out states to the end of the inning.</li>
          <li>Score every plate appearance by the runs it scored plus the change in run expectancy (RE24). The batter gets that value and the pitcher its negative.</li>
          <li>Shrink each player&apos;s runs per plate appearance toward the league average. The amount comes from how well his odd plate appearances predict his even ones.</li>
          <li>Replacement level is the pooled rate of the players beyond each group&apos;s regulars: 30 per infield position and catcher, 90 outfielders, 15 designated hitters before 2022 and 30 after, 150 starters and 240 relievers.</li>
          <li>Each group&apos;s budget is what its players were paid that season (a salary counts toward the job a player mainly did). Every player gets the group&apos;s low-end salary, and the rest is split by runs above replacement. Two-way players are valued for both jobs.</li>
        </ol>
        <div className="table-wrap mt-5" tabIndex={0}>
          <table className="data">
            <caption className="sr-only">Shrinkage fit by skill</caption>
            <thead>
              <tr>
                <th scope="col">Skill</th>
                <th scope="col" className="r">
                  Split-half reliability
                </th>
                <th scope="col" className="r">
                  PA per half
                </th>
                <th scope="col" className="r">
                  Shrinkage k (PA)
                </th>
                <th scope="col" className="r">
                  Run sd per PA
                </th>
                <th scope="col" className="r">
                  Player-seasons
                </th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(d.metrics.shrinkage).map(([k, s]) => (
                <tr key={k}>
                  <td className="font-medium">{SKILL_LABEL[k] ?? k}</td>
                  <td className="r figure">{num(s.reliability_half, 2)}</td>
                  <td className="r figure">{num(s.n_half, 0)}</td>
                  <td className="r figure">{num(s.k, 0)}</td>
                  <td className="r figure">{num(s.sigma, 3)}</td>
                  <td className="r figure">{count(s.pairs)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {fits.length > 0 && (
          <div className="table-wrap mt-5" tabIndex={0}>
            <table className="data">
              <caption className="pb-2 text-left text-[13px] text-muted">Group budgets, {fitSeason} (the last season with salaries)</caption>
              <thead>
                <tr>
                  <th scope="col">Group</th>
                  <th scope="col" className="r">
                    Players valued
                  </th>
                  <th scope="col" className="r">
                    With a salary
                  </th>
                  <th scope="col" className="r">
                    Budget
                  </th>
                  <th scope="col" className="r">
                    Low-end salary
                  </th>
                  <th scope="col" className="r">
                    Runs/PA avg
                  </th>
                  <th scope="col" className="r">
                    Replacement
                  </th>
                </tr>
              </thead>
              <tbody>
                {fits.map((p) => (
                  <tr key={p.position}>
                    <td className="font-medium">{JOB_LABEL[p.position] ?? p.position}</td>
                    <td className="r figure">{p.pool}</td>
                    <td className="r figure">{p.with_salary}</td>
                    <td className="r figure">{money(p.budget)}</td>
                    <td className="r figure">{money(p.floor)}</td>
                    <td className="r figure">{num(p.mean_runs_per_pa, 3, { signed: true })}</td>
                    <td className="r figure">{num(p.replacement_runs_per_pa, 3, { signed: true })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Market estimate: LightGBM on payroll share" subtitle={`Trained on ${m.train_seasons[0]}–${m.train_seasons[1]} (${count(m.n_train)} player-seasons), ${m.calibration_seasons && m.n_calibration ? `range calibrated on ${m.calibration_seasons[0]}–${m.calibration_seasons[1]} (${count(m.n_calibration)}), ` : ''}tested on ${m.test_seasons[0]}–${m.test_seasons[1]} (${count(m.n_test)})`}>
        <p className="max-w-[72ch] text-[14px] leading-relaxed">
          Predicts a player&apos;s share of the league&apos;s total salaries from his previous two seasons&apos; playing time, runs added and box-score lines, plus his position or role, age and years since his debut. Years since debut matters most in baseball: players earn close to the minimum until arbitration and free agency. Three quantile models give the median and an 80% range. The range is then calibrated: the last two training seasons are held back, and the range is widened until 80% of those salaries fall inside it (conformalized quantile regression). After testing, the served model is refit on every season with salaries.
        </p>
        <dl className="mt-5 grid grid-cols-1 gap-5 sm:grid-cols-3">
          <div>
            <dt className="label">Mean error, test seasons</dt>
            <dd className="figure mt-1 text-[24px]">{money(m.mae)}</dd>
            <dd className="mt-1 text-[12.5px] text-muted">Median test salary {money(m.median_salary_test)}</dd>
          </div>
          <div>
            <dt className="label">Baseline error</dt>
            <dd className="figure mt-1 text-[24px]">{money(m.baseline_mae)}</dd>
            <dd className="mt-1 text-[12.5px] text-muted">
              {m.baseline}
              {m.improvement_vs_baseline !== null ? `; the model is ${pct(m.improvement_vs_baseline, 0)} better` : ''}
            </dd>
          </div>
          <div>
            <dt className="label">80% range coverage</dt>
            <dd className="figure mt-1 text-[24px]">{pct(m.interval_80_coverage, 0)}</dd>
            <dd className="mt-1 text-[12.5px] text-muted">
              Share of test salaries inside the range
              {m.interval_80_coverage_uncalibrated !== undefined
                ? `; ${pct(m.interval_80_coverage_uncalibrated, 0)} before calibration`
                : ''}
            </dd>
          </div>
        </dl>
        <div className="table-wrap mt-5" tabIndex={0}>
          <table className="data">
            <caption className="sr-only">Market model error by group</caption>
            <thead>
              <tr>
                <th scope="col">Group</th>
                <th scope="col" className="r">
                  Test player-seasons
                </th>
                <th scope="col" className="r">
                  Model error
                </th>
                <th scope="col" className="r">
                  Baseline error
                </th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(m.by_group).map(([g, e]) => (
                <tr key={g}>
                  <td className="font-medium">{JOB_LABEL[g] ?? g}</td>
                  <td className="r figure">{count(e.n)}</td>
                  <td className="r figure">{money(e.mae)}</td>
                  <td className="r figure">{money(e.baseline_mae)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Salary matching" subtitle="The salary file has names and teams, not ids">
        <p className="max-w-[72ch] text-[14px] leading-relaxed">
          Each salary row is matched to a Retrosheet player-season by exact name within the season, then by name and team, then by the most similar name on that team (the file drops some accented letters). {pct(sm.match_rate, 1)} of {count(sm.rows)} salary rows matched: {count(sm.exact)} exactly, {count(sm.team)} by team, {count(sm.similar)} by similar name. The largest of the {count(sm.unmatched)} unmatched rows belong to players who missed the whole season (Justin Verlander in 2021, Stephen Strasburg in 2023 and 2024), so there is no Retrosheet line to attach them to.
        </p>
      </Card>

      <Card title="Limits" subtitle="What these numbers do not capture">
        <ul className="list-disc space-y-2 pl-5 text-[14px] leading-relaxed">
          <li>Fielding and baserunning are not counted, so a great defender is valued only for his hitting. Valuing hitters within their position offsets part of this: a shortstop is compared with shortstops.</li>
          <li>Run values are not adjusted for ballpark or league.</li>
          <li>A pitcher is charged for every run scored on his plate appearances, including those his fielders could have prevented.</li>
          <li>Salaries end in {d.last_salary_season}. Later seasons carry each group&apos;s {d.last_salary_season} budget and compare value with the market estimate.</li>
        </ul>
      </Card>

      <Card title="Sources" subtitle={`Build ${d.data_version}, made ${date(d.built_at)}`}>
        <p className="mb-4 text-[13.5px] font-medium">{d.notice}</p>
        <ul className="space-y-3 text-[14px]">
          {d.sources.map((s) => (
            <li key={s.key}>
              <a className="link font-medium" href={s.homepage} target="_blank" rel="noreferrer">
                {s.title}
              </a>
              <span className="text-muted">
                {' '}
                · {s.files} {s.files === 1 ? 'file' : 'files'}
              </span>
              <div className="text-[13px] text-muted">{s.license}</div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
