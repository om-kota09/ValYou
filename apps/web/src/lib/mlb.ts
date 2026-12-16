import { useQuery } from '@tanstack/react-query'
import { apiGet } from './api'

export interface MlbMeta {
  available: boolean
  reason?: string
  data_version?: string
  built_at?: string
  latest_season?: number
  last_salary_season?: number | null
  default_season?: number
  valued_positions?: string[]
  position_groups?: string[]
  seasons?: { season: number; players: number; payroll: number | null; salary_known: boolean }[]
}

/** One page of /mlb/players. salary_known is false in seasons without salaries, where the verdict sort uses the gap to typical pay. */
export interface MlbPlayersResponse {
  season: number
  salary_known: boolean
  total: number
  items: MlbRow[]
}

export interface MlbRow {
  id: string
  name: string
  team: string | null
  label: string | null // the job or jobs valued, e.g. "SS" or "DH+SP"
  position: string | null
  role: string | null
  games: number
  pa: number
  bf: number
  salary: number | null
  in_pool: boolean
  runs_per_pa: number | null
  rar: number | null
  value: number | null
  value_lo: number | null
  value_hi: number | null
  surplus: number | null
  gap?: number | null // value minus salary, or minus the market estimate where salaries are unknown
  market_estimate: number | null
  market_lo: number | null
  market_hi: number | null
}

export interface MlbOverview {
  season: number
  salary_known: boolean
  comparison_basis: 'salary' | 'market_estimate'
  last_salary_season: number | null
  payroll: number | null
  players: number
  valued: number
  valued_with_salary: number
  valued_budget: number
  positions: { position: string; pool: number; budget: number; floor: number; mean_runs_per_pa: number; replacement_runs_per_pa: number; starters: number; budget_basis: string | null }[]
  scatter: MlbRow[]
  favorable: MlbRow[]
  unfavorable: MlbRow[]
}

export interface MlbJob {
  valued_as: string
  opportunities: number
  runs_per_pa: number | null
  shrunk_runs_per_pa: number | null
  rar: number | null
  rar_lo: number | null
  rar_hi: number | null
  value: number | null
  value_lo: number | null
  value_hi: number | null
}

export interface MlbSeasonRow {
  season: number
  team: string | null
  teams: string[]
  position: string | null
  role: string | null
  games: number
  pa: number
  bf: number
  runs_bat: number
  runs_pit: number
  salary: number | null
  salary_known: boolean
  salary_note: string | null
  games_by_position: Record<string, number>
  stats: Record<string, number>
  in_pool: boolean
  jobs: MlbJob[]
  rar: number | null
  value: number | null
  value_lo: number | null
  value_hi: number | null
  surplus: number | null
  market_estimate: number | null
  market_lo: number | null
  market_hi: number | null
}

export interface MlbPlayer {
  id: string
  name: string
  position: string | null
  role: string | null
  birth_date: string | null
  debut_season: number | null
  latest_team: string | null
  mlbam_id: number | null
  bbref_id: string | null
  latest_season: number
  last_salary_season: number | null
  not_valued_reason: string | null
  seasons: MlbSeasonRow[]
}

export const MLB_GROUPS: [string, string][] = [
  ['', 'All positions'],
  ['C', 'Catcher'],
  ['1B', 'First base'],
  ['2B', 'Second base'],
  ['3B', 'Third base'],
  ['SS', 'Shortstop'],
  ['OF', 'Outfield'],
  ['DH', 'Designated hitter'],
  ['SP', 'Starting pitcher'],
  ['RP', 'Relief pitcher'],
]

export const JOB_LABEL: Record<string, string> = Object.fromEntries(MLB_GROUPS.filter(([k]) => k))

export function useMlbMeta() {
  return useQuery({ queryKey: ['mlb-meta'], queryFn: ({ signal }) => apiGet<MlbMeta>('/mlb/meta', undefined, signal), staleTime: 60_000 })
}

/**
 * The most underpaid valued player of the last season with salaries, one row, for the home page.
 * Runs only when MLB data is loaded.
 */
export function useMlbTop(meta: MlbMeta | undefined) {
  const season = meta?.available ? meta.last_salary_season ?? meta.default_season ?? meta.latest_season : undefined
  return useQuery({
    queryKey: ['mlb-top', season],
    queryFn: ({ signal }) => apiGet<MlbPlayersResponse>('/mlb/players', { season, sort: 'surplus', order: 'desc', valued_only: true, page_size: 1 }, signal),
    enabled: season !== undefined,
    staleTime: 60_000,
  })
}
