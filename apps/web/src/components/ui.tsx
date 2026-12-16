import * as Tooltip from '@radix-ui/react-tooltip'
import clsx from 'clsx'
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Info, Loader2, Minus, RefreshCw } from 'lucide-react'
import { isValidElement, type ReactNode, useState } from 'react'
import { ApiError } from '../lib/api'
import { money } from '../lib/format'
import { type Basis, TYPICAL, WORTH, verdict } from '../lib/words'

export function Card({ title, subtitle, actions, children, className }: { title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={clsx('card min-w-0 p-5', className)}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 max-w-[68ch]">
            {title && <h2 className="text-[16px] font-semibold leading-snug tracking-[-0.01em]">{title}</h2>}
            {subtitle && <p className="mt-1 text-[13px] leading-relaxed text-muted">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

/** One headline figure in a row of figures that share a ruled strip. */
export function Kpi({ label, children, sub }: { label: string; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0 border-border py-4 sm:px-5 sm:first:pl-0 sm:[&:not(:first-child)]:border-l">
      <div className="label">{label}</div>
      <div className="mt-2 truncate text-[22px] font-medium leading-tight tracking-[-0.02em]">{children}</div>
      {sub && <div className="mt-1 truncate text-[12.5px] text-muted">{sub}</div>}
    </div>
  )
}

/** The top of every page: what it shows, one hard fact, and its controls. */
export function PageHeader({ eyebrow, title, children, fact, actions, below }: { eyebrow?: ReactNode; title: ReactNode; children?: ReactNode; fact?: ReactNode; actions?: ReactNode; below?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-col gap-5 border-b border-border pb-8 lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0 max-w-3xl">
        {eyebrow && <div className="eyebrow enter">{eyebrow}</div>}
        <h1 className="enter mt-2 text-[30px] font-semibold leading-[1.1] tracking-[-0.03em] text-balance [overflow-wrap:anywhere] sm:text-[38px]">{title}</h1>
        {children && <p className="enter-2 mt-3 max-w-[62ch] text-[15px] leading-relaxed text-muted">{children}</p>}
        {fact && <div className="enter-3 mt-3 text-[13px] text-muted">{fact}</div>}
        {below && <div className="enter-3 relative z-20 mt-5">{below}</div>}
      </div>
      {actions && <div className="enter-3 flex flex-wrap items-end gap-3">{actions}</div>}
    </div>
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
        <Tooltip.Content sideOffset={6} className="z-50 max-w-xs origin-[var(--radix-tooltip-content-transform-origin)] rounded-md border border-border bg-surface px-3 py-2 text-[13px] leading-snug text-text shadow-[var(--shadow-pop)]">
          {text}
          <Tooltip.Arrow className="fill-[var(--border)]" />
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}

/**
 * A labelled figure. kind 'number' sets the value in the mono face so digits line up; kind 'text'
 * (a verdict or a word such as "n/a") stays in the sans face. Left out, a <Verdict> or a string
 * with no digits counts as text and everything else as a number.
 */
export function Stat({ label, value, sub, tip, tone, kind }: { label: string; value: ReactNode; sub?: ReactNode; tip?: ReactNode; tone?: 'pos' | 'neg' | 'neutral'; kind?: 'number' | 'text' }) {
  const guessed = (isValidElement(value) && value.type === Verdict) || (typeof value === 'string' && !/\d/.test(value)) ? 'text' : 'number'
  const text = (kind ?? guessed) === 'text'
  return (
    <div className="min-w-0">
      <div className="label flex items-center gap-1">
        {label}
        {tip && <InfoTip text={tip} label={`About ${label}`} />}
      </div>
      <div className={clsx('mt-1.5 leading-tight', text ? 'text-[22px] font-semibold tracking-[-0.02em]' : 'figure text-[26px] font-medium', tone === 'pos' && 'text-pos', tone === 'neg' && 'text-neg')}>{value}</div>
      {sub && <div className="tnum mt-1 text-[12.5px] leading-snug text-muted">{sub}</div>}
    </div>
  )
}

export function Badge({ children, tone = 'neutral', title }: { children: ReactNode; tone?: 'neutral' | 'accent' | 'warn' | 'pos' | 'neg'; title?: string }) {
  return (
    <span
      title={title}
      className={clsx(
        'inline-flex items-center gap-1 rounded border px-1.5 py-px text-[11.5px] font-medium whitespace-nowrap',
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

/** A visually hidden live region: screen readers read out its text whenever it changes. Keep it mounted. */
export function LiveStatus({ children }: { children: ReactNode }) {
  return (
    <p role="status" aria-live="polite" aria-atomic="true" className="sr-only">
      {children}
    </p>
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

/** Whether asking again could help: no answer, a timeout, rate limiting or a server error. A 404 or a bad address will not change. */
function retryable(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true
  const s = error.status
  return s === 0 || s === 408 || s === 429 || s >= 500
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-md border border-neg/30 bg-neg-soft p-3 text-[14px]">
      <AlertTriangle size={18} className="mt-0.5 text-neg" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="font-semibold">Could not load this</div>
        <div className="text-muted">{msg}</div>
      </div>
      {onRetry && retryable(error) && (
        <button className="btn" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-border-strong p-8 text-center">
      <div className="font-semibold">{title}</div>
      {children && <div className="mt-1 text-[14px] text-muted">{children}</div>}
    </div>
  )
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'info'; children: ReactNode }) {
  return (
    <div className={clsx('flex items-start gap-2 rounded-md border-l-2 px-3 py-2 text-[13.5px]', tone === 'warn' ? 'border-warn bg-warn-soft text-warn' : 'border-chart-3 bg-surface-2 text-chart-3')}>
      {tone === 'warn' ? <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden /> : <Info size={15} className="mt-0.5 shrink-0" aria-hidden />}
      <div className="min-w-0 text-text">{children}</div>
    </div>
  )
}

export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string; disabled?: boolean; title?: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-0.5 rounded-md border border-border bg-surface-2 p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          disabled={o.disabled}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={clsx(
            'rounded-[5px] px-2.5 py-1.5 text-[13px] font-medium transition-[color,background-color,transform] duration-150 active:scale-[0.97]',
            value === o.value ? 'bg-surface text-text shadow-[0_1px_2px_rgb(0_0_0/0.08)] ring-1 ring-border' : 'text-muted hover:text-text',
            o.disabled && 'cursor-not-allowed opacity-50',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/** eager loads the photo at once and ahead of other images: for the one photo at the top of a profile. */
export function Avatar({ name, url, size = 44, eager }: { name: string; url?: string | null; size?: number; eager?: boolean }) {
  const [failed, setFailed] = useState(false)
  if (!url || failed) return <Initials name={name} size={size} />
  return (
    <img
      src={url}
      alt={name}
      width={size}
      height={size}
      loading={eager ? 'eager' : 'lazy'}
      fetchPriority={eager ? 'high' : undefined}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="shrink-0 rounded-full bg-surface-2 object-cover object-top"
      style={{ width: size, height: size }}
    />
  )
}

export function Initials({ name, size = 44 }: { name: string; size?: number }) {
  const parts = name.split(' ').filter(Boolean)
  const init = ((parts[0]?.[0] ?? '') + (parts[parts.length - 1]?.[0] ?? '')).toUpperCase()
  return (
    <div aria-hidden className="flex shrink-0 items-center justify-center rounded-full bg-surface-2 font-semibold text-muted" style={{ width: size, height: size, fontSize: size * 0.36 }}>
      {init}
    </div>
  )
}

/** A comparison of worth and pay, said in words: "Underpaid by $7.0M". Icon plus text, so color is never the only cue. */
export function Verdict({ worth, against, basis, short, wrap, className }: { worth: number | null | undefined; against: number | null | undefined; basis: Basis; short?: boolean; wrap?: boolean; className?: string }) {
  const v = verdict(worth, against, basis)
  if (!v) return <span className="text-muted">—</span>
  const Icon = v.tone === 'pos' ? ArrowUpRight : v.tone === 'neg' ? ArrowDownRight : Minus
  return (
    <span className={clsx('inline-flex gap-1 font-medium', wrap ? 'items-baseline' : 'items-center whitespace-nowrap', v.tone === 'pos' && 'text-pos', v.tone === 'neg' && 'text-neg', v.tone === 'neutral' && 'text-muted', className)}>
      <Icon size={14} aria-hidden className="shrink-0" />
      {short ? v.short : v.text}
    </span>
  )
}

/** The pay line under the worth figure in a profile hero: what he was paid, or typical pay when his pay isn't known. */
export function HeroPay({ pay, typical }: { pay: number | null; typical: number | null }) {
  if (pay === null && typical === null) return null
  return (
    <div data-testid="hero-pay" className="mt-2 text-[14px] text-muted">
      {pay !== null ? 'Paid ' : `${TYPICAL} `}
      <span className={clsx('figure text-[18px] font-medium', pay !== null ? 'text-chart-3' : 'text-text')}>{money(pay ?? typical)}</span>
    </div>
  )
}

/** The verdict in a profile hero, in words, on its own line, with how firm it is underneath. */
export function HeroVerdict({ worth, pay, typical, sub }: { worth: number | null; pay: number | null; typical: number | null; sub?: ReactNode }) {
  if (worth === null || (pay === null && typical === null)) return null
  return (
    <div className="mt-4">
      <div data-testid="hero-verdict" className="text-[22px] leading-tight font-semibold tracking-[-0.02em]">
        <Verdict wrap className="font-semibold" worth={worth} against={pay ?? typical} basis={pay !== null ? 'pay' : 'typical'} />
      </div>
      {sub && <div className="mt-1 text-[12.5px] leading-snug text-muted">{sub}</div>}
    </div>
  )
}

/** Three plain sentences above a league overview: what worth, pay and the verdict mean. */
export function HowToRead({ payWord, typicalOnly, scope }: { payWord: string; typicalOnly?: boolean; scope: string }) {
  const items = [
    { term: WORTH, body: `What his play was worth this season. We take what teams actually spent on ${scope} and split it by how much each player helped his team.` },
    typicalOnly
      ? { term: TYPICAL, body: `This season's ${payWord}s are not published yet, so each player is compared with what players like him usually earn.` }
      : { term: `Paid`, body: `His real ${payWord} for the same season.` },
    {
      term: 'The verdict',
      body: typicalOnly
        ? 'Worth more than typical pay means his play outran his price tag. Small gaps are called about typical: the estimates are not that precise.'
        : `Underpaid means he was worth more than his ${payWord}, overpaid means less. Small gaps are called about right: the estimates are not that precise.`,
    },
  ]
  return (
    <section aria-label="How to read these numbers" className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-3">
      {items.map((it) => (
        <div key={it.term} className="bg-surface px-4 py-3.5">
          <div className="text-[13px] font-semibold">{it.term}</div>
          <p className="mt-1 text-[13px] leading-snug text-muted">{it.body}</p>
        </div>
      ))}
    </section>
  )
}
