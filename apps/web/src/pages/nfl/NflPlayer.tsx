import { useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ValueRangeBar } from '../../components/charts'
import { NotFound } from '../../components/NotFound'
import { Card, ErrorState, HeroPay, HeroVerdict, InfoTip, Initials, Loading, Notice, Stat, Verdict } from '../../components/ui'
import { likely, summary } from '../../lib/words'
import { apiGet, isNotFound } from '../../lib/api'
import { useTitle } from '../../lib/title'
import { money, num, pct } from '../../lib/format'
import { type NflPlayer as Data, type NflSeasonRow } from '../../lib/nfl'

// Box-score lines worth showing for each position group.
const STAT_LINES: Record<string, [string, string][]> = {
  QB: [['completions', 'Completions'], ['attempts', 'Attempts'], ['passing_yards', 'Passing yards'], ['passing_tds', 'Passing TDs'], ['passing_interceptions', 'Interceptions'], ['sacks_suffered', 'Sacks taken'], ['rushing_yards', 'Rushing yards']],
  RB: [['carries', 'Carries'], ['rushing_yards', 'Rushing yards'], ['rushing_tds', 'Rushing TDs'], ['targets', 'Targets'], ['receptions', 'Receptions'], ['receiving_yards', 'Receiving yards']],
  WR: [['targets', 'Targets'], ['receptions', 'Receptions'], ['receiving_yards', 'Receiving yards'], ['receiving_tds', 'Receiving TDs'], ['carries', 'Carries']],
  TE: [['targets', 'Targets'], ['receptions', 'Receptions'], ['receiving_yards', 'Receiving yards'], ['receiving_tds', 'Receiving TDs']],
  DEF: [['def_tackles_solo', 'Solo tackles'], ['def_tackle_assists', 'Assisted tackles'], ['def_tackles_for_loss', 'Tackles for loss'], ['def_sacks', 'Sacks'], ['def_qb_hits', 'QB hits'], ['def_interceptions', 'Interceptions'], ['def_pass_defended', 'Passes defended'], ['def_fumbles_forced', 'Forced fumbles']],
  ST: [['fg_made', 'Field goals made'], ['fg_att', 'Field goal attempts'], ['pt_att', 'Punts']],
}

function statLines(group: string | null): [string, string][] {
  if (group && STAT_LINES[group]) return STAT_LINES[group]
  if (group === 'DL' || group === 'LB' || group === 'DB') return STAT_LINES.DEF
  return []
}

function age(birth: string | null, season: number): string | null {
  return birth ? `age ${season - Number(birth.slice(0, 4))} in ${season}` : null
}

/** The season row the page shows: the one in the address if the player has it, otherwise his latest. */
function shownSeason<T extends { season: number }>(seasons: T[], wanted: string | null): T | undefined {
  return seasons.find((x) => x.season === Number(wanted)) ?? seasons[seasons.length - 1]
}

