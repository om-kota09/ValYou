import { useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ValueRangeBar } from '../../components/charts'
import { NotFound } from '../../components/NotFound'
import { Card, ErrorState, HeroPay, HeroVerdict, InfoTip, Initials, Loading, Stat, Verdict } from '../../components/ui'
import { likely, summary } from '../../lib/words'
import { apiGet, isNotFound } from '../../lib/api'
import { useTitle } from '../../lib/title'
import { money, num } from '../../lib/format'
import { JOB_LABEL, type MlbPlayer as Data, type MlbSeasonRow } from '../../lib/mlb'

const BAT_LINE: [string, string][] = [['pa', 'Plate appearances'], ['h', 'Hits'], ['doubles', 'Doubles'], ['hr', 'Home runs'], ['bb', 'Walks'], ['so', 'Strikeouts'], ['sb', 'Stolen bases'], ['rbi', 'Runs batted in']]
const PIT_LINE: [string, string][] = [['bf', 'Batters faced'], ['k', 'Strikeouts'], ['bb_allowed', 'Walks'], ['hr_allowed', 'Home runs allowed'], ['er', 'Earned runs'], ['gs', 'Games started'], ['sv', 'Saves']]

function innings(outs: number | undefined): string {
  if (!outs) return '0'
  return `${Math.floor(outs / 3)}${outs % 3 ? `.${outs % 3}` : ''}`
}

function jobName(job: string): string {
  return JOB_LABEL[job] ?? job
}

/** The season row the page shows: the one in the address if the player has it, otherwise his latest. */
function shownSeason<T extends { season: number }>(seasons: T[], wanted: string | null): T | undefined {
  return seasons.find((x) => x.season === Number(wanted)) ?? seasons[seasons.length - 1]
}

