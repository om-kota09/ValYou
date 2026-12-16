import type { Meta } from './api'

export type LeagueKey = 'nba' | 'nfl' | 'mlb'

export interface NavItem {
  to: string
  label: string
  end?: boolean
  /** Shown only when this returns true for the NBA meta. The route itself always works. */
  show?: (meta: Meta) => boolean
}

/** A piece of the footer's data credit: plain text, or a source name that links to the source. */
export type CreditPart = string | { text: string; href: string }

export interface League {
  key: LeagueKey
  label: string
  base: string
  nav: NavItem[]
  credit: CreditPart[]
}

export const LEAGUES: League[] = [
  {
    key: 'nba',
    label: 'NBA',
    base: '/nba',
    nav: [
      { to: '/nba', label: 'Overview', end: true },
      { to: '/nba/players', label: 'Players' },
      { to: '/nba/offseason', label: 'Off-season', show: (m) => m.freshness?.latest_move_date != null || m.freshness?.upcoming_season != null },
      { to: '/nba/compare', label: 'Compare' },
      { to: '/nba/scenario', label: 'Scenario Lab' },
      { to: '/nba/models', label: 'Models & Data' },
    ],
    credit: [
      'Box scores via ',
      { text: 'NocturneBear', href: 'https://github.com/NocturneBear/NBA-Data-2010-2024' },
      ' and ',
      { text: 'Kaggle', href: 'https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores' },
      ' · RAPTOR by ',
      { text: 'FiveThirtyEight', href: 'https://github.com/fivethirtyeight/data/tree/master/nba-raptor' },
      ' (CC BY 4.0) · photos from ',
      { text: 'Wikimedia Commons', href: 'https://commons.wikimedia.org' },
    ],
  },
  {
    key: 'nfl',
    label: 'NFL',
    base: '/nfl',
    nav: [
      { to: '/nfl', label: 'Overview', end: true },
      { to: '/nfl/players', label: 'Players' },
      { to: '/nfl/models', label: 'Models & Data' },
    ],
    credit: [
      'Play data via ',
      { text: 'nflverse', href: 'https://github.com/nflverse/nflverse-data' },
      ' (CC BY 4.0) · contracts and cap hits via ',
      { text: 'OverTheCap', href: 'https://overthecap.com' },
    ],
  },
  {
    key: 'mlb',
    label: 'MLB',
    base: '/mlb',
    nav: [
      { to: '/mlb', label: 'Overview', end: true },
      { to: '/mlb/players', label: 'Players' },
      { to: '/mlb/models', label: 'Models & Data' },
    ],
    credit: [
      'The information used here was obtained free of charge from and is copyrighted by ',
      { text: 'Retrosheet', href: 'https://www.retrosheet.org' },
      ' · ids from the ',
      { text: 'Chadwick register', href: 'https://github.com/chadwickbureau/register' },
      ' (ODC-By) · salaries via ',
      { text: 'Spotrac', href: 'https://www.spotrac.com' },
    ],
  },
]

/** The league a path belongs to, or null on the home page. */
export function leagueOf(pathname: string): League | null {
  return LEAGUES.find((l) => pathname === l.base || pathname.startsWith(`${l.base}/`)) ?? null
}

/**
 * The link to a player's page, opened on a given season (and, on the NBA, a snapshot date).
 * Empty values are left out, so a link without a season opens the player's latest one.
 */
export function profileHref(league: LeagueKey, id: number | string, opts: { season?: string | number | null; asOf?: string | null } = {}): string {
  const q = new URLSearchParams()
  if (opts.season !== undefined && opts.season !== null && opts.season !== '' && opts.season !== 0) q.set('season', String(opts.season))
  if (opts.asOf) q.set('as_of', opts.asOf)
  const qs = q.toString()
  return `/${league}/players/${id}${qs ? `?${qs}` : ''}`
}

/** The league's players list, with the given filters and sort. Empty values are left out. */
export function playersHref(league: LeagueKey, params: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  const qs = q.toString()
  return `/${league}/players${qs ? `?${qs}` : ''}`
}
