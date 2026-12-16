import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, Rectangle, ResponsiveContainer, Tooltip, XAxis, YAxis, type BarShapeProps, type LegendPayload } from 'recharts'
import { useMeta } from '../lib/meta'
import { useTitle } from '../lib/title'
import { ChartTip } from '../components/charts'
import { PlayerSearch } from '../components/PlayerSearch'
import { Card, ErrorState, Loading, Notice, PageHeader, Segmented, Verdict } from '../components/ui'
import { apiGet, type PlayerInfo, type PlayersResponse, type Valuation } from '../lib/api'
import { AXIS_TICK } from '../lib/chartStyle'
import { date, FEATURE_SHORT, money, moneyAxis, niceTicks, num, pct, WINDOW_LABELS } from '../lib/format'
import { TYPICAL, WORTH, likely } from '../lib/words'

interface CompareResponse {
  as_of: string
  season: string | null
  window: string
  aligned_model_versions: boolean
  players: ({ player_id: number; ok: true; valuation: Valuation } | { player_id: number; ok: false; name: string | null; reason: string })[]
}

const WINDOWS = ['last_30_days', 'season_to_date', 'season'] as const

interface ChartRow {
  name: string
  full: string
  value: number
  lo: number | null
  hi: number | null
  salary: number | null
  market: number | null
  v: Valuation
}

// Legend entries in the same order as the bars, not alphabetical.
const LEGEND_ORDER: Record<string, number> = { value: 0, salary: 1, market: 2 }

/** Surname only, cut to `max` characters so every player keeps a readable tick on a phone. */
function surname(full: string, max: number): string {
  const last = full.split(' ').slice(-1)[0] ?? full
  return last.length > max ? `${last.slice(0, max - 1)}…` : last
}

/** The worth bar plus a whisker from the low to the high end of its likely range. */
function WorthBar(props: BarShapeProps) {
  const { x, y, width, height, fill } = props
  const r = props.payload as ChartRow | undefined
  let whisker = null
  if (r && r.lo !== null && r.hi !== null && r.value > 0 && height > 0) {
    // The bar runs from 0 (its bottom edge) to the estimate (its top edge), so the scale is linear in between.
    const bottom = y + height
    const at = (d: number) => bottom - (Math.max(0, d) / r.value) * height
    const cx = x + width / 2
    const cap = Math.min(6, width / 3)
    const lines = (
      <>
        <line x1={cx} x2={cx} y1={at(r.hi)} y2={at(r.lo)} />
        <line x1={cx - cap} x2={cx + cap} y1={at(r.hi)} y2={at(r.hi)} />
        <line x1={cx - cap} x2={cx + cap} y1={at(r.lo)} y2={at(r.lo)} />
      </>
    )
    whisker = (
      <g data-testid="range-whisker" strokeLinecap="round">
        {/* A surface-coloured halo keeps the whisker readable where it crosses its own bar. */}
        <g stroke="var(--surface)" strokeWidth={4}>
          {lines}
        </g>
        <g stroke="var(--chart-1)" strokeWidth={2}>
          {lines}
        </g>
      </g>
    )
  }
  return (
    <g>
      <Rectangle x={x} y={y} width={width} height={height} fill={fill} />
      {whisker}
    </g>
  )
}

function CompareTip({ active, row }: { active?: boolean; row?: ChartRow }) {
  if (!active || !row) return null
  const v = row.v
  return (
    <ChartTip>
      <div className="font-semibold">{row.full}</div>
      <div className="tnum">
        {WORTH} {money(row.value)} {row.lo !== null && row.hi !== null && <span className="text-muted">({likely(row.lo, row.hi)})</span>}
      </div>
      <div className="tnum">Paid {row.salary === null ? <span className="text-muted">not known</span> : money(row.salary)}</div>
      <div className="tnum">
        {TYPICAL} {row.market === null ? '—' : money(row.market)}
      </div>
      <div>{v.salary.amount === null ? <Verdict worth={v.value.estimate} against={v.market?.estimate} basis="typical" /> : <Verdict worth={v.value.estimate} against={v.salary.amount} basis="pay" />}</div>
    </ChartTip>
  )
}

const feature = (f: string | undefined) => (f ? (FEATURE_SHORT[f] ?? f) : '—')

