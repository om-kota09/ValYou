import { lazy, Suspense, useEffect } from 'react'
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { Layout } from './components/Layout'
import { ChunkLoaded, RouteErrorBoundary } from './components/RouteErrorBoundary'
import { Loading } from './components/ui'
import { leagueOf } from './lib/leagues'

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

function title(pathname: string): string {
  const lg = leagueOf(pathname)
  if (!lg) return 'ValYou · Player valuation for the NBA, NFL and MLB'
  const rest = pathname.slice(lg.base.length).replace(/\/$/, '')
  const page = PAGE_TITLES[rest] ?? (rest.startsWith('/players/') ? 'Player' : null)
  return page ? `${lg.label} ${page} · ValYou` : 'ValYou'
}

/** Old NBA addresses (before the NBA moved under /nba) keep working. */
function LegacyNba({ to }: { to: string }) {
  const { search } = useLocation()
  const { id } = useParams()
  return <Navigate replace to={`${to.replace(':id', id ?? '')}${search}`} />
}

export default function App() {
  const loc = useLocation()
  useEffect(() => {
    document.title = title(loc.pathname)
  }, [loc.pathname])
  return (
    <Layout>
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
            <Route path="*" element={<div className="card p-6">Page not found.</div>} />
          </Routes>
          <ChunkLoaded />
        </Suspense>
      </RouteErrorBoundary>
    </Layout>
  )
}
