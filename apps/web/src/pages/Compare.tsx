import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ErrorBar, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useMeta } from '../lib/meta'
import { PlayerSearch } from '../components/PlayerSearch'
import { Card, Delta, ErrorState, Loading, Notice, Segmented } from '../components/ui'
import { apiGet, type PlayersResponse, type Valuation } from '../lib/api'
import { date, money, num, pct, WINDOW_LABELS } from '../lib/format'

interface CompareResponse {
  as_of: string
  season: string | null
  window: string
  aligned_model_versions: boolean
  players: ({ player_id: number; ok: true; valuation: Valuation } | { player_id: number; ok: false; name: string | null; reason: string })[]
}

const WINDOWS = ['last_30_days', 'season_to_date', 'season'] as const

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
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={5} />
  const suggestions = (top.data?.items ?? []).filter((r) => !ids.includes(r.player_id))
  const oks = (q.data?.players ?? []).filter((p): p is { player_id: number; ok: true; valuation: Valuation } => p.ok)
  const fails = (q.data?.players ?? []).filter((p): p is { player_id: number; ok: false; name: string | null; reason: string } => !p.ok)
  const chart = oks.map((p) => ({
    name: p.valuation.player.name.split(' ').slice(-1)[0],
    full: p.valuation.player.name,
    value: p.valuation.value.estimate,
    err: [p.valuation.value.estimate - p.valuation.value.lo, p.valuation.value.hi - p.valuation.value.estimate],
    salary: p.valuation.salary.amount,
    market: p.valuation.market?.estimate ?? null,
  }))
  const rows: [string, (v: Valuation) => React.ReactNode][] = [
    ['Team games / pace', (v) => `${v.assumptions.team_games} · ${num(v.assumptions.pace, 1)}`],
    ['Games · minutes in window', (v) => `${v.evidence.games} · ${num(v.evidence.minutes, 0)}`],
    ['Expected minutes per game', (v) => num(v.value.expected_mpg, 1)],
    ['Expected availability', (v) => pct(v.value.expected_availability, 0)],
    ['Contribution /100 poss', (v) => `${num(v.contribution.estimate, 1, { signed: true })} (${num(v.contribution.lo, 1, { signed: true })} to ${num(v.contribution.hi, 1, { signed: true })})`],
    ['Actual salary', (v) => (v.salary.amount === null ? <span className="text-muted">unavailable</span> : money(v.salary.amount))],
    ['Est. annual value', (v) => `${money(v.value.estimate)} (${money(v.value.lo)}–${money(v.value.hi)})`],
    ['Market estimate', (v) => (v.market ? `${money(v.market.estimate)} (${pct(v.market.cap_share)} of cap)` : '—')],
    ['Model-est. surplus', (v) => (v.surplus.estimate === null ? <span className="text-muted">n/a</span> : <Delta value={v.surplus.estimate} format={(x) => money(x, { signed: true })} />)],
    ['Blended pts /100', (v) => num(v.evidence.blended.pts_100, 1)],
    ['Blended TS%', (v) => pct(v.evidence.blended.ts_pct)],
    ['Blended ast /100', (v) => num(v.evidence.blended.ast_100, 1)],
    ['Blended on-court +/- /100', (v) => num(v.evidence.blended.pm_100, 1, { signed: true })],
    ['Top positive driver', (v) => v.contribution.drivers?.top_positive[0]?.feature ?? '—'],
    ['Top negative driver', (v) => v.contribution.drivers?.top_negative[0]?.feature ?? '—'],
  ]
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight">Compare</h1>
        <p className="text-[14px] text-muted">Two to four players on the same season, cutoff, window and model versions.</p>
      </div>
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
            {ids.map((id) => {
              const name = q.data?.players.find((p) => p.player_id === id)
              const label = name ? (name.ok ? name.valuation.player.name : (name.name ?? `#${id}`)) : `Player ${id}`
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
        <Card title="Add at least two players" subtitle={`Search above, or start from the highest estimated values in ${season}. Comparisons align every player on the same cutoff and model.`}>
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
            <Card title={`Value, salary and market estimate · ${season} as of ${date(q.data.as_of)}`} subtitle="Error bars show each player's 80% value range.">
              <div className="h-[300px] w-full" role="img" aria-label="Grouped bars comparing estimated value, salary and market estimate for each player.">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chart} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: 'var(--muted)', fontSize: 12 }} />
                    <YAxis tickFormatter={(v) => money(v)} tick={{ fill: 'var(--muted)', fontSize: 12 }} width={62} />
                    <Tooltip formatter={(v) => money(Number(v))} labelFormatter={(_, p) => (p?.[0]?.payload as { full?: string })?.full ?? ''} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="value" name="Est. value" fill="var(--chart-1)" isAnimationActive={false}>
                      <ErrorBar dataKey="err" stroke="var(--text)" width={6} />
                    </Bar>
                    <Bar dataKey="salary" name="Actual salary" fill="var(--chart-3)" isAnimationActive={false} />
                    <Bar dataKey="market" name="Market est." fill="var(--chart-2)" isAnimationActive={false} />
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
                          <Link to={`/players/${p.player_id}?season=${season}`} className="hover:underline">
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
