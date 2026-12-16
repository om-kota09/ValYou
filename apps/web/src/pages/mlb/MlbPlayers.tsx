import { keepPreviousData, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { useId } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Card, Empty, ErrorState, Loading, PageHeader, Verdict } from '../../components/ui'
import { apiGet } from '../../lib/api'
import { money, num } from '../../lib/format'
import { MLB_GROUPS, useMlbMeta, type MlbPlayersResponse } from '../../lib/mlb'
import { MlbUnavailable } from './MlbOverview'

const PAGE = 50

export default function MlbPlayers() {
  const meta = useMlbMeta()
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
    queryKey: ['mlb-players', season, position, name, sort, order, page],
    queryFn: ({ signal }) => apiGet<MlbPlayersResponse>('/mlb/players', { season, position: position || null, q: name || null, sort, order, page, page_size: PAGE }, signal),
    enabled: !!meta.data?.available && season > 0,
    placeholderData: keepPreviousData,
  })
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={8} />
  if (!meta.data.available) return <MlbUnavailable reason={meta.data.reason} />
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
  // Seasons without salaries have nothing to show in a Salary column; the verdict compares with typical pay.
  const showSalary = q.data?.salary_known !== false
  const pages = Math.max(1, Math.ceil(total / PAGE))
  return (
    <div>
      <PageHeader eyebrow="MLB · Players" title="Every MLB player who batted or pitched">
        Every hitter with 100 plate appearances and every pitcher with enough batters faced gets a worth and a verdict. Everyone shows his salary, where known, and what players like him usually earn.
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
            {MLB_GROUPS.map(([v, l]) => (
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
      <Card title={`${num(total, 0)} players`} subtitle={`${season} regular season. Players who played too little to value sort by typical pay. Two-way players add up their hitting and pitching.`}>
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
                  {head('pa', 'PA')}
                  {head('bf', 'BF')}
                  {showSalary && head('salary', 'Salary')}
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
                      <Link className="link font-medium" to={`/mlb/players/${r.id}?season=${season}`}>
                        {r.name}
                      </Link>
                      <div className="text-[12px] text-muted">
                        {r.label ?? r.position ?? r.role} · {r.team ?? 'no team'}
                      </div>
                    </td>
                    <td className="r figure">{r.games}</td>
                    <td className="r figure">{r.pa ? num(r.pa, 0) : '—'}</td>
                    <td className="r figure">{r.bf ? num(r.bf, 0) : '—'}</td>
                    {showSalary && <td className="r figure">{money(r.salary)}</td>}
                    <td className="r figure">
                      {r.value === null ? (
                        <span className="text-faint" title="Too few plate appearances or batters faced to value">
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
                      {r.salary !== null ? <Verdict short worth={r.value} against={r.salary} basis="pay" /> : <Verdict short worth={r.value} against={r.market_estimate} basis="typical" />}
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
