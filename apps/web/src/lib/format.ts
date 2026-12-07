// Display formatting only. No valuation arithmetic lives in the frontend.

export function money(v: number | null | undefined, opts: { signed?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const sign = opts.signed ? (v > 0 ? '+' : v < 0 ? '−' : '') : v < 0 ? '−' : ''
  const a = Math.abs(v)
  if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(2)}B`
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(1)}M`
  if (a >= 1e3) return `${sign}$${Math.round(a / 1e3)}K`
  return `${sign}$${Math.round(a)}`
}

export function num(v: number | null | undefined, digits = 1, opts: { signed?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const s = Math.abs(v).toFixed(digits)
  if (opts.signed) return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s
  return v < 0 ? `−${s}` : s
}

export function pct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${(v * 100).toFixed(digits)}%`
}

export function date(v: string | null | undefined): string {
  if (!v) return '—'
  const d = new Date(`${v.slice(0, 10)}T12:00:00`)
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

export function range(lo: number | null | undefined, hi: number | null | undefined, f: (x: number) => string = (x) => money(x)): string {
  if (lo === null || lo === undefined || hi === null || hi === undefined) return '—'
  return `${f(lo)} – ${f(hi)}`
}

export const WINDOW_LABELS: Record<string, string> = {
  latest_game: 'Latest game',
  last_7_days: 'Last 7 days',
  last_30_days: 'Last 30 days',
  season_to_date: 'Season to date',
  season: 'Full season',
  custom: 'Custom',
  career: 'Career',
}

export const STATUS_LABELS: Record<string, string> = {
  played: 'Played',
  dnp_coach: "DNP (coach's decision)",
  out_injury_illness: 'Out (reported injury/illness)',
  out_rest: 'Out (rest)',
  out_personal: 'Out (personal)',
  out_suspension: 'Out (suspension)',
  out_other: 'Out (other / not with team)',
  dnp_unspecified: 'Did not play (no reason given)',
}

export const FEATURE_SHORT: Record<string, string> = {
  pts_100: 'Scoring rate',
  usage_100: 'Usage load',
  ts_pct: 'True shooting',
  fg3a_rate: '3PA rate',
  fg3_pct: '3P%',
  ft_rate: 'FT rate',
  ast_100: 'Assists',
  tov_100: 'Turnovers',
  oreb_100: 'Off. rebounds',
  dreb_100: 'Def. rebounds',
  stl_100: 'Steals',
  blk_100: 'Blocks',
  pf_100: 'Fouls',
  pm_100: 'On-court +/-',
  mpg: 'Minutes/game',
  start_share: 'Start share',
  availability: 'Availability',
  experience: 'Experience',
  experience_censored: 'Pre-2010 veteran flag',
  no_prior: 'No prior season',
  shot_missing: 'No shot data',
}
