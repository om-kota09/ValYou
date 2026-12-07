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

const TITLES: Record<string, string> = {
  '/': 'Overview',
  '/players': 'Players',
  '/compare': 'Compare',
  '/scenario': 'Scenario Lab',
  '/models': 'Models & Data',
}

export default function App() {
  const loc = useLocation()
  useEffect(() => {
    const t = TITLES[loc.pathname]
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
        <Route path="*" element={<div className="card p-6">Page not found.</div>} />
      </Routes>
      </Suspense>
    </Layout>
  )
}
