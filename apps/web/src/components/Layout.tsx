import clsx from 'clsx'
import { Menu, Moon, Sun, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { date } from '../lib/format'
import { useMeta } from '../lib/meta'
import { LEAGUES, leagueOf, profileHref, type LeagueKey } from '../lib/leagues'
import { useMlbMeta } from '../lib/mlb'
import { useNflMeta } from '../lib/nfl'
import { PlayerSearch } from './PlayerSearch'
import { LiveStatus } from './ui'

const REPO_URL = 'https://github.com/om-kota09/ValYou'

/** Hover text for the data hash, which stays out of the visible footer. */
const versionTitle = (v: string | null | undefined) => (v ? `Data version ${v}` : undefined)

function LeagueSwitch({ current }: { current: LeagueKey | null }) {
  return (
    <div role="group" aria-label="League" className="flex items-center rounded-md border border-border p-0.5 text-[12.5px] font-medium">
      {LEAGUES.map((l) => (
        <Link
          key={l.key}
          to={l.base}
          aria-current={current === l.key ? 'page' : undefined}
          className={clsx('rounded-[5px] px-2 py-1 transition-colors duration-150 sm:px-2.5', current === l.key ? 'bg-text text-bg' : 'text-muted hover:text-text')}
        >
          {l.label}
        </Link>
      ))}
    </div>
  )
}

function useTheme(): [string, () => void] {
  const [theme, setTheme] = useState<string>(() => {
    try {
      return localStorage.getItem('valyou-theme') ?? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    } catch {
      return 'light'
    }
  })
  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0f1012' : '#f6f5f1')
    try {
      localStorage.setItem('valyou-theme', theme)
    } catch {
      /* storage unavailable */
    }
  }, [theme])
  return [theme, () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))]
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2">
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden className="shrink-0">
        <rect width="20" height="20" rx="5" fill="var(--accent)" />
        <path d="M5 13.5l3.2-3.6 2.6 2.4L15 7" stroke="var(--bg)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      </svg>
      <span className="text-[18px] font-semibold tracking-[-0.03em] text-text">valyou</span>
    </span>
  )
}

/**
 * Reads the page title out after a page change, for screen readers. It stays quiet on the first
 * page load, which screen readers announce themselves, and follows the title when a page names
 * itself once its data loads (a player's profile).
 */
function RouteAnnouncer({ title }: { title: string }) {
  const [message, setMessage] = useState('')
  // Adjusting state during render: announce once the title differs from the one the site opened with.
  const [last, setLast] = useState(title)
  if (last !== title) {
    setLast(title)
    setMessage(title)
  }
  return <LiveStatus>{message}</LiveStatus>
}