export default function NflPlayer() {
  const { id } = useParams()
  const [sp, setSp] = useSearchParams()
  const sid = useId()
  const q = useQuery({ queryKey: ['nfl-player', id], queryFn: ({ signal }) => apiGet<Data>(`/nfl/players/${encodeURIComponent(id ?? '')}`, undefined, signal), enabled: !!id?.trim() })
  useTitle(q.data?.name, q.data ? shownSeason(q.data.seasons, sp.get('season'))?.season : null, 'NFL')
  if (!id?.trim() || isNotFound(q.error)) return <NotFound player />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return <Loading rows={8} />
  const p = q.data
  const seasons = p.seasons
  const s: NflSeasonRow | undefined = shownSeason(seasons, sp.get('season'))
  const inProgress = s?.season === p.latest_season && (p.latest_week ?? 18) < 18
  const lines = statLines(p.position_group)
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-6 border-b border-border pb-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-end">
        <div className="flex min-w-0 items-start gap-5">
          <div className="enter hidden shrink-0 sm:block" data-testid="profile-avatar">
            <Initials name={p.name} size={112} />
          </div>
          <div className="min-w-0">
            <div className="eyebrow enter">
              NFL · {s?.position ?? p.position} · {s?.team ?? p.latest_team ?? 'no team'} · {s?.season}
            </div>
            <div className="mt-2 flex items-center gap-3">
              <div className="enter shrink-0 sm:hidden" data-testid="profile-avatar">
                <Initials name={p.name} size={56} />
              </div>
              <h1 className="enter min-w-0 text-[30px] font-semibold leading-[1.1] tracking-[-0.03em] text-balance [overflow-wrap:anywhere] sm:text-[38px]">{p.name}</h1>
            </div>
            <div className="enter-2 mt-2 text-[14px] text-muted">
              {[s ? age(p.birth_date, s.season) : null, p.draft ? `drafted ${p.draft.year}, round ${p.draft.round}, pick ${p.draft.pick}` : 'undrafted or draft unknown', `${seasons[0]?.season}–${seasons[seasons.length - 1]?.season} in the data`].filter(Boolean).join(' · ')}
            </div>
            {p.contract && (
              <div className="enter-2 mt-1 text-[13.5px]">
                <span className="font-medium">Latest contract:</span> {p.contract.team}, signed {p.contract.year_signed}, {p.contract.years} {p.contract.years === 1 ? 'year' : 'years'}, {money(p.contract.value)} ({money(p.contract.apy)} a year, {money(p.contract.guaranteed)} guaranteed)
              </div>
            )}
            {seasons.length > 1 && (
              <div className="enter-3 mt-4">
                <label htmlFor={sid} className="label block">
                  Season
                </label>
                <select id={sid} className="input mt-1" value={s?.season} onChange={(e) => setSp({ season: e.target.value }, { replace: true })}>
                  {[...seasons].reverse().map((x) => (
                    <option key={x.season} value={x.season}>
                      {x.season}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </div>
        <div className="enter-3 card min-w-0 p-5" data-testid="profile-hero">
          {s && s.value !== null && s.value_lo !== null && s.value_hi !== null ? (
            <>
              <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
                <div>
                  <div className="label flex items-center gap-1">
                    {s.season === p.latest_season ? 'Worth this season' : `Worth in ${s.season}`}
                    <InfoTip text="What the league paid this position's players that season, split by expected points added above a replacement player. A model estimate, not a contract offer." label="About worth" />
                  </div>
                  <div className="figure mt-1 text-[40px] font-medium leading-none tracking-[-0.02em]">{money(s.value)}</div>
                  <HeroPay pay={s.cap_number} typical={s.market_estimate} />
                </div>
                <div className="tnum pb-1 text-[13px] text-muted sm:text-right">
                  {likely(s.value_lo, s.value_hi)}
                  <div>{inProgress ? `${s.season} through week ${p.latest_week}, full-season pace` : `${s.season} season`}</div>
                </div>
              </div>
              <HeroVerdict worth={s.value} pay={s.cap_number} typical={s.market_estimate} sub={s.cap_number !== null ? 'His worth against his cap hit' : 'His cap hit isn’t known yet, so against typical pay'} />
              <p className="mt-4 max-w-[62ch] text-[14px] leading-relaxed">
                {summary({ worth: s.value, lo: s.value_lo, hi: s.value_hi, pay: s.cap_number, payWord: 'cap hit', typical: s.market_estimate, season: String(s.season) })}
              </p>
              <div className="mt-4">
                <ValueRangeBar value={s.value} lo={s.value_lo} hi={s.value_hi} salary={s.cap_number} market={s.market_estimate} salaryLabel="Cap hit" />
              </div>
            </>
          ) : (
            <>
              <div className="label flex items-center gap-1">
                Typical pay for players like him
                <InfoTip text="What players with this profile (previous season's snaps and stats, position, age and draft slot) are usually paid, as a share of the cap." label="About typical pay" />
              </div>
              <div className="figure mt-1 text-[40px] font-medium leading-none tracking-[-0.02em]">{money(s?.market_estimate)}</div>
              <div className="tnum mt-2 text-[13px] text-muted">
                {likely(s?.market_lo, s?.market_hi)} · cap hit {money(s?.cap_number)}
              </div>
              {!p.valued_position ? (
                <p className="mt-4 text-[13px] text-muted">{p.not_valued_reason}</p>
              ) : (
                <p className="mt-4 text-[13px] text-muted">Too few credited plays in {s?.season} to value from expected points added.</p>
              )}
            </>
          )}
        </div>
      </div>

      {s && (
        <>
          <Card title={`${s.season} season`} subtitle={`${s.team ?? 'No team'} · ${s.games} games${s.offense_snaps ? ` · ${num(s.offense_snaps, 0)} offensive snaps` : ''}${s.defense_snaps ? ` · ${num(s.defense_snaps, 0)} defensive snaps` : ''}`}>
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3">
              <Stat label="Paid (cap hit)" kind={s.cap_number === null ? 'text' : 'number'} value={s.cap_number === null ? <span className="text-[18px] font-medium text-muted">Unavailable</span> : money(s.cap_number)} sub={s.cap_share ? `${pct(s.cap_share)} of the ${s.season} cap` : 'No OverTheCap cap number for this season'} tip="The cap number OverTheCap lists for this player and season." />
              <Stat label="Typical pay" value={money(s.market_estimate)} sub={`What players like him usually earn · ${likely(s.market_lo, s.market_hi)}`} tip="LightGBM estimate of cap share from the previous season's evidence, times this season's cap." />
              <Stat
                label="Points added per play"
                kind={s.shrunk_epa_per_play === null ? 'text' : 'number'}
                value={s.shrunk_epa_per_play === null ? <span className="text-[18px] text-muted">n/a</span> : num(s.shrunk_epa_per_play, 3, { signed: true })}
                sub={s.epa_per_play === null ? 'No credited plays at this position' : `observed ${num(s.epa_per_play, 3, { signed: true })} on ${num(s.plays, 0)} plays`}
                tip="Expected points added per credited play, shrunk toward the position average by an amount fitted from how well odd weeks predict even weeks."
              />
            </div>
            {lines.length > 0 && (
              <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border pt-4 text-[13.5px] sm:grid-cols-4">
                {lines.map(([k, label]) => (
                  <div key={k}>
                    <dt className="label">{label}</dt>
                    <dd className="figure">{num(s.stats[k] ?? 0, 0)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </Card>
          {inProgress && <Notice tone="info">The {s.season} season is in progress: the value scales this player&apos;s production so far to a full season.</Notice>}
        </>
      )}

      <Card title="Season by season" subtitle="Regular seasons. Value appears in seasons with enough credited plays at a valued position.">
        <div className="table-wrap" tabIndex={0}>
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Season</th>
                <th scope="col">Team</th>
                <th scope="col" className="r">
                  Games
                </th>
                <th scope="col" className="r">
                  EPA/play
                </th>
                <th scope="col" className="r">
                  Cap hit
                </th>
                <th scope="col" className="r">
                  Worth
                </th>
                <th scope="col" className="r">
                  Typical pay
                </th>
                <th scope="col" className="r">
                  Verdict
                </th>
              </tr>
            </thead>
            <tbody>
              {[...seasons].reverse().map((x) => (
                <tr key={x.season} className={x.season === s?.season ? 'bg-surface-2' : undefined}>
                  <td>
                    <Link className="link" to={`?season=${x.season}`} replace>
                      {x.season}
                    </Link>
                  </td>
                  <td>{x.team ?? '—'}</td>
                  <td className="r figure">{x.games}</td>
                  <td className="r figure">{x.shrunk_epa_per_play === null ? '—' : num(x.shrunk_epa_per_play, 3, { signed: true })}</td>
                  <td className="r figure">{money(x.cap_number)}</td>
                  <td className="r figure">{money(x.value)}</td>
                  <td className="r figure">{money(x.market_estimate)}</td>
                  <td className="r">
                    {x.cap_number !== null ? <Verdict short worth={x.value} against={x.cap_number} basis="pay" /> : <Verdict short worth={x.value} against={x.market_estimate} basis="typical" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
