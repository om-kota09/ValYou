import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Play, Square } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useMeta } from '../lib/meta'
import { ChartTip } from '../components/charts'
import { PlayerSearch } from '../components/PlayerSearch'
import { Badge, Card, Delta, Empty, ErrorState, InfoTip, Loading, Notice, PageHeader, Segmented, Spinner, Stat } from '../components/ui'
import { apiGet, apiPost, type Job, type SimulationResult, type Valuation } from '../lib/api'
import { AXIS_TICK } from '../lib/chartStyle'
import { date, money, moneyAxis, num, pct } from '../lib/format'

interface Team {
  id: number
  tricode: string
  name: string
}
interface TeamContext {
  tricode: string
  rotation: { player_id: number; name: string; mpg_share_of_240: number; contribution: number; games: number }[]
  rotation_basis: { basis: string; team_games: number }
  minutes_weighted_contribution: number
}

interface Controls {
  player: number | null
  season: string
  asOf: string
  team: number | null
  mpg: number
  availabilityMode: 'model' | 'set'
  availability: number
  displacement: 'proportional' | 'lowest_rated_first'
  preference: 'contending' | 'balanced' | 'development'
  draws: number
  seed: number
}

export default function ScenarioLab() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const qc = useQueryClient()
  const initialSeason = sp.get('season') ?? meta.data?.default_season ?? ''
  const [c, setC] = useState<Controls>({ player: sp.get('player') ? Number(sp.get('player')) : null, season: initialSeason, asOf: '', team: null, mpg: 28, availabilityMode: 'model', availability: 0.9, displacement: 'proportional', preference: 'balanced', draws: 1000, seed: 7 })
  const [job, setJob] = useState<{ id: number; token: string; controls: Controls } | null>(null)
  const seasonMeta = meta.data?.seasons.find((s) => s.id === c.season)
  // Fill defaults once their data arrives (adjusting state during render; each guard converges).
  const defaultSeason = meta.data?.default_season
  if (!c.season && defaultSeason) setC((x) => ({ ...x, season: defaultSeason }))
  if (seasonMeta && (!c.asOf || c.asOf < seasonMeta.start || c.asOf > seasonMeta.end)) {
    const mid = seasonMeta.snapshot_dates[Math.floor(seasonMeta.snapshot_dates.length / 2)] ?? seasonMeta.end
    setC((x) => ({ ...x, asOf: mid }))
  }
  useEffect(() => {
    const n = new URLSearchParams()
    if (c.player) n.set('player', String(c.player))
    if (c.season) n.set('season', c.season)
    setSp(n, { replace: true })
  }, [c.player, c.season, setSp])

  const teams = useQuery({ queryKey: ['teams', c.season], queryFn: ({ signal }) => apiGet<Team[]>('/teams', { season: c.season }, signal), enabled: !!c.season })
  const base = useQuery({
    queryKey: ['valuation', c.player, c.season, 'season_to_date', c.asOf, null, null],
    queryFn: ({ signal }) => apiGet<Valuation>(`/players/${c.player}/valuation`, { season: c.season, as_of: c.asOf, window: 'season_to_date' }, signal),
    enabled: !!c.player && !!c.asOf,
  })
  const baseTeam = base.data?.team_id
  if (base.data && c.team === null && baseTeam) {
    const mpg = Math.round(base.data.value.expected_mpg)
    setC((x) => ({ ...x, team: baseTeam, mpg }))
  }
  const ctx = useQuery({ queryKey: ['team-context', c.team, c.season, c.asOf], queryFn: ({ signal }) => apiGet<TeamContext>(`/teams/${c.team}/context`, { as_of: c.asOf, season: c.season }, signal), enabled: !!c.team && !!c.asOf })

  const start = useMutation({
    mutationFn: () =>
      apiPost<{ job_id: number; job_token: string }>('/simulations', {
        player_id: c.player,
        as_of: c.asOf,
        season: c.season,
        team_id: c.team,
        projected_mpg: c.mpg,
        availability: c.availabilityMode === 'set' ? c.availability : null,
        draws: c.draws,
        seed: c.seed,
        displacement: c.displacement,
        preference: c.preference,
      }),
    onSuccess: (r) => setJob({ id: r.job_id, token: r.job_token, controls: c }),
  })
  const status = useQuery({
    queryKey: ['sim', job?.id],
    queryFn: ({ signal }) => apiGet<Job & { result: SimulationResult | null }>(`/simulations/${job!.id}`, undefined, signal),
    enabled: !!job,
    refetchInterval: (q) => (q.state.data && ['succeeded', 'failed', 'cancelled'].includes(q.state.data.status) ? false : 800),
  })
  const cancel = useMutation({
    mutationFn: () => apiPost<Job>(`/jobs/${job!.id}/cancel`, undefined, { 'X-Job-Token': job!.token }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sim', job?.id] }),
  })
  const stale = useMemo(() => !!job && JSON.stringify(job.controls) !== JSON.stringify(c), [job, c])
  const running = status.data && ['queued', 'running'].includes(status.data.status)
  const res = status.data?.status === 'succeeded' ? status.data.result : null
  const teamName = (id: number | null) => teams.data?.find((t) => t.id === id)?.tricode ?? '—'
  const hist = res ? res.histogram_value.counts.map((n, i) => ({ x: (res.histogram_value.edges[i] + res.histogram_value.edges[i + 1]) / 2, lo: res.histogram_value.edges[i], hi: res.histogram_value.edges[i + 1], n })) : []
  const histTotal = hist.reduce((a, b) => a + b.n, 0)
  // The x axis is categorical (one bin per bar), so a reference line sits on the bin holding the value.
  const binAt = (v: number | null | undefined) => (v === null || v === undefined ? null : (hist.find((b, i) => v >= b.lo && (v < b.hi || (i === hist.length - 1 && v <= b.hi)))?.x ?? null))
  const baseWorthX = binAt(base.data?.value.estimate)
  const salaryX = binAt(base.data?.salary.amount)
  const names = new Map((ctx.data?.rotation ?? []).map((r) => [r.player_id, r.name]))

  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={5} />
  const upd = (patch: Partial<Controls>) => setC((x) => ({ ...x, ...patch }))
  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Scenario Lab" title="What a player is worth in a different role">
        Change a player&apos;s minutes, availability, role or team and carry the model&apos;s uncertainty through to the dollar value. Scenarios follow your assumptions: they are not bids, coaching opinions or causal estimates.
      </PageHeader>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[380px_minmax(0,1fr)]">
        <Card title="Assumptions" subtitle="Baseline comes from the model at the cutoff; edit to explore.">
          <div className="space-y-4">
            <div>
              <span className="label block">Player</span>
              <div className="mt-1">
                <PlayerSearch onSelect={(h) => upd({ player: h.id, team: null })} placeholder={base.data ? base.data.player.name : 'Choose a player…'} />
              </div>
              {base.data && (
                <div className="mt-1 text-[13px] text-muted">
                  Selected: <Link className="underline" to={`/nba/players/${c.player}?season=${c.season}`}>{base.data.player.name}</Link> · baseline {num(base.data.value.expected_mpg, 1)} mpg, {pct(base.data.value.expected_availability, 0)} availability, {money(base.data.value.estimate)} value
                </div>
              )}
              {base.isError && <p className="mt-1 text-[13px] text-neg">{(base.error as Error).message}</p>}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="sl-season" className="label block">
                  Season
                </label>
                <select id="sl-season" className="input mt-1 w-full" value={c.season} onChange={(e) => upd({ season: e.target.value, asOf: '', team: null })}>
                  {[...meta.data.seasons].reverse().map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.id}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="sl-asof" className="label block">
                  Cutoff
                </label>
                <select id="sl-asof" className="input mt-1 w-full" value={c.asOf} onChange={(e) => upd({ asOf: e.target.value })}>
                  {(seasonMeta?.snapshot_dates ?? []).map((d) => (
                    <option key={d} value={d}>
                      {date(d)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="sl-team" className="label block">
                Destination team (roster as of cutoff)
              </label>
              <select id="sl-team" className="input mt-1 w-full" value={c.team ?? ''} onChange={(e) => upd({ team: e.target.value ? Number(e.target.value) : null })}>
                <option value="">Current team</option>
                {(teams.data ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.tricode} · {t.name}
                    {base.data?.team_id === t.id ? ' (current)' : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="sl-mpg" className="label flex justify-between">
                <span>Projected minutes per game</span>
                <span className="tnum text-text">{c.mpg}</span>
              </label>
              <input id="sl-mpg" type="range" min={0} max={42} step={1} value={c.mpg} onChange={(e) => upd({ mpg: Number(e.target.value) })} className="mt-2 w-full accent-[var(--accent-strong)]" />
              <p className="text-[12px] text-muted">Minutes come out of the destination rotation, which is normalized to 240 regulation player-minutes.</p>
            </div>
            <div>
              <span className="label block">Availability</span>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <Segmented label="Availability source" value={c.availabilityMode} onChange={(v) => upd({ availabilityMode: v })} options={[{ value: 'model', label: 'Model' }, { value: 'set', label: 'Set' }]} />
                {c.availabilityMode === 'set' && (
                  <label className="flex items-center gap-2 text-[13px]">
                    <input type="range" min={0.3} max={1} step={0.01} value={c.availability} onChange={(e) => upd({ availability: Number(e.target.value) })} aria-label="Availability share of games" />
                    <span className="tnum">{pct(c.availability, 0)}</span>
                  </label>
                )}
              </div>
            </div>
            <div>
              <span className="label block">Whose minutes are displaced</span>
              <div className="mt-1">
                <Segmented label="Displacement rule" value={c.displacement} onChange={(v) => upd({ displacement: v })} options={[{ value: 'proportional', label: 'Proportional' }, { value: 'lowest_rated_first', label: 'Lowest-rated first' }]} />
              </div>
            </div>
            <div>
              <span className="label flex items-center gap-1">
                Decision preference <InfoTip text="An explicit weighting of the same outcome distribution: contending scores the 25th percentile (downside-aware), development the 75th. Not a learned model." />
              </span>
              <div className="mt-1">
                <Segmented label="Decision preference" value={c.preference} onChange={(v) => upd({ preference: v })} options={[{ value: 'contending', label: 'Contending' }, { value: 'balanced', label: 'Balanced' }, { value: 'development', label: 'Development' }]} />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="sl-draws" className="label block">
                  Draws
                </label>
                <select id="sl-draws" className="input mt-1 w-full" value={c.draws} onChange={(e) => upd({ draws: Number(e.target.value) })}>
                  <option value={1000}>1,000 (quick)</option>
                  <option value={5000}>5,000</option>
                  <option value={20000}>20,000 (deep)</option>
                </select>
              </div>
              <div>
                <label htmlFor="sl-seed" className="label block">
                  Seed
                </label>
                <input id="sl-seed" type="number" min={0} className="input mt-1 w-full" value={c.seed} onChange={(e) => upd({ seed: Math.max(0, Number(e.target.value) || 0) })} />
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" disabled={!c.player || !c.asOf || !base.data || start.isPending || !!running} onClick={() => start.mutate()} title={!c.player ? 'Choose a player first' : undefined}>
                <Play size={15} aria-hidden /> Run scenario
              </button>
              <button className="btn" disabled={!running || cancel.isPending} onClick={() => cancel.mutate()} title={!running ? 'Nothing is running' : undefined}>
                <Square size={14} aria-hidden /> Cancel
              </button>
            </div>
            {start.isError && <ErrorState error={start.error} />}
            {cancel.isError && <ErrorState error={cancel.error} />}
          </div>
        </Card>

        <div className="min-w-0 space-y-4">
          {ctx.data && (
            <Card title={`${ctx.data.tricode} rotation at cutoff`} subtitle={`Minutes per team game over the ${ctx.data.rotation_basis.basis} (${ctx.data.rotation_basis.team_games} games), normalized to 240`}>
              <div className="flex flex-wrap gap-2 text-[12.5px]">
                {ctx.data.rotation.slice(0, 10).map((r) => (
                  <span key={r.player_id} className="rounded-md border border-border px-2 py-1">
                    {r.name} <span className="tnum text-muted">{num(r.mpg_share_of_240, 0)} min · {num(r.contribution, 1, { signed: true })}</span>
                  </span>
                ))}
              </div>
            </Card>
          )}
          {!job && (
            <Empty title="No scenario run yet">
              {c.player ? 'Adjust the assumptions and press Run scenario.' : 'Choose a player, then press Run scenario.'} Jobs run in the background worker and are saved.
            </Empty>
          )}
          {job && status.isError && <ErrorState error={status.error} onRetry={() => status.refetch()} />}
          {job && status.data && (
            <Card
              title={
                <span className="flex flex-wrap items-center gap-2">
                  Scenario #{job.id}
                  <Badge tone={status.data.status === 'succeeded' ? 'pos' : status.data.status === 'failed' ? 'neg' : status.data.status === 'cancelled' ? 'warn' : 'accent'}>{status.data.status}</Badge>
                  {stale && res && <Badge tone="warn">stale: controls changed, rerun to update</Badge>}
                </span>
              }
              subtitle={running ? undefined : status.data.finished_at ? `Finished ${new Date(status.data.finished_at + 'Z').toLocaleTimeString()}` : undefined}
            >
              {running && (
                <div className="space-y-2">
                  <Spinner label={status.data.message || (status.data.status === 'queued' ? 'Queued; waiting for the worker…' : 'Running…')} />
                  <div className="h-2 w-full overflow-hidden rounded bg-surface-2" role="progressbar" aria-valuenow={Math.round(status.data.progress * 100)} aria-valuemin={0} aria-valuemax={100}>
                    <div className="h-2 bg-accent-strong" style={{ width: `${Math.round(status.data.progress * 100)}%` }} />
                  </div>
                  {status.data.status === 'queued' && <p className="text-[12.5px] text-muted">If this stays queued, the worker process is not running (`make worker`).</p>}
                </div>
              )}
              {status.data.status === 'failed' && <ErrorState error={new Error(status.data.error ?? 'Simulation failed')} onRetry={() => start.mutate()} />}
              {status.data.status === 'cancelled' && <Notice>Cancelled. No results were saved for this run.</Notice>}
              {res && (
                <div className={stale ? 'opacity-70' : ''}>
                  <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">
                    <Stat label="Downside (P10)" value={money(res.downside_base_upside.downside_p10)} sub="player annual value" />
                    <Stat label="Base (P50)" value={money(res.downside_base_upside.base_p50)} sub={`mean ${money(res.player_value.mean)} ± ${money(res.player_value.mc_standard_error)} MC s.e.`} />
                    <Stat label="Upside (P90)" value={money(res.downside_base_upside.upside_p90)} sub="player annual value" />
                  </div>
                  <p className="mt-2 text-[12.5px] text-muted">{res.interval_note}</p>
                  <div className="mt-4 h-[220px] w-full" role="img" aria-label="Histogram of simulated annual value.">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart accessibilityLayer={false} data={hist} margin={{ top: 18, right: 8, left: 4, bottom: 4 }} barCategoryGap={1}>
                        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                        <XAxis dataKey="x" tickFormatter={(v: number) => moneyAxis(Math.abs(v) >= 1e6 ? Math.round(v / 1e5) * 1e5 : v)} tick={AXIS_TICK} minTickGap={30} />
                        <YAxis tick={AXIS_TICK} width={40} />
                        <Tooltip
                          cursor={{ fill: 'var(--surface-2)' }}
                          content={({ active, payload }) => {
                            const b = payload?.[0]?.payload as (typeof hist)[number] | undefined
                            if (!active || !b) return null
                            return (
                              <ChartTip>
                                <div className="tnum">
                                  Between {money(b.lo)} and {money(b.hi)} · {pct(histTotal ? b.n / histTotal : 0, 0)} of simulated outcomes
                                </div>
                              </ChartTip>
                            )
                          }}
                        />
                        <Bar dataKey="n" fill="var(--chart-1)" isAnimationActive={false} />
                        {baseWorthX !== null && <ReferenceLine x={baseWorthX} stroke="var(--chart-1)" strokeDasharray="4 3" strokeWidth={1.5} label={{ value: 'Baseline worth', position: 'top', fill: 'var(--muted)', fontSize: 11 }} />}
                        {salaryX !== null && <ReferenceLine x={salaryX} stroke="var(--chart-3)" strokeDasharray="4 3" strokeWidth={1.5} label={{ value: 'Salary', position: 'top', fill: 'var(--muted)', fontSize: 11 }} />}
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
                    <div>
                      <h3 className="text-[14px] font-semibold">Team effect ({teamName(res.rotation.team_id)})</h3>
                      <p className="tnum mt-1 text-[14px]">
                        Season point margin change: <Delta value={res.team_margin_points.mean} format={(x) => num(x, 1, { signed: true })} /> (P10 {num(res.team_margin_points.p10, 1, { signed: true })}, P90 {num(res.team_margin_points.p90, 1, { signed: true })})
                      </p>
                      <p className="mt-1 text-[13px] text-muted">
                        {res.decision.score_basis}: {num(res.decision.team_margin_score, 1, { signed: true })} points. {res.decision.note}
                      </p>
                      <div className="table-wrap mt-2" tabIndex={0}>
                        <table className="data">
                          <thead>
                            <tr>
                              <th scope="col">Rotation player</th>
                              <th scope="col" className="r">
                                Min before
                              </th>
                              <th scope="col" className="r">
                                After
                              </th>
                              <th scope="col" className="r">
                                Rating
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            <tr>
                              <td className="font-medium">{base.data?.player.name ?? 'Selected player'}</td>
                              <td className="r">{num(res.rotation.player_mpg_before, 1)}</td>
                              <td className="r">{num(res.rotation.player_mpg_after, 1)}</td>
                              <td className="r">{num(res.player_contribution.p50, 1, { signed: true })}</td>
                            </tr>
                            {res.rotation.players
                              .filter((r) => Math.abs(r.mpg_after - r.mpg_before) > 0.05 || r.mpg_before > 10)
                              .map((r) => (
                                <tr key={r.player_id}>
                                  <td>{names.get(r.player_id) ?? `#${r.player_id}`}</td>
                                  <td className="r">{num(r.mpg_before, 1)}</td>
                                  <td className="r">{num(r.mpg_after, 1)}</td>
                                  <td className="r">{num(r.contribution, 1, { signed: true })}</td>
                                </tr>
                              ))}
                          </tbody>
                        </table>
                      </div>
                      <p className="mt-1 text-[12px] text-muted">Rotation minutes total {num(res.rotation.total_after, 1)} of 240 after the change ({res.rotation.displacement_rule.replace(/_/g, ' ')}).</p>
                    </div>
                    <div>
                      <h3 className="text-[14px] font-semibold">Sensitivity (expected-value inputs)</h3>
                      <div className="table-wrap mt-2" tabIndex={0}>
                        <table className="data">
                          <tbody>
                            {res.sensitivity.map((s, i) => (
                              <tr key={i}>
                                <td>{s.control}</td>
                                <td>{s.setting}</td>
                                <td className="r">{money(s.value)}</td>
                                <td className="r">
                                  <Delta value={s.delta} format={(x) => money(x, { signed: true })} />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <h3 className="mt-4 text-[14px] font-semibold">Exact assumptions used</h3>
                      <dl className="mt-1 grid grid-cols-2 gap-x-3 gap-y-1 text-[12.5px]">
                        {Object.entries({
                          'Cutoff': `${res.season} · ${date(res.as_of)}`,
                          'Availability': `${pct(Number(res.assumptions.availability_used), 0)} (${res.assumptions.availability_source})`,
                          'Replacement level': `${res.assumptions.replacement_level} per 100`,
                          'Budget': money(Number(res.assumptions.budget)),
                          'Team games · pace': `${res.assumptions.team_games} · ${num(Number(res.assumptions.pace), 1)}`,
                          'Residuals': String(res.assumptions.residual_sampling),
                          'Seed · draws': `${res.seed} · ${res.draws.toLocaleString()}`,
                          'Runtime': `${res.runtime_s}s`,
                        }).map(([k, v]) => (
                          <div key={k} className="contents">
                            <dt className="text-muted">{k}</dt>
                            <dd className="tnum">{v}</dd>
                          </div>
                        ))}
                      </dl>
                      <p className="mt-2 text-[12px] text-muted">{String(res.assumptions.overtime)}. {String(res.assumptions.wins_note)}</p>
                    </div>
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
