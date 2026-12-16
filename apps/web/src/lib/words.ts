// One plain vocabulary for every league, so the same idea always has the same name.
//   Worth        what a player's play was worth in dollars (the model's estimated value)
//   Paid         his salary (NBA, MLB) or cap hit (NFL)
//   Typical pay  what players with his profile usually earn (the market model's estimate)
// A comparison is shown as a verdict in words, never as a bare signed number.

import { money } from './format'

export const WORTH = 'Worth'
export const TYPICAL = 'Typical pay'
export const WORTH_TIP = 'What his play was worth in the season shown, in dollars: what teams actually spent on players, split by how much each player helped his team.'
export const TYPICAL_TIP = 'What players with a similar track record, age and role usually earn. It is an estimate, not a contract.'

export const RANGE_TIP = 'The smaller figures under each worth are its likely range: 8 times in 10, his true worth falls between them.'
export const FLAG_TIP = 'The source lists the same salary as last season, which may be a copying error'

export type Basis = 'pay' | 'typical'
export type VerdictTone = 'pos' | 'neg' | 'neutral'

/** Within this margin a gap is too small to call, given how uncertain the estimates are. */
function closeCall(gap: number, ref: number): boolean {
  return Math.abs(gap) < Math.max(1e6, 0.15 * Math.abs(ref))
}

/**
 * The verdict for worth against what he was paid (basis 'pay') or against typical pay
 * (basis 'typical', used when the season's salaries are not known yet).
 */
export function verdict(worth: number | null | undefined, against: number | null | undefined, basis: Basis): { text: string; short: string; tone: VerdictTone } | null {
  if (worth === null || worth === undefined || against === null || against === undefined) return null
  const gap = worth - against
  if (closeCall(gap, against)) return basis === 'pay' ? { text: 'Paid about right', short: 'About right', tone: 'neutral' } : { text: 'Worth about typical pay', short: 'About typical', tone: 'neutral' }
  const amount = money(Math.abs(gap))
  if (basis === 'pay') return gap > 0 ? { text: `Underpaid by ${amount}`, short: `Underpaid ${amount}`, tone: 'pos' } : { text: `Overpaid by ${amount}`, short: `Overpaid ${amount}`, tone: 'neg' }
  return gap > 0 ? { text: `Worth ${amount} more than typical`, short: `+${amount} vs typical`, tone: 'pos' } : { text: `Worth ${amount} less than typical`, short: `${amount} under typical`, tone: 'neg' }
}

/** "likely $18.4M to $30.3M" for an 80% range. */
export function likely(lo: number | null | undefined, hi: number | null | undefined): string {
  if (lo === null || lo === undefined || hi === null || hi === undefined) return ''
  return `likely ${money(lo)} to ${money(hi)}`
}

/**
 * One plain sentence for the top of a profile, e.g. "Worth $76.8M this season (likely $62.9M to
 * $90.6M). He was paid $16.9M, so he was underpaid by about $59.9M."
 */
export function summary(o: { worth: number | null | undefined; lo?: number | null; hi?: number | null; pay?: number | null; payWord: string; typical?: number | null; season?: string }): string | null {
  if (o.worth === null || o.worth === undefined) return null
  const when = o.season ? `in ${o.season}` : 'this season'
  const range = o.lo != null && o.hi != null ? ` (${likely(o.lo, o.hi)})` : ''
  const first = `His play was worth ${money(o.worth)} ${when}${range}.`
  if (o.pay != null) {
    const v = verdict(o.worth, o.pay, 'pay')!
    const tail = v.tone === 'neutral' ? 'so he was paid about right.' : `so he was ${v.text.charAt(0).toLowerCase()}${v.text.slice(1).replace(' by ', ' by about ')}.`
    return `${first} His ${o.payWord} was ${money(o.pay)}, ${tail}`
  }
  if (o.typical != null) {
    const v = verdict(o.worth, o.typical, 'typical')!
    const tail = v.tone === 'neutral' ? 'about what he was worth.' : `so he was ${v.text.charAt(0).toLowerCase()}${v.text.slice(1)} pay.`
    return `${first} His ${o.payWord} isn't known yet. Players like him usually earn ${money(o.typical)}, ${tail}`
  }
  return first
}

/** The five steps of the profile's "How this figure is built" section, from court impact to dollars. */
export const BREAKDOWN = {
  title: 'How this figure is built',
  steps: {
    impact: 'Impact against a replacement player',
    time: 'Playing time',
    par: 'Points above replacement',
    share: 'Share of the league total',
    dollars: 'Dollars',
  },
  baseline: 'At or below replacement level, so he gets the baseline',
} as const
