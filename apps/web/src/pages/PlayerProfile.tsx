import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { FlaskConical, GitCompare } from 'lucide-react'
import { useId } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { DriverBars, HistoryChart, ValueRangeBar } from '../components/charts'
import { NotFound } from '../components/NotFound'
import { ValueBreakdown } from '../components/ValueBreakdown'
import { useMeta } from '../lib/meta'
import { useTitle } from '../lib/title'
import { Avatar, Badge, Card, Delta, Empty, ErrorState, HeroPay, HeroVerdict, InfoTip, Loading, Notice, Segmented, Stat } from '../components/ui'
import { apiGet, isNotFound, type HistoryPoint, type PlayerInfo, type Valuation } from '../lib/api'
import { date, money, num, pct, STATUS_LABELS, WINDOW_LABELS } from '../lib/format'
import { TYPICAL, TYPICAL_TIP, WORTH_TIP, likely, summary } from '../lib/words'

const WINDOWS = ['latest_game', 'last_7_days', 'last_30_days', 'season_to_date', 'season', 'custom'] as const

interface GameLogs {
  total: number
  items: { game_id: number; date: string; team: string; opponent: string | null; status: string; started: boolean | null; minutes: number | null; pts: number | null; reb: number | null; ast: number | null; fgm: number | null; fga: number | null; fg3m: number | null; fg3a: number | null; tov: number | null; plus_minus: number | null }[]
}

