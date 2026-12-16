import { Link, useLocation, useNavigate } from 'react-router-dom'
import { LEAGUES, leagueOf, profileHref } from '../lib/leagues'
import { useTitle } from '../lib/title'
import { PlayerSearch } from './PlayerSearch'
import { PageHeader } from './ui'

export const NOT_FOUND_TITLE = 'Page not found · ValYou'

/** What a bad link or an unknown player id lands on: a heading, a player search and links onward. */
export function NotFound({ player = false }: { player?: boolean }) {
  const { pathname } = useLocation()
  const nav = useNavigate()
  const lg = leagueOf(pathname)
  const key = lg?.key ?? null
  // The tab says so even on a player address, whose generic title would read 'NBA Player'.
  useTitle('Page not found')
  const links = lg
    ? [
        { to: lg.base, label: `${lg.label} overview` },
        { to: `${lg.base}/players`, label: `All ${lg.label} players` },
        ...(lg.key === 'nba' ? [{ to: '/nba/compare', label: 'Compare players' }] : []),
        { to: '/', label: 'Home' },
      ]
    : [...LEAGUES.map((l) => ({ to: l.base, label: `${l.label} overview` })), { to: '/', label: 'Home' }]
  return (
    <div className="space-y-6">
      <PageHeader eyebrow={lg ? lg.label : 'ValYou'} title={player ? 'Player not found' : 'Page not found'}>
        {player
          ? `No ${lg ? `${lg.label} ` : ''}player has the id in this address. Search for the player by name instead.`
          : 'Nothing lives at this address. It may be mistyped, or the page may have moved.'}
      </PageHeader>
      {key && (
        <div className="max-w-md">
          {key === 'nba' ? (
            <PlayerSearch key="nba" onSelect={(h) => nav(profileHref('nba', h.id, { season: h.last_season }))} placeholder="Find an NBA player" />
          ) : (
            <PlayerSearch key={key} league={key} onSelect={(h) => nav(profileHref(key, h.id))} placeholder={`Find an ${key.toUpperCase()} player`} />
          )}
        </div>
      )}
      <nav aria-label="Where to go next">
        <ul className="flex flex-wrap gap-x-5 gap-y-2 text-[14px]">
          {links.map((l) => (
            <li key={l.to}>
              <Link className="link" to={l.to}>
                {l.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  )
}
