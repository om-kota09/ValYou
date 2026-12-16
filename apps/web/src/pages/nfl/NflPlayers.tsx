import { keepPreviousData, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { useId } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Card, Empty, ErrorState, Loading, PageHeader, Verdict } from '../../components/ui'
import { apiGet } from '../../lib/api'
import { money, num, pct } from '../../lib/format'
import { useNflMeta, type NflRow } from '../../lib/nfl'
import { NflUnavailable } from './NflOverview'

const GROUPS: [string, string][] = [
  ['', 'All positions'],
  ['QB', 'Quarterbacks'],
  ['RB', 'Running backs'],
  ['WR', 'Wide receivers'],
  ['TE', 'Tight ends'],
  ['OL', 'Offensive line'],
  ['DL', 'Defensive line'],
  ['LB', 'Linebackers'],
  ['DB', 'Defensive backs'],
  ['ST', 'Specialists'],
]
const PAGE = 50

export default function NflPlayers() {
  const meta = useNflMeta()
  const [sp, setSp] = useSearchParams()
  const ids = { season: useId(), pos: useId(), q: useId() }
  const season = Number(sp.get('season') ?? meta.data?.default_season ?? 0)
  const position = sp.get('position') ?? ''
  const name = sp.get('q') ?? ''
  const sort = sp.get('sort') ?? 'value'
  const order = sp.get('order') ?? 'desc'
  const page = Number(sp.get('page') ?? 1)
  const set = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') n.delete(k)
      else n.set(k, v)
    }
    if (!('page' in patch)) n.delete('page')
    setSp(n, { replace: true })
  }
  const q = useQuery({
    queryKey: ['nfl-players', season, position, name, sort, order, page],
    queryFn: ({ signal }) => apiGet<{ total: number; items: NflRow[] }>('/nfl/players', { season, position: position || null, q: name || null, sort, order, page, page_size: PAGE }, signal),
    enabled: !!meta.data?.available && season > 0,
    placeholderData: keepPreviousData,
  })
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={8} />
  if (!meta.data.available) return <NflUnavailable reason={meta.data.reason} />
  // Names sort A to Z on the first click, every other column largest first, as on the NBA list.
  const sortBy = (key: string) => {
    if (sort === key) set({ order: order === 'desc' ? 'asc' : 'desc' })
    else set({ sort: key, order: key === 'name' ? 'asc' : 'desc' })
  }
  const head = (key: string, label: string, right = true) => (
    <th scope="col" className={clsx(right && 'r')} aria-sort={sort === key ? (order === 'asc' ? 'ascending' : 'descending') : undefined}>
      <button className="inline-flex items-center gap-1 uppercase hover:text-text" onClick={() => sortBy(key)}>
        {label}
        {sort === key && (order === 'asc' ? <ArrowUp size={12} aria-hidden /> : <ArrowDown size={12} aria-hidden />)}
      </button>
    </th>
  )
  const total = q.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE))
  return (
    <div>
      <PageHeader eyebrow="NFL · Players" title="Every NFL player with a snap, a stat or a cap hit">
        Quarterbacks, running backs, receivers and tight ends get a worth and a verdict. Every player shows his cap hit and what players like him usually earn.
      </PageHeader>
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={ids.season} className="label block">
            Season
          </label>
          <select id={ids.season} className="input mt-1" value={season} onChange={(e) => set({ season: e.target.value })}>
            {[...(meta.data.seasons ?? [])].reverse().map((s) => (
              <option key={s.season} value={s.season}>
                {s.season}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={ids.pos} className="label block">
            Position
          </label>
          <select id={ids.pos} className="input mt-1" value={position} onChange={(e) => set({ position: e.target.value })}>
            {GROUPS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </div>
        <div className="min-w-[200px] flex-1 sm:max-w-xs">
          <label htmlFor={ids.q} className="label block">
            Name
          </label>
          <input id={ids.q} className="input mt-1 w-full" placeholder="Filter by name" defaultValue={name} onChange={(e) => set({ q: e.target.value })} />
        </div>
      </div>
      <Card title={`${num(total, 0)} players`} subtitle={`${season} regular season. Players at positions we can't value sort by typical pay.`}>
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {!q.data && q.isLoading && <Loading rows={10} />}
        {q.data && q.data.items.length === 0 && <Empty title="No players match these filters" />}
        {q.data && q.data.items.length > 0 && (
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">#</th>
                  {head('name', 'Player', false)}
                  {head('games', 'Games')}
                  {head('snap_share', 'Snap share')}
                  {head('cap_number', 'Cap hit')}
                  {head('value', 'Worth')}
                  {head('market_estimate', 'Typical pay')}
                  {head('surplus', 'Verdict')}
                </tr>
              </thead>
              <tbody>
                {q.data.items.map((r, i) => (
                  <tr key={r.id}>
                    <td className="figure text-faint">{(page - 1) * PAGE + i + 1}</td>
                    <td>
                      <Link className="link font-medium" to={`/nfl/players/${r.id}?season=${season}`}>
                        {r.name}
                      </Link>
                      <div className="text-[12px] text-muted">
                        {r.position} · {r.team ?? 'no team'}
                      </div>
                    </td>
                    <td className="r figure">{r.games}</td>
                    <td className="r figure">{r.snap_share === null ? '—' : pct(r.snap_share, 0)}</td>
                    <td className="r figure">{money(r.cap_number)}</td>
                    <td className="r figure">
                      {r.value === null ? (
                        <span className="text-faint" title="No per-player value from expected points at this position">
                          —
                        </span>
                      ) : (
                        <>
                          {money(r.value)}
                          <div className="text-[11.5px] text-muted">
                            {money(r.value_lo)}–{money(r.value_hi)}
                          </div>
                        </>
                      )}
                    </td>
                    <td className="r figure">{money(r.market_estimate)}</td>
                    <td className="r text-[13px]">
                      <Verdict short worth={r.value} against={r.cap_number} basis="pay" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="mt-4 flex items-center justify-between text-[13px] text-muted">
            <span>
              Page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <button className="btn" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>
                Previous page
              </button>
              <button className="btn" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>
                Next page
              </button>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}
