import clsx from 'clsx'
import { ArrowLeftRight, Database, FlaskConical, GitCompare, LayoutDashboard, Menu, Moon, Sun, Users, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { date } from '../lib/format'
import { useMeta } from '../lib/meta'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/players', label: 'Players', icon: Users },
  { to: '/offseason', label: 'Off-season', icon: ArrowLeftRight },
  { to: '/compare', label: 'Compare', icon: GitCompare },
  { to: '/scenario', label: 'Scenario Lab', icon: FlaskConical },
  { to: '/models', label: 'Models & Data', icon: Database },
]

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
    <span className="flex items-baseline gap-2">
      <span className="text-[21px] font-bold tracking-tight text-white">
        val<span className="text-[#2dd4bf]">you</span>
      </span>
    </span>
  )
}

export function Layout({ children }: { children: ReactNode }) {
  const [theme, toggle] = useTheme()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const meta = useMeta()
  // Close the mobile menu on navigation (adjusting state during render).
  const [path, setPath] = useState(loc.pathname)
  if (path !== loc.pathname) {
    setPath(loc.pathname)
    setOpen(false)
  }
  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-1">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          className={({ isActive }) =>
            clsx('flex items-center gap-2.5 rounded-lg px-3 py-2 text-[14px] font-medium', isActive ? 'bg-white/10 text-white' : 'text-nav-text hover:bg-white/5 hover:text-white')
          }
        >
          <Icon size={17} aria-hidden />
          {label}
        </NavLink>
      ))}
    </nav>
  )
  const m = meta.data
  const status = (
    <div className="space-y-1 text-[12px] text-nav-text">
      {m && (
        <>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2 py-0.5 font-medium text-white">
            <span className={clsx('h-1.5 w-1.5 rounded-full', m.data_mode === 'demo' ? 'bg-amber-400' : 'bg-[#2dd4bf]')} aria-hidden />
            {m.data_mode_label}
          </div>
          <div>Games through {date(m.latest_game_date)}</div>
          {m.freshness?.latest_move_date && (
            <div>
              {m.freshness.upcoming_season} moves through {date(m.freshness.latest_move_date)}
            </div>
          )}
          {m.last_ingestion && <div>Data refreshed {date(m.last_ingestion.finished_at)}</div>}
          <div className="truncate" title={m.data_version ?? ''}>
            Data version {m.data_version}
          </div>
        </>
      )}
      {meta.isError && <div className="text-red-300">API unreachable</div>}
    </div>
  )
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <aside className="hidden bg-nav lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:gap-6 lg:p-4">
        <div>
          <Wordmark />
          <div className="mt-0.5 text-[12px] text-nav-text">NBA player valuation</div>
        </div>
        {nav}
        <div className="mt-auto space-y-3">
          {status}
          <button onClick={toggle} className="flex items-center gap-2 rounded-lg px-3 py-2 text-[13px] text-nav-text hover:bg-white/5 hover:text-white" aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
            {theme === 'dark' ? <Sun size={15} aria-hidden /> : <Moon size={15} aria-hidden />}
            {theme === 'dark' ? 'Light theme' : 'Dark theme'}
          </button>
        </div>
      </aside>
      <header className="sticky top-0 z-30 flex items-center justify-between bg-nav px-4 py-2.5 lg:hidden">
        <div className="flex items-baseline gap-2">
          <Wordmark />
          <span className="text-[12px] text-nav-text">NBA player valuation</span>
        </div>
        <div className="flex items-center gap-1">
          <button onClick={toggle} className="rounded-lg p-2 text-nav-text" aria-label="Toggle theme">
            {theme === 'dark' ? <Sun size={18} aria-hidden /> : <Moon size={18} aria-hidden />}
          </button>
          <button onClick={() => setOpen((o) => !o)} className="rounded-lg p-2 text-white" aria-expanded={open} aria-controls="mobile-nav" aria-label="Menu">
            {open ? <X size={20} aria-hidden /> : <Menu size={20} aria-hidden />}
          </button>
        </div>
      </header>
      {open && (
        <div id="mobile-nav" className="sticky top-[52px] z-20 space-y-4 bg-nav px-4 pb-4 lg:hidden">
          {nav}
          {status}
        </div>
      )}
      <main id="main" className="min-w-0 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        {m?.data_mode === 'demo' && (
          <div className="mb-4 rounded-lg border border-amber-400 bg-warn-soft px-3 py-2 text-[14px] font-medium text-warn">
            Demo mode: every player, team, salary and game here is synthetic and fictional.
          </div>
        )}
        {children}
      </main>
    </div>
  )
}
