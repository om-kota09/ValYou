import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { Avatar, Badge, Card, Delta, Empty, ErrorState, Loading, Notice, PageHeader, Segmented } from '../components/ui'
import { apiGet, type OffseasonMove, type OffseasonResponse } from '../lib/api'
import { date, money } from '../lib/format'
import { profileHref } from '../lib/leagues'

const KINDS = ['all', 'trade', 'signing', 'draft_signing', 'two_way', 'waived', 'abroad'] as const
const KIND_LABELS: Record<(typeof KINDS)[number], string> = {
  all: 'All moves',
  trade: 'Trades',
  signing: 'Signings',
  draft_signing: 'Draft picks',
  two_way: 'Two-way',
  waived: 'Waived',
  abroad: 'Abroad',
}

function moveText(m: OffseasonMove): string {
  switch (m.kind) {
    case 'trade':
      return `Traded${m.from_team ? ` from ${m.from_team}` : ''} to ${m.to_team ?? '—'}${m.detail ? ` (${m.detail})` : ''}`
    case 'signing':
      return m.from_team && m.from_team === m.to_team ? `Re-signed with ${m.to_team}` : `Signed with ${m.to_team ?? '—'}${m.from_team ? ` (from ${m.from_team})` : ''}`
    case 'draft_signing':
      return `Signed draft deal with ${m.to_team ?? '—'}${m.detail ? ` · ${m.detail}` : ''}`
    case 'two_way':
      return `Two-way contract with ${m.to_team ?? '—'}`
    case 'waived':
      return `Waived by ${m.from_team ?? '—'}`
    case 'abroad':
      return `Left for ${m.detail ?? m.to_team ?? 'a club abroad'}${m.from_team ? ` (from ${m.from_team})` : ''}`
  }
}

export default function Offseason() {
  const [sp, setSp] = useSearchParams()
  const kind = (sp.get('kind') ?? 'all') as (typeof KINDS)[number]
  const team = sp.get('team')
  const set = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '' || v === 'all') n.delete(k)
      else n.set(k, v)
    }
    setSp(n, { replace: true })
  }
  const q = useQuery({
    queryKey: ['offseason', kind, team],
    queryFn: ({ signal }) => apiGet<OffseasonResponse>('/offseason', { kind: kind === 'all' ? null : kind, team }, signal),
    placeholderData: keepPreviousData,
  })
  // The team list and net-value table always come from the unfiltered season.
  const all = useQuery({ queryKey: ['offseason', 'all', null], queryFn: ({ signal }) => apiGet<OffseasonResponse>('/offseason', undefined, signal) })

  const d = q.data
  const failed = q.isError ? q : all.isError ? all : null
  if (failed || !d?.season || !all.data)
    return (
      <div className="space-y-5">
        <PageHeader eyebrow="Off-season" title="Off-season moves">
          Trades, signings, draft-pick deals, waivers and departures between one season and the next, with each player&apos;s estimated value.
        </PageHeader>
        {failed ? (
          <ErrorState error={failed.error} onRetry={() => failed.refetch()} />
        ) : !d || !all.data ? (
          <Loading rows={8} />
        ) : (
          <Empty title="No off-season moves in this data">
            Trades, signings and departures appear here between the Finals and opening night. Until then, see the{' '}
            <Link className="link" to="/nba">
              overview
            </Link>{' '}
            or{' '}
            <Link className="link" to="/nba/players">
              every player
            </Link>
            .
          </Empty>
        )}
      </div>
    )
  const teams = all.data.teams
  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Off-season" title={`${d.season} off-season moves`}>
        <>
          Every trade, signing, draft-pick deal, waiver and departure since the {d.previous_season} season ended, with each player&apos;s estimated {d.previous_season} value
          {d.value_as_of ? ` (as of ${date(d.value_as_of)})` : ''} and, where a contract table lists it, the salary they are owed for {d.season}.
        </>
      </PageHeader>

      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="label block" htmlFor="team-select">
              Team
            </label>
            <select id="team-select" className="input mt-1" value={team ?? ''} onChange={(e) => set({ team: e.target.value || null })}>
              <option value="">All teams</option>
              {teams.map((t) => (
                <option key={t.team} value={t.team}>
                  {t.team}
                </option>
              ))}
            </select>
          </div>
          <div className="min-w-0">
            <span className="label block">Move type</span>
            <div className="mt-1">
              <Segmented label="Move type" value={kind} onChange={(k) => set({ kind: k })} options={KINDS.map((k) => ({ value: k, label: KIND_LABELS[k] }))} />
            </div>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <Card title={`Moves (${d.items.length})`} subtitle={team ? `Involving ${team}` : 'All teams'} className="xl:col-span-2">
          {d.items.length === 0 ? (
            <Empty title="No moves">No moves match these filters.</Empty>
          ) : (
            <div className="table-wrap" tabIndex={0}>
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Date</th>
                    <th scope="col">Player</th>
                    <th scope="col">Move</th>
                    <th scope="col" className="r">
                      {d.previous_season} value
                    </th>
                    <th scope="col" className="r">
                      {d.previous_season} salary
                    </th>
                    <th scope="col" className="r">
                      {d.season} salary
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {d.items.map((m, i) => (
                    <tr key={`${m.player_name}-${m.kind}-${m.date}-${i}`}>
                      <td className="text-muted">{m.date ? date(m.date) : '—'}</td>
                      <td>
                        <span className="mr-2 inline-block align-middle">
                          <Avatar name={m.player_name} url={m.photo_url} size={26} />
                        </span>
                        {m.player_id ? (
                          <Link to={profileHref('nba', m.player_id, { season: d.previous_season })} className="font-medium hover:underline">
                            {m.player_name}
                          </Link>
                        ) : (
                          <span className="font-medium">{m.player_name}</span>
                        )}
                      </td>
                      <td className="min-w-[220px] whitespace-normal">{moveText(m)}</td>
                      <td className="r figure">{money(m.prev_value)}</td>
                      <td className="r figure">{money(m.prev_salary)}</td>
                      <td className="r figure">
                        {money(m.next_salary)}
                        {m.next_option && (
                          <span className="ml-1">
                            <Badge>{m.next_option.replace('_', ' ')}</Badge>
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="Net value moved" subtitle={`Estimated ${d.previous_season} value of players gained minus players sent away (trades and signings of valued players)`}>
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Team</th>
                  <th scope="col" className="r">
                    In
                  </th>
                  <th scope="col" className="r">
                    Out
                  </th>
                  <th scope="col" className="r">
                    Net
                  </th>
                </tr>
              </thead>
              <tbody>
                {teams.map((t) => (
                  <tr key={t.team}>
                    <td>
                      <button className="hover:underline" onClick={() => set({ team: t.team })}>
                        {t.team}
                      </button>
                    </td>
                    <td className="r figure">{money(t.value_in)}</td>
                    <td className="r figure">{money(t.value_out)}</td>
                    <td className="r figure">
                      <Delta value={t.net_value} format={(v) => money(v, { signed: true })} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <Notice tone="info">
        Moves come from Wikipedia&apos;s{' '}
        <a className="underline" href={d.items[0]?.source_url ?? 'https://en.wikipedia.org'} target="_blank" rel="noreferrer">
          season transaction list
        </a>{' '}
        (CC BY-SA 4.0, Wikipedia contributors) and are refreshed with each data build. Values are model estimates from the {d.previous_season} season, not predictions of how a player
        will fit a new team. Salaries for {d.season} come from contract tables captured in June and miss deals signed later.
      </Notice>
    </div>
  )
}