export default function MlbPlayer() {
  const { id } = useParams()
  const [sp, setSp] = useSearchParams()
  const sid = useId()
  const q = useQuery({ queryKey: ['mlb-player', id], queryFn: ({ signal }) => apiGet<Data>(`/mlb/players/${encodeURIComponent(id ?? '')}`, undefined, signal), enabled: !!id?.trim() })
  useTitle(q.data?.name, q.data ? shownSeason(q.data.seasons, sp.get('season'))?.season : null, 'MLB')
  if (!id?.trim() || isNotFound(q.error)) return <NotFound player />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return <Loading rows={8} />
  const p = q.data
  const seasons = p.seasons
  const s: MlbSeasonRow | undefined = shownSeason(seasons, sp.get('season'))
  const job = s?.jobs.map((j) => j.valued_as).join(' + ') || s?.position || s?.role || p.position || p.role
  const age = p.birth_date && s ? s.season - Number(p.birth_date.slice(0, 4)) : null
  const batted = (s?.pa ?? 0) > 0
  const pitched = (s?.bf ?? 0) > 0
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-6 border-b border-border pb-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-end">
        <div className="flex min-w-0 items-start gap-5">
          <div className="enter hidden shrink-0 sm:block" data-testid="profile-avatar">
            <Initials name={p.name} size={112} />
          </div>
          <div className="min-w-0">
            <div className="eyebrow enter">
              MLB · {job} · {s?.team ?? p.latest_team ?? 'no team'} · {s?.season}
            </div>
            <div className="mt-2 flex items-center gap-3">
              <div className="enter shrink-0 sm:hidden" data-testid="profile-avatar">
                <Initials name={p.name} size={56} />
              </div>
              <h1 className="enter min-w-0 text-[30px] font-semibold leading-[1.1] tracking-[-0.03em] text-balance [overflow-wrap:anywhere] sm:text-[38px]">{p.name}</h1>
            </div>
            <div className="enter-2 mt-2 text-[14px] text-muted">
              {[age ? `age ${age} in ${s?.season}` : null, p.debut_season ? `MLB debut ${p.debut_season}` : null, `${seasons[0]?.season}–${seasons[seasons.length - 1]?.season} in the data`].filter(Boolean).join(' · ')}
            </div>
            {p.bbref_id && (
              <div className="enter-2 mt-1 text-[13.5px]">
                <a className="link" href={`https://www.baseball-reference.com/players/${p.bbref_id[0]}/${p.bbref_id}.shtml`} target="_blank" rel="noreferrer">
                  Baseball-Reference page
                </a>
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
                    <InfoTip text="What the league paid this player's position or pitching role that season, split by runs above a replacement player. A model estimate, not a contract offer." label="About worth" />
                  </div>
                  <div className="figure mt-1 text-[40px] font-medium leading-none tracking-[-0.02em]">{money(s.value)}</div>
                  <HeroPay pay={s.salary} typical={s.market_estimate} />
                </div>
                <div className="tnum pb-1 text-[13px] text-muted sm:text-right">
                  {likely(s.value_lo, s.value_hi)}
                  <div>{s.season} season</div>
                </div>
              </div>
              <HeroVerdict worth={s.value} pay={s.salary} typical={s.market_estimate} sub={s.salary !== null ? 'His worth against his salary' : 'His salary isn’t known yet, so against typical pay'} />
              <p className="mt-4 max-w-[62ch] text-[14px] leading-relaxed">
                {summary({ worth: s.value, lo: s.value_lo, hi: s.value_hi, pay: s.salary, payWord: 'salary', typical: s.market_estimate, season: String(s.season) })}
              </p>
              {s.salary_note && (
                <p data-testid="salary-note" className="mt-2 max-w-[62ch] text-[13px] leading-snug text-muted">
                  {s.salary === null ? `His ${s.season} salary isn’t in the file yet. For reference: ` : ''}
                  {s.salary_note}
                </p>
              )}
              <div className="mt-4">
                <ValueRangeBar value={s.value} lo={s.value_lo} hi={s.value_hi} salary={s.salary} market={s.market_estimate} salaryLabel="Salary" />
              </div>
            </>
          ) : (
            <>
              <div className="label flex items-center gap-1">
                Typical pay for players like him
                <InfoTip text="What players with this profile (previous seasons' playing time and results, position or role, age and years since debut) are usually paid." label="About typical pay" />
              </div>
              <div className="figure mt-1 text-[40px] font-medium leading-none tracking-[-0.02em]">{money(s?.market_estimate)}</div>
              <div className="tnum mt-2 text-[13px] text-muted">
                {likely(s?.market_lo, s?.market_hi)} · salary {money(s?.salary)}
              </div>
              <p className="mt-4 text-[13px] text-muted">{p.not_valued_reason ?? `Too few plate appearances or batters faced in ${s?.season} to value.`}</p>
            </>
          )}
        </div>
      </div>

      {s && (
        <Card title={`${s.season} season`} subtitle={`${s.teams.length > 1 ? s.teams.join(', ') : (s.team ?? 'No team')} · ${s.games} games${batted ? ` · ${num(s.pa, 0)} plate appearances` : ''}${pitched ? ` · ${innings(s.stats.ip_outs)} innings` : ''}`}>
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3">
            <Stat
              label="Paid (salary)"
              kind={s.salary === null ? 'text' : 'number'}
              value={s.salary === null ? <span className="text-[18px] font-medium text-muted">Unavailable</span> : money(s.salary)}
              sub={s.salary === null ? (s.salary_known ? 'Not in the salary file' : s.salary_note ? 'Not in the salary file yet; see the note above' : `The salary file runs through ${p.last_salary_season}`) : s.salary_note ? `Paid in ${s.season}; the rest is deferred` : 'Reported pay for the season'}
              tip="Salaries come from a file compiled from Spotrac; 2020 amounts are prorated for the 60-game season."
            />
            <Stat label="Typical pay" value={money(s.market_estimate)} sub={`What players like him usually earn · ${likely(s.market_lo, s.market_hi)}`} tip="LightGBM estimate of the player's share of league payroll from the two previous seasons, times this season's payroll." />
            <Stat
              label="Runs added above a backup"
              kind={s.rar === null ? 'text' : 'number'}
              value={s.rar === null ? <span className="text-[18px] text-muted">n/a</span> : num(s.rar, 1, { signed: true })}
              sub={s.jobs.length ? s.jobs.map((j) => `${jobName(j.valued_as)} ${num(j.rar, 1, { signed: true })}`).join(' · ') : 'Not valued this season'}
              tip="Runs added per plate appearance (prevented per batter faced for pitchers), shrunk toward the league average, above the rate of the players beyond each position's regulars, times plate appearances."
            />
          </div>
          {batted && (
            <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border pt-4 text-[13.5px] sm:grid-cols-4">
              {BAT_LINE.map(([k, label]) => (
                <div key={k}>
                  <dt className="label">{label}</dt>
                  <dd className="figure">{num(s.stats[k] ?? 0, 0)}</dd>
                </div>
              ))}
            </dl>
          )}
          {pitched && (
            <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border pt-4 text-[13.5px] sm:grid-cols-4">
              <div>
                <dt className="label">Innings</dt>
                <dd className="figure">{innings(s.stats.ip_outs)}</dd>
              </div>
              {PIT_LINE.map(([k, label]) => (
                <div key={k}>
                  <dt className="label">{label}</dt>
                  <dd className="figure">{num(s.stats[k] ?? 0, 0)}</dd>
                </div>
              ))}
            </dl>
          )}
        </Card>
      )}

      <Card title="Season by season" subtitle={`Regular seasons since 2011. Salaries run through ${p.last_salary_season}.`}>
        <div className="table-wrap" tabIndex={0}>
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Season</th>
                <th scope="col">Team</th>
                <th scope="col">Valued as</th>
                <th scope="col" className="r">
                  PA
                </th>
                <th scope="col" className="r">
                  BF
                </th>
                <th scope="col" className="r">
                  Runs above repl.
                </th>
                <th scope="col" className="r">
                  Salary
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
                  <td>{x.jobs.map((j) => j.valued_as).join(' + ') || '—'}</td>
                  <td className="r figure">{x.pa ? num(x.pa, 0) : '—'}</td>
                  <td className="r figure">{x.bf ? num(x.bf, 0) : '—'}</td>
                  <td className="r figure">{x.rar === null ? '—' : num(x.rar, 1, { signed: true })}</td>
                  <td className="r figure">{money(x.salary)}</td>
                  <td className="r figure">{money(x.value)}</td>
                  <td className="r figure">{money(x.market_estimate)}</td>
                  <td className="r">
                    {x.salary !== null ? <Verdict short worth={x.value} against={x.salary} basis="pay" /> : <Verdict short worth={x.value} against={x.market_estimate} basis="typical" />}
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
