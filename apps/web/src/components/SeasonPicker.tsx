import { useId } from 'react'
import type { Meta } from '../lib/api'
import { date } from '../lib/format'

export function SeasonPicker({ meta, season, asOf, onChange, showDate = true }: { meta: Meta; season: string; asOf: string | null; onChange: (season: string, asOf: string | null) => void; showDate?: boolean }) {
  const sid = useId()
  const did = useId()
  const s = meta.seasons.find((x) => x.id === season)
  const dates = s?.snapshot_dates ?? []
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div>
        <label htmlFor={sid} className="label block">
          Season
        </label>
        <select id={sid} className="input mt-1" value={season} onChange={(e) => onChange(e.target.value, null)}>
          {[...meta.seasons].reverse().map((x) => (
            <option key={x.id} value={x.id}>
              {x.id}
              {x.has_salary ? '' : ' (no salary data)'}
            </option>
          ))}
        </select>
      </div>
      {showDate && (
        <div>
          <label htmlFor={did} className="label block">
            As of
          </label>
          <select id={did} className="input mt-1" value={asOf ?? dates[dates.length - 1] ?? ''} onChange={(e) => onChange(season, e.target.value)}>
            {dates.map((d, i) => (
              <option key={d} value={d}>
                {date(d)}
                {i === dates.length - 1 ? ' (season end)' : ''}
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  )
}
