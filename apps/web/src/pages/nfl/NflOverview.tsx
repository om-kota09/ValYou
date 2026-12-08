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
import { seasonLabel, useNflMeta, type NflOverview as Data, type NflRow } from '../../lib/nfl'

export function NflUnavailable({ reason }: { reason?: string }) {
  return (
    <div>
      <PageHeader eyebrow="NFL" title="NFL data is not loaded on this server" />
      <Empty title="No NFL build yet">{reason ?? 'Run `valyou nfl-build` on the server to download nflverse data and fit the NFL models.'}</Empty>
    </div>
  )
}

function SurplusTable({ rows }: { rows: NflRow[] }) {
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col" className="r">
              Cap hit
            </th>
            <th scope="col" className="r">
              Value
            </th>
            <th scope="col" className="r">
              Surplus
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <Link className="link font-medium" to={`/nfl/players/${r.id}`}>
                  {r.name}
                </Link>
                <div className="text-[12px] text-muted">
                  {r.position} · {r.team}
                </div>
              </td>
              <td className="r figure">{money(r.cap_number)}</td>
              <td className="r figure">{money(r.value)}</td>
              <td className="r figure">
                <Delta value={r.surplus} format={(x) => money(x, { signed: true })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function NflOverview() {
  const meta = useNflMeta()
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const sid = useId()
  const season = Number(sp.get('season') ?? meta.data?.default_season ?? 0)
  const q = useQuery({
    queryKey: ['nfl-overview', season],
    queryFn: ({ signal }) => apiGet<Data>('/nfl/overview', { season }, signal),
    enabled: !!meta.data?.available && season > 0,
    placeholderData: keepPreviousData,
  })
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={8} />
  if (!meta.data.available) return <NflUnavailable reason={meta.data.reason} />
  const d = q.data
  const above = (d?.scatter ?? []).filter((r) => (r.surplus ?? 0) > 0)
  const below = (d?.scatter ?? []).filter((r) => (r.surplus ?? 0) <= 0)
  const maxAxis = Math.max(1, ...(d?.scatter ?? []).flatMap((r) => [r.value ?? 0, r.cap_number ?? 0])) * 1.05
  const open = (p: unknown) => {
    const r = (p as { payload?: NflRow }).payload
    if (r) nav(`/nfl/players/${r.id}`)
  }
  return (
    <div>
      <PageHeader
        eyebrow={`NFL · ${d ? seasonLabel(d.season, d.latest_week, d.in_progress) : season}`}
        title="What NFL players are worth, next to their cap hit"
        fact={d ? `${num(d.players, 0)} players this season · ${d.valued} valued from expected points added · cap ${money(d.salary_cap)} per team` : undefined}
        actions={
          <div>
            <label htmlFor={sid} className="label block">
              Season
            </label>
            <select id={sid} className="input mt-1" value={season} onChange={(e) => setSp({ season: e.target.value }, { replace: true })}>
              {[...(meta.data.seasons ?? [])].reverse().map((s) => (
                <option key={s.season} value={s.season}>
                  {s.season}
                  {s.in_progress ? ` (through week ${meta.data.latest_week})` : ''}
                </option>
              ))}
            </select>
          </div>
        }
        below={
          <div className="max-w-md">
            <PlayerSearch league="nfl" onSelect={(h) => nav(`/nfl/players/${h.id}`)} placeholder="Search any NFL player since 2013…" />
          </div>
        }
      >
        Quarterbacks, running backs, receivers and tight ends are valued by the expected points they add over a replacement player, splitting what the league paid each position. Every player also gets a market estimate from the previous season&apos;s evidence.
      </PageHeader>

      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={6} />}
      {d && (
        <div className="space-y-6">
          {d.in_progress && <Notice tone="info">The {d.season} season is in progress. Values use each player&apos;s rate so far at a full {d.season >= 2021 ? 17 : 16}-game pace.</Notice>}
          <div className="enter-3 grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Paid to valued players" sub={`${d.valued_with_cap} QB, RB, WR and TE with a cap hit`}>
              {money(d.valued_budget)}
            </Kpi>
            <Kpi label="Valued above cap hit" sub={`of ${d.valued_with_cap} valued players`}>
              {above.length} <span className="text-[14px] text-muted">players</span>
            </Kpi>
            <Kpi label="Largest surplus" sub={d.favorable[0] ? <Delta value={d.favorable[0].surplus} format={(x) => money(x, { signed: true })} /> : undefined}>
              {d.favorable[0] ? (
                <Link className="link" to={`/nfl/players/${d.favorable[0].id}`}>
                  {d.favorable[0].name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label="Largest shortfall" sub={d.unfavorable[0] ? <Delta value={d.unfavorable[0].surplus} format={(x) => money(x, { signed: true })} /> : undefined}>
              {d.unfavorable[0] ? (
                <Link className="link" to={`/nfl/players/${d.unfavorable[0].id}`}>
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
                  Cap hit vs estimated value
                  <InfoTip text="Each dot is a quarterback, running back, receiver or tight end with a cap hit. The value splits what the league paid the position by expected points added above a replacement player, so a dot above the dashed line earned more than its share." />
                </span>
              }
              subtitle="Above the dashed line, a player is valued above his cap hit. Click a dot to open the player."
            >
              {d.scatter.length === 0 ? (
                <Empty title="No valued players with a cap hit this season" />
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${d.scatter.length} players: cap hit on the horizontal axis, estimated value on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart margin={{ top: 8, right: 16, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey="cap_number" name="Cap hit" domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: 'Cap hit', position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name="Estimated value" domain={[0, maxAxis]} tickFormatter={(v) => money(v)} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: maxAxis, y: maxAxis }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
                        <Tooltip
                          cursor={{ strokeDasharray: '3 3', stroke: 'var(--border-strong)' }}
                          content={({ payload }) => {
                            const r = payload?.[0]?.payload as NflRow | undefined
                            if (!r) return null
                            return (
                              <ChartTip>
                                <div className="font-semibold">
                                  {r.name} <span className="font-normal text-muted">{r.position} · {r.team}</span>
                                </div>
                                <div className="tnum">Cap hit {money(r.cap_number)}</div>
                                <div className="tnum">
                                  Value {money(r.value)} ({money(r.value_lo)}–{money(r.value_hi)})
                                </div>
                                <div className="tnum">Surplus {money(r.surplus, { signed: true })}</div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Scatter name="At or below" data={below} fill="var(--chart-2)" fillOpacity={0.45} onClick={open} cursor="pointer" isAnimationActive={false} />
                        <Scatter name="Valued above" data={above} fill="var(--chart-1)" fillOpacity={0.75} onClick={open} cursor="pointer" isAnimationActive={false} />
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-1" aria-hidden /> Valued above cap hit ({above.length})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-2/60" aria-hidden /> At or below ({below.length})
                    </span>
                  </div>
                </>
              )}
            </Card>
            <Card title="Valued positions this season" subtitle="Each position's pool shares what its players were paid, split by expected points added above a replacement player.">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Position</th>
                      <th scope="col" className="r">
                        Players
                      </th>
                      <th scope="col" className="r">
                        Paid
                      </th>
                      <th scope="col" className="r">
                        <span title="Expected points added per play: pool average and the backups' pooled rate that sets replacement level">EPA/play avg · repl.</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.positions.map((p) => (
                      <tr key={p.position}>
                        <td className="font-medium">{p.position}</td>
                        <td className="r figure">{p.pool}</td>
                        <td className="r figure">{money(p.budget)}</td>
                        <td className="r figure">
                          {num(p.mean_epa_per_play, 3, { signed: true })} · {num(p.replacement_epa_per_play, 3, { signed: true })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-[12.5px] text-muted">
                Linemen, linebackers and defensive backs have no value from expected points: public play-by-play does not credit them individually. They keep a market estimate. <Link className="link" to="/nfl/models">How the NFL model works</Link>
              </p>
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Card title="Largest surpluses" subtitle="Estimated value minus cap hit">
              <SurplusTable rows={d.favorable} />
            </Card>
            <Card title="Largest shortfalls" subtitle="Cap hit above estimated value">
              <SurplusTable rows={d.unfavorable} />
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
