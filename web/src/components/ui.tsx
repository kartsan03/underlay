import { ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Powers } from '../lib/data'
import { issuerColor } from '../lib/data'
import { tint } from '../lib/format'

/** Underlay mark: the token (outlined slab) sitting on the underlying (filled slab). */
export function Mark({ size = 28, dark = false }: { size?: number; dark?: boolean }) {
  const fill = dark ? '#f2efea' : '#00173d'
  const line = dark ? '#9abee7' : '#316ccd'
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect x="3" y="17" width="22" height="10" rx="3" fill={fill} />
      <rect x="7" y="5" width="22" height="10" rx="3" fill="none" stroke={line} strokeWidth="2.2" />
    </svg>
  )
}

export function Wordmark({ dark = false, size = 'md' }: { dark?: boolean; size?: 'md' | 'lg' }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <Mark size={size === 'lg' ? 34 : 28} dark={dark} />
      <span className={`${size === 'lg' ? 'text-[26px]' : 'text-[21px]'} font-medium tracking-[-0.03em] ${dark ? 'text-white' : 'text-ink'}`}>
        Underlay
      </span>
    </span>
  )
}

export function Monogram({ text, size = 32 }: { text: string; size?: number }) {
  const t = text.replace(/x$/, '').slice(0, 2).toUpperCase()
  return (
    <span className="inline-flex shrink-0 items-center justify-center rounded-full font-medium text-white"
      style={{ width: size, height: size, background: tint(text.replace(/x$/i, '').toUpperCase()), fontSize: size * 0.38 }}>
      {t}
    </span>
  )
}

