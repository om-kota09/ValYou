import { AlertTriangle, RefreshCw } from 'lucide-react'
import { Component, useEffect, type ErrorInfo, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { isChunkError, readKey, reloadForChunk, writeKey } from '../lib/chunkReload'
import { leagueOf } from '../lib/leagues'

/** Rendered beside the routes inside Suspense, so its effect runs only once the page's code has loaded. */
export function ChunkLoaded() {
  useEffect(() => {
    if (readKey() === window.location.pathname) writeKey(null)
  }, [])
  return null
}

function Fallback({ pathname }: { pathname: string }) {
  const lg = leagueOf(pathname)
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-md border border-neg/30 bg-neg-soft p-4 text-[14px]">
      <AlertTriangle size={18} className="mt-0.5 text-neg" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="font-semibold">This page hit a problem</div>
        <div className="text-muted">Reloading usually fixes it. If it keeps happening, the other pages still work.</div>
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          className="btn"
          onClick={() => {
            writeKey(null)
            window.location.reload()
          }}
        >
          <RefreshCw size={14} aria-hidden /> Reload
        </button>
        <Link className="btn" to={lg?.base ?? '/'}>
          {lg ? `${lg.label} overview` : 'Home'}
        </Link>
      </div>
    </div>
  )
}

/** Catches a page that crashes or whose code fails to load, so the header and footer stay in place. Key it by pathname. */
export class RouteErrorBoundary extends Component<{ pathname: string; children: ReactNode }, { error: unknown; reloading: boolean; settled: boolean }> {
  state = { error: null as unknown, reloading: false, settled: false }

  static getDerivedStateFromError(error: unknown) {
    return { error }
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    if (isChunkError(error) && reloadForChunk()) {
      this.setState({ reloading: true })
      return
    }
    this.setState({ settled: true })
    console.error(error, info.componentStack)
  }

  render() {
    if (this.state.error === null) return this.props.children
    // Until componentDidCatch decides whether to reload, and while a reload is pending, show nothing rather than flash the message.
    if (this.state.reloading || !this.state.settled) return null
    return <Fallback pathname={this.props.pathname} />
  }
}