export function Layout({ children, title }: { children: ReactNode; title: string }) {
  const [theme, toggle] = useTheme()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const nav = useNavigate()
  const meta = useMeta()
  const lg = leagueOf(loc.pathname)
  const league = lg?.key ?? null
  const nflMeta = useNflMeta()
  const mlbMeta = useMlbMeta()
  // An item with a show() test waits for the meta, so the Off-season tab never flashes in and out.
  const items = (lg?.nav ?? []).filter((i) => !i.show || (meta.data ? i.show(meta.data) : false))
  // Close the mobile menu on navigation (adjusting state during render).
  const [path, setPath] = useState(loc.pathname)
  if (path !== loc.pathname) {
    setPath(loc.pathname)
    setOpen(false)
  }
  const m = meta.data
  const links = (vertical: boolean) => (
    <nav aria-label="Main" className={clsx('flex', vertical ? 'flex-col gap-1' : 'items-stretch gap-1')}>
      {items.map(({ to, label, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          className={({ isActive }) =>
            clsx(
              'relative flex items-center whitespace-nowrap text-[14px] transition-colors duration-150',
              vertical ? 'rounded-md px-3 py-3' : 'px-3',
              isActive ? 'font-medium text-text' : 'text-muted hover:text-text',
              isActive && vertical && 'bg-surface-2',
            )
          }
        >
          {({ isActive }) => (
            <>
              {label}
              {!vertical && <span aria-hidden className={clsx('absolute inset-x-3 -bottom-px h-0.5 rounded-full bg-accent transition-transform duration-200 ease-[var(--ease-out)]', isActive ? 'scale-x-100' : 'scale-x-0')} />}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  )
  const search = (compact: boolean) =>
    league === 'nfl' || league === 'mlb' ? (
      <PlayerSearch key={league} league={league} onSelect={(h) => nav(profileHref(league, h.id))} placeholder={`Find an ${league.toUpperCase()} player`} compact={compact} />
    ) : league === 'nba' ? (
      <PlayerSearch key="nba" onSelect={(h) => nav(profileHref('nba', h.id, { season: h.last_season }))} placeholder="Find an NBA player" compact={compact} />
    ) : null
  const themeButton = (
    <button onClick={toggle} className="btn h-9 w-9 border-transparent px-0 hover:border-border" aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
      {theme === 'dark' ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
    </button>
  )
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <RouteAnnouncer title={title} />
      <header className="sticky top-0 z-30 border-b border-border bg-bg/85 backdrop-blur-md">
        <div className="page flex h-14 items-stretch gap-2 sm:gap-6">
          <div className="flex items-center gap-2 sm:gap-3">
            <Link to="/" className="flex items-center" aria-label="ValYou home">
              <Wordmark />
            </Link>
            <LeagueSwitch current={league} />
          </div>
          {items.length > 0 && <div className="hidden xl:flex">{links(false)}</div>}
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            {league && <div className="hidden w-64 md:block xl:w-48 2xl:w-64">{search(true)}</div>}
            {themeButton}
            {league && <button onClick={() => setOpen((o) => !o)} className="btn h-9 w-9 px-0 xl:hidden" aria-expanded={open} aria-controls="mobile-nav" aria-label="Menu">
              {open ? <X size={18} aria-hidden /> : <Menu size={18} aria-hidden />}
            </button>}
          </div>
        </div>
      </header>
      {open && league && (
        <div id="mobile-nav" className="fixed inset-x-0 bottom-0 top-14 z-20 overflow-y-auto border-t border-border bg-bg xl:hidden">
          <div className="page space-y-4 py-4">
            <div className="md:hidden">
              {search(false)}
            </div>
            {links(true)}
          </div>
        </div>
      )}
      <main id="main" tabIndex={-1} className="page min-w-0 flex-1 py-6 focus:outline-none lg:py-10">
        {m?.data_mode === 'demo' && (
          <div className="mb-6 rounded-md border border-warn/40 bg-warn-soft px-3 py-2 text-[14px] font-medium text-warn">
            Demo mode: every player, team, salary and game here is synthetic and fictional.
          </div>
        )}
        {children}
      </main>
      <footer className="border-t border-border">
        <div className="page flex flex-col gap-3 pt-6 text-[12.5px] text-muted md:flex-row md:items-center md:justify-between">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {league === 'nfl' && nflMeta.data?.available && (
              <>
                <span className="inline-flex items-center gap-1.5 font-medium text-text">
                  <span className="h-1.5 w-1.5 rounded-full bg-pos" aria-hidden />
                  NFL data
                </span>
                <span>
                  {nflMeta.data.latest_season} through week {nflMeta.data.latest_week}
                </span>
                <span title={versionTitle(nflMeta.data.data_version)}>Built {date(nflMeta.data.built_at)}</span>
              </>
            )}
            {league === 'mlb' && mlbMeta.data?.available && (
              <>
                <span className="inline-flex items-center gap-1.5 font-medium text-text">
                  <span className="h-1.5 w-1.5 rounded-full bg-pos" aria-hidden />
                  MLB data
                </span>
                <span>Seasons through {mlbMeta.data.latest_season}</span>
                <span>Salaries through {mlbMeta.data.last_salary_season}</span>
                <span title={versionTitle(mlbMeta.data.data_version)}>Built {date(mlbMeta.data.built_at)}</span>
              </>
            )}
            {league === 'nba' && m && (
              <>
                <span className="inline-flex items-center gap-1.5 font-medium text-text">
                  <span className={clsx('h-1.5 w-1.5 rounded-full', m.data_mode === 'demo' ? 'bg-warn' : 'bg-pos')} aria-hidden />
                  {m.data_mode_label}
                </span>
                <span title={m.last_ingestion ? undefined : versionTitle(m.data_version)}>Games through {date(m.latest_game_date)}</span>
                {m.freshness?.latest_move_date && (
                  <span>
                    {m.freshness.upcoming_season} moves through {date(m.freshness.latest_move_date)}
                  </span>
                )}
                {m.last_ingestion && <span title={versionTitle(m.data_version)}>Data refreshed {date(m.last_ingestion.finished_at)}</span>}
              </>
            )}
            {league === 'nba' && meta.isError && <span className="text-neg">API unreachable</span>}
          </div>
          <div>
            {lg
              ? lg.credit.map((part) =>
                  typeof part === 'string' ? (
                    part
                  ) : (
                    <a key={part.href} className="link" href={part.href} target="_blank" rel="noreferrer">
                      {part.text}
                    </a>
                  ),
                )
              : 'Valuations for the NBA, NFL and MLB from public play-by-play, box scores and reported pay'}
          </div>
        </div>
        <div className="page flex flex-wrap items-center gap-x-4 gap-y-1 pb-6 pt-3 text-[12.5px] text-muted">
          <a className="link" href={REPO_URL}>
            Source code
          </a>
          <a className="link" href="/api/v1/docs">
            API
          </a>
          {lg ? (
            <Link className="link" to={`${lg.base}/models`}>
              How it works
            </Link>
          ) : (
            <a className="link" href={`${REPO_URL}/blob/main/docs/methodology.md`}>
              How it works
            </a>
          )}
          <a className="link" href={`${REPO_URL}/blob/main/LICENSE`}>
            MIT license
          </a>
        </div>
      </footer>
    </div>
  )
}
