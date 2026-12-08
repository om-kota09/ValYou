import { useQuery } from '@tanstack/react-query'
import { Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { apiGet } from '../../lib/api'
import { date, money, num, pct } from '../../lib/format'
import { NflUnavailable } from './NflOverview'
import { useNflMeta } from '../../lib/nfl'

interface Shrink {
  k: number
  reliability_half: number
  n_half: number
  sigma: number
  pairs: number
}
interface GroupEval {
  n: number
  mae_cap_share: number
  baseline_mae_cap_share: number
}
interface PositionFit {
  position: string
  season: number
  mean_epa_per_play: number
  replacement_epa_per_play: number
  budget: number
  floor: number
  pool: number
  with_cap: number
}
interface ModelsResponse {
  data_version: string
  built_at: string
  latest_season: number
  latest_week: number | null
  metrics: {
    shrinkage: Record<string, Shrink>
    shrinkage_fit_seasons: [number, number]
    positions: PositionFit[]
    market: {
      train_seasons: [number, number]
      test_seasons: [number, number]
      n_train: number
      n_test: number
      mae_cap_share: number
      baseline_mae_cap_share: number
      improvement_vs_baseline: number | null
      interval_80_coverage: number
      baseline: string
      by_group: Record<string, GroupEval>
    }
  }
  rules: { valued_positions: string[]; starters: Record<string, number>; min_plays: Record<string, number>; salary_cap: Record<string, number> }
  sources: { key: string; title: string; homepage: string; license: string; files: number }[]
  retrieved: { source: string; file: string; sha256: string; retrieved_at: string }[]
}

const GROUP_LABEL: Record<string, string> = { OL: 'Offensive line', DL: 'Defensive line', LB: 'Linebackers', DB: 'Defensive backs', ST: 'Specialists' }

export default function NflModels() {
  const meta = useNflMeta()
  const q = useQuery({
    queryKey: ['nfl-models'],
    queryFn: ({ signal }) => apiGet<ModelsResponse>('/nfl/models', undefined, signal),
    enabled: meta.data?.available === true,
  })
  if (meta.data && !meta.data.available) return <NflUnavailable reason={meta.data.reason} />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return <Loading rows={8} />
  const d = q.data
  const m = d.metrics.market
  const latestFits = d.metrics.positions.filter((p) => p.season === d.latest_season)
  return (
    <div className="space-y-5">
      <PageHeader eyebrow="NFL · Models & Data" title="How the NFL numbers are made">
        Two models. Value splits what a position is paid by expected points added above a replacement player. The market estimate predicts a player&apos;s cap hit from last season&apos;s evidence.
      </PageHeader>

      <Card title="Value: expected points added above replacement" subtitle={`Quarterbacks, running backs, wide receivers and tight ends · shrinkage fitted on ${d.metrics.shrinkage_fit_seasons[0]}–${d.metrics.shrinkage_fit_seasons[1]}`}>
        <ol className="list-decimal space-y-2 pl-5 text-[14px] leading-relaxed">
          <li>Credit each player with plays and expected points added (EPA): a quarterback gets dropbacks, sacks and carries; other skill players get carries and targets.</li>
          <li>Shrink EPA per play toward the position average. The amount comes from how well a player&apos;s odd weeks predict his even weeks.</li>
          <li>Replacement level is the pooled EPA per play of the backups beyond each position&apos;s starter count (32 quarterbacks, 32 running backs, 96 receivers, 32 tight ends).</li>
          <li>Points above replacement are scaled to a full season, so a season in progress is on the same footing as a finished one.</li>
          <li>The position&apos;s budget is what the league paid the players in its pool that season. Each player gets the position&apos;s low-end cap hit, and the rest is split by points above replacement. The 80% range comes from the play-to-play noise in EPA.</li>
        </ol>
        <div className="table-wrap mt-5" tabIndex={0}>
          <table className="data">
            <caption className="sr-only">Shrinkage fit by position</caption>
            <thead>
              <tr>
                <th scope="col">Position</th>
                <th scope="col" className="r">Split-half reliability</th>
                <th scope="col" className="r">Plays per half</th>
                <th scope="col" className="r">Shrinkage k (plays)</th>
                <th scope="col" className="r">EPA sd per play</th>
                <th scope="col" className="r">Player-seasons</th>
                <th scope="col" className="r">Starters</th>
                <th scope="col" className="r">Min. plays</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(d.metrics.shrinkage).map(([p, s]) => (
                <tr key={p}>
                  <td className="font-medium">{p}</td>
                  <td className="r figure">{num(s.reliability_half, 2)}</td>
                  <td className="r figure">{num(s.n_half, 0)}</td>
                  <td className="r figure">{num(s.k, 0)}</td>
                  <td className="r figure">{num(s.sigma, 2)}</td>
                  <td className="r figure">{s.pairs.toLocaleString('en-US')}</td>
                  <td className="r figure">{d.rules.starters[p]}</td>
                  <td className="r figure">{d.rules.min_plays[p]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {latestFits.length > 0 && (
          <div className="table-wrap mt-5" tabIndex={0}>
            <table className="data">
              <caption className="pb-2 text-left text-[13px] text-muted">Position budgets, {d.latest_season}</caption>
              <thead>
                <tr>
                  <th scope="col">Position</th>
                  <th scope="col" className="r">Players valued</th>
                  <th scope="col" className="r">With a cap hit</th>
                  <th scope="col" className="r">Budget</th>
                  <th scope="col" className="r">Low-end cap hit</th>
                  <th scope="col" className="r">Mean EPA/play</th>
                  <th scope="col" className="r">Replacement EPA/play</th>
                </tr>
              </thead>
              <tbody>
                {latestFits.map((p) => (
                  <tr key={p.position}>
                    <td className="font-medium">{p.position}</td>
                    <td className="r figure">{p.pool}</td>
                    <td className="r figure">{p.with_cap}</td>
                    <td className="r figure">{money(p.budget)}</td>
                    <td className="r figure">{money(p.floor)}</td>
                    <td className="r figure">{num(p.mean_epa_per_play, 3, { signed: true })}</td>
                    <td className="r figure">{num(p.replacement_epa_per_play, 3, { signed: true })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Market estimate: LightGBM on cap share" subtitle={`Trained on ${m.train_seasons[0]}–${m.train_seasons[1]} (${m.n_train.toLocaleString('en-US')} player-seasons), tested on ${m.test_seasons[0]}–${m.test_seasons[1]} (${m.n_test.toLocaleString('en-US')})`}>
        <p className="max-w-[72ch] text-[14px] leading-relaxed">
          Predicts the share of the salary cap a player&apos;s cap hit takes, from the previous season&apos;s snaps, games and box-score stats, plus position group, age, experience and draft slot. Three quantile models give the median and an 80% range. Every position is covered, including the line, the defense and specialists. After testing, the served model is refit on every complete season.
        </p>
        <dl className="mt-5 grid grid-cols-1 gap-5 sm:grid-cols-3">
          <div>
            <dt className="label">Mean error, test seasons</dt>
            <dd className="figure mt-1 text-[24px]">{pct(m.mae_cap_share, 2)} of the cap</dd>
          </div>
          <div>
            <dt className="label">Baseline error</dt>
            <dd className="figure mt-1 text-[24px]">{pct(m.baseline_mae_cap_share, 2)} of the cap</dd>
            <dd className="mt-1 text-[12.5px] text-muted">{m.baseline}{m.improvement_vs_baseline !== null ? `; the model is ${pct(m.improvement_vs_baseline, 0)} better` : ''}</dd>
          </div>
          <div>
            <dt className="label">80% range coverage</dt>
            <dd className="figure mt-1 text-[24px]">{pct(m.interval_80_coverage, 0)}</dd>
            <dd className="mt-1 text-[12.5px] text-muted">Share of test cap hits inside the range</dd>
          </div>
        </dl>
        <div className="table-wrap mt-5" tabIndex={0}>
          <table className="data">
            <caption className="sr-only">Market model error by position group</caption>
            <thead>
              <tr>
                <th scope="col">Position group</th>
                <th scope="col" className="r">Test player-seasons</th>
                <th scope="col" className="r">Model error</th>
                <th scope="col" className="r">Baseline error</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(m.by_group).map(([g, e]) => (
                <tr key={g}>
                  <td className="font-medium">{GROUP_LABEL[g] ?? g}</td>
                  <td className="r figure">{e.n.toLocaleString('en-US')}</td>
                  <td className="r figure">{pct(e.mae_cap_share, 2)}</td>
                  <td className="r figure">{pct(e.baseline_mae_cap_share, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Limits" subtitle="What these numbers do not capture">
        <ul className="list-disc space-y-2 pl-5 text-[14px] leading-relaxed">
          <li>Expected points added credits the ball carrier and the target. Blocking, route running that draws coverage away and pass protection are not measured, so linemen, defenders and specialists get a market estimate but no value.</li>
          <li>A team&apos;s quarterback and scheme shape his receivers&apos; EPA. The model does not separate them.</li>
          <li>Cap hits include signing-bonus proration, so a cap hit is not the same as cash paid that year.</li>
          <li>OverTheCap&apos;s contract file is the only pay source; a player missing from it has no cap hit.</li>
        </ul>
      </Card>

      <Card title="Salary caps" subtitle="League-announced cap per team, which is the basis for cap share">
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-[13.5px]">
          {Object.entries(d.rules.salary_cap).map(([y, c]) => (
            <span key={y} className="tnum">
              <span className="text-muted">{y}</span> {money(c)}
            </span>
          ))}
        </div>
      </Card>

      <Card title="Sources" subtitle={`Build ${d.data_version}, made ${date(d.built_at)}`}>
        <ul className="space-y-3 text-[14px]">
          {d.sources.map((s) => (
            <li key={s.key}>
              <a className="link font-medium" href={s.homepage} target="_blank" rel="noreferrer">
                {s.title}
              </a>
              <span className="text-muted"> · {s.files} {s.files === 1 ? 'file' : 'files'}</span>
              <div className="text-[13px] text-muted">{s.license}</div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
