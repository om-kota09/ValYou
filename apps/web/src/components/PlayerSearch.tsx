import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { apiGet } from '../lib/api'

interface NbaHit {
  id: number
  name: string
  first_season: string | null
  last_season: string | null
  is_synthetic: boolean
}

/** An NFL or MLB search hit: string ids from nflverse or Retrosheet. */
interface NflHit {
  id: string
  name: string
  position: string | null
  team: string | null
}

type Hit = NbaHit | NflHit
type Common = { placeholder?: string; autoFocus?: boolean; compact?: boolean }
type Props = (Common & { league?: 'nba'; onSelect: (h: NbaHit) => void; exclude?: number[] }) | (Common & { league: 'nfl' | 'mlb'; onSelect: (h: NflHit) => void; exclude?: string[] })

export function PlayerSearch(props: Props) {
  const { placeholder = 'Search players…', autoFocus, compact = false } = props
  const league = props.league ?? 'nba'
  const exclude = (props.exclude ?? []) as (number | string)[]
  const onSelect = props.onSelect as (h: Hit) => void
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  // The header search takes focus on "/", like most data tools.
  useEffect(() => {
    if (!compact) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (e.key !== '/' || e.metaKey || e.ctrlKey || t.closest('input, textarea, select, [contenteditable]')) return
      e.preventDefault()
      inputRef.current?.focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [compact])
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 180)
    return () => clearTimeout(t)
  }, [q])
  const { data, isFetching, isError } = useQuery({
    queryKey: ['search', league, debounced],
    queryFn: ({ signal }) => (league !== 'nba' ? apiGet<Hit[]>(`/${league}/search`, { q: debounced }, signal) : apiGet<Hit[]>('/players/search', { q: debounced, limit: 10 }, signal)),
    enabled: debounced.length >= 2,
  })
  const hits = (data ?? []).filter((h) => !exclude.includes(h.id))
  // Reset the highlighted row when the results change (adjusting state during render).
  const [shownFor, setShownFor] = useState(debounced)
  if (shownFor !== debounced) {
    setShownFor(debounced)
    setActive(0)
  }
  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [])
  const choose = (h: Hit) => {
    onSelect(h)
    setQ('')
    setOpen(false)
  }
  return (
    <div ref={ref} className="relative w-full">
      <label htmlFor={id} className="sr-only">
        {placeholder}
      </label>
      <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
      <input
        ref={inputRef}
        id={id}
        role="combobox"
        aria-expanded={open && debounced.length >= 2}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        autoFocus={autoFocus}
        className={`input w-full pl-9 ${compact ? 'h-9 min-h-0 bg-surface-2 pr-8 text-[13.5px]' : ''}`}
        placeholder={placeholder}
        value={q}
        onChange={(e) => {
          setQ(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setActive((a) => Math.min(a + 1, hits.length - 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => Math.max(a - 1, 0))
          } else if (e.key === 'Enter' && hits[active]) {
            e.preventDefault()
            choose(hits[active])
          } else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {compact && !q && (
        <kbd aria-hidden className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-border px-1.5 font-mono text-[11px] text-faint">
          /
        </kbd>
      )}
      {open && debounced.length >= 2 && (
        <ul id={`${id}-list`} role="listbox" className="absolute z-40 mt-1 max-h-80 w-full min-w-64 overflow-auto rounded-md border border-border bg-surface py-1 shadow-[var(--shadow-pop)]">
          {isError && <li className="px-3 py-2 text-[13px] text-neg">Search failed. Is the API running?</li>}
          {!isError && hits.length === 0 && <li className="px-3 py-2 text-[13px] text-muted">{isFetching ? 'Searching…' : 'No players match.'}</li>}
          {hits.map((h, i) => (
            <li
              key={h.id}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault()
                choose(h)
              }}
              onMouseEnter={() => setActive(i)}
              className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-[14px] ${i === active ? 'bg-surface-2' : ''}`}
            >
              <span className="truncate font-medium">{h.name}</span>
              <span className="tnum shrink-0 text-[12px] text-muted">
                {'position' in h ? [h.position, h.team].filter(Boolean).join(' · ') : `${h.first_season?.slice(0, 4)}–${h.last_season?.slice(0, 4)}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