export default function PlayerProfile() {
  const { id } = useParams()
  // Only a plain positive whole number reaches the API: anything else ("abc", "1e3", "-4") is a bad link.
  const validId = /^[1-9]\d*$/.test(id ?? '')
  const pid = Number(id)
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const ids = { asof: useId(), start: useId(), end: useId() }
  const info = useQuery({ queryKey: ['player', pid], queryFn: ({ signal }) => apiGet<PlayerInfo>(`/players/${pid}`, undefined, signal), enabled: validId })
  const lastPlayed = info.data?.seasons.filter((s) => s.games > 0).map((s) => s.season).pop()
  const season = sp.get('season') ?? lastPlayed ?? meta.data?.default_season ?? ''
  const seasonMeta = meta.data?.seasons.find((s) => s.id === season)
  const window = (sp.get('window') ?? 'season_to_date') as (typeof WINDOWS)[number]
  const asOf = sp.get('as_of') ?? seasonMeta?.end ?? null
  const start = sp.get('start')
  const end = sp.get('end')
  const customReady = window !== 'custom' || (!!start && !!end)
  const playoffs = sp.get('playoffs') === '1'
  const set = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') n.delete(k)
      else n.set(k, v)
    }
    setSp(n, { replace: true })
  }
  const val = useQuery({
    queryKey: ['valuation', pid, season, window, asOf, start, end, playoffs],
    queryFn: ({ signal }) =>
      apiGet<Valuation>(`/players/${pid}/valuation`, { season, window, as_of: asOf, start: window === 'custom' ? start : null, end: window === 'custom' ? end : null, include_playoffs: playoffs ? 'true' : null }, signal),
    enabled: validId && !!season && !!asOf && customReady,
    placeholderData: keepPreviousData,
  })
  const hist = useQuery({ queryKey: ['history', pid], queryFn: ({ signal }) => apiGet<{ points: HistoryPoint[]; note: string }>(`/players/${pid}/history`, undefined, signal), enabled: validId })
  useTitle(info.data?.name, season, 'NBA')
  const logs = useQuery({ queryKey: ['logs', pid, season], queryFn: ({ signal }) => apiGet<GameLogs>(`/players/${pid}/game-logs`, { season, page_size: 15 }, signal), enabled: validId && !!season })

  if (!validId || isNotFound(info.error)) return <NotFound player />
  if (info.isError) return <ErrorState error={info.error} onRetry={() => info.refetch()} />
  if (!info.data || !meta.data) return <Loading rows={8} />
  const p = info.data
  const v = val.data
  // Show a result only if it matches the current request (guards against stale overwrites).
  const current = v && v.season === season && v.observation_window.kind === window && v.includes_playoffs === playoffs ? v : undefined
  const playedSeasons = p.seasons.filter((s) => s.games > 0).map((s) => s.season)
  const seasonOptions = meta.data.seasons.filter((s) => playedSeasons.includes(s.id))
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-6 border-b border-border pb-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-end">
        <div className="flex min-w-0 items-start gap-5">
          <div className="enter hidden shrink-0 sm:block" data-testid="profile-avatar">
            <Avatar name={p.name} url={p.photo?.url} size={112} eager />
          </div>
          <div className="min-w-0">
            <div className="eyebrow enter">
              Player · {p.seasons.find((s) => s.season === season)?.team ?? 'no team'} · {season}
            </div>
            <div className="mt-2 flex items-center gap-3">
              <div className="enter shrink-0 sm:hidden" data-testid="profile-avatar">
                <Avatar name={p.name} url={p.photo?.url} size={56} eager />
              </div>
              <h1 className="enter min-w-0 text-[30px] font-semibold leading-[1.1] tracking-[-0.03em] text-balance [overflow-wrap:anywhere] sm:text-[38px]">{p.name}</h1>
            </div>
            <div className="enter-2 mt-2 text-[14px] text-muted">
              {p.position ? `${p.position} · ` : ''}
              {p.first_season?.slice(0, 4)}–{p.last_season?.slice(0, 4)} in the dataset
            </div>
            {p.upcoming && (
              <div className="enter-2 mt-1 text-[13.5px]">
                <span className="font-medium">{p.upcoming.season}:</span> {p.upcoming.team_name ?? 'no roster listing yet'}
                {p.upcoming.age_at_season_start !== null && ` · age ${p.upcoming.age_at_season_start}`}
                {p.upcoming.contracted.length > 0 &&
                  ` · contracted ${p.upcoming.contracted
                    .slice(0, 3)
                    .map((c) => `${c.season} ${money(c.amount)}${c.option ? ` (${c.option.replace('_', ' ')})` : ''}`)
                    .join(', ')}`}
              </div>
            )}
            <div className="enter-3 mt-4 flex flex-wrap gap-2">
              <Link className="btn" to={`/nba/compare?ids=${pid}&season=${season}`}>
                <GitCompare size={15} aria-hidden /> Compare
              </Link>
              <Link className="btn" to={`/nba/scenario?player=${pid}&season=${season}`}>
                <FlaskConical size={15} aria-hidden /> Scenario
              </Link>
            </div>
            {p.photo && (
              <div className="mt-3 text-[11px] text-faint">
                Photo: {p.photo.artist ?? 'Wikimedia Commons contributor'},{' '}
                {p.photo.license_url ? (
                  <a href={p.photo.license_url} target="_blank" rel="noreferrer" className="link">
                    {p.photo.license}
                  </a>
                ) : (
                  p.photo.license
                )}{' '}
                via{' '}
                <a href={p.photo.file_page} target="_blank" rel="noreferrer" className="link">
                  Wikimedia Commons
                </a>
              </div>
            )}
          </div>
        </div>
        <div className="enter-3 card min-w-0 p-5" data-testid="profile-hero">
          {current ? (
            <>
              <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
                <div>
                  <div className="label flex items-center gap-1">
                    {season === lastPlayed ? 'Worth this season' : `Worth in ${season}`}
                    <InfoTip text={`${WORTH_TIP} ${current.value.label}. ${current.value.interval_type}.`} label="About worth" />
                  </div>
                  <div className="figure mt-1 text-[40px] font-medium leading-none tracking-[-0.02em]" data-testid="hero-worth">
                    {money(current.value.estimate)}
                  </div>
                  <HeroPay pay={current.salary.amount} typical={current.market?.estimate ?? null} />
                </div>
                <div className="tnum pb-1 text-[13px] text-muted sm:text-right">
                  {likely(current.value.lo, current.value.hi)}
                  <div>
                    as of {date(current.as_of)}
                    {val.isFetching ? ' · updating…' : ''}
                  </div>
                </div>
              </div>
              <HeroVerdict
                worth={current.value.estimate}
                pay={current.salary.amount}
                typical={current.market?.estimate ?? null}
                sub={
                  current.salary.amount === null
                    ? 'His salary isn’t known yet, so against typical pay'
                    : current.surplus.estimate === null
                      ? current.surplus.reason
                      : current.surplus.lo! < 0 && current.surplus.hi! > 0
                        ? 'Close call: the likely range includes paid about right'
                        : 'Clear even at the edges of the likely range'
                }
              />
              <p className="mt-4 max-w-[62ch] text-[14px] leading-relaxed">
                {summary({ worth: current.value.estimate, lo: current.value.lo, hi: current.value.hi, pay: current.salary.amount, payWord: 'salary', typical: current.market?.estimate, season: current.season })}
              </p>
              <div className="mt-4">
                <ValueRangeBar value={current.value.estimate} lo={current.value.lo} hi={current.value.hi} salary={current.salary.amount} market={current.market?.estimate ?? null} />
              </div>
            </>
          ) : val.isError ? (
            <p className="text-[13.5px] text-muted">The valuation could not be loaded.</p>
          ) : !customReady ? (
            <p className="text-[13.5px] text-muted">Pick a start and end date for the custom window.</p>
          ) : (
            <Loading rows={3} />
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
        <div>
          <label className="label block" htmlFor="season-select">
            Season
          </label>
          <select id="season-select" className="input mt-1" value={season} onChange={(e) => set({ season: e.target.value, as_of: null, start: null, end: null })}>
            {[...seasonOptions].reverse().map((s) => (
              <option key={s.id} value={s.id}>
                {s.id}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label block" htmlFor={ids.asof}>
            Cutoff (as of)
          </label>
          <input id={ids.asof} type="date" className="input mt-1" min={seasonMeta?.start} max={seasonMeta?.end} value={asOf ?? ''} onChange={(e) => set({ as_of: e.target.value || null })} />
        </div>
        <div className="min-w-0">
          <span className="label flex items-center gap-1">
            Observation window
            <InfoTip
              label="About the observation window"
              text={`The window chooses which recent games count as evidence, blended with the prior year. The dollar figures are always an annual value for the ${season} season. Dates are league game dates, inclusive. Including playoff games adds them to the evidence and moves the cutoff to the end of the player's playoff run; the league reference pool stays the regular season.`}
            />
          </span>
          <div className="mt-1">
            <Segmented label="Observation window" value={window} onChange={(w) => set({ window: w })} options={WINDOWS.map((w) => ({ value: w, label: WINDOW_LABELS[w] }))} />
          </div>
        </div>
        <label className="flex min-h-9 items-center gap-2 text-[13.5px]">
          <input type="checkbox" className="accent-[var(--accent)]" checked={playoffs} onChange={(e) => set({ playoffs: e.target.checked ? '1' : null })} />
          Include playoff games
        </label>
        {window === 'custom' && (
          <div className="flex gap-2">
            <div>
              <label className="label block" htmlFor={ids.start}>
                From
              </label>
              <input id={ids.start} type="date" className="input mt-1" min={seasonMeta?.start} max={asOf ?? undefined} value={start ?? ''} onChange={(e) => set({ start: e.target.value || null })} />
            </div>
            <div>
              <label className="label block" htmlFor={ids.end}>
                To
              </label>
              <input id={ids.end} type="date" className="input mt-1" min={start ?? seasonMeta?.start} max={asOf ?? undefined} value={end ?? ''} onChange={(e) => set({ end: e.target.value || null })} />
            </div>
          </div>
        )}
      </div>

      {val.isError && <ErrorState error={val.error} onRetry={() => val.refetch()} />}
      {current && (
        <>
          {current.warnings.length > 0 && (
            <div className="space-y-2">
              {current.warnings.map((w) => (
                <Notice key={w}>{w}</Notice>
              ))}
            </div>
          )}
          {current.playoffs.games > 0 && (
            <Notice tone="info">
              {current.season} playoffs: {current.playoffs.games} games, {num(current.playoffs.minutes, 0)} minutes, {num(current.playoffs.pts_per_game ?? 0, 1)} points and {current.playoffs.plus_minus_per_game !== null && current.playoffs.plus_minus_per_game > 0 ? '+' : ''}
              {num(current.playoffs.plus_minus_per_game ?? 0, 1)} plus-minus per game.{' '}
              {current.includes_playoffs ? 'These games are included in the evidence below.' : 'Tick "Include playoff games" to count them in the evidence.'}
            </Notice>
          )}
          {current.evidence.no_new_evidence && <Notice>{current.evidence.message} Last cutoff with evidence is before {date(current.observation_window.start)}.</Notice>}
          <Card
            title={`${current.season}: pay and impact as of ${date(current.as_of)}`}
            subtitle={`${current.observation_window.label}: ${current.evidence.games} games, ${num(current.evidence.minutes, 0)} minutes (${date(current.observation_window.start)} – ${date(current.observation_window.end)})`}
          >
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3">
              <Stat
                label="Paid"
                kind={current.salary.amount === null ? 'text' : 'number'}
                value={current.salary.amount === null ? <span className="text-[18px] font-medium text-muted">Unavailable</span> : money(current.salary.amount)}
                sub={current.salary.amount === null ? current.salary.reason : current.salary.basis_label}
                tip="His salary for the same season, as reported by the source."
              />
              <Stat
                label={TYPICAL}
                value={current.market ? money(current.market.estimate) : '—'}
                sub={current.market ? `What players like him usually earn · ${likely(current.market.lo, current.market.hi)}` : 'Not available'}
                tip={`${TYPICAL_TIP} ${current.market?.definition ?? ''}`}
              />
              <Stat
                label="Impact on the court"
                value={`${num(current.contribution.estimate, 1, { signed: true })}`}
                sub={`points per 100 possessions compared with an average player`}
                tip={`${current.contribution.basis} ${current.contribution.interval_type}.`}
              />
            </div>
          </Card>
          <ValueBreakdown v={current} />

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <Card title="Worth over his career" subtitle={hist.data?.note}>
              {hist.isError && <ErrorState error={hist.error} onRetry={() => hist.refetch()} />}
              {hist.data && (hist.data.points.length ? <HistoryChart points={hist.data.points} highlightSeason={season} /> : <Empty title="No stored snapshots for this player" />)}
              {!hist.data && hist.isLoading && <Loading rows={4} />}
            </Card>
            <Card title="Evidence in this window" subtitle={`Blended with ${current.evidence.prior_games} prior games (${num(current.evidence.prior_minutes, 0)} min) from the previous 365 days`}>
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Rate</th>
                      <th scope="col" className="r">
                        <span title="Observed in the selected window">Observed</span>
                      </th>
                      <th scope="col" className="r">
                        <span title="Blended with the prior 365 days and shrunk toward league average">Blended</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ['Points /100 poss', 'pts_100', 1],
                      ['True shooting', 'ts_pct', 3],
                      ['Assists /100', 'ast_100', 1],
                      ['Turnovers /100', 'tov_100', 1],
                      ['Usage /100', 'usage_100', 1],
                      ['On-court +/- /100', 'pm_100', 1],
                    ].map(([label, key, dg]) => (
                      <tr key={key as string}>
                        <td>{label}</td>
                        <td className="r">{num(current.evidence.observed[key as string], dg as number)}</td>
                        <td className="r">{num(current.evidence.blended[key as string], dg as number)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-3 text-[13px]">
                <div>
                  <div className="label">Availability</div>
                  <div className="tnum">
                    {current.evidence.games} played · {current.evidence.coach_dnp_games} coach DNP · {current.evidence.unavailable_games} out, of {current.evidence.rostered_games} rostered games
                  </div>
                </div>
                <div>
                  <div className="label">Expected role</div>
                  <div className="tnum">
                    {num(current.value.expected_mpg, 1)} mpg · {pct(current.value.expected_availability, 0)} availability
                  </div>
                </div>
              </div>
              <p className="mt-2 text-[12px] text-muted">
                Shrinkage: {num(current.evidence.shrinkage.k_box_possessions, 0)} pseudo-possessions for box rates and {num(current.evidence.shrinkage.k_plus_minus_possessions, 0)} for plus-minus, {current.evidence.shrinkage.source} on 2011-12 to 2015-16. Per-100 rates use a box-score possession estimate.
              </p>
            </Card>
          </div>

          {current.latest_game && (
            <Card title={`Latest game: ${date(current.latest_game.date)}`} subtitle={current.latest_game.note}>
              <div className="flex flex-wrap gap-6">
                <div className="tnum text-[14px]">
                  {STATUS_LABELS[current.latest_game.status]} · {num(current.latest_game.line.minutes, 0)} min · {current.latest_game.line.pts} pts · {current.latest_game.line.fgm}/{current.latest_game.line.fga} FG · {current.latest_game.line.fg3m}/{current.latest_game.line.fg3a} 3P ·{' '}
                  {(current.latest_game.line.oreb ?? 0) + (current.latest_game.line.dreb ?? 0)} reb · {current.latest_game.line.ast} ast · {current.latest_game.line.tov} tov · {num(current.latest_game.line.plus_minus, 0, { signed: true })} +/-
                </div>
                <div className="text-[14px]">
                  Change in his worth from this game: <Delta value={current.latest_game.effect_on_value} format={(x) => money(x, { signed: true })} />{' '}
                  <span className="text-muted">
                    ({money(current.latest_game.season_to_date_estimate_before?.value)} → {money(current.latest_game.season_to_date_estimate_after?.value)})
                  </span>
                </div>
              </div>
            </Card>
          )}

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Card title="What drives his impact" subtitle={`Player-specific model terms in ${current.contribution.units}`}>
              {current.contribution.drivers ? <DriverBars drivers={current.contribution.drivers} format={(x) => num(x, 2)} /> : <Empty title="Attribution not available for this model type" />}
            </Card>
            <Card title="How the figure moves with other assumptions" subtitle="One assumption changed at a time. The league pool is held fixed, except for replacement level and allocation shape, which are recomputed over the stored pool. The served value splits the budget linearly by points above replacement; the concave rows compress the top of the scale.">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Assumption</th>
                      <th scope="col" className="r">
                        Value
                      </th>
                      <th scope="col" className="r">
                        Change
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {current.sensitivity.map((s, i) => (
                      <tr key={i}>
                        <td>
                          {s.assumption}
                          <div className="text-[12px] text-muted">{s.change}</div>
                        </td>
                        <td className="r">{money(s.value)}</td>
                        <td className="r">
                          <Delta value={s.delta} format={(x) => money(x, { signed: true })} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Card title="Similar historical player-seasons" subtitle={current.comparables.method ?? current.comparables.reason}>
              {current.comparables.items.length === 0 ? (
                <Empty title="No comparables">{current.comparables.reason}</Empty>
              ) : (
                <div className="table-wrap" tabIndex={0}>
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Player-season</th>
                        <th scope="col" className="r">
                          MPG
                        </th>
                        <th scope="col" className="r">
                          Pts/100
                        </th>
                        <th scope="col" className="r">
                          TS%
                        </th>
                        <th scope="col" className="r">
                          Salary
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {current.comparables.items.map((c) => (
                        <tr key={`${c.player_id}-${c.season}`}>
                          <td>
                            <Link className="font-medium hover:underline" to={`/nba/players/${c.player_id}?season=${c.season}`}>
                              {c.name}
                            </Link>
                            <div className="text-[12px] text-muted">{c.season}</div>
                          </td>
                          <td className="r">{num(c.mpg, 1)}</td>
                          <td className="r">{num(c.pts_100, 1)}</td>
                          <td className="r">{pct(c.ts_pct)}</td>
                          <td className="r">
                            {c.salary === null ? (
                              <span className="text-muted">n/a</span>
                            ) : (
                              <>
                                {money(c.salary)}
                                <div className="text-[12px] text-muted">{pct(c.salary_cap_share)} of cap</div>
                              </>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card title="Assumptions and provenance">
              <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-[13.5px] sm:grid-cols-2">
                <div>
                  <dt className="label">Budget</dt>
                  <dd className="tnum">
                    {money(current.assumptions.budget)} ({current.assumptions.budget_basis.replace(/_/g, ' ')})
                  </dd>
                </div>
                <div>
                  <dt className="label">Baseline per pool player</dt>
                  <dd className="tnum">{money(current.assumptions.baseline_salary)}</dd>
                </div>
                <div>
                  <dt className="label">Replacement level</dt>
                  <dd className="tnum">{num(current.assumptions.replacement_level, 1, { signed: true })} per 100 poss (declared)</dd>
                </div>
                <div>
                  <dt className="label">Reference pool</dt>
                  <dd className="tnum">
                    {current.assumptions.pool_size} players as of {date(current.assumptions.pool_as_of)}
                  </dd>
                </div>
                <div>
                  <dt className="label">Pace · team games</dt>
                  <dd className="tnum">
                    {num(current.assumptions.pace, 1)} poss/48 · {current.assumptions.team_games}
                  </dd>
                </div>
                <div>
                  <dt className="label">Points above replacement</dt>
                  <dd className="tnum">{num(current.value.points_above_replacement, 0)} pts of margin</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="label">Learned vs declared</dt>
                  <dd>
                    Learned: {current.assumptions.learned.join(', ')}. Declared: {current.assumptions.declared.join(', ')}.
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="label">Versions</dt>
                  <dd className="break-all text-[12.5px] text-muted">
                    Contribution {current.model_versions.contribution} · Market {current.model_versions.market} · Data {current.data_version}
                  </dd>
                </div>
              </dl>
              {current.assumptions.pool_note && <p className="mt-2 text-[13px] text-warn">{current.assumptions.pool_note}</p>}
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Card title={`Game log · ${season}`} subtitle="Most recent first. Status distinguishes coach's decisions from reported absences; a missing row means the player was not on that team's box score.">
              {logs.isError && <ErrorState error={logs.error} onRetry={() => logs.refetch()} />}
              {logs.data && (
                <div className="table-wrap" tabIndex={0}>
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Date</th>
                        <th scope="col">Opp</th>
                        <th scope="col">Status</th>
                        <th scope="col" className="r">
                          Min
                        </th>
                        <th scope="col" className="r">
                          Pts
                        </th>
                        <th scope="col" className="r">
                          Reb
                        </th>
                        <th scope="col" className="r">
                          Ast
                        </th>
                        <th scope="col" className="r">
                          FG
                        </th>
                        <th scope="col" className="r">
                          +/-
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {logs.data.items.map((g) => (
                        <tr key={g.game_id}>
                          <td>{date(g.date)}</td>
                          <td>{g.opponent}</td>
                          <td>{g.status === 'played' ? (g.started ? 'Started' : 'Bench') : <span className="text-muted">{STATUS_LABELS[g.status] ?? g.status}</span>}</td>
                          <td className="r">{num(g.minutes, 0)}</td>
                          <td className="r">{g.pts ?? '—'}</td>
                          <td className="r">{g.reb ?? '—'}</td>
                          <td className="r">{g.ast ?? '—'}</td>
                          <td className="r">{g.fga === null ? '—' : `${g.fgm}/${g.fga}`}</td>
                          <td className="r">{num(g.plus_minus, 0, { signed: true })}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card title="Missing signals" subtitle="What this estimate cannot see">
              <ul className="space-y-2 text-[13.5px]">
                {current.missing_signals.map((m) => (
                  <li key={m.concept}>
                    <span className="font-medium">{m.concept}.</span> <span className="text-muted">{m.reason}</span>
                  </li>
                ))}
              </ul>
              {current.market?.drivers && (
                <details className="mt-4">
                  <summary className="cursor-pointer text-[13.5px] font-medium">
                    Market estimate drivers <span className="font-normal text-muted">(LightGBM TreeSHAP terms for predicted salary share of cap)</span>
                  </summary>
                  <div className="mt-2">
                    <DriverBars drivers={current.market.drivers} format={(x) => pct(x, 1)} max={6} />
                  </div>
                </details>
              )}
              {p.salaries.some((s) => s.quality_flag) && (
                <p className="mt-3 text-[12.5px] text-muted">
                  <Badge tone="warn">note</Badge> Some salary rows for this player repeat the prior season's amount in the source.
                </p>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
