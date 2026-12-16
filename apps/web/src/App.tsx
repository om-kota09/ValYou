import { lazy, Suspense, useEffect, useRef } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigationType, useParams } from 'react-router-dom'
import { Layout } from './components/Layout'
import { NOT_FOUND_TITLE, NotFound } from './components/NotFound'
import { ChunkLoaded, RouteErrorBoundary } from './components/RouteErrorBoundary'
import { Loading } from './components/ui'
import { leagueOf } from './lib/leagues'
import { usePageTitle } from './lib/title'

const Home = lazy(() => import('./pages/Home'))
const Compare = lazy(() => import('./pages/Compare'))
const ModelsData = lazy(() => import('./pages/ModelsData'))
const Offseason = lazy(() => import('./pages/Offseason'))
const Overview = lazy(() => import('./pages/Overview'))
const PlayerProfile = lazy(() => import('./pages/PlayerProfile'))
const Players = lazy(() => import('./pages/Players'))
const ScenarioLab = lazy(() => import('./pages/ScenarioLab'))
const NflOverview = lazy(() => import('./pages/nfl/NflOverview'))
const NflPlayers = lazy(() => import('./pages/nfl/NflPlayers'))
const NflPlayer = lazy(() => import('./pages/nfl/NflPlayer'))
const NflModels = lazy(() => import('./pages/nfl/NflModels'))
const MlbOverview = lazy(() => import('./pages/mlb/MlbOverview'))
const MlbPlayers = lazy(() => import('./pages/mlb/MlbPlayers'))
const MlbPlayer = lazy(() => import('./pages/mlb/MlbPlayer'))
const MlbModels = lazy(() => import('./pages/mlb/MlbModels'))

const PAGE_TITLES: Record<string, string> = {
  '': 'Overview',
  '/players': 'Players',
  '/offseason': 'Off-season',
  '/compare': 'Compare',
  '/scenario': 'Scenario Lab',
  '/models': 'Models & Data',
}

// Addresses from before the NBA moved under /nba; each redirects to its /nba page.
const LEGACY = /^\/(players(\/[^/]+)?|offseason|compare|scenario|models)$/

function title(pathname: string): string {
  const path = pathname.replace(/\/+$/, '') || '/'
  const lg = leagueOf(path)
  if (!lg) return path === '/' ? 'ValYou · Player valuation for the NBA, NFL and MLB' : LEGACY.test(path) ? 'ValYou' : NOT_FOUND_TITLE
  const rest = path.slice(lg.base.length)
  if (lg.nav.some((n) => n.to === path)) return `${lg.label} ${PAGE_TITLES[rest] ?? ''} · ValYou`
  if (/^\/players\/[^/]+$/.test(rest)) return `${lg.label} Player · ValYou`
  return NOT_FOUND_TITLE
}

/** Old NBA addresses (before the NBA moved under /nba) keep working. */
function LegacyNba({ to }: { to: string }) {
  const { search } = useLocation()
  const { id } = useParams()
  return <Navigate replace to={`${to.replace(':id', id ?? '')}${search}`} />
}

export default function App() {
  const loc = useLocation()
  const navType = useNavigationType()
  // Profiles and Compare replace this generic title with their own once their data loads (useTitle).
  const pageTitle = usePageTitle(title(loc.pathname))
  // A new page opens at the top with focus on its content. Back and Forward (POP) keep the
  // browser's restored scroll, redirects (REPLACE, such as an old /players address on first load)
  // leave focus at the start of the document, a #fragment scrolls to its target, and query-string
  // changes (filters, sorting) never move focus or scroll, because only the pathname is watched.
  const prevPath = useRef(loc.pathname)
  useEffect(() => {
    if (prevPath.current === loc.pathname) return
    prevPath.current = loc.pathname
    if (navType !== 'PUSH' || loc.hash) return
    window.scrollTo(0, 0)
    document.getElementById('main')?.focus({ preventScroll: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs on pathname changes only
  }, [loc.pathname])
  return (
    <Layout title={pageTitle}>
      <RouteErrorBoundary key={loc.pathname} pathname={loc.pathname}>
        <Suspense fallback={<Loading rows={5} />}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/nba" element={<Overview />} />
            <Route path="/nba/players" element={<Players />} />
            <Route path="/nba/players/:id" element={<PlayerProfile />} />
            <Route path="/nba/offseason" element={<Offseason />} />
            <Route path="/nba/compare" element={<Compare />} />
            <Route path="/nba/scenario" element={<ScenarioLab />} />
            <Route path="/nba/models" element={<ModelsData />} />
            <Route path="/players" element={<LegacyNba to="/nba/players" />} />
            <Route path="/players/:id" element={<LegacyNba to="/nba/players/:id" />} />
            <Route path="/offseason" element={<LegacyNba to="/nba/offseason" />} />
            <Route path="/compare" element={<LegacyNba to="/nba/compare" />} />
            <Route path="/scenario" element={<LegacyNba to="/nba/scenario" />} />
            <Route path="/models" element={<LegacyNba to="/nba/models" />} />
            <Route path="/nfl" element={<NflOverview />} />
            <Route path="/nfl/players" element={<NflPlayers />} />
            <Route path="/nfl/players/:id" element={<NflPlayer />} />
            <Route path="/nfl/models" element={<NflModels />} />
            <Route path="/mlb" element={<MlbOverview />} />
            <Route path="/mlb/players" element={<MlbPlayers />} />
            <Route path="/mlb/players/:id" element={<MlbPlayer />} />
            <Route path="/mlb/models" element={<MlbModels />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
          <ChunkLoaded />
        </Suspense>
      </RouteErrorBoundary>
    </Layout>
  )
}
