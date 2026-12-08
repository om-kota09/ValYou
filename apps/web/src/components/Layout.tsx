import clsx from 'clsx'
import { Menu, Moon, Sun, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { date } from '../lib/format'
import { useMeta } from '../lib/meta'
import { useNflMeta } from '../lib/nfl'
import { PlayerSearch } from './PlayerSearch'

const NAV = [
  { to: '/', label: 'Overview', end: true },
  { to: '/players', label: 'Players' },
  { to: '/offseason', label: 'Off-season' },
  { to: '/compare', label: 'Compare' },
  { to: '/scenario', label: 'Scenario Lab' },
  { to: '/models', label: 'Models & Data' },
]

const NFL_NAV = [
  { to: '/nfl', label: 'Overview', end: true },
  { to: '/nfl/players', label: 'Players' },
  { to: '/nfl/models', label: 'Models & Data' },
]

function LeagueSwitch({ league }: { league: 'nba' | 'nfl' }) {
  return (
    <div role="group" aria-label="League" className="flex items-center rounded-md border border-border p-0.5 text-[12.5px] font-medium">
      {(['nba', 'nfl'] as const).map((l) => (
        <Link
          key={l}
          to={l === 'nba' ? '/' : '/nfl'}
          aria-current={league === l ? 'page' : undefined}
          className={clsx('rounded-[5px] px-2.5 py-1 transition-colors duration-150', league === l ? 'bg-text text-bg' : 'text-muted hover:text-text')}
        >
          {l.toUpperCase()}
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
        <circle cx="10" cy="10" r="9" fill="var(--accent)" />
        <path d="M1.5 10h17M10 1v18M3.6 3.9c2.6 2.2 2.6 10 0 12.2M16.4 3.9c-2.6 2.2-2.6 10 0 12.2" stroke="var(--bg)" strokeWidth="1.2" fill="none" />
      </svg>
      <span className="text-[18px] font-semibold tracking-[-0.03em] text-text">valyou</span>
    </span>
  )
}

export function Layout({ children }: { children: ReactNode }) {
  const [theme, toggle] = useTheme()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const nav = useNavigate()
  const meta = useMeta()
  const league: 'nba' | 'nfl' = loc.pathname === '/nfl' || loc.pathname.startsWith('/nfl/') ? 'nfl' : 'nba'
  const nflMeta = useNflMeta()
  const items = league === 'nfl' ? NFL_NAV : NAV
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
    league === 'nfl' ? (
      <PlayerSearch key="nfl" league="nfl" onSelect={(h) => nav(`/nfl/players/${h.id}`)} placeholder="Find an NFL player" compact={compact} />
    ) : (
      <PlayerSearch key="nba" onSelect={(h) => nav(`/players/${h.id}`)} placeholder="Find a player" compact={compact} />
    )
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
      <header className="sticky top-0 z-30 border-b border-border bg-bg/85 backdrop-blur-md">
        <div className="page flex h-14 items-stretch gap-6">
          <div className="flex items-center gap-3">
            <Link to="/" className="flex items-center" aria-label="ValYou home">
              <Wordmark />
            </Link>
            <LeagueSwitch league={league} />
          </div>
          <div className="hidden lg:flex">{links(false)}</div>
          <div className="ml-auto flex items-center gap-2">
            <div className="hidden w-64 md:block">
              {search(true)}
            </div>
            {themeButton}
            <button onClick={() => setOpen((o) => !o)} className="btn h-9 w-9 px-0 lg:hidden" aria-expanded={open} aria-controls="mobile-nav" aria-label="Menu">
              {open ? <X size={18} aria-hidden /> : <Menu size={18} aria-hidden />}
            </button>
          </div>
        </div>
      </header>
      {open && (
        <div id="mobile-nav" className="fixed inset-x-0 bottom-0 top-14 z-20 overflow-y-auto border-t border-border bg-bg lg:hidden">
          <div className="page space-y-4 py-4">
            <div className="md:hidden">
              {search(false)}
            </div>
            {links(true)}
          </div>
        </div>
      )}
      <main id="main" className="page min-w-0 flex-1 py-6 lg:py-10">
        {m?.data_mode === 'demo' && (
          <div className="mb-6 rounded-md border border-warn/40 bg-warn-soft px-3 py-2 text-[14px] font-medium text-warn">
            Demo mode: every player, team, salary and game here is synthetic and fictional.
          </div>
        )}
        {children}
      </main>
      <footer className="border-t border-border">
        <div className="page flex flex-col gap-3 py-6 text-[12.5px] text-muted md:flex-row md:items-center md:justify-between">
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
                <span>Built {date(nflMeta.data.built_at)}</span>
                <span className="font-mono text-[11.5px]" title="Hash of every source file in this build">
                  data {nflMeta.data.data_version}
                </span>
              </>
            )}
            {league === 'nba' && m && (
              <>
                <span className="inline-flex items-center gap-1.5 font-medium text-text">
                  <span className={clsx('h-1.5 w-1.5 rounded-full', m.data_mode === 'demo' ? 'bg-warn' : 'bg-pos')} aria-hidden />
                  {m.data_mode_label}
                </span>
                <span>Games through {date(m.latest_game_date)}</span>
                {m.freshness?.latest_move_date && (
                  <span>
                    {m.freshness.upcoming_season} moves through {date(m.freshness.latest_move_date)}
                  </span>
                )}
                {m.last_ingestion && <span>Data refreshed {date(m.last_ingestion.finished_at)}</span>}
                <span className="font-mono text-[11.5px]" title="Hash of every source file in this build">
                  data {m.data_version}
                </span>
              </>
            )}
            {meta.isError && <span className="text-neg">API unreachable</span>}
          </div>
          <div>
            {league === 'nfl'
              ? 'Play data via nflverse (CC BY 4.0) · contracts and cap hits via OverTheCap'
              : 'Box scores via NocturneBear and Kaggle · RAPTOR by FiveThirtyEight (CC BY 4.0) · photos from Wikimedia Commons'}
          </div>
        </div>
      </footer>
    </div>
  )
}