export default function Compare() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const ids = (sp.get('ids') ?? '').split(',').filter(Boolean).map(Number)
  const season = sp.get('season') ?? meta.data?.default_season ?? ''
  const window = (sp.get('window') ?? 'season_to_date') as (typeof WINDOWS)[number]
  const seasonMeta = meta.data?.seasons.find((s) => s.id === season)
  const asOf = sp.get('as_of') ?? seasonMeta?.end ?? null
  const set = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') n.delete(k)
      else n.set(k, v)
    }
    setSp(n, { replace: true })
  }
  const q = useQuery({
    queryKey: ['compare', ids.join(','), season, window, asOf],
    queryFn: ({ signal }) => apiGet<CompareResponse>('/comparisons', { ids: ids.join(','), season, window, as_of: asOf }, signal),
    enabled: ids.length >= 2 && !!season && !!asOf,
    placeholderData: keepPreviousData,
  })
  // Suggestions while fewer than two players are chosen: the season's highest estimated values.
  const top = useQuery({
    queryKey: ['players', 'compare-suggestions', season],
    queryFn: ({ signal }) => apiGet<PlayersResponse>('/players', { season, sort: 'value', order: 'desc', min_games: 20, page_size: 8 }, signal),
    enabled: ids.length < 2 && !!season,
  })
  // Chip names share the profile's cache key, so a player opened from a profile is already cached.
  // Width of the chart, so x-axis names can be cut to fit their slot (four players on a 320px phone).
  const [chartWidth, setChartWidth] = useState(0)
  const infos = useQueries({
    queries: ids.map((id) => ({ queryKey: ['player', id], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet<PlayerInfo>(`/players/${id}`, undefined, signal) })),
  })
  const nameOf = (id: number, i: number): string => {
    const known = infos[i]?.data?.name
    if (known) return known
    const p = q.data?.players.find((x) => x.player_id === id)
    if (p) return p.ok ? p.valuation.player.name : (p.name ?? `Player ${id}`)
    return `Player ${id}`
  }
  // The tab names the chosen players once their names have loaded: 'Jokic vs Embiid · Compare · ValYou'.
  const named = ids.length > 0 && infos.every((r) => r.data?.name)
  useTitle(named ? ids.map((id, i) => surname(nameOf(id, i), 40)).join(' vs ') : null, 'Compare')
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={5} />
  const suggestions = (top.data?.items ?? []).filter((r) => !ids.includes(r.player_id))
  const oks = (q.data?.players ?? []).filter((p): p is { player_id: number; ok: true; valuation: Valuation } => p.ok)
  const fails = (q.data?.players ?? []).filter((p): p is { player_id: number; ok: false; name: string | null; reason: string } => !p.ok)
  // About 7px per character at the axis font size; 78px goes to the y axis and margins.
  const nameMax = chartWidth > 0 && oks.length > 0 ? Math.max(4, Math.min(10, Math.floor((chartWidth - 78) / oks.length / 7.5))) : 10
  const chart: ChartRow[] = oks.map((p) => ({
    name: surname(p.valuation.player.name, nameMax),
    full: p.valuation.player.name,
    value: p.valuation.value.estimate,
    lo: p.valuation.value.lo ?? null,
    hi: p.valuation.value.hi ?? null,
    salary: p.valuation.salary.amount,
    market: p.valuation.market?.estimate ?? null,
    v: p.valuation,
  }))
  // The y axis must reach the top of every likely range, or a whisker would run off the plot.
  const yAxis = niceTicks(Math.max(1, ...chart.flatMap((r) => [r.value, r.hi ?? 0, r.salary ?? 0, r.market ?? 0])))
  const chartLabel = chart
    .map((r) => `${r.full} worth ${money(r.value)}${r.salary !== null ? ` vs paid ${money(r.salary)}` : r.market !== null ? ` vs typical pay ${money(r.market)}` : ''}`)
    .join('; ')
  const rows: [string, (v: Valuation) => React.ReactNode][] = [
    [WORTH, (v) => <>{money(v.value.estimate)} <span className="text-muted">({likely(v.value.lo, v.value.hi)})</span></>],
    ['Paid', (v) => (v.salary.amount === null ? <span className="text-muted">not known</span> : money(v.salary.amount))],
    ['Verdict', (v) => (v.salary.amount === null ? <Verdict worth={v.value.estimate} against={v.market?.estimate} basis="typical" /> : <Verdict worth={v.value.estimate} against={v.salary.amount} basis="pay" />)],
    [TYPICAL, (v) => (v.market ? money(v.market.estimate) : '—')],
    ['Impact (points per 100 possessions vs average)', (v) => num(v.contribution.estimate, 1, { signed: true })],
    ['Games · minutes counted', (v) => `${v.evidence.games} · ${num(v.evidence.minutes, 0)}`],
    ['Expected minutes per game', (v) => num(v.value.expected_mpg, 1)],
    ['Expected availability', (v) => pct(v.value.expected_availability, 0)],
    ['Team games / pace', (v) => `${v.assumptions.team_games} · ${num(v.assumptions.pace, 1)}`],
    ['Blended pts /100', (v) => num(v.evidence.blended.pts_100, 1)],
    ['Blended TS%', (v) => pct(v.evidence.blended.ts_pct)],
    ['Blended ast /100', (v) => num(v.evidence.blended.ast_100, 1)],
    ['Blended on-court +/- /100', (v) => num(v.evidence.blended.pm_100, 1, { signed: true })],
    ['Top positive driver', (v) => feature(v.contribution.drivers?.top_positive[0]?.feature)],
    ['Top negative driver', (v) => feature(v.contribution.drivers?.top_negative[0]?.feature)],
  ]
  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Compare" title="Compare players side by side">
        Two to four players on the same season, cutoff, observation window and model versions.
      </PageHeader>
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[220px] flex-1">
            <span className="label block">Add player ({ids.length}/4)</span>
            <div className="mt-1">{ids.length < 4 ? <PlayerSearch exclude={ids} onSelect={(h) => set({ ids: [...ids, h.id].join(',') })} /> : <div className="text-[13px] text-muted">Maximum of four players.</div>}</div>
          </div>
          <div>
            <label htmlFor="cmp-season" className="label block">
              Season
            </label>
            <select id="cmp-season" className="input mt-1" value={season} onChange={(e) => set({ season: e.target.value, as_of: null })}>
              {[...meta.data.seasons].reverse().map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="cmp-asof" className="label block">
              Cutoff
            </label>
            <input id="cmp-asof" type="date" className="input mt-1" min={seasonMeta?.start} max={seasonMeta?.end} value={asOf ?? ''} onChange={(e) => set({ as_of: e.target.value || null })} />
          </div>
          <div>
            <span className="label block">Window</span>
            <div className="mt-1">
              <Segmented label="Window" value={window} onChange={(w) => set({ window: w })} options={WINDOWS.map((w) => ({ value: w, label: WINDOW_LABELS[w] }))} />
            </div>
          </div>
        </div>
        {ids.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {ids.map((id, i) => {
              const label = nameOf(id, i)
              return (
                <span key={id} className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 py-1 pl-3 pr-1 text-[13px]">
                  {label}
                  <button aria-label={`Remove ${label}`} className="rounded-full p-0.5 hover:bg-border" onClick={() => set({ ids: ids.filter((x) => x !== id).join(',') || null })}>
                    <X size={13} aria-hidden />
                  </button>
                </span>
              )
            })}
          </div>
        )}
      </Card>
      {ids.length < 2 && (
        <Card title={ids.length === 1 ? `Compare ${nameOf(ids[0], 0)} with…` : 'Add at least two players'} subtitle={`Search above, or start from the highest estimated values in ${season}. Comparisons align every player on the same cutoff and model.`}>
          {suggestions.length === 0 ? (
            top.isLoading ? <Loading rows={2} /> : null
          ) : (
            <div className="flex flex-wrap gap-2">
              {ids.length === 0 && (
                <button className="btn btn-primary" onClick={() => set({ ids: suggestions.slice(0, 3).map((r) => r.player_id).join(',') })}>
                  Compare the top 3
                </button>
              )}
              {suggestions.map((r) => (
                <button key={r.player_id} className="btn" aria-label={`Add ${r.name}`} onClick={() => set({ ids: [...ids, r.player_id].join(',') })}>
                  {r.name} <span className="text-muted">{money(r.value)}</span>
                </button>
              ))}
            </div>
          )}
        </Card>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {ids.length >= 2 && !q.data && q.isLoading && <Loading rows={6} />}
      {q.data && ids.length >= 2 && (
        <>
          {fails.map((f) => (
            <Notice key={f.player_id}>
              {f.name ?? `Player ${f.player_id}`}: {f.reason}
            </Notice>
          ))}
          {!q.data.aligned_model_versions && <Notice>Players were valued with different model versions.</Notice>}
          {oks.length > 0 && (
            <Card title={`Worth, pay and typical pay · ${season} as of ${date(q.data.as_of)}`} subtitle="The thin line on each worth bar shows its likely range.">
              <div className="h-[300px] w-full" role="img" aria-label={`${chartLabel}.`}>
                <ResponsiveContainer width="100%" height="100%" onResize={(w) => setChartWidth(w)}>
                  <BarChart accessibilityLayer={false} data={chart} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis dataKey="name" interval={0} tick={AXIS_TICK} />
                    <YAxis domain={[0, yAxis.top]} ticks={yAxis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} width={62} />
                    <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => <CompareTip active={active} row={payload?.[0]?.payload as ChartRow | undefined} />} />
                    <Legend wrapperStyle={{ fontSize: 12 }} itemSorter={(item: LegendPayload) => LEGEND_ORDER[String(item.dataKey)] ?? 9} />
                    <Bar dataKey="value" name="Worth" fill="var(--chart-1)" isAnimationActive={false} shape={WorthBar} />
                    <Bar dataKey="salary" name="Paid" fill="var(--chart-3)" isAnimationActive={false} />
                    <Bar dataKey="market" name="Typical pay" fill="var(--chart-2)" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}
          {oks.length > 0 && (
            <Card title="Side by side">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Measure</th>
                      {oks.map((p) => (
                        <th key={p.player_id} scope="col" className="r">
                          <Link to={`/nba/players/${p.player_id}?season=${season}`} className="hover:underline">
                            {p.valuation.player.name}
                          </Link>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(([label, f]) => (
                      <tr key={label}>
                        <td>{label}</td>
                        {oks.map((p) => (
                          <td key={p.player_id} className="r">
                            {f(p.valuation)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
