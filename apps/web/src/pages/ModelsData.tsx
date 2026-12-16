import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, Upload } from 'lucide-react'
import { useState } from 'react'
import { useMeta } from '../lib/meta'
import { Badge, Card, Empty, ErrorState, Loading, Notice, PageHeader } from '../components/ui'
import { apiGet, apiPost, apiUpload, type Job } from '../lib/api'
import { date, money, num, pct } from '../lib/format'

interface Metric {
  n: number
  mae: number
  rmse: number
  spearman: number | null
  bias: number
  interval_coverage?: number
  interval_mean_width?: number
  mae_ci90?: [number, number]
}
interface Comparison {
  algorithm: string
  description: string
  params: Record<string, unknown>
  validation: Metric
  test: Metric
  training_info: Record<string, unknown> | null
}
interface Card_ {
  version: string
  kind: string
  algorithm: string
  target: string
  units: string
  splits: { train: string[]; validation: string; calibration: string; test: string }
  training_rows: Record<string, number>
  interval: { type: string; level: number; calibrated_on: string }
  comparison: Comparison[]
  references: Record<string, { validation: Metric; test: Metric }>
  backtest: Record<string, number | string>[]
  slices_test: Record<string, { slice: string; n: number; mae: number | null; small_sample: boolean }[]>
  selection_rationale: string
  limitations: string[]
  environment: Record<string, string>
  trained_at: string
  train_seconds: number
  shrinkage: { k_box: number; k_pm: number; source: string; evidence: { fit_seasons: string[]; player_windows: number } }
}
interface ModelsResponse {
  champions: Record<string, number | null>
  runs: { id: number; kind: string; algorithm: string; version: string; status: string; created_at: string; is_champion: boolean; card: Card_ }[]
  promotions: { id: number; kind: string; model_run_id: number; previous_model_run_id: number | null; promoted_at: string; reason: string }[]
  feature_definitions: { name: string; definition: string; unit: string; kind: string }[]
  unmeasured: { concept: string; reason: string }[]
  mapping: { formula: string; replacement_level_default: number; budget_basis: string; pool: string }
}
interface DataStatus {
  data_mode: string
  data_version: string
  sources: { key: string; title: string; homepage: string; license_note: string; notes: string[]; files: string[] }[]
  snapshots: { id: number; source: string; url: string; retrieved_at: string; sha256: string; bytes: number; rows: number | null }[]
  ingestion_runs: { id: number; status: string; started_at: string; finished_at: string | null; data_version: string; error: string | null }[]
  coverage: { season: string; salary_cap: number | null; start: string; end: string; regular_games: number; players: number; salary_records: number; salary_flagged: number; impact_ratings: number }[]
  validation_issues: { source: string; severity: string; reason: string; count: number }[]
  connected_mode: { available: boolean; reason: string }
}

function MetricCells({ m, units }: { m: Metric; units: 'pts' | 'share' }) {
  const f = (x: number) => (units === 'share' ? pct(x, 2) : num(x, 2))
  return (
    <>
      <td className="r">{f(m.mae)}</td>
      <td className="r">{f(m.rmse)}</td>
      <td className="r">{m.spearman === null ? '—' : num(m.spearman, 3)}</td>
    </>
  )
}

