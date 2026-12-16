import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMeta } from '../lib/meta'
import { SeasonPicker } from '../components/SeasonPicker'
import { Avatar, Badge, Card, Empty, ErrorState, Loading, PageHeader, Verdict } from '../components/ui'
import { apiGet, type PlayersResponse } from '../lib/api'
import { date, money, num, pct } from '../lib/format'
import { profileHref } from '../lib/leagues'

const COLS: { key: string; label: string; sortable?: string; right?: boolean }[] = [
  { key: 'name', label: 'Player', sortable: 'name' },
  { key: 'value', label: 'Worth', sortable: 'value', right: true },
  { key: 'salary', label: 'Paid', sortable: 'salary', right: true },
  { key: 'surplus', label: 'Verdict', sortable: 'surplus', right: true },
  { key: 'market', label: 'Typical pay', sortable: 'market', right: true },
  { key: 'value_vs_market', label: 'vs typical pay', sortable: 'value_vs_market', right: true },
  { key: 'contribution', label: 'Impact', sortable: 'contribution', right: true },
  { key: 'games', label: 'GP', sortable: 'games', right: true },
  { key: 'minutes', label: 'Min', sortable: 'minutes', right: true },
]

export default function Players() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const [qInput, setQInput] = useState(sp.get('q') ?? '')
  const ids = { q: useId(), team: useId(), role: useId(), mg: useId() }
  const season = sp.get('season') ?? meta.data?.default_season ?? ''
  const params = {
    season,
    as_of: sp.get('as_of'),
    q: sp.get('q'),
    team: sp.get('team'),
    role: sp.get('role'),
    min_games: Number(sp.get('min_games') ?? 0),
    sort: sp.get('sort') ?? 'value',
    order: sp.get('order') ?? 'desc',
    page: Number(sp.get('page') ?? 1),
    page_size: 25,
  }
  const set = (patch: Record<string, string | null>, resetPage = true) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') n.delete(k)
      else n.set(k, v)
    }
    if (resetPage) n.delete('page')
    setSp(n, { replace: true })
  }
  useEffect(() => {
    const t = setTimeout(() => {
      if ((sp.get('q') ?? '') !== qInput) set({ q: qInput || null })
    }, 250)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qInput])
  const teams = useQuery({ queryKey: ['teams', season], queryFn: ({ signal }) => apiGet<{ id: number; tricode: string; name: string }[]>('/teams', { season }, signal), enabled: !!season })
  const q = useQuery({ queryKey: ['players', params], queryFn: ({ signal }) => apiGet<PlayersResponse>('/players', params, signal), enabled: !!season, placeholderData: keepPreviousData })
  if (meta.isError) return <ErrorState error={meta.error} onRetry={() => meta.refetch()} />
  if (!meta.data) return <Loading rows={6} />
  const d = q.data
  const pages = d ? Math.max(1, Math.ceil(d.total / d.page_size)) : 1
  // Seasons without reported salaries swap salary and surplus for the gap to the market estimate.
  const hidden = d?.salary_available === false ? ['salary', 'surplus'] : ['value_vs_market']
  const cols = COLS.filter((c) => !hidden.includes(c.key))
  const sortBy = (key: string) => {
    if (params.sort === key) set({ order: params.order === 'desc' ? 'asc' : 'desc' })
    else set({ sort: key, order: key === 'name' ? 'asc' : 'desc' })
  }
  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Players" title="Every player in the league pool">
        Every player this season with what his play was worth, what he was paid and whether that makes him underpaid or overpaid. Click a column to sort.
      </PageHeader>
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[200px] flex-1">
            <label htmlFor={ids.q} className="label block">
              Name
            </label>
            <input id={ids.q} className="input mt-1 w-full" placeholder="Filter by name" value={qInput} onChange={(e) => setQInput(e.target.value)} />
          </div>
          <SeasonPicker meta={meta.data} season={season} asOf={params.as_of} onChange={(s, a) => set({ season: s, as_of: a, team: null })} />
          <div>
            <label htmlFor={ids.team} className="label block">
              Team
            </label>
            <select id={ids.team} className="input mt-1" value={params.team ?? ''} onChange={(e) => set({ team: e.target.value || null })}>
              <option value="">All teams</option>
              {(teams.data ?? []).map((t) => (
                <option key={t.id} value={t.tricode}>
                  {t.tricode}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={ids.role} className="label block">
              Role
            </label>
            <select id={ids.role} className="input mt-1" value={params.role ?? ''} onChange={(e) => set({ role: e.target.value || null })}>
              <option value="">All roles</option>
              <option value="starter">Starter (30+ exp. mpg)</option>
              <option value="rotation">Rotation (24–30)</option>
              <option value="bench">Bench (12–24)</option>
              <option value="fringe">Fringe (&lt;12)</option>
            </select>
          </div>
          <div>
            <label htmlFor={ids.mg} className="label block">
              Min. games
            </label>
            <select id={ids.mg} className="input mt-1" value={params.min_games} onChange={(e) => set({ min_games: e.target.value === '0' ? null : e.target.value })}>
              {[0, 10, 20, 40, 60].map((g) => (
                <option key={g} value={g}>
                  {g}+
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {!d && q.isLoading && <Loading rows={10} />}
      {d && (
        <Card
          title={`${d.total} players`}
          subtitle={`Snapshot ${date(d.snapshot_as_of)} · pool of ${d.pool_size} · worth is for the ${d.season} season · impact is points per 100 possessions against an average player${d.salary_available ? '' : ' · salaries for this season aren’t known yet, so players are compared with typical pay'}`}
          actions={q.isFetching ? <span className="text-[13px] text-muted">Updating…</span> : undefined}
        >
          {d.items.length === 0 ? (
            <Empty title={d.empty_reason ?? 'No results'}>Try clearing a filter or choosing another season.</Empty>
          ) : (
            <div className="table-wrap" tabIndex={0}>
              <table className="data">
                <thead>
                  <tr>
                    {cols.map((c) => (
                      <th key={c.key} scope="col" className={c.right ? 'r' : ''} aria-sort={params.sort === c.sortable ? (params.order === 'asc' ? 'ascending' : 'descending') : 'none'}>
                        {c.sortable ? (
                          <button className="inline-flex items-center gap-1 hover:text-text" onClick={() => sortBy(c.sortable!)}>
                            {c.label}
                            {params.sort === c.sortable && (params.order === 'asc' ? <ArrowUp size={12} aria-hidden /> : <ArrowDown size={12} aria-hidden />)}
                          </button>
                        ) : (
                          c.label
                        )}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {d.items.map((r) => (
                    <tr key={r.player_id}>
                      <td>
                        <span className="mr-2 inline-block align-middle">
                          <Avatar name={r.name} url={r.photo_url} size={26} />
                        </span>
                        <Link to={profileHref('nba', r.player_id, { season: d.season, asOf: params.as_of })} className="font-medium hover:underline">
                          {r.name}
                        </Link>{' '}
                        <span className="text-[12px] text-muted">
                          {r.team} · {r.role}
                        </span>
                        {r.games < 10 && (
                          <span className="ml-1">
                            <Badge tone="warn">small sample</Badge>
                          </span>
                        )}
                      </td>
                      <td className="r figure font-medium">{money(r.value)}</td>
                      {d.salary_available && (
                        <>
                          <td className="r figure">
                            {r.salary === null ? <span className="text-muted" title="No salary record for this player-season">n/a</span> : money(r.salary)}
                            {r.salary_quality_flag && <span title="The source lists the same salary as last season, which may be a copying error" className="ml-1 text-warn">*</span>}
                          </td>
                          <td className="r">{r.salary === null ? <span className="text-muted">n/a</span> : <Verdict short worth={r.value} against={r.salary} basis="pay" />}</td>
                        </>
                      )}
                      <td className="r figure">{money(r.market_estimate)}</td>
                      {!d.salary_available && (
                        <td className="r" title="His worth against what players like him usually earn (salaries for this season aren't known yet)">
                          <Verdict short worth={r.value} against={r.market_estimate} basis="typical" />
                        </td>
                      )}
                      <td className="r" title="Points per 100 possessions compared with an average player">{num(r.contribution, 1, { signed: true })}</td>
                      <td className="r">{r.games}</td>
                      <td className="r">{num(r.minutes, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[13px] text-muted">
            <span>
              Page {d.page} of {pages} · values are availability-adjusted; ranges are {pct(0.8, 0)} predictive intervals
            </span>
            <div className="flex gap-2">
              <button className="btn" disabled={d.page <= 1} onClick={() => set({ page: String(d.page - 1) }, false)}>
                <ChevronLeft size={14} aria-hidden /> Previous
              </button>
              <button className="btn" disabled={d.page >= pages} onClick={() => set({ page: String(d.page + 1) }, false)}>
                Next <ChevronRight size={14} aria-hidden />
              </button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
