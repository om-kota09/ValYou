import clsx from 'clsx'
import { ChevronRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { Valuation } from '../lib/api'
import { money, num, pct } from '../lib/format'
import { BREAKDOWN } from '../lib/words'

const whole = (x: number) => Math.round(x).toLocaleString('en-US')

/**
 * Rebuilds a player's NBA dollar figure from the valuation payload in five steps, mirroring
 * value_given_pool in backend valuation/mapping.py. Everything is computed from raw fields and
 * rounded only for display, so the last row lands on the hero figure.
 */
export function ValueBreakdown({ v }: { v: Valuation }) {
  const a = v.assumptions
  const mpg = Math.min(Math.max(v.value.expected_mpg, 0), 48)
  const avail = Math.min(Math.max(v.value.expected_availability, 0), 1)
  const impact = v.contribution.estimate - a.replacement_level
  const possessions = (mpg * a.team_games * avail * a.pace) / 48
  const par = v.value.points_above_replacement
  const above = par > 0
  const residual = a.budget - a.pool_size * a.baseline_salary
  // When no one in the pool is above replacement the model splits the residual evenly.
  const even = !(a.total_positive_par > 0)
  const share = even ? 1 / Math.max(a.pool_size, 1) : Math.max(par, 0) / a.total_positive_par
  const dollars = a.baseline_salary + residual * share

  const steps: { label: string; figure: ReactNode; detail: ReactNode }[] = [
    {
      label: BREAKDOWN.steps.impact,
      figure: `${num(impact, 1, { signed: true })} per 100`,
      detail: `His impact of ${num(v.contribution.estimate, 1, { signed: true })} points per 100 possessions, measured against the declared replacement level of ${num(a.replacement_level, 1, { signed: true })}: the kind of player any team can sign cheaply.`,
    },
    {
      label: BREAKDOWN.steps.time,
      figure: `${whole(possessions)} poss`,
      detail: `${num(mpg, 1)} minutes a game × ${a.team_games} team games × ${pct(avail, 0)} of games available, at ${num(a.pace, 1)} possessions per 48 minutes.`,
    },
    {
      label: BREAKDOWN.steps.par,
      figure: `${num(par, 0, { signed: true })} pts`,
      detail: 'Impact × possessions ÷ 100: the points of scoring margin he adds over a replacement player across the season.',
    },
    {
      label: BREAKDOWN.steps.share,
      figure: pct(above || even ? share : 0, 2),
      detail: even
        ? `No one in the league pool is above replacement, so the money is split evenly across all ${a.pool_size} players.`
        : above
          ? `His ${whole(par)} points ÷ the ${whole(a.total_positive_par)} points above replacement of all ${a.pool_size} players in the league pool.`
          : `${BREAKDOWN.baseline}.`,
    },
    {
      label: BREAKDOWN.steps.dollars,
      figure: (
        <span className="text-accent" data-testid="breakdown-total">
          {money(dollars)}
        </span>
      ),
      detail:
        above || even ? (
          <>
            The {money(a.baseline_salary)} baseline every pool player gets, plus {pct(share, 2)} of {money(residual)}: the {money(a.budget)} budget less {a.pool_size} baselines.
          </>
        ) : (
          <>The {money(a.baseline_salary)} baseline every pool player gets. Players above replacement split the rest of the {money(a.budget)} budget.</>
        ),
    },
  ]

  return (
    <details className="breakdown card group min-w-0 p-5" data-testid="value-breakdown">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-[16px] font-semibold leading-snug tracking-[-0.01em] [&::-webkit-details-marker]:hidden">
        <ChevronRight size={16} aria-hidden className="shrink-0 text-muted transition-transform duration-150 group-open:rotate-90" />
        <span>
          {BREAKDOWN.title}: <span className="font-normal text-muted">five steps from court impact to {money(dollars)}</span>
        </span>
      </summary>
      <ol className="mt-4 divide-y divide-border border-t border-border">
        {steps.map((s, i) => (
          <li key={s.label} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3 py-3" data-testid="breakdown-step">
            <span className="tnum text-[13px] leading-6 text-muted">{i + 1}</span>
            <div className="min-w-0">
              {/* Label and figure share a line so the figure stays next to its step on a 320px phone. */}
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <div className="text-[14px] font-medium leading-6">{s.label}</div>
                <div className={clsx('figure ml-auto text-[16px] font-medium whitespace-nowrap', i === steps.length - 1 && 'text-[20px]')}>{s.figure}</div>
              </div>
              <p className="mt-0.5 max-w-[62ch] text-[13px] leading-relaxed text-muted">{s.detail}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-[12.5px] text-muted">
        Every player's worth comes from the same split of one league budget, so the pool adds up to the budget exactly. The formula is on{' '}
        <Link className="link" to="/nba/models">
          Models &amp; Data
        </Link>
        .
      </p>
    </details>
  )
}
