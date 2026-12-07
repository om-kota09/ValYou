import * as Tooltip from '@radix-ui/react-tooltip'
import clsx from 'clsx'
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Info, Loader2, Minus, RefreshCw } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { ApiError } from '../lib/api'

export function Card({ title, subtitle, actions, children, className }: { title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={clsx('card p-4 min-w-0', className)}>
      {(title || actions) && (
        <header className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold leading-tight">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-[13px] text-muted">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function InfoTip({ text, label = 'More information' }: { text: ReactNode; label?: string }) {
  return (
    <Tooltip.Root delayDuration={150}>
      <Tooltip.Trigger asChild>
        <button type="button" aria-label={label} className="inline-flex h-5 w-5 items-center justify-center rounded text-muted hover:text-text">
          <Info size={14} aria-hidden />
        </button>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content sideOffset={6} className="z-50 max-w-xs rounded-md border border-border bg-surface px-3 py-2 text-[13px] leading-snug text-text shadow-lg">
          {text}
          <Tooltip.Arrow className="fill-[var(--border)]" />
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}

export function Stat({ label, value, sub, tip, tone }: { label: string; value: ReactNode; sub?: ReactNode; tip?: ReactNode; tone?: 'pos' | 'neg' | 'neutral' }) {
  return (
    <div className="min-w-0">
      <div className="label flex items-center gap-1">
        {label}
        {tip && <InfoTip text={tip} label={`About ${label}`} />}
      </div>
      <div className={clsx('tnum mt-1 text-2xl font-semibold leading-tight', tone === 'pos' && 'text-pos', tone === 'neg' && 'text-neg')}>{value}</div>
      {sub && <div className="tnum mt-0.5 text-[13px] text-muted">{sub}</div>}
    </div>
  )
}

export function Badge({ children, tone = 'neutral', title }: { children: ReactNode; tone?: 'neutral' | 'accent' | 'warn' | 'pos' | 'neg'; title?: string }) {
  return (
    <span
      title={title}
      className={clsx(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-medium whitespace-nowrap',
        tone === 'neutral' && 'border-border bg-surface-2 text-muted',
        tone === 'accent' && 'border-transparent bg-accent-soft text-accent',
        tone === 'warn' && 'border-transparent bg-warn-soft text-warn',
        tone === 'pos' && 'border-transparent bg-pos-soft text-pos',
        tone === 'neg' && 'border-transparent bg-neg-soft text-neg',
      )}
    >
      {children}
    </span>
  )
}

/** Signed value with an icon so color is never the only cue. */
export function Delta({ value, format, className }: { value: number | null | undefined; format: (v: number) => string; className?: string }) {
  if (value === null || value === undefined || Number.isNaN(value)) return <span className="text-muted">—</span>
  const Icon = value > 0 ? ArrowUpRight : value < 0 ? ArrowDownRight : Minus
  return (
    <span className={clsx('tnum inline-flex items-center gap-0.5', value > 0 ? 'text-pos' : value < 0 ? 'text-neg' : 'text-muted', className)}>
      <Icon size={14} aria-hidden />
      {format(value)}
    </span>
  )
}

export function Loading({ label = 'Loading…', rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton h-5" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  )
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[13px] text-muted" role="status">
      <Loader2 size={14} className="animate-spin" aria-hidden />
      {label}
    </span>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : 'Something went wrong.'
  const unreachable = error instanceof ApiError && error.status === 0
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-lg border border-neg/30 bg-neg-soft p-3 text-[14px]">
      <AlertTriangle size={18} className="mt-0.5 text-neg" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{unreachable ? 'Cannot reach the ValYou API' : 'Could not load this'}</div>
        <div className="text-muted">{msg}</div>
      </div>
      {onRetry && (
        <button className="btn" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-border p-6 text-center">
      <div className="font-semibold">{title}</div>
      {children && <div className="mt-1 text-[14px] text-muted">{children}</div>}
    </div>
  )
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'info'; children: ReactNode }) {
  return (
    <div className={clsx('flex items-start gap-2 rounded-lg px-3 py-2 text-[13.5px]', tone === 'warn' ? 'bg-warn-soft text-warn' : 'bg-accent-soft text-accent')}>
      {tone === 'warn' ? <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden /> : <Info size={15} className="mt-0.5 shrink-0" aria-hidden />}
      <div className="min-w-0 text-text">{children}</div>
    </div>
  )
}

export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string; disabled?: boolean; title?: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-1 rounded-lg border border-border bg-surface-2 p-1">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          disabled={o.disabled}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={clsx('rounded-md px-2.5 py-1 text-[13px] font-medium', value === o.value ? 'bg-surface text-text shadow-sm ring-1 ring-border' : 'text-muted hover:text-text', o.disabled && 'cursor-not-allowed opacity-50')}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Avatar({ name, url, size = 44 }: { name: string; url?: string | null; size?: number }) {
  const [failed, setFailed] = useState(false)
  if (!url || failed) return <Initials name={name} size={size} />
  return (
    <img
      src={url}
      alt={name}
      width={size}
      height={size}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="shrink-0 rounded-full bg-accent-soft object-cover object-top"
      style={{ width: size, height: size }}
    />
  )
}

export function Initials({ name, size = 44 }: { name: string; size?: number }) {
  const parts = name.split(' ').filter(Boolean)
  const init = ((parts[0]?.[0] ?? '') + (parts[parts.length - 1]?.[0] ?? '')).toUpperCase()
  return (
    <div aria-hidden className="flex shrink-0 items-center justify-center rounded-full bg-accent-soft font-semibold text-accent" style={{ width: size, height: size, fontSize: size * 0.36 }}>
      {init}
    </div>
  )
}
