// Thin typed client over the ValYou Python API. All numbers shown in the UI come from here.

/** What a reader sees when the API does not answer, which is usually a server starting up. */
export const UNREACHABLE = "Can't reach ValYou right now. It may be waking up; try again in a few seconds."

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

/** The API says there is no such thing (404), or the address is not one it accepts (422). */
export function isNotFound(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 422)
}

export type Params = Record<string, string | number | boolean | null | undefined>

function qs(params?: Params): string {
  if (!params) return ''
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') u.set(k, String(v))
  }
  const s = u.toString()
  return s ? `?${s}` : ''
}

export async function apiGet<T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/v1${path}${qs(params)}`, { signal })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, UNREACHABLE)
  }
  return handle<T>(res, 'That address is not valid.')
}

export async function apiPost<T>(path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(headers ?? {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, UNREACHABLE)
  }
  return handle<T>(res)
}

export async function apiUpload<T>(path: string, file: File, headers?: Record<string, string>): Promise<T> {
  const fd = new FormData()
  fd.append('file', file)
  const res = await fetch(`/api/v1${path}`, { method: 'POST', body: fd, headers })
  return handle<T>(res)
}

/** `invalid` is what a reader sees for a FastAPI validation error, whose detail is a list of field problems. */
async function handle<T>(res: Response, invalid = 'Some of these inputs are not valid.'): Promise<T> {
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    const d = data as { detail?: unknown; code?: string } | null
    let msg = `Request failed (${res.status})`
    if (typeof d?.detail === 'string') msg = d.detail
    else if (Array.isArray(d?.detail)) msg = invalid
    else if (d?.detail) msg = JSON.stringify(d.detail)
    // A gateway error comes from the proxy in front of a sleeping or restarting server, not from ValYou.
    if (res.status === 502 || res.status === 503 || res.status === 504) msg = UNREACHABLE
    throw new ApiError(res.status, msg, d?.code)
  }
  return data as T
}

// ----------------------------------------------------------------- types

export interface Meta {
  product: string
  descriptor: string
  data_mode: string
  data_mode_label: string
  data_version: string | null
  latest_game_date: string | null
  last_ingestion: { id: number; finished_at: string } | null
  seasons: { id: string; start: string; end: string; snapshot_dates: string[]; has_salary: boolean }[]
  default_season: string | null
  windows: string[]
  models: { contribution: string | null; market: string | null }
  admin_enabled: boolean
  freshness: {
    sources: { source: string; title: string; retrieved_at: string | null }[]
    latest_game_date: string | null
    latest_move_date: string | null
    upcoming_season: string | null
  }
}

export interface LeagueRow {
  player_id: number
  name: string
  photo_url: string | null
  is_synthetic: boolean
  team: string | null
  team_id: number | null
  games: number
  minutes: number
  mpg: number | null
  contribution: number
  contribution_lo: number
  contribution_hi: number
  expected_minutes: number
  expected_availability: number
  value: number
  value_lo: number
  value_hi: number
  market_estimate: number | null
  market_lo: number | null
  market_hi: number | null
  salary: number | null
  salary_quality_flag: string | null
  surplus: number | null
  value_vs_market: number | null
  value_width: number
  role: string
}

export interface PlayersResponse {
  season: string
  snapshot_as_of: string
  total: number
  pool_size: number
  salary_available: boolean
  page: number
  page_size: number
  items: LeagueRow[]
  empty_reason: string | null
}

/**
 * The query for a season's top NBA player: the most underpaid regular (20+ games), or, in a season
 * without salaries, the one whose worth most exceeds typical pay. One row, for the home page.
 */
export function nbaTopParams(meta: Meta): Params | null {
  const season = meta.default_season
  if (!season) return null
  const salaried = meta.seasons.find((s) => s.id === season)?.has_salary ?? false
  return { season, sort: salaried ? 'surplus' : 'value_vs_market', order: 'desc', min_games: 20, page_size: 1 }
}

export interface Driver {
  feature: string
  label: string
  value: number | null
  effect: number
}

export interface Drivers {
  method: string
  base: number
  prediction: number
  reconciles: boolean
  items: Driver[]
  units: string
  top_positive: Driver[]
  top_negative: Driver[]
}

export interface Valuation {
  player: { id: number; name: string; is_synthetic: boolean }
  season: string
  as_of: string
  includes_playoffs: boolean
  playoffs: { games: number; minutes: number; pts_per_game: number | null; plus_minus_per_game: number | null }
  team_id: number | null
  observation_window: { kind: string; label: string; start: string | null; end: string }
  forecast_horizon: string
  currency: string
  data_version: string
  model_versions: { contribution: string; market: string | null }
  salary: { amount: number | null; basis: string | null; basis_label?: string; reason: string | null; quality_flag: string | null; team_label?: string; source?: string }
  contribution: { estimate: number; lo: number; hi: number; units: string; interval_type: string; drivers: Drivers | null; basis: string }
  value: { estimate: number; lo: number; hi: number; interval_type: string; points_above_replacement: number; expected_mpg: number; expected_availability: number; label: string }
  market: null | { estimate: number; lo: number; hi: number; cap_share: number; cap: number; model_version: string; definition: string; drivers: Drivers | null }
  surplus: { estimate: number | null; lo?: number; hi?: number; definition?: string; reason?: string }
  assumptions: Record<string, unknown> & {
    replacement_level: number
    budget: number
    budget_basis: string
    baseline_salary: number
    pace: number
    team_games: number
    pool_size: number
    pool_as_of: string
    /** Sum of max(PAR, 0) over the reference pool: the denominator of every player's share. */
    total_positive_par: number
    pool_note: string | null
    learned: string[]
    declared: string[]
  }
  sensitivity: { assumption: string; change: string; value: number | null; delta: number | null }[]
  evidence: {
    window: { kind: string; label: string; start: string | null; end: string }
    games: number
    minutes: number
    rostered_games: number
    unavailable_games: number
    coach_dnp_games: number
    prior_games: number
    prior_minutes: number
    no_new_evidence: boolean
    message: string | null
    observed: Record<string, number | null>
    blended: Record<string, number | null>
    shrinkage: { k_box_possessions: number; k_plus_minus_possessions: number; source: string }
  }
  latest_game: null | {
    game_id: number
    date: string
    status: string
    line: Record<string, number | null>
    season_to_date_estimate_before: { contribution: number; value: number } | null
    season_to_date_estimate_after: { contribution: number; value: number } | null
    effect_on_value: number | null
    note: string
  }
  comparables: { method: string | null; items: { player_id: number; name: string; season: string; distance: number; mpg: number; pts_100: number; ts_pct: number; salary: number | null; salary_cap_share: number | null }[]; reason?: string }
  missing_signals: { concept: string; reason: string }[]
  warnings: string[]
}

export interface HistoryPoint {
  season_id: string
  as_of: string
  games: number
  minutes: number
  contribution: number
  contribution_lo: number
  contribution_hi: number
  value: number
  value_lo: number
  value_hi: number
  market_estimate: number | null
  salary: number | null
  team: string | null
}

export interface PlayerInfo {
  id: number
  name: string
  position: string | null
  is_synthetic: boolean
  first_season: string | null
  last_season: string | null
  seasons: { season: string; team: string | null; games: number }[]
  salaries: { season: string; amount: number; basis: string; team_label: string | null; quality_flag: string | null; source: string }[]
  photo: Photo | null
  upcoming: {
    season: string | null
    team: string | null
    team_name: string | null
    position: string | null
    birth_date: string | null
    age_at_season_start: number | null
    contracted: { season: string; amount: number; option: string | null }[]
    roster_source: string | null
  } | null
}

export interface Photo {
  url: string
  file_page: string
  artist: string | null
  license: string | null
  license_url: string | null
}

export interface OffseasonMove {
  player_id: number | null
  player_name: string
  kind: 'trade' | 'signing' | 'two_way' | 'draft_signing' | 'waived' | 'abroad'
  date: string | null
  from_team: string | null
  to_team: string | null
  detail: string | null
  source_url: string
  photo_url: string | null
  prev_value: number | null
  prev_market: number | null
  prev_salary: number | null
  next_salary: number | null
  next_option: string | null
  next_surplus: number | null
}

export interface OffseasonResponse {
  season: string | null
  seasons: string[]
  previous_season: string | null
  value_as_of: string | null
  items: OffseasonMove[]
  teams: { team: string; value_in: number; value_out: number; net_value: number }[]
  source: string
}

export interface Job {
  id: number
  kind: string
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  progress: number
  message: string
  error: string | null
  cancel_requested: boolean
  created_at: string
  started_at: string | null
  finished_at: string | null
  params: Record<string, unknown>
}

export interface Summary {
  mean: number
  p10: number
  p25: number
  p50: number
  p75: number
  p90: number
  std: number
  mc_standard_error: number
}

export interface SimulationResult {
  player_value: Summary
  team_margin_points: Summary
  player_contribution: Summary
  player_availability: Summary
  histogram_value: { counts: number[]; edges: number[] }
  histogram_team_margin: { counts: number[]; edges: number[] }
  downside_base_upside: { downside_p10: number; base_p50: number; upside_p90: number }
  decision: { preference: string; score_basis: string; team_margin_score: number; note: string }
  sensitivity: { control: string; setting: string; value: number; delta: number }[]
  deterministic_value: number
  convergence: { running_mean_by_chunk: number[]; chunk_size: number }
  rotation: {
    team_id: number
    same_team_role_change: boolean
    player_mpg_before: number
    player_mpg_after: number
    displacement_rule: string
    players: { player_id: number; mpg_before: number; mpg_after: number; contribution: number }[]
    basis: string
    team_games: number
    total_after: number
  }
  assumptions: Record<string, unknown>
  interval_note: string
  seed: number
  draws: number
  runtime_s: number
  season: string
  as_of: string
  warnings: string[]
  model_version: string
  data_version: string
  inputs: Record<string, unknown>
}