export function IssuerChip({ issuer, small = false }: { issuer: string; small?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border border-app-line bg-white ${small ? 'px-1.5 py-0.5 text-[12px]' : 'px-2 py-0.5 text-[13px]'} text-app-text`}>
      <span className="h-2 w-2 rounded-full" style={{ background: issuerColor(issuer) }} />
      {issuer}
    </span>
  )
}

export function Help({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex">
      <svg width="16" height="16" viewBox="0 0 16 16" className="text-app-muted/70" aria-label={text} role="img">
        <circle cx="8" cy="8" r="6.6" fill="none" stroke="currentColor" strokeWidth="1.3" />
        <path d="M6.3 6.2a1.8 1.8 0 1 1 2.4 1.7c-.5.2-.7.5-.7 1v.4" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
        <circle cx="8" cy="11.3" r=".8" fill="currentColor" />
      </svg>
      <span className="pointer-events-none absolute left-1/2 top-6 z-30 hidden w-64 -translate-x-1/2 rounded-lg bg-ink px-3 py-2 text-[13px] font-normal leading-snug text-white shadow-pop group-hover:block">
        {text}
      </span>
    </span>
  )
}

export function Delta({ value, goodWhenDown = true, suffix = 'from 7d ago', fmt }: {
  value: number | null; goodWhenDown?: boolean; suffix?: string; fmt: (v: number) => string
}) {
  if (value === null || !Number.isFinite(value) || value === 0) return <span className="text-[15px] text-app-muted">no change {suffix}</span>
  const down = value < 0
  const good = goodWhenDown ? down : !down
  return (
    <span className="text-[15px] text-app-muted">
      <span className={good ? 'text-up' : 'text-down'}>{down ? '▼' : '▲'} {fmt(Math.abs(value))}</span> {suffix}
    </span>
  )
}

export function Kpi({ label, help, value, sub }: { label: string; help?: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-1.5 text-[16px] text-app-muted">{label}{help && <Help text={help} />}</div>
      <div className="tabular mt-1 text-[31px] font-light leading-tight tracking-[-0.02em] text-app-text">{value}</div>
      {sub && <div className="mt-1">{sub}</div>}
    </div>
  )
}

export function Card({ title, actions, children, className = '', pad = true }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean
}) {
  return (
    <section className={`min-w-0 rounded-2xl border border-app-line bg-white ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 md:px-6">
          {title && <h2 className="text-[21px] font-normal tracking-[-0.01em] text-app-text">{title}</h2>}
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={pad ? 'p-5 md:p-6' : ''}>{children}</div>
    </section>
  )
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label?: string
}) {
  return (
    <div className="flex min-w-0 max-w-full items-center gap-3">
      {label && <span className="shrink-0 text-[15px] font-medium text-app-text">{label}</span>}
      <div className="no-scrollbar flex min-w-0 overflow-x-auto rounded-lg bg-app-head p-1" role="tablist">
        {options.map((o) => (
          <button key={o.value} role="tab" aria-selected={value === o.value} onClick={() => onChange(o.value)}
            className={`shrink-0 rounded-md px-3 py-1.5 text-[13px] transition ${value === o.value ? 'bg-white text-app-text shadow-sm ring-1 ring-app-line' : 'text-app-muted hover:text-app-text'}`}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export function OutlineButton({ children, onClick, href }: { children: ReactNode; onClick?: () => void; href?: string }) {
  const cls = 'inline-flex items-center gap-2 rounded-md border border-ink/70 bg-white px-3.5 py-1.5 text-[13px] text-ink hover:bg-app-bg'
  return href ? <a className={cls} href={href} download>{children}</a> : <button className={cls} onClick={onClick}>{children}</button>
}

const POWER_TEXT: Record<string, [string, string]> = {
  freeze: ['Freeze', 'The issuer can freeze your token account, so you cannot move or sell.'],
  pause: ['Pause', 'The issuer can pause all transfers of this token.'],
  move: ['Move', 'The issuer can move tokens out of your account (permanent delegate).'],
  mint: ['Mint', 'The issuer can create new tokens.'],
  hook: ['Hook', 'Every transfer runs the issuer’s own program, which can refuse it.'],
}

function PowerIcon({ k }: { k: string }) {
  const p = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }
  switch (k) {
    case 'freeze': return <svg width="14" height="14" viewBox="0 0 16 16"><path {...p} d="M8 1.5v13M2.4 4.8l11.2 6.4M2.4 11.2l11.2-6.4M6 2.8 8 4.4l2-1.6M6 13.2l2-1.6 2 1.6" /></svg>
    case 'pause': return <svg width="14" height="14" viewBox="0 0 16 16"><path {...p} d="M5.5 3.5v9M10.5 3.5v9" /></svg>
    case 'move': return <svg width="14" height="14" viewBox="0 0 16 16"><path {...p} d="M2.5 8h10M9.5 4.5 13 8l-3.5 3.5" /></svg>
    case 'mint': return <svg width="14" height="14" viewBox="0 0 16 16"><path {...p} d="M8 3v10M3 8h10" /></svg>
    default: return <svg width="14" height="14" viewBox="0 0 16 16"><path {...p} d="M10 2.5v6.5a3 3 0 0 1-6 0V7.5M4 7.5 2.5 9M4 7.5 5.5 9" /></svg>
  }
}

export function PowerGlyphs({ powers, labels = false }: { powers: Powers; labels?: boolean }) {
  if (!powers.known) return <span className="text-app-muted">unknown</span>
  const on = (['freeze', 'pause', 'move', 'mint', 'hook'] as const).filter((k) => powers[k])
  if (!on.length) return <span className="text-app-muted">none</span>
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {on.map((k) => (
        <span key={k} title={POWER_TEXT[k][1]}
          className={`inline-flex items-center gap-1 rounded-md bg-app-head px-1.5 py-1 text-[12px] text-app-muted ${k === 'move' ? '!bg-[#fdecea] !text-[#b42318]' : ''}`}>
          <PowerIcon k={k} />{labels && POWER_TEXT[k][0]}
        </span>
      ))}
    </span>
  )
}
export const POWER_EXPLAIN = POWER_TEXT

export function Spark({ values, w = 96, h = 28, color = '#316ccd' }: { values: (number | null)[]; w?: number; h?: number; color?: string }) {
  const v = values.filter((x): x is number => x !== null && Number.isFinite(x))
  if (v.length < 2) return <span className="text-app-muted">—</span>
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1
  const pts = values.map((x, i) => (x === null ? null : [(i / (values.length - 1)) * w, h - 2 - ((x - lo) / span) * (h - 4)]))
  let d = ''
  pts.forEach((p, i) => { if (p) d += `${d && pts[i - 1] ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}` })
  return <svg width={w} height={h} aria-hidden="true"><path d={d} fill="none" stroke={color} strokeWidth="1.5" /></svg>
}

export function Disclosure({ summary, children }: { summary: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <div>
      <button className="text-[14px] text-brand hover:underline" onClick={() => setOpen(!open)}>{open ? 'Hide ' : ''}{summary}</button>
      {open && <div className="mt-3">{children}</div>}
    </div>
  )
}

export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="text-brand hover:underline">{children}</Link>
}

export function Loading({ error }: { error?: string | null }) {
  return <div className="py-24 text-center text-app-muted">{error ? `Could not load data (${error}).` : 'Loading…'}</div>
}
