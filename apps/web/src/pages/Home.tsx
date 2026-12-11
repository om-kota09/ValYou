import { ArrowRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PageHeader } from '../components/ui'
import { date } from '../lib/format'
import { useMeta } from '../lib/meta'
import { useMlbMeta } from '../lib/mlb'
import { useNflMeta } from '../lib/nfl'

function LeagueCard({ to, league, title, method, coverage, unavailable }: { to: string; league: string; title: string; method: string; coverage: ReactNode; unavailable?: boolean }) {
  return (
    <Link to={to} className="card group flex flex-col p-6 transition-[transform,box-shadow] duration-200 ease-[var(--ease-out)] hover:-translate-y-0.5 hover:shadow-[var(--shadow-pop)]">
      <div className="flex items-center justify-between">
        <span className="rounded-md bg-text px-2 py-0.5 text-[12.5px] font-semibold tracking-wide text-bg">{league}</span>
        <ArrowRight size={18} aria-hidden className="text-muted transition-transform duration-200 ease-[var(--ease-out)] group-hover:translate-x-0.5 group-hover:text-text" />
      </div>
      <h2 className="mt-5 text-[22px] font-semibold leading-tight tracking-[-0.02em]">{title}</h2>
      <p className="mt-2 flex-1 text-[14px] leading-relaxed text-muted">{method}</p>
      <div className="mt-5 border-t border-border pt-4 text-[13px] text-muted">{unavailable ? 'Data not loaded on this server' : coverage}</div>
    </Link>
  )
}

export default function Home() {
  const nba = useMeta()
  const nfl = useNflMeta()
  const mlb = useMlbMeta()
  return (
    <div>
      <PageHeader eyebrow="ValYou" title="What players are worth, next to what they are paid">
        ValYou puts a dollar value on each player&apos;s season from public play-by-play and box scores, and sets it beside his pay and a market estimate, with an 80% range on every number. Pick a league.
      </PageHeader>
      <div className="enter-3 grid grid-cols-1 gap-5 md:grid-cols-3">
        <LeagueCard
          to="/nba"
          league="NBA"
          title="NBA players since 2010-11"
          method="A box-score impact model, trained on RAPTOR, splits the league's payroll by points above replacement. Includes a Scenario Lab for trades and minutes."
          coverage={nba.data ? <>Games through {date(nba.data.latest_game_date)}</> : '…'}
        />
        <LeagueCard
          to="/nfl"
          league="NFL"
          title="NFL players since 2013"
          method="Expected points added per play values quarterbacks, running backs, receivers and tight ends against their position's pay. Every player has a cap-hit market estimate."
          coverage={nfl.data?.available ? <>{nfl.data.latest_season} season through week {nfl.data.latest_week}</> : '…'}
          unavailable={nfl.data?.available === false}
        />
        <LeagueCard
          to="/mlb"
          league="MLB"
          title="MLB players since 2011"
          method="Runs added on every plate appearance value hitters within their position and pitchers within their role, splitting what each group was paid."
          coverage={mlb.data?.available ? <>Seasons through {mlb.data.latest_season} · salaries through {mlb.data.last_salary_season}</> : '…'}
          unavailable={mlb.data?.available === false}
        />
      </div>
    </div>
  )
}
