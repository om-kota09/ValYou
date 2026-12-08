import { lazy, Suspense, useEffect } from 'react'
import { Route, Routes, useLocation } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Loading } from './components/ui'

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

const TITLES: Record<string, string> = {
  '/': 'Overview',
  '/players': 'Players',
  '/compare': 'Compare',
  '/scenario': 'Scenario Lab',
  '/models': 'Models & Data',
  '/nfl': 'NFL Overview',
  '/nfl/players': 'NFL Players',
  '/nfl/models': 'NFL Models & Data',
}

export default function App() {
  const loc = useLocation()
  useEffect(() => {
    const t = TITLES[loc.pathname] ?? (loc.pathname.startsWith('/nfl/players/') ? 'NFL Player' : loc.pathname.startsWith('/players/') ? 'Player' : undefined)
    if (t) document.title = `${t} · ValYou`
  }, [loc.pathname])
  return (
    <Layout>
      <Suspense fallback={<Loading rows={5} />}>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/players" element={<Players />} />
        <Route path="/players/:id" element={<PlayerProfile />} />
        <Route path="/offseason" element={<Offseason />} />
        <Route path="/compare" element={<Compare />} />
        <Route path="/scenario" element={<ScenarioLab />} />
        <Route path="/models" element={<ModelsData />} />
        <Route path="/nfl" element={<NflOverview />} />
        <Route path="/nfl/players" element={<NflPlayers />} />
        <Route path="/nfl/players/:id" element={<NflPlayer />} />
        <Route path="/nfl/models" element={<NflModels />} />
        <Route path="*" element={<div className="card p-6">Page not found.</div>} />
      </Routes>
      </Suspense>
    </Layout>
  )
}
