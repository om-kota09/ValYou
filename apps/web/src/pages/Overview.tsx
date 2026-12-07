import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { useMeta } from '../lib/meta'
import { PlayerSearch } from '../components/PlayerSearch'
import { SeasonPicker } from '../components/SeasonPicker'
import { Badge, Card, Delta, Empty, ErrorState, InfoTip, Loading, Notice } from '../components/ui'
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
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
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
          {rows.map((r) => (
            <tr key={r.player_id}>
              <td>
                <Link className="font-medium hover:underline" to={`/players/${r.player_id}`}>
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
              <td className="r">{money(bySalary ? r.salary : r.market_estimate)}</td>
              <td className="r">
                {money(r.value)}
                <div className="text-[12px] text-muted">
                  {money(r.value_lo)}–{money(r.value_hi)}
                </div>
              </td>
              <td className="r">
                <Delta value={bySalary ? r.surplus : r.value_vs_market} format={(v) => money(v, { signed: true })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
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
  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 2xl:flex-row 2xl:items-end 2xl:justify-between">
        <div className="min-w-0 flex-1">
          <h1 className="text-[22px] font-semibold tracking-tight">Overview</h1>
          <p className="text-[14px] text-muted">Estimated annual basketball value versus reported salary (or the market model's estimate where salaries are missing), by season and cutoff date. Estimates depend on the evidence and assumptions shown.</p>
          <div className="mt-3 max-w-xl">
            <PlayerSearch onSelect={(h) => nav(`/players/${h.id}`)} placeholder="Search any player (2010-11 to 2023-24)…" />
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-3">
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
          <Badge tone="accent">{meta.data.data_mode_label}</Badge>
        </div>
      </div>
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={8} />}
      {d && (
        <>
          <div className="text-[13px] text-muted">
            Snapshot {date(d.snapshot_as_of)} · {d.pool_size} players in the reference pool · {d.eligible} with {minGames}+ games · {d.with_salary} with a salary record
            {q.isFetching && ' · updating…'}
          </div>
          {!d.salary_available && <Notice>{d.salary_note}</Notice>}
          <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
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
              subtitle={bySalary ? 'Dashed line: value = salary. Click a dot to open the player.' : 'No reported salaries this season. Dashed line: value = market estimate. Click a dot to open the player.'}
            >
              {d.scatter.length === 0 ? (
                <Empty title="No players to compare">No players with a salary or market estimate meet the filter.</Empty>
              ) : (
                <div className="h-[360px] w-full" role="img" aria-label={`Scatter plot of ${d.scatter.length} players: ${xLabel.toLowerCase()} on the horizontal axis, estimated value on the vertical axis.`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 8, right: 16, bottom: 28, left: 8 }}>
                      <CartesianGrid stroke="var(--chart-grid)" />
                      <XAxis type="number" dataKey={xKey} name={xLabel} domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={{ fill: 'var(--muted)', fontSize: 12 }} label={{ value: xLabel, position: 'insideBottom', offset: -16, fill: 'var(--muted)', fontSize: 12 }} />
                      <YAxis type="number" dataKey="value" name="Estimated value" domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={{ fill: 'var(--muted)', fontSize: 12 }} width={64} />
                      <ReferenceLine segment={[{ x: 0, y: 0 }, { x: maxAxis, y: maxAxis }]} stroke="var(--muted)" strokeDasharray="5 4" ifOverflow="hidden" />
                      <Tooltip
                        cursor={{ strokeDasharray: '3 3' }}
                        content={({ payload }) => {
                          const r = payload?.[0]?.payload as Row | undefined
                          if (!r) return null
                          return (
                            <div className="rounded-md border border-border bg-surface px-3 py-2 text-[13px] shadow-lg">
                              <div className="font-semibold">
                                {r.name} <span className="text-muted">{r.team}</span>
                              </div>
                              <div className="tnum">{bySalary ? `Salary ${money(r.salary)}` : `Market estimate ${money(r.market_estimate)}`}</div>
                              <div className="tnum">
                                Value {money(r.value)} ({money(r.value_lo)}–{money(r.value_hi)})
                              </div>
                              <div className="tnum">{bySalary ? `Surplus ${money(r.surplus, { signed: true })}` : `Value − market ${money(r.value_vs_market, { signed: true })}`}</div>
                            </div>
                          )
                        }}
                      />
                      <Scatter data={d.scatter} fill="var(--chart-1)" fillOpacity={0.55} onClick={(p) => nav(`/players/${(p as unknown as { payload: Row }).payload?.player_id ?? (p as unknown as Row).player_id}`)} cursor="pointer" />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
            <Card title="Recent estimate changes" subtitle={d.previous_snapshot ? `From ${date(d.previous_snapshot)} to ${date(d.snapshot_as_of)} (stored point-in-time snapshots)` : undefined}>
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
                            <Link className="font-medium hover:underline" to={`/players/${r.player_id}`}>
                              {r.name}
                            </Link>
                            <div className="text-[12px] text-muted">
                              {r.team} · {r.games - r.prev_games} new games
                            </div>
                          </td>
                          <td className="r">
                            {money(r.value)}
                            <div className="text-[12px] text-muted">was {money(r.prev_value)}</div>
                          </td>
                          <td className="r">
                            <Delta value={r.value_change} format={(v) => money(v, { signed: true })} />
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
              <div className="grid gap-5 xl:grid-cols-2">
                <Card title="Most favorable contracts (model-estimated surplus)" subtitle="Value minus salary for the same season. Rookie-scale deals appear here by design; that is a favorable contract, not proof of market error.">
                  <ContractTable rows={d.favorable} caption="Most favorable contracts" basis="salary" />
                </Card>
                <Card title="Least favorable contracts (model-estimated surplus)" subtitle="A negative surplus does not mean a poor player; stars on large deals can land here.">
                  <ContractTable rows={d.unfavorable} caption="Least favorable contracts" basis="salary" />
                </Card>
              </div>
            ) : (
              <div className="grid gap-5 xl:grid-cols-2">
                <Card title="Valued most above the market estimate" subtitle="Estimated value minus what the market model says this profile usually earns. Not a surplus: actual salaries are not available for this season.">
                  <ContractTable rows={d.favorable} caption="Valued most above the market estimate" basis="market_estimate" />
                </Card>
                <Card title="Valued most below the market estimate" subtitle="Veterans and stars often land here: the market model prices reputation and role that the value estimate does not.">
                  <ContractTable rows={d.unfavorable} caption="Valued most below the market estimate" basis="market_estimate" />
                </Card>
              </div>
            ))}
          {d.budget && (
            <p className="text-[12.5px] text-muted">
              Dollar mapping: {money(d.budget.budget)} budget ({d.budget.basis.replace(/_/g, ' ')}), {money(d.budget.baseline)} baseline per pool player, replacement level {d.budget.replacement_level} per 100 possessions, {d.budget.pool_size}-player pool. {d.note}{' '}
              <Link to="/models" className="underline">
                Method and assumptions
              </Link>
            </p>
          )}
        </>
      )}
    </div>
  )
}
