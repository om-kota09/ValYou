export type LeagueKey = 'nba' | 'nfl' | 'mlb'

export interface League {
  key: LeagueKey
  label: string
  base: string
  nav: { to: string; label: string; end?: boolean }[]
  credit: string
}

export const LEAGUES: League[] = [
  {
    key: 'nba',
    label: 'NBA',
    base: '/nba',
    nav: [
      { to: '/nba', label: 'Overview', end: true },
      { to: '/nba/players', label: 'Players' },
      { to: '/nba/offseason', label: 'Off-season' },
      { to: '/nba/compare', label: 'Compare' },
      { to: '/nba/scenario', label: 'Scenario Lab' },
      { to: '/nba/models', label: 'Models & Data' },
    ],
    credit: 'Box scores via NocturneBear and Kaggle · RAPTOR by FiveThirtyEight (CC BY 4.0) · photos from Wikimedia Commons',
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
    credit: 'Play data via nflverse (CC BY 4.0) · contracts and cap hits via OverTheCap',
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
    credit: 'The information used here was obtained free of charge from and is copyrighted by Retrosheet · ids from the Chadwick register (ODC-By) · salaries via Spotrac',
  },
]

/** The league a path belongs to, or null on the home page. */
export function leagueOf(pathname: string): League | null {
  return LEAGUES.find((l) => pathname === l.base || pathname.startsWith(`${l.base}/`)) ?? null
}
