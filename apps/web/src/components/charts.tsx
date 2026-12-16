import { AXIS_TICK } from '../lib/chartStyle'
import type { ReactNode } from 'react'
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Drivers, HistoryPoint } from '../lib/api'
import { date, FEATURE_SHORT, money, moneyAxis, niceTicks, num } from '../lib/format'

/** The one tooltip look used by every chart. */
export function ChartTip({ children }: { children: ReactNode }) {
  return <div data-testid="chart-tip" className="rounded-md border border-border bg-surface px-3 py-2 text-[12.5px] leading-relaxed shadow-[var(--shadow-pop)]">{children}</div>
}


/**
 * Salary, estimated value and market estimate on one dollar scale: the 80% value range as a
 * band, the estimate as a tick, salary and market estimate as markers. Reads at a glance whether
 * the salary sits inside the plausible range.
 */
export function ValueRangeBar({ value, lo, hi, salary, market, salaryLabel = 'Paid' }: { value: number; lo: number; hi: number; salary: number | null; market: number | null; salaryLabel?: string }) {
  const { ticks, top } = niceTicks(Math.max(hi, salary ?? 0, market ?? 0, 1))
  const at = (x: number) => `${Math.max(0, Math.min(100, (x / top) * 100))}%`
  return (
    <figure className="m-0" aria-label={`Worth ${money(value)}, likely ${money(lo)} to ${money(hi)}${salary !== null ? `; ${salaryLabel.toLowerCase()} ${money(salary)}` : ''}${market !== null ? `; typical pay ${money(market)}` : ''}.`}>
      <div className="relative h-16">
        <div className="absolute inset-x-0 top-7 h-px bg-border-strong" aria-hidden />
        <div className="grow-x absolute top-4 h-6 rounded-[3px] bg-chart-1/20 ring-1 ring-inset ring-chart-1/40" style={{ left: at(lo), width: `calc(${at(hi)} - ${at(lo)})` }} aria-hidden />
        <div className="absolute top-2.5 h-9 w-0.5 -translate-x-1/2 rounded-full bg-chart-1" style={{ left: at(value) }} aria-hidden />
        {market !== null && (
          <div className="absolute top-4 h-6 w-0 -translate-x-1/2 border-l-2 border-dashed border-chart-2" style={{ left: at(market) }} aria-hidden />
        )}
        {salary !== null && (
          <div className="absolute top-[22px] h-3 w-3 -translate-x-1/2 rotate-45 rounded-[2px] bg-chart-3 ring-2 ring-surface" style={{ left: at(salary) }} aria-hidden />
        )}
        <div className="absolute inset-x-0 bottom-0 flex justify-between font-mono text-[10.5px] text-faint" aria-hidden>
          {ticks.map((t) => (
            <span key={t}>{moneyAxis(t)}</span>
          ))}
        </div>
      </div>
      <figcaption className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-3 w-4 rounded-[2px] bg-chart-1/25 ring-1 ring-inset ring-chart-1/50" aria-hidden /> Worth (likely range)
        </span>
        {salary !== null && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rotate-45 rounded-[2px] bg-chart-3" aria-hidden /> {salaryLabel}
          </span>
        )}
        {market !== null && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 border-l-2 border-dashed border-chart-2" aria-hidden /> Typical pay for players like him
          </span>
        )}
      </figcaption>
    </figure>
  )
}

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
    <div className="h-[320px] w-full" role="img" aria-label={`Worth over ${points.length} updates with its likely range, salary and typical pay.`}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 28, bottom: 4, left: 4 }}>
          <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
          <XAxis dataKey="as_of" tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: 'var(--border-strong)' }} tickFormatter={(v: string) => (v.includes('start') ? '' : v.slice(0, 7))} minTickGap={24} />
          <YAxis tickFormatter={moneyAxis} tick={AXIS_TICK} tickLine={false} axisLine={false} width={62} />
          <Tooltip
            content={({ payload }) => {
              const r = payload?.[0]?.payload as (HistoryPoint & { gap?: boolean }) | undefined
              if (!r || r.gap) return null
              return (
                <ChartTip>
                  <div className="font-semibold">
                    {date(r.as_of)} · {r.season_id} {r.team}
                  </div>
                  <div className="tnum">
                    Worth {money(r.value)} <span className="text-muted">(likely {money(r.value_lo)} to {money(r.value_hi)})</span>
                  </div>
                  <div className="tnum">Paid {money(r.salary)}</div>
                  <div className="tnum">Typical pay {money(r.market_estimate)}</div>
                  <div className="tnum text-muted">
                    {r.games} games, {num(r.minutes, 0)} min season to date
                  </div>
                  {highlightSeason === r.season_id && <div className="text-accent">Selected season</div>}
                </ChartTip>
              )
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12, paddingTop: 8 }} iconType="plainline" />
          <Area dataKey="band" name="Likely range" stroke="none" fill="var(--chart-1)" fillOpacity={0.14} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="value" name="Worth" stroke="var(--chart-1)" strokeWidth={2} dot={{ r: 1.8, strokeWidth: 0, fill: 'var(--chart-1)' }} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="salary" name="Salary" stroke="var(--chart-3)" strokeWidth={2} type="stepAfter" dot={false} isAnimationActive={false} connectNulls={false} />
          <Line dataKey="market_estimate" name="Typical pay" stroke="var(--chart-2)" strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls={false} />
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
      <ul className="space-y-2">
        {items.map((i) => (
          <li key={i.feature} className="grid grid-cols-[minmax(110px,150px)_minmax(0,1fr)_72px] items-center gap-2 text-[13px]">
            <span className="truncate" title={i.label}>
              {FEATURE_SHORT[i.feature] ?? i.feature}
              {i.value !== null && <span className="tnum ml-1 text-muted">{Math.abs(i.value) < 2 && i.value % 1 !== 0 ? i.value.toFixed(3) : num(i.value, 1)}</span>}
            </span>
            <span className="relative h-2.5 rounded-sm bg-surface-2" aria-hidden>
              <span className="absolute -top-1 bottom-[-4px] w-px bg-border-strong" style={{ left: '50%' }} />
              <span
                className={`absolute top-0 h-2.5 rounded-sm ${i.effect >= 0 ? 'bg-pos' : 'bg-neg'}`}
                style={{ left: i.effect >= 0 ? '50%' : `${50 - (Math.abs(i.effect) / scale) * 50}%`, width: `${(Math.abs(i.effect) / scale) * 50}%`, opacity: 0.8 }}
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
