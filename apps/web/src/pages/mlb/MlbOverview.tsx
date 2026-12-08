import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { PlayerSearch } from '../../components/PlayerSearch'
import { Card, Delta, Empty, ErrorState, InfoTip, Kpi, Loading, Notice, PageHeader } from '../../components/ui'
import { apiGet } from '../../lib/api'
import { AXIS_TICK } from '../../lib/chartStyle'
import { money, num } from '../../lib/format'
import { JOB_LABEL, useMlbMeta, type MlbOverview as Data, type MlbRow } from '../../lib/mlb'

export function MlbUnavailable({ reason }: { reason?: string }) {
  return (
    <div>
      <PageHeader eyebrow="MLB" title="MLB data is not loaded on this server" />
      <Empty title="No MLB build yet">{reason ?? 'Run `valyou mlb-build` on the server to download Retrosheet data and fit the MLB models.'}</Empty>
    </div>
  )
}

/** What a player is compared with: his salary, or the market estimate in seasons without salaries. */
function payOf(r: MlbRow, bySalary: boolean): number | null {
  return bySalary ? r.salary : r.market_estimate
}

function GapTable({ rows, bySalary }: { rows: MlbRow[]; bySalary: boolean }) {
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col" className="r">
              {bySalary ? 'Salary' : 'Market est.'}
            </th>
            <th scope="col" className="r">
              Value
            </th>
            <th scope="col" className="r">
              {bySalary ? 'Surplus' : 'Value vs market'}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <Link className="link font-medium" to={`/mlb/players/${r.id}`}>
                  {r.name}
                </Link>
                <div className="text-[12px] text-muted">
                  {r.label} · {r.team}
                </div>
              </td>
              <td className="r figure">{money(payOf(r, bySalary))}</td>
              <td className="r figure">{money(r.value)}</td>
              <td className="r figure">
                <Delta value={r.gap} format={(x) => money(x, { signed: true })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function MlbOverview() {
  const meta = useMlbMeta()
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const sid = useId()
  const season = Number(sp.get('season') ?? meta.data?.default_season ?? 0)
  const q = useQuery({
    queryKey: ['mlb-overview', season],
    queryFn: ({ signal }) => apiGet<Data>('/mlb/overview', { season }, signal),
    enabled: !!meta.data?.available && season > 0,
    placeholderData: keepPreviousData,
  })
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={8} />
  if (!meta.data.available) return <MlbUnavailable reason={meta.data.reason} />
  const d = q.data
  const bySalary = d?.comparison_basis !== 'market_estimate'
  const payWord = bySalary ? 'salary' : 'market estimate'
  const above = (d?.scatter ?? []).filter((r) => (r.gap ?? 0) > 0)
  const below = (d?.scatter ?? []).filter((r) => (r.gap ?? 0) <= 0)
  const maxAxis = Math.max(1, ...(d?.scatter ?? []).flatMap((r) => [r.value ?? 0, payOf(r, bySalary) ?? 0])) * 1.05
  const scatter = (rows: MlbRow[]) => rows.map((r) => ({ ...r, pay: payOf(r, bySalary) }))
  const open = (p: unknown) => {
    const r = (p as { payload?: MlbRow }).payload
    if (r) nav(`/mlb/players/${r.id}`)
  }
  return (
    <div>
      <PageHeader
        eyebrow={`MLB · ${d?.season ?? season} season`}
        title="What MLB players are worth, next to their salary"
        fact={d ? `${num(d.players, 0)} players this season · ${d.valued} valued from runs above replacement` : undefined}
        actions={
          <div>
            <label htmlFor={sid} className="label block">
              Season
            </label>
            <select id={sid} className="input mt-1" value={season} onChange={(e) => setSp({ season: e.target.value }, { replace: true })}>
              {[...(meta.data.seasons ?? [])].reverse().map((s) => (
                <option key={s.season} value={s.season}>
                  {s.season}
                  {s.salary_known ? '' : ' (no salaries yet)'}
                </option>
              ))}
            </select>
          </div>
        }
        below={
          <div className="max-w-md">
            <PlayerSearch league="mlb" onSelect={(h) => nav(`/mlb/players/${h.id}`)} placeholder="Search any MLB player since 2011…" />
          </div>
        }
      >
        Every plate appearance is scored by the runs it added, from Retrosheet play-by-play. Hitters are valued within their fielding position and pitchers within their role, splitting what the league paid that group by runs above a replacement player.
      </PageHeader>

      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={6} />}
      {d && (
        <div className="space-y-6">
          {!d.salary_known && (
            <Notice tone="info">
              Salaries for {d.season} are not in the salary file yet (it runs through {d.last_salary_season}). Each position&apos;s budget is carried from {d.last_salary_season}, and values are compared with the market estimate instead of a salary.
            </Notice>
          )}
          <div className="enter-3 grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label={d.salary_known ? 'Paid to valued players' : 'Budget for valued players'} sub={d.salary_known ? `${num(d.valued_with_salary, 0)} valued players with a salary` : `carried from ${d.last_salary_season}`}>
              {money(d.valued_budget)}
            </Kpi>
            <Kpi label={`Valued above ${payWord}`} sub={`of ${d.scatter.length} compared`}>
              {above.length} <span className="text-[14px] text-muted">players</span>
            </Kpi>
            <Kpi label={d.salary_known ? 'Largest surplus' : 'Most above market'} sub={d.favorable[0] ? <Delta value={d.favorable[0].gap} format={(x) => money(x, { signed: true })} /> : undefined}>
              {d.favorable[0] ? (
                <Link className="link" to={`/mlb/players/${d.favorable[0].id}`}>
                  {d.favorable[0].name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label={d.salary_known ? 'Largest shortfall' : 'Most below market'} sub={d.unfavorable[0] ? <Delta value={d.unfavorable[0].gap} format={(x) => money(x, { signed: true })} /> : undefined}>
              {d.unfavorable[0] ? (
                <Link className="link" to={`/mlb/players/${d.unfavorable[0].id}`}>
                  {d.unfavorable[0].name}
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
                  {d.salary_known ? 'Salary' : 'Market estimate'} vs estimated value
                  <InfoTip text="Each dot is a valued player. His value splits what his position or pitching role was paid by runs above a replacement player, so a dot above the dashed line produced more than his share." />
                </span>
              }
              subtitle={`Above the dashed line, a player is valued above his ${payWord}. Click a dot to open the player.`}
            >
              {d.scatter.length === 0 ? (
                <Empty title="No valued players to compare this season" />
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${d.scatter.length} players: ${payWord} on the horizontal axis, estimated value on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart margin={{ top: 8, right: 16, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey="pay" name={payWord} domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: d.salary_known ? 'Salary' : 'Market estimate', position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name="Estimated value" domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: maxAxis, y: maxAxis }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
                        <Tooltip
                          cursor={{ strokeDasharray: '3 3', stroke: 'var(--border-strong)' }}
                          content={({ payload }) => {
                            const r = payload?.[0]?.payload as MlbRow | undefined
                            if (!r) return null
                            return (
                              <ChartTip>
                                <div className="font-semibold">
                                  {r.name} <span className="font-normal text-muted">{r.label} · {r.team}</span>
                                </div>
                                <div className="tnum">
                                  {d.salary_known ? 'Salary' : 'Market estimate'} {money(payOf(r, bySalary))}
                                </div>
                                <div className="tnum">
                                  Value {money(r.value)} ({money(r.value_lo)}–{money(r.value_hi)})
                                </div>
                                <div className="tnum">
                                  {d.salary_known ? 'Surplus' : 'Value vs market'} {money(r.gap, { signed: true })}
                                </div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Scatter name="At or below" data={scatter(below)} fill="var(--chart-2)" fillOpacity={0.45} onClick={open} cursor="pointer" isAnimationActive={false} />
                        <Scatter name="Valued above" data={scatter(above)} fill="var(--chart-1)" fillOpacity={0.75} onClick={open} cursor="pointer" isAnimationActive={false} />
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-1" aria-hidden /> Valued above {payWord} ({above.length})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-2/60" aria-hidden /> At or below ({below.length})
                    </span>
                  </div>
                </>
              )}
            </Card>
            <Card title="Positions and roles this season" subtitle="Each group shares what its players were paid, split by runs above a replacement player.">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Group</th>
                      <th scope="col" className="r">
                        Players
                      </th>
                      <th scope="col" className="r">
                        {d.salary_known ? 'Paid' : 'Budget'}
                      </th>
                      <th scope="col" className="r">
                        <span title="Runs per plate appearance (per batter faced for pitchers): group average and the backups' pooled rate that sets replacement level">Runs/PA avg · repl.</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.positions.map((p) => (
                      <tr key={p.position}>
                        <td className="font-medium">{JOB_LABEL[p.position] ?? p.position}</td>
                        <td className="r figure">{p.pool}</td>
                        <td className="r figure">{money(p.budget)}</td>
                        <td className="r figure">
                          {num(p.mean_runs_per_pa, 3, { signed: true })} · {num(p.replacement_runs_per_pa, 3, { signed: true })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-[12.5px] text-muted">
                Fielding and baserunning are not counted. <Link className="link" to="/mlb/models">How the MLB model works</Link>
              </p>
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Card title={d.salary_known ? 'Largest surpluses' : 'Most above market'} subtitle={d.salary_known ? 'Estimated value minus salary' : 'Estimated value minus market estimate'}>
              <GapTable rows={d.favorable} bySalary={bySalary} />
            </Card>
            <Card title={d.salary_known ? 'Largest shortfalls' : 'Most below market'} subtitle={d.salary_known ? 'Salary above estimated value' : 'Market estimate above estimated value'}>
              <GapTable rows={d.unfavorable} bySalary={bySalary} />
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
