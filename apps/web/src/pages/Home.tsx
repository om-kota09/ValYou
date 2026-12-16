import { useQuery } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { useSyncExternalStore, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ValueRangeBar } from '../components/charts'
import { Avatar, PageHeader, Verdict } from '../components/ui'
import { apiGet, nbaTopParams, type LeagueRow, type PlayersResponse } from '../lib/api'
import { date, money } from '../lib/format'
import { profileHref, type LeagueKey } from '../lib/leagues'
import { useMeta } from '../lib/meta'
import { useMlbMeta, useMlbTop } from '../lib/mlb'
import { useNflMeta, useNflTop } from '../lib/nfl'
import { WORTH } from '../lib/words'

const LG = '(min-width: 64rem)'

/** True while the window is at least the lg breakpoint wide. */
function useWide(): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const mq = window.matchMedia(LG)
      mq.addEventListener('change', onChange)
      return () => mq.removeEventListener('change', onChange)
    },
    () => window.matchMedia(LG).matches,
  )
}

/** One league's top player of a season: who, which season, his worth and the verdict. */
interface TopFact {
  league: LeagueKey
  id: number | string
  name: string
  photo?: string | null
  season: string | number
  worth: number | null
  pay: number | null
  typical: number | null
}

/**
 * The fact line under a league card: links to the player's season. 'loading' keeps its space so
 * the card does not grow when the row arrives; null (league not loaded, or no row) leaves it out.
 */
function FactLine({ fact }: { fact: TopFact | 'loading' | null }) {
  if (fact === null) return null
  const box = 'relative z-10 -mx-2 mt-4 flex min-h-[76px] items-center gap-3 rounded-md px-2 py-2'
  if (fact === 'loading') {
    return (
      <div className={box} aria-hidden>
        <div className="skeleton h-8 w-8 shrink-0 rounded-full" />
        <div className="flex-1 space-y-1.5">
          <div className="skeleton h-4 w-3/4" />
          <div className="skeleton h-3.5 w-1/2" />
        </div>
      </div>
    )
  }
  const against = fact.pay ?? fact.typical
  return (
    <Link to={profileHref(fact.league, fact.id, { season: fact.season })} className={`${box} transition-colors duration-150 hover:bg-surface-2`}>
      <Avatar name={fact.name} url={fact.photo} size={32} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14px] font-medium">{fact.name}</span>
        <span className="block text-[12.5px] text-muted">
          {fact.league.toUpperCase()} {fact.season} · {WORTH.toLowerCase()} <span className="figure text-text">{money(fact.worth)}</span>
        </span>
        <span className="block text-[12.5px]">
          <Verdict short wrap worth={fact.worth} against={against} basis={fact.pay !== null ? 'pay' : 'typical'} />
        </span>
      </span>
    </Link>
  )
}

function LeagueCard({ to, league, title, method, coverage, unavailable, fact }: { to: string; league: string; title: string; method: string; coverage: ReactNode; unavailable?: boolean; fact: TopFact | 'loading' | null }) {
  // The title link stretches over the whole card; the fact line is a separate link above it, so links never nest.
  return (
    <div className="card group relative flex flex-col p-6 transition-[transform,box-shadow] duration-200 ease-[var(--ease-out)] hover:-translate-y-0.5 hover:shadow-[var(--shadow-pop)]">
      <div className="flex items-center justify-between">
        <span className="rounded-md bg-text px-2 py-0.5 text-[12.5px] font-semibold tracking-wide text-bg">{league}</span>
        <ArrowRight size={18} aria-hidden className="text-muted transition-transform duration-200 ease-[var(--ease-out)] group-hover:translate-x-0.5 group-hover:text-text" />
      </div>
      <h2 className="mt-5 text-[22px] font-semibold leading-tight tracking-[-0.02em]">
        <Link to={to} className="after:absolute after:inset-0 after:rounded-[inherit] after:content-['']">
          {title}
        </Link>
      </h2>
      <p className="mt-2 flex-1 text-[14px] leading-relaxed text-muted">{method}</p>
      <FactLine fact={unavailable ? null : fact} />
      <div className="mt-4 border-t border-border pt-4 text-[13px] text-muted">{unavailable ? 'Data not loaded on this server' : coverage}</div>
    </div>
  )
}

/** The NBA top player's worth as a likely range beside his pay, for wide screens. */
function RangeCard({ row, season }: { row: LeagueRow | undefined; season: string }) {
  return (
    <section aria-label="Likely range of the NBA top player's worth" className="card w-[340px] p-5">
      <div className="label">Likely range · NBA {season}</div>
      <div className="mt-1 min-h-[22px] truncate text-[15px] font-semibold">{row ? row.name : <span className="skeleton block h-5 w-2/3" aria-hidden />}</div>
      <div className="mt-3 min-h-[118px]">
        {row ? <ValueRangeBar value={row.value} lo={row.value_lo} hi={row.value_hi} salary={row.salary} market={row.market_estimate} /> : <div className="skeleton h-16" aria-hidden />}
      </div>
      <p className="mt-2 text-[12.5px] leading-snug text-muted">The shaded band is the likely range of his worth: 8 times in 10, his true worth falls inside it. The line marks the single best estimate.</p>
    </section>
  )
}

