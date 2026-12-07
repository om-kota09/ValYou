import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Drivers, HistoryPoint } from '../lib/api'
import { date, FEATURE_SHORT, money, num } from '../lib/format'

/** Estimate over time with its interval band, actual salary and market estimate. */
export function HistoryChart({ points, highlightSeason }: { points: HistoryPoint[]; highlightSeason?: string }) {
  // Insert a gap row between seasons so lines are not drawn across the off-season.
  const rows: Record<string, unknown>[] = []
  let prev: string | null = null
  for (const p of points) {
    if (prev && p.season_id !== prev) rows.push({ as_of: `${p.season_id} start`, gap: true })
    rows.push({ ...p, band: [p.value_lo, p.value_hi] })
    prev = p.season_id
  }
  return (
    <div className="h-[320px] w-full" role="img" aria-label={`Estimated annual value over ${points.length} stored snapshots with 80% range, reported salary and market estimate.`}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 8, right: 12, bottom: 4, left: 4 }}>
          <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
          <XAxis dataKey="as_of" tick={{ fill: 'var(--muted)', fontSize: 11 }} tickFormatter={(v: string) => (v.includes('start') ? '' : v.slice(0, 7))} minTickGap={24} />
          <YAxis tickFormatter={(v) => money(v)} tick={{ fill: 'var(--muted)', fontSize: 12 }} width={62} />
          <Tooltip
            content={({ payload }) => {
              const r = payload?.[0]?.payload as (HistoryPoint & { gap?: boolean }) | undefined
              if (!r || r.gap) return null
              return (
                <div className="rounded-md border border-border bg-surface px-3 py-2 text-[13px] shadow-lg">
                  <div className="font-semibold">
                    {date(r.as_of)} · {r.season_id} {r.team}
                  </div>
                  <div className="tnum">
                    Value {money(r.value)} ({money(r.value_lo)}–{money(r.value_hi)})
                  </div>
                  <div className="tnum">Salary {money(r.salary)}</div>
                  <div className="tnum">Market est. {money(r.market_estimate)}</div>
                  <div className="tnum text-muted">
                    {r.games} games, {num(r.minutes, 0)} min season to date
                  </div>
                  {highlightSeason === r.season_id && <div className="text-accent">Selected season</div>}
                </div>
              )
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Area dataKey="band" name="80% range" stroke="none" fill="var(--chart-1)" fillOpacity={0.15} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="value" name="Estimated value" stroke="var(--chart-1)" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="salary" name="Reported salary" stroke="var(--chart-3)" strokeWidth={2} type="stepAfter" dot={false} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="market_estimate" name="Market estimate" stroke="var(--chart-2)" strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Attribution bars that reconcile: base + sum(effects) = prediction. */
export function DriverBars({ drivers, format, max = 8 }: { drivers: Drivers; format: (v: number) => string; max?: number }) {
  const items = drivers.items.slice(0, max)
  const rest = drivers.items.slice(max).reduce((a, b) => a + b.effect, 0)
  const scale = Math.max(...items.map((i) => Math.abs(i.effect)), Math.abs(rest), 1e-9)
  return (
    <div>
      <ul className="space-y-1.5">
        {items.map((i) => (
          <li key={i.feature} className="grid grid-cols-[minmax(110px,150px)_1fr_72px] items-center gap-2 text-[13px]">
            <span className="truncate" title={i.label}>
              {FEATURE_SHORT[i.feature] ?? i.feature}
              {i.value !== null && <span className="tnum ml-1 text-muted">{Math.abs(i.value) < 2 && i.value % 1 !== 0 ? i.value.toFixed(3) : num(i.value, 1)}</span>}
            </span>
            <span className="relative h-3 rounded bg-surface-2" aria-hidden>
              <span className="absolute top-0 h-3 w-px bg-border" style={{ left: '50%' }} />
              <span
                className={`absolute top-0 h-3 rounded ${i.effect >= 0 ? 'bg-pos' : 'bg-neg'}`}
                style={{ left: i.effect >= 0 ? '50%' : `${50 - (Math.abs(i.effect) / scale) * 50}%`, width: `${(Math.abs(i.effect) / scale) * 50}%`, opacity: 0.75 }}
              />
            </span>
            <span className="tnum text-right">{(i.effect >= 0 ? '+' : '−') + format(Math.abs(i.effect))}</span>
          </li>
        ))}
      </ul>
      <div className="tnum mt-2 border-t border-border pt-2 text-[12.5px] text-muted">
        Baseline {format(drivers.base)} {items.length < drivers.items.length && <>· other features {(rest >= 0 ? '+' : '−') + format(Math.abs(rest))}</>} · prediction {format(drivers.prediction)}{' '}
        {drivers.reconciles ? '· reconciles exactly' : '· does not reconcile (check)'}
      </div>
      <div className="mt-1 text-[12px] text-muted">Method: {drivers.method}. Attributions describe the model's arithmetic, not causes.</div>
    </div>
  )
}
