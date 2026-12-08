import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { type ReactNode, useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { useMeta } from '../lib/meta'
import { PlayerSearch } from '../components/PlayerSearch'
import { SeasonPicker } from '../components/SeasonPicker'
import { ChartTip } from '../components/charts'
import { AXIS_TICK } from '../lib/chartStyle'
import { Badge, Card, Delta, Empty, ErrorState, InfoTip, Loading, Notice, PageHeader } from '../components/ui'
import { apiGet } from '../lib/api'
import { date, money } from '../lib/format'

interface Row {
  player_id: number
  name: string
  team: string | null
  games: number
  salary: number | null
  value: number
  value_lo: number
  value_hi: number
  surplus: number | null
  contribution: number
  market_estimate: number | null
  value_vs_market: number | null
  salary_quality_flag: string | null
}

interface OverviewData {
  season: string
  snapshot_as_of: string
  previous_snapshot: string | null
  min_games: number
  pool_size: number
  eligible: number
  with_salary: number
  scatter: Row[]
  favorable: Row[]
  unfavorable: Row[]
  recent_changes: { player_id: number; name: string; team: string; prev_value: number; value: number; value_change: number; games: number; prev_games: number }[]
  salary_available: boolean
  comparison_basis: 'salary' | 'market_estimate'
  salary_note: string | null
  budget: { budget: number; basis: string; pool_size: number; baseline: number; replacement_level: number } | null
  note: string
}

function ContractTable({ rows, caption, basis }: { rows: Row[]; caption: string; basis: 'salary' | 'market_estimate' }) {
  const bySalary = basis === 'salary'
  const gapOf = (r: Row) => (bySalary ? r.surplus : r.value_vs_market) ?? 0
  const scale = Math.max(...rows.map((r) => Math.abs(gapOf(r))), 1)
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" className="w-8 r">
              #
            </th>
            <th scope="col">Player</th>
            <th scope="col" className="r">
              {bySalary ? 'Salary' : 'Market est.'}
            </th>
            <th scope="col" className="r">
              Est. value
            </th>
            <th scope="col" className="r">
              {bySalary ? 'Surplus' : 'Value − market'}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.player_id}>
              <td className="r font-mono text-[12px] text-faint">{i + 1}</td>
              <td>
                <Link className="link font-medium" to={`/players/${r.player_id}`}>
                  {r.name}
                </Link>
                <div className="flex items-center gap-1.5 text-[12px] text-muted">
                  {r.team}
                  {r.salary_quality_flag && (
                    <Badge tone="warn" title="Salary equals the prior season's amount in the source; possible copy error">
                      check salary
                    </Badge>
                  )}
                </div>
              </td>
              <td className="r font-mono text-[13px]">{money(bySalary ? r.salary : r.market_estimate)}</td>
              <td className="r font-mono text-[13px]">
                {money(r.value)}
                <div className="text-[11.5px] text-faint">
                  {money(r.value_lo)}–{money(r.value_hi)}
                </div>
              </td>
              <td className="r">
                <div className="flex items-center justify-end gap-2">
                  <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-surface-2 sm:block" aria-hidden>
                    <span className={`block h-full rounded-full ${gapOf(r) >= 0 ? 'bg-pos' : 'ml-auto bg-neg'}`} style={{ width: `${(Math.abs(gapOf(r)) / scale) * 100}%` }} />
                  </span>
                  <Delta className="font-mono text-[13px]" value={bySalary ? r.surplus : r.value_vs_market} format={(v) => money(v, { signed: true })} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Kpi({ label, children, sub }: { label: string; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0 border-border py-4 sm:px-5 sm:first:pl-0 sm:[&:not(:first-child)]:border-l">
      <div className="label">{label}</div>
      <div className="mt-2 truncate text-[22px] font-medium leading-tight tracking-[-0.02em]">{children}</div>
      {sub && <div className="mt-1 truncate text-[12.5px] text-muted">{sub}</div>}
    </div>
  )
}

export default function Overview() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const mgId = useId()
  const season = sp.get('season') ?? meta.data?.default_season ?? ''
  const asOf = sp.get('as_of')
  const minGames = Number(sp.get('min_games') ?? 20)
  const q = useQuery({
    queryKey: ['overview', season, asOf, minGames],
    queryFn: ({ signal }) => apiGet<OverviewData>('/overview', { season, as_of: asOf, min_games: minGames }, signal),
    enabled: !!season,
    placeholderData: keepPreviousData,
  })
  const set = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) n.delete(k)
      else n.set(k, v)
    }
    setSp(n)
  }
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={6} />
  const d = q.data
  const bySalary = d?.comparison_basis !== 'market_estimate'
  const xKey = bySalary ? 'salary' : 'market_estimate'
  const xLabel = bySalary ? 'Reported salary' : 'Market estimate (model)'
  const maxAxis = d ? Math.max(...d.scatter.map((r) => Math.max((bySalary ? r.salary : r.market_estimate) ?? 0, r.value)), 1) : 1
  const open = (p: unknown) => {
    const r = (p as { payload?: Row }).payload ?? (p as Row)
    if (r?.player_id) nav(`/players/${r.player_id}`)
  }
  const compared = d ? d.scatter.filter((r) => (bySalary ? r.salary : r.market_estimate) !== null) : []
  const gap = (r: Row) => (bySalary ? r.surplus : r.value_vs_market) ?? 0
  const above = compared.filter((r) => gap(r) > 0)
  const below = compared.filter((r) => gap(r) <= 0)
  const best = d?.favorable[0]
  const worst = d?.unfavorable[0]
  return (
    <div>
      <PageHeader
        eyebrow={`Overview · ${season}`}
        title="What NBA players are worth, next to what they are paid"
        below={
          <div className="max-w-md">
            <PlayerSearch onSelect={(h) => nav(`/players/${h.id}`)} placeholder="Search any player since 2010-11…" />
          </div>
        }
        fact={d ? `Snapshot ${date(d.snapshot_as_of)} · ${d.pool_size} players in the league pool · ${d.with_salary} of the ${d.eligible} with ${d.min_games}+ games have a reported salary${q.isFetching ? ' · updating…' : ''}` : undefined}
        actions={
          <>
            <SeasonPicker meta={meta.data} season={season} asOf={asOf} onChange={(s, a) => set({ season: s, as_of: a })} />
            <div>
              <label htmlFor={mgId} className="label block">
                Min. games
              </label>
              <select id={mgId} className="input mt-1" value={minGames} onChange={(e) => set({ min_games: e.target.value })}>
                {[0, 10, 20, 40, 60].map((g) => (
                  <option key={g} value={g}>
                    {g}+
                  </option>
                ))}
              </select>
            </div>
          </>
        }
      >
        Each player&apos;s on-court contribution is priced in dollars for the season and set against
        their salary and a market model&apos;s estimate, with an 80% range on every figure.
      </PageHeader>
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={8} />}
      {d && (
        <div className="space-y-8">
          {!d.salary_available && <Notice>{d.salary_note}</Notice>}
          <div className="grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="League budget" sub={d.budget ? `${d.budget.basis.replace(/_/g, ' ')} · ${d.budget.pool_size} players` : undefined}>
              <span className="figure">{d.budget ? money(d.budget.budget) : '—'}</span>
            </Kpi>
            <Kpi label={bySalary ? 'Valued above salary' : 'Valued above market'} sub={`of ${compared.length} players with ${minGames}+ games`}>
              <span className="figure">{above.length}</span>
              <span className="text-[14px] text-muted"> players</span>
            </Kpi>
            <Kpi label={bySalary ? 'Largest surplus' : 'Furthest above market'} sub={best ? <Delta value={gap(best)} format={(v) => money(v, { signed: true })} /> : undefined}>
              {best ? (
                <Link to={`/players/${best.player_id}`} className="link">
                  {best.name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label={bySalary ? 'Largest shortfall' : 'Furthest below market'} sub={worst ? <Delta value={gap(worst)} format={(v) => money(v, { signed: true })} /> : undefined}>
              {worst ? (
                <Link to={`/players/${worst.player_id}`} className="link">
                  {worst.name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
          </div>
          <div className="grid gap-6 xl:grid-cols-[1.45fr_1fr]">
            <Card
              title={
                <span className="flex items-center gap-1">
                  {bySalary ? 'Salary vs estimated annual value' : 'Market estimate vs estimated annual value'}
                  <InfoTip
                    text={
                      bySalary
                        ? 'Each dot is a player. Points above the dashed equality line have an estimated value above reported salary. Estimates carry wide uncertainty (see ranges in the tables).'
                        : 'Each dot is a player. The horizontal axis is the market model’s estimate of what that profile is usually paid, not a reported salary. Points above the dashed line have an estimated value above that market price.'
                    }
                  />
                </span>
              }
              subtitle={bySalary ? 'Above the dashed line, a player is valued above their salary. Click a dot to open the player.' : 'No reported salaries this season. Above the dashed line, a player is valued above the market estimate.'}
            >
              {compared.length === 0 ? (
                <Empty title="No players to compare">No players with a salary or market estimate meet the filter.</Empty>
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${compared.length} players: ${xLabel.toLowerCase()} on the horizontal axis, estimated value on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart margin={{ top: 8, right: 16, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey={xKey} name={xLabel} domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: xLabel, position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name="Estimated value" domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: maxAxis, y: maxAxis }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
                        <Tooltip
                          cursor={{ strokeDasharray: '3 3', stroke: 'var(--border-strong)' }}
                          content={({ payload }) => {
                            const r = payload?.[0]?.payload as Row | undefined
                            if (!r) return null
                            return (
                              <ChartTip>
                                <div className="font-semibold">
                                  {r.name} <span className="font-normal text-muted">{r.team}</span>
                                </div>
                                <div className="tnum">{bySalary ? `Salary ${money(r.salary)}` : `Market estimate ${money(r.market_estimate)}`}</div>
                                <div className="tnum">
                                  Value {money(r.value)} ({money(r.value_lo)}–{money(r.value_hi)})
                                </div>
                                <div className="tnum">{bySalary ? `Surplus ${money(r.surplus, { signed: true })}` : `Value − market ${money(r.value_vs_market, { signed: true })}`}</div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Scatter name="Valued below" data={below} fill="var(--chart-2)" fillOpacity={0.45} onClick={open} cursor="pointer" isAnimationActive={false} />
                        <Scatter name="Valued above" data={above} fill="var(--chart-1)" fillOpacity={0.75} onClick={open} cursor="pointer" isAnimationActive={false} />
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-1" aria-hidden /> Valued above {bySalary ? 'salary' : 'market estimate'} ({above.length})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-2/60" aria-hidden /> At or below ({below.length})
                    </span>
                  </div>
                </>
              )}
            </Card>
            <Card title="Recent estimate changes" subtitle={d.previous_snapshot ? `From ${date(d.previous_snapshot)} to ${date(d.snapshot_as_of)}, stored point-in-time snapshots` : undefined}>
              {d.recent_changes.length === 0 ? (
                <Empty title="No earlier snapshot this season">Changes appear once the season has two stored snapshots before this date.</Empty>
              ) : (
                <div className="table-wrap" tabIndex={0}>
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Player</th>
                        <th scope="col" className="r">
                          Value now
                        </th>
                        <th scope="col" className="r">
                          Change
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.recent_changes.map((r) => (
                        <tr key={r.player_id}>
                          <td>
                            <Link className="link font-medium" to={`/players/${r.player_id}`}>
                              {r.name}
                            </Link>
                            <div className="text-[12px] text-muted">
                              {r.team} · {r.games - r.prev_games} new games
                            </div>
                          </td>
                          <td className="r font-mono text-[13px]">
                            {money(r.value)}
                            <div className="text-[11.5px] text-faint">was {money(r.prev_value)}</div>
                          </td>
                          <td className="r">
                            <Delta className="font-mono text-[13px]" value={r.value_change} format={(v) => money(v, { signed: true })} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
          {d.favorable.length > 0 &&
            (bySalary ? (
              <div className="grid gap-6 xl:grid-cols-2">
                <Card title="Most favorable contracts" subtitle="Estimated value minus salary for the same season. Rookie-scale deals appear here by design; that is a favorable contract, not proof of market error.">
                  <ContractTable rows={d.favorable} caption="Most favorable contracts" basis="salary" />
                </Card>
                <Card title="Least favorable contracts" subtitle="A negative surplus does not mean a poor player; stars on large deals can land here.">
                  <ContractTable rows={d.unfavorable} caption="Least favorable contracts" basis="salary" />
                </Card>
              </div>
            ) : (
              <div className="grid gap-6 xl:grid-cols-2">
                <Card title="Valued most above the market estimate" subtitle="Estimated value minus what the market model says this profile usually earns. Not a surplus: actual salaries are not available for this season.">
                  <ContractTable rows={d.favorable} caption="Valued most above the market estimate" basis="market_estimate" />
                </Card>
                <Card title="Valued most below the market estimate" subtitle="Veterans and stars often land here: the market model prices reputation and role that the value estimate does not.">
                  <ContractTable rows={d.unfavorable} caption="Valued most below the market estimate" basis="market_estimate" />
                </Card>
              </div>
            ))}
          {d.budget && (
            <p className="max-w-[90ch] text-[12.5px] leading-relaxed text-muted">
              Dollar mapping: {money(d.budget.budget)} budget ({d.budget.basis.replace(/_/g, ' ')}), {money(d.budget.baseline)} baseline per pool player, replacement level {d.budget.replacement_level} per 100 possessions, {d.budget.pool_size}-player pool. {d.note}{' '}
              <Link to="/models" className="link text-text">
                Method and assumptions
              </Link>
            </p>
          )}
        </div>
      )}
    </div>
  )
}