export default function Home() {
  const nba = useMeta()
  const nfl = useNflMeta()
  const mlb = useMlbMeta()
  const wide = useWide()

  const nbaParams = nba.data ? nbaTopParams(nba.data) : null
  const nbaTop = useQuery({
    queryKey: ['nba-top', nbaParams],
    queryFn: ({ signal }) => apiGet<PlayersResponse>('/players', nbaParams!, signal),
    enabled: nbaParams !== null,
    staleTime: 60_000,
  })
  const nflTop = useNflTop(nfl.data)
  const mlbTop = useMlbTop(mlb.data)

  const nbaRow = nbaTop.data?.items[0]
  const nflRow = nflTop.data?.items[0]
  const mlbRow = mlbTop.data?.items[0]
  const nbaFact: TopFact | 'loading' | null = nbaRow
    ? { league: 'nba', id: nbaRow.player_id, name: nbaRow.name, photo: nbaRow.photo_url, season: nbaTop.data!.season, worth: nbaRow.value, pay: nbaRow.salary, typical: nbaRow.market_estimate }
    : nba.isPending || nbaTop.isLoading
      ? 'loading'
      : null
  const nflFact: TopFact | 'loading' | null = nflRow
    ? { league: 'nfl', id: nflRow.id, name: nflRow.name, season: nflTop.data!.season, worth: nflRow.value, pay: nflRow.cap_number, typical: nflRow.market_estimate }
    : nfl.isPending || nflTop.isLoading
      ? 'loading'
      : null
  const mlbFact: TopFact | 'loading' | null = mlbRow
    ? { league: 'mlb', id: mlbRow.id, name: mlbRow.name, season: mlbTop.data!.season, worth: mlbRow.value, pay: mlbRow.salary, typical: mlbRow.market_estimate }
    : mlb.isPending || mlbTop.isLoading
      ? 'loading'
      : null

  // One line of hard facts, counting only the leagues this server has loaded.
  let eyebrow: ReactNode = 'ValYou'
  if (!nba.isPending && !nfl.isPending && !mlb.isPending) {
    const starts: number[] = []
    if (nba.data?.seasons.length) starts.push(Math.min(...nba.data.seasons.map((s) => Number(s.id.slice(0, 4)))))
    if (nfl.data?.available && nfl.data.seasons?.length) starts.push(Math.min(...nfl.data.seasons.map((s) => s.season)))
    if (mlb.data?.available && mlb.data.seasons?.length) starts.push(Math.min(...mlb.data.seasons.map((s) => s.season)))
    if (starts.length) {
      const parts = [`${starts.length} ${starts.length === 1 ? 'league' : 'leagues'}`, `seasons from ${Math.min(...starts)}`]
      if (nba.data?.latest_game_date) parts.push(`NBA games through ${date(nba.data.latest_game_date)}`)
      eyebrow = parts.join(' · ')
    }
  }

  // The range card keeps its place while the NBA row loads, so the header does not grow when it arrives.
  const showRange = wide && !nba.isError && !nbaTop.isError && (nba.isPending || (nbaParams !== null && (nbaTop.isPending || !!nbaRow)))

  return (
    <div>
      <PageHeader
        eyebrow={<span className="block min-h-[2lh] sm:min-h-0">{eyebrow}</span>}
        title="What players are worth, next to what they are paid"
        actions={showRange ? <RangeCard row={nbaRow} season={nbaParams ? String(nbaParams.season) : ''} /> : undefined}
      >
        ValYou puts a dollar value on each player&apos;s season from public play-by-play and box scores, and sets it beside his pay and a market estimate, with an 80% range on every number. Pick a league.
      </PageHeader>
      <div className="enter-3 grid grid-cols-1 gap-5 md:grid-cols-3">
        <LeagueCard
          to="/nba"
          league="NBA"
          title="NBA players since 2010-11"
          method="A box-score impact model, trained on RAPTOR, splits the league's payroll by points above replacement. Includes a Scenario Lab for trades and minutes."
          coverage={nba.data ? <>Games through {date(nba.data.latest_game_date)}</> : '…'}
          fact={nbaFact}
        />
        <LeagueCard
          to="/nfl"
          league="NFL"
          title="NFL players since 2013"
          method="Expected points added per play values quarterbacks, running backs, receivers and tight ends against their position's pay. Every player has a cap-hit market estimate."
          coverage={nfl.data?.available ? <>{nfl.data.latest_season} season through week {nfl.data.latest_week}</> : '…'}
          unavailable={nfl.data?.available === false}
          fact={nflFact}
        />
        <LeagueCard
          to="/mlb"
          league="MLB"
          title="MLB players since 2011"
          method="Runs added on every plate appearance value hitters within their position and pitchers within their role, splitting what each group was paid."
          coverage={mlb.data?.available ? <>Seasons through {mlb.data.latest_season} · salaries through {mlb.data.last_salary_season}</> : '…'}
          unavailable={mlb.data?.available === false}
          fact={mlbFact}
        />
      </div>
    </div>
  )
}
