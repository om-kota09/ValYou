import { useQuery } from '@tanstack/react-query'
import { apiGet } from './api'

export interface NflMeta {
  available: boolean
  reason?: string
  data_version?: string
  built_at?: string
  latest_season?: number
  latest_week?: number | null
  default_season?: number
  valued_positions?: string[]
  seasons?: { season: number; players: number; salary_cap: number | null; scheduled_games: number; in_progress: boolean }[]
}

export interface NflRow {
  id: string
  name: string
  team: string | null
  position: string | null
  games: number
  plays: number
  offense_share: number | null
  defense_share: number | null
  snap_share: number | null
  cap_number: number | null
  in_pool: boolean
  epa_per_play: number | null
  shrunk_epa_per_play: number | null
  par: number | null
  value: number | null
  value_lo: number | null
  value_hi: number | null
  surplus: number | null
  market_estimate: number | null
  market_lo: number | null
  market_hi: number | null
}

/** One page of /nfl/players. */
export interface NflPlayersResponse {
  season: number
  total: number
  items: NflRow[]
}

export interface NflOverview {
  season: number
  latest_week: number | null
  in_progress: boolean
  salary_cap: number | null
  league_cap_spending: number
  players: number
  valued: number
  valued_with_cap: number
  valued_budget: number
  positions: { position: string; pool: number; budget: number; floor: number; mean_epa_per_play: number; replacement_epa_per_play: number; starters: number; min_plays: number }[]
  scatter: NflRow[]
  favorable: NflRow[]
  unfavorable: NflRow[]
}

export interface NflSeasonRow extends Omit<NflRow, 'id' | 'name' | 'snap_share'> {
  season: number
  epa: number | null
  offense_snaps: number | null
  defense_snaps: number | null
  st_snaps: number | null
  cap_share: number | null
  par_lo: number | null
  par_hi: number | null
  stats: Record<string, number>
}

export interface NflPlayer {
  id: string
  name: string
  position: string | null
  position_group: string | null
  birth_date: string | null
  draft: { year: number; round: number | null; pick: number | null } | null
  latest_team: string | null
  contract: { team: string; position: string; year_signed: number | null; years: number | null; value: number | null; apy: number | null; guaranteed: number | null; apy_cap_pct: number | null; is_active: boolean | null } | null
  valued_position: boolean
  not_valued_reason: string | null
  latest_season: number
  latest_week: number | null
  seasons: NflSeasonRow[]
}

export const NFL_POSITIONS = ['QB', 'RB', 'WR', 'TE', 'T', 'G', 'C', 'DE', 'DT', 'LB', 'CB', 'S', 'K', 'P']

export function useNflMeta() {
  return useQuery({ queryKey: ['nfl-meta'], queryFn: ({ signal }) => apiGet<NflMeta>('/nfl/meta', undefined, signal), staleTime: 60_000 })
}

/** "Season 2026 · week 13" for a season in progress, "2025 season" otherwise. */
export function seasonLabel(season: number, latestWeek: number | null | undefined, inProgress: boolean): string {
  return inProgress && latestWeek ? `${season} season through week ${latestWeek}` : `${season} season`
}

/** The default season's most underpaid valued player, one row, for the home page. Runs only when NFL data is loaded. */
export function useNflTop(meta: NflMeta | undefined) {
  const season = meta?.available ? meta.default_season ?? meta.latest_season : undefined
  return useQuery({
    queryKey: ['nfl-top', season],
    queryFn: ({ signal }) => apiGet<NflPlayersResponse>('/nfl/players', { season, sort: 'surplus', order: 'desc', valued_only: true, page_size: 1 }, signal),
    enabled: season !== undefined,
    staleTime: 60_000,
  })
}
