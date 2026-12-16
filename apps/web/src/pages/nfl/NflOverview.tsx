import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTip } from '../../components/charts'
import { PlayerSearch } from '../../components/PlayerSearch'
import { Card, Empty, ErrorState, HowToRead, InfoTip, Kpi, Loading, Notice, PageHeader, Verdict } from '../../components/ui'
import { RANGE_TIP, WORTH, WORTH_TIP, likely, verdict } from '../../lib/words'
import { apiGet } from '../../lib/api'
import { playersHref, profileHref } from '../../lib/leagues'
import { AXIS_TICK } from '../../lib/chartStyle'
import { money, moneyAxis, niceTicks, num } from '../../lib/format'
import { seasonLabel, useNflMeta, type NflOverview as Data, type NflRow } from '../../lib/nfl'

export function NflUnavailable({ reason }: { reason?: string }) {
  return (
    <div>
      <PageHeader eyebrow="NFL" title="NFL data is not loaded on this server" />
      <Empty title="No NFL build yet">{reason ?? 'Run `valyou nfl-build` on the server to download nflverse data and fit the NFL models.'}</Empty>
    </div>
  )
}

function SurplusTable({ rows, season }: { rows: NflRow[]; season: number }) {
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col" className="r">
              Paid (cap hit)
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
                <Link className="link font-medium" to={profileHref('nfl', r.id, { season })}>
                  {r.name}
                </Link>
                <div className="text-[12px] text-muted">
                  {r.position} · {r.team}
                </div>
              </td>
              <td className="r figure">{money(r.cap_number)}</td>
              <td className="r figure">
                {money(r.value)}
                <div className="text-[11.5px] text-muted">
                  {money(r.value_lo)}–{money(r.value_hi)}
                </div>
              </td>
              <td className="r text-[13px]">
                <Verdict short worth={r.value} against={r.cap_number} basis="pay" />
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
  const axis = niceTicks(Math.max(1, ...(d?.scatter ?? []).flatMap((r) => [r.value ?? 0, r.cap_number ?? 0])))
  const open = (p: unknown) => {
    const r = (p as { payload?: NflRow }).payload
    if (r) nav(profileHref('nfl', r.id, { season }))
  }
  return (
    <div>
      <PageHeader
        eyebrow={`NFL · ${d ? seasonLabel(d.season, d.latest_week, d.in_progress) : season}`}
        title="What NFL players are worth, next to their cap hit"
        fact={d ? `${num(d.players, 0)} players this season · ${d.valued} valued · salary cap ${money(d.salary_cap)} per team` : undefined}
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
        Every play is scored by how much it moved his team toward points. That turns the season of each quarterback, running back, receiver and tight end into a dollar figure, set beside his cap hit, so you can see who is underpaid and who is overpaid.
      </PageHeader>

      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={6} />}
      {d && (
        <div className="space-y-6">
          <HowToRead payWord="cap hit" scope="each position" />
          {d.in_progress && <Notice tone="info">The {d.season} season is still going. Worth is projected to a full {d.season >= 2021 ? 17 : 16}-game season from each player&apos;s play so far.</Notice>}
          <div className="enter-3 grid grid-cols-1 border-y border-border sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Total pay being split" sub={`across ${d.valued_with_cap} QBs, RBs, WRs and TEs`}>
              <span className="figure">{money(d.valued_budget)}</span>
            </Kpi>
            <Kpi label="Underpaid players" sub={`of ${d.valued_with_cap} valued players`}>
              <span className="figure">{above.length}</span>
              <span className="text-[14px] text-muted"> players</span>
            </Kpi>
            <Kpi label="Most underpaid" sub={d.favorable[0] ? <Verdict worth={d.favorable[0].value} against={d.favorable[0].cap_number} basis="pay" /> : undefined}>
              {d.favorable[0] ? (
                <Link className="link" to={profileHref('nfl', d.favorable[0].id, { season })}>
                  {d.favorable[0].name}
                </Link>
              ) : (
                '—'
              )}
            </Kpi>
            <Kpi label="Most overpaid" sub={d.unfavorable[0] ? <Verdict worth={d.unfavorable[0].value} against={d.unfavorable[0].cap_number} basis="pay" /> : undefined}>
              {d.unfavorable[0] ? (
                <Link className="link" to={profileHref('nfl', d.unfavorable[0].id, { season })}>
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
                  Who is underpaid, who is overpaid
                  <InfoTip text={WORTH_TIP} />
                </span>
              }
              subtitle="Each dot is a player. Above the dashed line he was worth more than his cap hit; below it, less. Click a dot to open the player."
            >
              {d.scatter.length === 0 ? (
                <Empty title="No valued players with a cap hit this season" />
              ) : (
                <>
                  <div className="h-[400px] w-full" role="img" aria-label={`Scatter plot of ${d.scatter.length} players: cap hit on the horizontal axis, worth on the vertical axis.`}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart accessibilityLayer={false} margin={{ top: 8, right: 24, bottom: 28, left: 8 }}>
                        <CartesianGrid stroke="var(--chart-grid)" />
                        <XAxis type="number" dataKey="cap_number" name="Cap hit" domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} label={{ value: 'Paid (cap hit)', position: 'insideBottom', offset: -18, fill: 'var(--muted)', fontSize: 12 }} />
                        <YAxis type="number" dataKey="value" name={WORTH} label={{ value: WORTH, angle: -90, position: 'insideLeft', fill: 'var(--muted)', fontSize: 12 }} domain={[0, axis.top]} ticks={axis.ticks} tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} />
                        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: axis.top, y: axis.top }]} stroke="var(--border-strong)" strokeDasharray="5 4" ifOverflow="hidden" />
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
                                <div className="tnum">Paid {money(r.cap_number)}</div>
                                <div className="tnum">
                                  {WORTH} {money(r.value)} <span className="text-muted">({likely(r.value_lo, r.value_hi)})</span>
                                </div>
                                <div className="font-medium">{verdict(r.value, r.cap_number, 'pay')?.text}</div>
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
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-1" aria-hidden /> Worth more than his cap hit ({above.length})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-chart-2/60" aria-hidden /> Worth the same or less ({below.length})
                    </span>
                  </div>
                </>
              )}
            </Card>
            <Card title="Pay by position" subtitle="Each position's total pay is shared among its players by how much each one added on the field.">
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
                        <span className="inline-flex items-center gap-1">
                          Average
                          <InfoTip text="Expected points added per play by the position's average player." label="About the average" />
                        </span>
                      </th>
                      <th scope="col" className="r">
                        <span className="inline-flex items-center gap-1">
                          Backup level
                          <InfoTip text="Expected points added per play by a typical backup at the position. Worth is counted from this level up." label="About the backup level" />
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.positions.map((p) => (
                      <tr key={p.position}>
                        <td className="font-medium">{p.position}</td>
                        <td className="r figure">{p.pool}</td>
                        <td className="r figure">{money(p.budget)}</td>
                        <td className="r figure">{num(p.mean_epa_per_play, 3, { signed: true })}</td>
                        <td className="r figure">{num(p.replacement_epa_per_play, 3, { signed: true })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-[12.5px] text-muted">
                Linemen, linebackers and defensive backs aren&apos;t valued: public play-by-play doesn&apos;t credit them play by play. Their pages still show typical pay. <Link className="link" to="/nfl/models">How the NFL model works</Link>
              </p>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            <Card title="Most underpaid" subtitle="Worth far more than his cap hit. Players on rookie contracts often top this list, because rookie pay is set by the league's wage scale.">
              <SurplusTable rows={d.favorable} season={season} />
              <RankingLink to={playersHref('nfl', { season, sort: 'surplus', order: 'desc' })} />
            </Card>
            <Card title="Most overpaid" subtitle="His cap hit was more than his play was worth. That doesn't make him a bad player: stars on big deals and players who missed games often land here.">
              <SurplusTable rows={d.unfavorable} season={season} />
              <RankingLink to={playersHref('nfl', { season, sort: 'surplus', order: 'asc' })} />
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
