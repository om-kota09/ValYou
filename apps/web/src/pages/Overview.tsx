import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { useMeta } from '../lib/meta'
import { PlayerSearch } from '../components/PlayerSearch'
import { SeasonPicker } from '../components/SeasonPicker'
import { ChartTip } from '../components/charts'
import { AXIS_TICK } from '../lib/chartStyle'
import { Card, Delta, Empty, ErrorState, HowToRead, InfoTip, Kpi, Loading, Notice, PageHeader, Verdict } from '../components/ui'
import { apiGet } from '../lib/api'
import { playersHref, profileHref } from '../lib/leagues'
import { date, money, moneyAxis, niceTicks } from '../lib/format'
import { FLAG_TIP, RANGE_TIP, TYPICAL, TYPICAL_TIP, WORTH, WORTH_TIP, likely, verdict } from '../lib/words'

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

function ContractTable({ rows, caption, basis, season, asOf }: { rows: Row[]; caption: string; basis: 'salary' | 'market_estimate'; season: string; asOf: string | null }) {
  const bySalary = basis === 'salary'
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
              {bySalary ? 'Paid' : TYPICAL}
            </th>
            <th scope="col" className="r">
              <span className="inline-flex items-center gap-1">
                {WORTH}
                <InfoTip text={RANGE_TIP} label="About the likely range" />
              </span>
            </th>
            <th scope="col" className="r">
              Verdict
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.player_id}>
              <td className="r font-mono text-[12px] text-faint">{i + 1}</td>
              <td className="min-w-[9rem] whitespace-normal [overflow-wrap:anywhere]">
                <Link className="link font-medium" to={profileHref('nba', r.player_id, { season, asOf })}>
                  {r.name}
                </Link>
                <div className="text-[12px] text-muted">{r.team}</div>
              </td>
              <td className="r figure text-[13px]">
                {money(bySalary ? r.salary : r.market_estimate)}
                {bySalary && r.salary_quality_flag && (
                  <span title={FLAG_TIP} className="ml-1 text-warn">
                    <span aria-hidden>*</span>
                    <span className="sr-only">{FLAG_TIP}</span>
                  </span>
                )}
              </td>
              <td className="r figure text-[13px]">
                {money(r.value)}
                <div className="text-[11.5px] text-muted">
                  {money(r.value_lo)}–{money(r.value_hi)}
                </div>
              </td>
              <td className="r text-[13px]">
                <Verdict short worth={r.value} against={bySalary ? r.salary : r.market_estimate} basis={bySalary ? 'pay' : 'typical'} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RankingLink({ to }: { to: string }) {
  return (
    <p className="mt-3 text-[13px]">
      <Link className="link" to={to}>
        See the full ranking <span aria-hidden="true">→</span>
      </Link>
    </p>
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
  const xLabel = bySalary ? 'Paid (salary)' : `${TYPICAL} for players like him`
  const axis = niceTicks(d ? Math.max(...d.scatter.map((r) => Math.max((bySalary ? r.salary : r.market_estimate) ?? 0, r.value)), 1) : 1)
  const open = (p: unknown) => {
    const r = (p as { payload?: Row }).payload ?? (p as Row)
    if (r?.player_id) nav(profileHref('nba', r.player_id, { season, asOf }))
  }
  const compared = d ? d.scatter.filter((r) => (bySalary ? r.salary : r.market_estimate) !== null) : []
  const gap = (r: Row) => (bySalary ? r.surplus : r.value_vs_market) ?? 0
  const above = compared.filter((r) => gap(r) > 0)
  const below = compared.filter((r) => gap(r) <= 0)
  const best = d?.favorable[0]
  const worst = d?.unfavorable[0]
  // The full players list, sorted the same way as the top tables above it.
  const ranking = (order: 'asc' | 'desc') => playersHref('nba', { season, as_of: asOf, min_games: minGames, sort: bySalary ? 'surplus' : 'value_vs_market', order })
  return (
    <div>
      <PageHeader
        eyebrow={`Overview · ${season}`}
        title="What NBA players are worth, next to what they are paid"
        below={
          <div className="max-w-md">
            <PlayerSearch onSelect={(h) => nav(`/nba/players/${h.id}`)} placeholder="Search any player since 2010-11…" />
          </div>
        }
        fact={d ? `Updated ${date(d.snapshot_as_of)} · ${d.with_salary} of the ${d.eligible} players with ${d.min_games}+ games have a known salary${q.isFetching ? ' · updating…' : ''}` : undefined}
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
        Every player&apos;s season on the court is turned into a dollar figure, then set beside what he
        was actually paid. That shows who is underpaid, who is overpaid and by roughly how much.
      </PageHeader>
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={8} />}
      {d && (
        <div className="space-y-8">
          <HowToRead payWord="salary" scope="NBA players" typicalOnly={!bySalary} />
          {!d.salary_available && <Notice>{d.salary_note}</Notice>}
          <div className="grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Total pay being split" sub={d.budget ? `across ${d.budget.pool_size} players` : undefined}>
              <span className="figure">{d.budget ? money(d.budget.budget) : '—'}</span>
            </Kpi>
            <Kpi label={bySalary ? 'Underpaid players' : 'Worth more than typical'} sub={`of ${compared.length} players with ${minGames}+ games`}>
              <span className="figure">{above.length}</span>
              <span className="text-[14px] text-muted"> players</span>
            </Kpi>
            <Kpi label={bySalary ? 'Most underpaid' : 'Furthest above typical'} sub={best ? <Verdict worth={best.value} against={bySalary ? best.salary : best.market_estimate} basis={bySalary ? 'pay' : 'typical'} /> : undefined}>
              {best ? (
                <Link to={profileHref('nba', best.player_id, { season, asOf })} className="link">
                  {best.name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label={bySalary ? 'Most overpaid' : 'Furthest below typical'} sub={worst ? <Verdict worth={worst.value} against={bySalary ? worst.salary : worst.market_estimate} basis={bySalary ? 'pay' : 'typical'} /> : undefined}>
              {worst ? (
                <Link to={profileHref('nba', worst.player_id, { season, asOf })} className="link">
                  {worst.name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
          </div>
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] xl:items-start">
            <Card
              title={
                <span className="flex items-center gap-1">
                  {bySalary ? 'Who is underpaid, who is overpaid' : 'Worth against typical pay'}
                  <InfoTip text={bySalary ? WORTH_TIP : TYPICAL_TIP} />
                </span>
              }
              subtitle={bySalary ? 'Each dot is a player. Above the dashed line he was worth more than he was paid; below it, less. Click a dot to open the player.' : 'Each dot is a player. Above the dashed line he was worth more than players like him usually earn.'}
            >
              {compared.length === 0 ? (
                <Empty title="No players to compare">No players with a salary or market estimate meet the filter.</Empty>
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${compared.length} players: ${xLabel.toLowerCase()} on the horizontal axis, estimated value on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart accessibilityLayer={false} margin={{ top: 8, right: 24, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey={xKey} name={xLabel} domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: xLabel, position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name={WORTH} label={{ value: WORTH, angle: -90, position: 'insideLeft', fill: 'var(--muted)', fontSize: 12 }} domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: axis.top, y: axis.top }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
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
                                <div className="tnum">{bySalary ? `Paid ${money(r.salary)}` : `${TYPICAL} ${money(r.market_estimate)}`}</div>
                                <div className="tnum">
                                  {WORTH} {money(r.value)} <span className="text-muted">({likely(r.value_lo, r.value_hi)})</span>
                                </div>
                                <div className="font-medium">{verdict(r.value, bySalary ? r.salary : r.market_estimate, bySalary ? 'pay' : 'typical')?.text}</div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Scatter name="Worth less" data={below} fill="var(--chart-2)" fillOpacity={0.45} onClick={open} cursor="pointer" isAnimationActive={false} />
                        <Scatter name="Worth more" data={above} fill="var(--chart-1)" fillOpacity={0.75} onClick={open} cursor="pointer" isAnimationActive={false} />
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-1" aria-hidden /> Worth more than {bySalary ? 'he was paid' : 'typical pay'} ({above.length})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-2/60" aria-hidden /> Worth the same or less ({below.length})
                    </span>
                  </div>
                </>
              )}
            </Card>
            <Card title="Biggest changes in worth" subtitle={d.previous_snapshot ? `Since the update on ${date(d.previous_snapshot)}, as new games came in` : undefined}>
              {d.recent_changes.length === 0 ? (
                <Empty title="No earlier snapshot this season">Changes appear once the season has two stored snapshots before this date.</Empty>
              ) : (
                <div className="table-wrap" tabIndex={0}>
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Player</th>
                        <th scope="col" className="r">
                          Worth now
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
                            <Link className="link font-medium" to={profileHref('nba', r.player_id, { season, asOf })}>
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
              <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                <Card title="Most underpaid" subtitle="Worth far more than his salary. Young players on rookie contracts often top this list, because league rules cap what they can be paid.">
                  <ContractTable rows={d.favorable} caption="Most underpaid players" basis="salary" season={season} asOf={asOf} />
                  <RankingLink to={ranking('desc')} />
                </Card>
                <Card title="Most overpaid" subtitle="Paid more than his play was worth this season. That doesn't make him a bad player: stars on big contracts often land here.">
                  <ContractTable rows={d.unfavorable} caption="Most overpaid players" basis="salary" season={season} asOf={asOf} />
                  <RankingLink to={ranking('asc')} />
                </Card>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
                <Card title="Worth most above typical pay" subtitle="Worth far more than players like him usually earn. Salaries for this season aren't known yet.">
                  <ContractTable rows={d.favorable} caption="Worth most above typical pay" basis="market_estimate" season={season} asOf={asOf} />
                  <RankingLink to={ranking('desc')} />
                </Card>
                <Card title="Worth most below typical pay" subtitle="Veterans and stars often land here: their pay reflects reputation and role, which this season's play alone doesn't capture.">
                  <ContractTable rows={d.unfavorable} caption="Worth most below typical pay" basis="market_estimate" season={season} asOf={asOf} />
                  <RankingLink to={ranking('asc')} />
                </Card>
              </div>
            ))}
          {d.budget && (
            <details className="max-w-[90ch] text-[12.5px] leading-relaxed text-muted">
              <summary className="cursor-pointer text-text">Technical details</summary>
              <p className="mt-2">
                Dollar mapping: {money(d.budget.budget)} budget ({d.budget.basis.replace(/_/g, ' ')}), {money(d.budget.baseline)} baseline per pool player, replacement level {d.budget.replacement_level} per 100 possessions, {d.budget.pool_size}-player pool. {d.note}{' '}
                <Link to="/nba/models" className="link text-text">
                  Method and assumptions
                </Link>
              </p>
            </details>
          )}
        </div>
      )}
    </div>
  )
}
