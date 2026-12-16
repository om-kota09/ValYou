import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { PlayerSearch } from '../../components/PlayerSearch'
import { Card, Empty, ErrorState, HowToRead, InfoTip, Kpi, Loading, Notice, PageHeader, Verdict } from '../../components/ui'
import { RANGE_TIP, TYPICAL, TYPICAL_TIP, WORTH, WORTH_TIP, likely, verdict } from '../../lib/words'
import { apiGet } from '../../lib/api'
import { playersHref, profileHref } from '../../lib/leagues'
import { AXIS_TICK } from '../../lib/chartStyle'
import { money, moneyAxis, niceTicks, num } from '../../lib/format'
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

function GapTable({ rows, bySalary, season }: { rows: MlbRow[]; bySalary: boolean; season: number }) {
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <thead>
          <tr>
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
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="min-w-[9rem] whitespace-normal [overflow-wrap:anywhere]">
                <Link className="link font-medium" to={profileHref('mlb', r.id, { season })}>
                  {r.name}
                </Link>
                <div className="text-[12px] text-muted">
                  {r.label} · {r.team}
                </div>
              </td>
              <td className="r figure">{money(payOf(r, bySalary))}</td>
              <td className="r figure">
                {money(r.value)}
                <div className="text-[11.5px] text-muted">
                  {money(r.value_lo)}–{money(r.value_hi)}
                </div>
              </td>
              <td className="r text-[13px]">
                <Verdict short worth={r.value} against={payOf(r, bySalary)} basis={bySalary ? 'pay' : 'typical'} />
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
  const payWord = bySalary ? 'salary' : 'typical pay'
  const basis = bySalary ? 'pay' : 'typical'
  const above = (d?.scatter ?? []).filter((r) => (r.gap ?? 0) > 0)
  const below = (d?.scatter ?? []).filter((r) => (r.gap ?? 0) <= 0)
  const axis = niceTicks(Math.max(1, ...(d?.scatter ?? []).flatMap((r) => [r.value ?? 0, payOf(r, bySalary) ?? 0])))
  const scatter = (rows: MlbRow[]) => rows.map((r) => ({ ...r, pay: payOf(r, bySalary) }))
  const open = (p: unknown) => {
    const r = (p as { payload?: MlbRow }).payload
    if (r) nav(profileHref('mlb', r.id, { season }))
  }
  return (
    <div>
      <PageHeader
        eyebrow={`MLB · ${d?.season ?? season} season`}
        title="What MLB players are worth, next to their salary"
        fact={d ? `${num(d.players, 0)} players this season · ${d.valued} played enough to be valued` : undefined}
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
        Every plate appearance is scored by the runs it added or saved. That turns each player&apos;s season into a dollar figure, set beside what he was actually paid, so you can see who is underpaid and who is overpaid.
      </PageHeader>

      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={6} />}
      {d && (
        <div className="space-y-6">
          <HowToRead payWord="salary" scope="MLB players at each position" typicalOnly={!bySalary} />
          {!d.salary_known && (
            <Notice tone="info">
              Salaries for {d.season} aren&apos;t published in our source yet (it runs through {d.last_salary_season}). Until they are, each player is compared with what players like him usually earn.
            </Notice>
          )}
          <div className="enter-3 grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Total pay being split" sub={d.salary_known ? `across ${num(d.valued_with_salary, 0)} players with a salary` : `using ${d.last_salary_season} pay levels`}>
              <span className="figure">{money(d.valued_budget)}</span>
            </Kpi>
            <Kpi label={bySalary ? 'Underpaid players' : 'Worth more than typical'} sub={`of ${d.scatter.length} compared`}>
              <span className="figure">{above.length}</span>
              <span className="text-[14px] text-muted"> players</span>
            </Kpi>
            <Kpi label={bySalary ? 'Most underpaid' : 'Furthest above typical'} sub={d.favorable[0] ? <Verdict worth={d.favorable[0].value} against={payOf(d.favorable[0], bySalary)} basis={basis} /> : undefined}>
              {d.favorable[0] ? (
                <Link className="link" to={profileHref('mlb', d.favorable[0].id, { season })}>
                  {d.favorable[0].name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label={bySalary ? 'Most overpaid' : 'Furthest below typical'} sub={d.unfavorable[0] ? <Verdict worth={d.unfavorable[0].value} against={payOf(d.unfavorable[0], bySalary)} basis={basis} /> : undefined}>
              {d.unfavorable[0] ? (
                <Link className="link" to={profileHref('mlb', d.unfavorable[0].id, { season })}>
                  {d.unfavorable[0].name}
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
              subtitle={`Each dot is a player. Above the dashed line he was worth more than his ${payWord}; below it, less. Click a dot to open the player.`}
            >
              {d.scatter.length === 0 ? (
                <Empty title="No valued players to compare this season" />
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${d.scatter.length} players: ${payWord} on the horizontal axis, worth on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart accessibilityLayer={false} margin={{ top: 8, right: 24, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey="pay" name={payWord} domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: bySalary ? 'Paid (salary)' : `${TYPICAL} for players like him`, position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name={WORTH} label={{ value: WORTH, angle: -90, position: 'insideLeft', fill: 'var(--muted)', fontSize: 12 }} domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: axis.top, y: axis.top }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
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
                                  {bySalary ? 'Paid' : TYPICAL} {money(payOf(r, bySalary))}
                                </div>
                                <div className="tnum">
                                  {WORTH} {money(r.value)} <span className="text-muted">({likely(r.value_lo, r.value_hi)})</span>
                                </div>
                                <div className="font-medium">{verdict(r.value, payOf(r, bySalary), basis)?.text}</div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Scatter name="Worth less" data={scatter(below)} fill="var(--chart-2)" fillOpacity={0.45} onClick={open} cursor="pointer" isAnimationActive={false} />
                        <Scatter name="Worth more" data={scatter(above)} fill="var(--chart-1)" fillOpacity={0.75} onClick={open} cursor="pointer" isAnimationActive={false} />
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
            <Card title="Pay by position" subtitle="Each position's total pay is shared among its players by how many runs each one added.">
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
                        <span className="inline-flex items-center gap-1">
                          Average
                          <InfoTip text="Runs added per plate appearance (per batter faced for pitchers) by the position's average player." label="About the average" />
                        </span>
                      </th>
                      <th scope="col" className="r">
                        <span className="inline-flex items-center gap-1">
                          Backup level
                          <InfoTip text="Runs added per plate appearance (per batter faced for pitchers) by a typical backup at the position. Worth is counted from this level up." label="About the backup level" />
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.positions.map((p) => (
                      <tr key={p.position}>
                        <td className="font-medium">{JOB_LABEL[p.position] ?? p.position}</td>
                        <td className="r figure">{p.pool}</td>
                        <td className="r figure">{money(p.budget)}</td>
                        <td className="r figure">{num(p.mean_runs_per_pa, 3, { signed: true })}</td>
                        <td className="r figure">{num(p.replacement_runs_per_pa, 3, { signed: true })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-[12.5px] text-muted">
                Fielding and baserunning aren&apos;t counted. <Link className="link" to="/mlb/models">How the MLB model works</Link>
              </p>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            <Card title={bySalary ? 'Most underpaid' : 'Worth most above typical pay'} subtitle={bySalary ? 'Worth far more than his salary. Young players before free agency often top this list, because their pay is held down by the rules.' : 'Worth far more than players like him usually earn.'}>
              <GapTable rows={d.favorable} bySalary={bySalary} season={season} />
              <RankingLink to={playersHref('mlb', { season, sort: 'surplus', order: 'desc' })} />
            </Card>
            <Card title={bySalary ? 'Most overpaid' : 'Worth most below typical pay'} subtitle="Paid more than his play was worth. Injured stars and big long-term deals often land here; it doesn't make him a bad player.">
              <GapTable rows={d.unfavorable} bySalary={bySalary} season={season} />
              <RankingLink to={playersHref('mlb', { season, sort: 'surplus', order: 'asc' })} />
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
