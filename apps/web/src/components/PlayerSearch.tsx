import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { apiGet } from '../lib/api'

interface Hit {
  id: number
  name: string
  first_season: string | null
  last_season: string | null
  is_synthetic: boolean
}

export function PlayerSearch({ onSelect, placeholder = 'Search players…', autoFocus, exclude = [] }: { onSelect: (h: Hit) => void; placeholder?: string; autoFocus?: boolean; exclude?: number[] }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 180)
    return () => clearTimeout(t)
  }, [q])
  const { data, isFetching, isError } = useQuery({
    queryKey: ['search', debounced],
    queryFn: ({ signal }) => apiGet<Hit[]>('/players/search', { q: debounced, limit: 10 }, signal),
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
        id={id}
        role="combobox"
        aria-expanded={open && debounced.length >= 2}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        autoFocus={autoFocus}
        className="input w-full pl-9"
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
      {open && debounced.length >= 2 && (
        <ul id={`${id}-list`} role="listbox" className="absolute z-40 mt-1 max-h-80 w-full overflow-auto rounded-lg border border-border bg-surface py-1 shadow-xl">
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
                {h.first_season?.slice(0, 4)}–{h.last_season?.slice(0, 4)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