function ModelCard({ run }: { run: ModelsResponse['runs'][number] }) {
  const c = run.card
  const units = c.kind === 'market' ? 'share' : 'pts'
  const f = (x: number) => (units === 'share' ? pct(x, 2) : num(x, 2))
  const chosen = c.comparison.find((x) => x.algorithm === c.algorithm)!
  const algos = c.comparison.map((x) => x.algorithm)
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{c.kind === 'contribution' ? 'Contribution model (A)' : 'Market salary-comparison model (C)'} <Badge tone="pos">champion: {c.algorithm}</Badge></span>} subtitle={c.target}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <div>
          <div className="label">Test MAE</div>
          <div className="tnum text-xl font-semibold">{f(chosen.test.mae)}</div>
          <div className="tnum text-[12px] text-muted">90% CI {chosen.test.mae_ci90 ? `${f(chosen.test.mae_ci90[0])}–${f(chosen.test.mae_ci90[1])}` : '—'} (player-blocked)</div>
        </div>
        <div>
          <div className="label">Rank correlation</div>
          <div className="tnum text-xl font-semibold">{num(chosen.test.spearman, 3)}</div>
          <div className="text-[12px] text-muted">Spearman on {c.splits.test}</div>
        </div>
        <div>
          <div className="label">{Math.round(c.interval.level * 100)}% interval coverage</div>
          <div className="tnum text-xl font-semibold">{pct(chosen.test.interval_coverage ?? null, 1)}</div>
          <div className="tnum text-[12px] text-muted">mean width {f(chosen.test.interval_mean_width ?? 0)}</div>
        </div>
        <div>
          <div className="label">Test rows</div>
          <div className="tnum text-xl font-semibold">{chosen.test.n}</div>
          <div className="text-[12px] text-muted">units: {c.units}</div>
        </div>
      </div>
      <p className="mt-3 text-[13px]">{c.selection_rationale}</p>
      <p className="mt-1 text-[12.5px] text-muted">
        Splits by target season: train {c.splits.train[0]}–{c.splits.train[c.splits.train.length - 1]} ({c.training_rows.train} rows), validation {c.splits.validation} (model selection), calibration {c.splits.calibration} (interval widths), test {c.splits.test} (reported once). Served model fit on train + validation.
      </p>
      <h3 className="mt-4 text-[14px] font-semibold">Identical-split comparison</h3>
      <div className="table-wrap mt-1" tabIndex={0}>
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col" className="r">Val MAE</th>
              <th scope="col" className="r">Test MAE</th>
              <th scope="col" className="r">Test RMSE</th>
              <th scope="col" className="r">Test Spearman</th>
              <th scope="col" className="r">Coverage</th>
            </tr>
          </thead>
          <tbody>
            {c.comparison.map((x) => (
              <tr key={x.algorithm}>
                <td>
                  <span className="font-medium">{x.algorithm}</span> <span className="text-[12px] text-muted">{x.description}</span>
                  {x.algorithm === c.algorithm && <span className="ml-1"><Badge tone="pos">selected</Badge></span>}
                </td>
                <td className="r">{f(x.validation.mae)}</td>
                <MetricCells m={x.test} units={units} />
                <td className="r">{pct(x.test.interval_coverage ?? null, 0)}</td>
              </tr>
            ))}
            {Object.entries(c.references).map(([name, r]) => (
              <tr key={name} className="text-muted">
                <td>
                  <span className="font-medium">reference</span> <span className="text-[12px]">{name}</span>
                </td>
                <td className="r">{f(r.validation.mae)}</td>
                <MetricCells m={r.test} units={units} />
                <td className="r">—</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {c.comparison.some((x) => x.algorithm === 'torch_mlp') && (
        <p className="mt-1 text-[12.5px] text-muted">
          PyTorch MLP: trained on CPU with early stopping ({String(c.comparison.find((x) => x.algorithm === 'torch_mlp')?.training_info?.epochs_run ?? '?')} epochs); compared on the same splits and not promoted unless it wins on validation.
        </p>
      )}
      {c.backtest.length > 0 && (
        <>
          <h3 className="mt-4 text-[14px] font-semibold">Rolling-origin backtest (MAE, re-tuned on each origin's past)</h3>
          <div className="table-wrap mt-1" tabIndex={0}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Target season</th>
                  <th scope="col" className="r">n</th>
                  {algos.map((a) => (
                    <th key={a} scope="col" className="r">{a}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {c.backtest.map((b) => (
                  <tr key={String(b.origin)}>
                    <td>{b.origin}</td>
                    <td className="r">{b.n}</td>
                    {algos.map((a) => (
                      <td key={a} className="r">{typeof b[a] === 'number' ? f(b[a] as number) : '—'}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <h3 className="mt-4 text-[14px] font-semibold">Errors by slice ({c.splits.test})</h3>
      <div className="mt-1 grid grid-cols-1 gap-3 md:grid-cols-2">
        {Object.entries(c.slices_test).map(([name, rows]) => (
          <div key={name} className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">{name.replace(/_/g, ' ')}</th>
                  <th scope="col" className="r">n</th>
                  <th scope="col" className="r">MAE</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.slice}>
                    <td>
                      {r.slice} {r.small_sample && <Badge tone="warn">small n</Badge>}
                    </td>
                    <td className="r">{r.n}</td>
                    <td className="r">{r.mae === null ? '—' : f(r.mae)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>
      <h3 className="mt-4 text-[14px] font-semibold">Limitations</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-[13px]">
        {c.limitations.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
      <p className="mt-3 break-all text-[12px] text-muted">
        {c.version} · trained {date(c.trained_at)} in {c.train_seconds}s · Python {c.environment.python}, scikit-learn {c.environment.sklearn} · seed {c.environment.seed}
      </p>
    </Card>
  )
}

function AdminPanel({ enabled, models }: { enabled: boolean; models: ModelsResponse }) {
  const [token, setToken] = useState<string>(() => {
    try {
      return sessionStorage.getItem('valyou-admin') ?? ''
    } catch {
      return ''
    }
  })
  const [jobId, setJobId] = useState<number | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const qc = useQueryClient()
  const headers = { 'X-Admin-Token': token }
  const save = (t: string) => {
    setToken(t)
    try {
      sessionStorage.setItem('valyou-admin', t)
    } catch {
      /* ignore */
    }
  }
  const check = useQuery({ queryKey: ['admin-check', token], queryFn: () => fetch('/api/v1/admin/check', { headers }).then((r) => r.ok), enabled: enabled && token.length > 0, retry: false })
  const authed = check.data === true
  const launch = useMutation({ mutationFn: (path: string) => apiPost<{ job_id: number }>(path, path.endsWith('train') ? { kinds: ['contribution', 'market'], promote: false } : undefined, headers), onSuccess: (r) => setJobId(r.job_id) })
  const job = useQuery({ queryKey: ['job', jobId], queryFn: () => apiGet<Job>(`/jobs/${jobId}`), enabled: !!jobId, refetchInterval: (q) => (q.state.data && ['succeeded', 'failed', 'cancelled'].includes(q.state.data.status) ? false : 1500) })
  const promote = useMutation({ mutationFn: (id: number) => apiPost(`/admin/models/${id}/promote`, undefined, headers), onSuccess: () => qc.invalidateQueries({ queryKey: ['models'] }) })
  const rollback = useMutation({ mutationFn: (kind: string) => apiPost(`/admin/models/${kind}/rollback`, undefined, headers), onSuccess: () => qc.invalidateQueries({ queryKey: ['models'] }) })
  const preview = useMutation({ mutationFn: (f: File) => apiUpload<{ import_id: string; rows: number; valid: number; invalid: number; invalid_rows: { line: number; reasons: string[] }[] }>('/admin/imports/salaries/preview', f, headers) })
  const commit = useMutation({ mutationFn: (id: string) => apiPost<{ committed: number }>(`/admin/imports/salaries/${id}/commit`, undefined, headers) })
  if (!enabled)
    return (
      <Card title={<span className="flex items-center gap-2"><Lock size={15} aria-hidden /> Administration</span>}>
        <Notice tone="info">Administrative actions (ingestion, CSV import, retraining, promotion) are disabled on this server. Set VALYOU_ADMIN_TOKEN when starting the API to enable them. Everything on this page stays readable without it.</Notice>
      </Card>
    )
  const why = authed ? undefined : 'Enter a valid admin token first'
  return (
    <Card title={<span className="flex items-center gap-2"><Lock size={15} aria-hidden /> Administration</span>} subtitle="Server-side authorization; the token is kept only in this browser tab's session storage.">
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label htmlFor="admin-token" className="label block">Admin token</label>
          <input id="admin-token" type="password" autoComplete="off" className="input mt-1" value={token} onChange={(e) => save(e.target.value)} />
        </div>
        {token && <Badge tone={authed ? 'pos' : 'neg'}>{check.isFetching ? 'checking…' : authed ? 'authorized' : 'not authorized'}</Badge>}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn" disabled={!authed || launch.isPending} title={why} onClick={() => launch.mutate('/admin/ingest')}>Refresh data</button>
        <button className="btn" disabled={!authed || launch.isPending} title={why} onClick={() => launch.mutate('/admin/train')}>Retrain (no auto-promote)</button>
        <button className="btn" disabled={!authed || launch.isPending} title={why} onClick={() => launch.mutate('/admin/snapshots')}>Rebuild snapshots</button>
        <button className="btn" disabled={!authed || rollback.isPending} title={why} onClick={() => rollback.mutate('contribution')}>Roll back contribution model</button>
      </div>
      {launch.isError && <div className="mt-2"><ErrorState error={launch.error} /></div>}
      {rollback.isError && <div className="mt-2"><ErrorState error={rollback.error} /></div>}
      {job.data && (
        <p className="mt-2 text-[13px]">
          Job #{job.data.id} ({job.data.kind}): <Badge tone={job.data.status === 'succeeded' ? 'pos' : job.data.status === 'failed' ? 'neg' : 'accent'}>{job.data.status}</Badge> {pct(job.data.progress, 0)} {job.data.message} {job.data.error}
        </p>
      )}
      <h3 className="mt-4 text-[14px] font-semibold">Promote a trained run</h3>
      <div className="table-wrap mt-1" tabIndex={0}>
        <table className="data">
          <tbody>
            {models.runs.map((r) => (
              <tr key={r.id}>
                <td>#{r.id} {r.kind}</td>
                <td className="break-all text-[12px]">{r.version}</td>
                <td>{r.is_champion ? <Badge tone="pos">champion</Badge> : <button className="btn" disabled={!authed || promote.isPending} title={why} onClick={() => promote.mutate(r.id)}>Promote</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {promote.isSuccess && <p className="mt-1 text-[13px] text-muted">Promoted. Rebuild snapshots so league tables use the new champion.</p>}
      <h3 className="mt-4 text-[14px] font-semibold">Import salaries (CSV)</h3>
      <p className="text-[12.5px] text-muted">Columns: player_name, season (e.g. 2019-20), amount (USD), basis (cash_salary | cap_hit | reported_annual_salary), team; optional nba_person_id. Max 20 MB. Preview first; nothing is written until you commit.</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input type="file" accept=".csv,text/csv" aria-label="Salary CSV file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} disabled={!authed} className="text-[13px]" />
        <button className="btn" disabled={!authed || !file || preview.isPending} title={why} onClick={() => file && preview.mutate(file)}>
          <Upload size={14} aria-hidden /> Preview
        </button>
      </div>
      {preview.isError && <div className="mt-2"><ErrorState error={preview.error} /></div>}
      {preview.data && (
        <div className="mt-2 text-[13px]">
          {preview.data.rows} rows · {preview.data.valid} valid · {preview.data.invalid} invalid
          {preview.data.invalid_rows.slice(0, 5).map((r) => (
            <div key={r.line} className="text-neg">Line {r.line}: {r.reasons.join('; ')}</div>
          ))}
          <div className="mt-2">
            <button className="btn btn-primary" disabled={!preview.data.valid || commit.isPending} onClick={() => commit.mutate(preview.data!.import_id)}>Commit {preview.data.valid} valid rows</button>
          </div>
        </div>
      )}
      {commit.data && <p className="mt-1 text-[13px] text-pos">Committed {commit.data.committed} rows.</p>}
    </Card>
  )
}

export default function ModelsData() {
  const meta = useMeta()
  const models = useQuery({ queryKey: ['models'], queryFn: ({ signal }) => apiGet<ModelsResponse>('/models', undefined, signal) })
  const data = useQuery({ queryKey: ['data-status'], queryFn: ({ signal }) => apiGet<DataStatus>('/data-status', undefined, signal) })
  const champs = models.data?.runs.filter((r) => r.is_champion) ?? []
  return (
    <div className="space-y-5">
      <PageHeader eyebrow="Methods" title="Models & Data">
        What was trained, on what data, how it was evaluated, and what it cannot see. There is no ground-truth &ldquo;fair salary&rdquo;: each model is scored against an observable target, and the dollar mapping is shown openly with its sensitivity.
      </PageHeader>
      {models.isError && <ErrorState error={models.error} onRetry={() => models.refetch()} />}
      {!models.data && models.isLoading && <Loading rows={8} />}
      {models.data && (
        <>
          {champs.length === 0 && <Empty title="No promoted models">Run training to create and promote models.</Empty>}
          {champs.map((r) => (
            <ModelCard key={r.id} run={r} />
          ))}
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Card title="Contribution-to-dollar mapping (B)" subtitle="A normative allocation of a declared budget, not an observed salary.">
              <pre className="overflow-x-auto whitespace-pre-wrap rounded-md bg-surface-2 p-3 text-[12.5px]">{models.data.mapping.formula}</pre>
              <ul className="mt-2 space-y-1 text-[13px]">
                <li><span className="font-medium">Replacement level R:</span> {models.data.mapping.replacement_level_default} per 100 possessions (declared; see player sensitivity).</li>
                <li><span className="font-medium">Budget:</span> {models.data.mapping.budget_basis}</li>
                <li><span className="font-medium">Pool:</span> {models.data.mapping.pool} Filters in the UI never change it.</li>
                <li><span className="font-medium">Conservation:</span> the pool's values sum exactly to the budget (tested).</li>
                <li><span className="font-medium">No wins conversion</span> is applied; contribution stays in points per 100 possessions.</li>
              </ul>
            </Card>
            <Card title="Unmeasured or unavailable concepts">
              <ul className="space-y-1.5 text-[13.5px]">
                {models.data.unmeasured.map((u) => (
                  <li key={u.concept}>
                    <span className="font-medium">{u.concept}.</span> <span className="text-muted">{u.reason}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
          <Card title="Feature definitions" subtitle="Direct measurements versus estimated proxies. Salary is never an input to the contribution model.">
            <div className="table-wrap" tabIndex={0}>
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Feature</th>
                    <th scope="col">Definition</th>
                    <th scope="col">Unit</th>
                    <th scope="col">Kind</th>
                  </tr>
                </thead>
                <tbody>
                  {models.data.feature_definitions.map((f) => (
                    <tr key={f.name}>
                      <td className="font-mono text-[12.5px]">{f.name}</td>
                      <td className="whitespace-normal">{f.definition}</td>
                      <td>{f.unit}</td>
                      <td>
                        <Badge tone={f.kind === 'measured' ? 'accent' : 'neutral'}>{f.kind.replace('_', ' ')}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
      {data.isError && <ErrorState error={data.error} onRetry={() => data.refetch()} />}
      {meta.data?.freshness && (
        <Card title="Data freshness" subtitle="The site rebuilds from its sources on a schedule; each source's last retrieval is listed here.">
          <div className="mb-2 text-[13.5px]">
            Games through <strong>{date(meta.data.freshness.latest_game_date)}</strong>
            {meta.data.freshness.latest_move_date && (
              <>
                {' '}
                · {meta.data.freshness.upcoming_season} moves through <strong>{date(meta.data.freshness.latest_move_date)}</strong>
              </>
            )}
            {meta.data.last_ingestion && (
              <>
                {' '}
                · last refresh <strong>{date(meta.data.last_ingestion.finished_at)}</strong>
              </>
            )}
          </div>
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Source</th>
                  <th scope="col">Last retrieved</th>
                </tr>
              </thead>
              <tbody>
                {meta.data.freshness.sources.map((s) => (
                  <tr key={s.source}>
                    <td className="whitespace-normal">{s.title}</td>
                    <td>{s.retrieved_at ? date(s.retrieved_at) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {data.data && (
        <>
          <Card title="Data sources and rights" subtitle={`Data version ${data.data.data_version} · ${data.data.connected_mode.reason}`}>
            <div className="space-y-3">
              {data.data.sources.map((s) => (
                <div key={s.key} className="rounded-lg border border-border p-3">
                  <div className="font-medium">
                    {s.title}{' '}
                    <a className="text-[13px] text-accent underline" href={s.homepage} target="_blank" rel="noreferrer">
                      source
                    </a>
                  </div>
                  <div className="text-[13px] text-muted">{s.license_note}</div>
                  {s.notes.map((n) => (
                    <div key={n} className="text-[13px] text-muted">{n}</div>
                  ))}
                </div>
              ))}
            </div>
            <div className="table-wrap mt-3" tabIndex={0}>
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">File</th>
                    <th scope="col">Retrieved</th>
                    <th scope="col" className="r">Rows</th>
                    <th scope="col">SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {data.data.snapshots.map((s) => (
                    <tr key={s.id}>
                      <td className="max-w-[360px] truncate" title={s.url}>{s.url.split('/').pop()}</td>
                      <td>{new Date(s.retrieved_at + 'Z').toLocaleString()}</td>
                      <td className="r">{s.rows?.toLocaleString() ?? '—'}</td>
                      <td className="font-mono text-[12px]">{s.sha256}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Card title="Coverage by season">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Season</th>
                      <th scope="col">Dates</th>
                      <th scope="col" className="r">Games</th>
                      <th scope="col" className="r">Players</th>
                      <th scope="col" className="r">Salaries</th>
                      <th scope="col" className="r">RAPTOR</th>
                      <th scope="col" className="r">Cap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.data.coverage.filter((c) => c.regular_games > 0 || c.salary_records > 0).map((c) => (
                      <tr key={c.season}>
                        <td>{c.season}</td>
                        <td className="text-[12.5px]">{c.start ? `${c.start} – ${c.end}` : '—'}</td>
                        <td className="r">{c.regular_games}</td>
                        <td className="r">{c.players}</td>
                        <td className="r">
                          {c.salary_records || <span className="text-muted">none</span>}
                          {c.salary_flagged > 0 && <span className="text-[12px] text-warn"> ({c.salary_flagged} flagged)</span>}
                        </td>
                        <td className="r">{c.impact_ratings || <span className="text-muted">none</span>}</td>
                        <td className="r">{money(c.salary_cap)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
            <Card title="Validation report (latest ingestion)" subtitle="Rows are quarantined with a reason rather than dropped silently; warnings are kept but flagged.">
              <div className="table-wrap" tabIndex={0}>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Reason</th>
                      <th scope="col">Severity</th>
                      <th scope="col" className="r">Rows</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.data.validation_issues.map((v) => (
                      <tr key={`${v.source}-${v.reason}`}>
                        <td>
                          {v.reason.replace(/_/g, ' ')} <span className="text-[12px] text-muted">{v.source}</span>
                        </td>
                        <td>
                          <Badge tone={v.severity === 'warning' ? 'warn' : 'neutral'}>{v.severity}</Badge>
                        </td>
                        <td className="r">{v.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-[12.5px] text-muted">Latest successful refresh: {data.data.ingestion_runs.find((r) => r.status === 'succeeded')?.finished_at ? new Date(data.data.ingestion_runs.find((r) => r.status === 'succeeded')!.finished_at + 'Z').toLocaleString() : '—'}</p>
            </Card>
          </div>
        </>
      )}
      {models.data && meta.data && <AdminPanel enabled={meta.data.admin_enabled} models={models.data} />}
    </div>
  )
}
