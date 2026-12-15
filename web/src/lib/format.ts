export const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

/** cost values are fractions (0.0156 = 1.56%) */
export function pct(v: number | null | undefined, digits = 2): string {
  if (!isNum(v)) return '—'
  const x = v * 100
  if (Math.abs(x) >= 99.5) return x > 0 ? 'over 99%' : 'under −99%'
  const s = Math.abs(x).toFixed(Math.abs(x) >= 10 ? 1 : digits)
  if (x !== 0 && Number(s) === 0) return (x < 0 ? '>−' : '<') + (1 / 10 ** digits).toFixed(digits) + '%'
  return (x < 0 && Number(s) !== 0 ? '−' : '') + s + '%'
}

export function signedPct(v: number | null | undefined, digits = 2): string {
  if (!isNum(v)) return '—'
  const s = pct(Math.abs(v), digits)
  return (v > 0 ? '+' : v < 0 ? '−' : '') + s
}

export function usd(v: number | null | undefined, opts: { compact?: boolean; cents?: boolean } = {}): string {
  if (!isNum(v)) return '—'
  const neg = v < 0 ? '−' : ''
  const a = Math.abs(v)
  if (opts.compact) {
    if (a >= 1e9) return `${neg}$${(a / 1e9).toFixed(a >= 1e10 ? 1 : 2)}B`
    if (a >= 1e6) return `${neg}$${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`
    if (a >= 1e3) return `${neg}$${(a / 1e3).toFixed(a >= 1e4 ? 0 : 1)}k`
  }
  const d = opts.cents || a < 10 ? 2 : 0
  return `${neg}$${a.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`
}

export function price(v: number | null | undefined): string {
  if (!isNum(v)) return '—'
  return '$' + v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 4 : 2 })
}

export const int = (v: number | null | undefined) => (isNum(v) ? Math.round(v).toLocaleString('en-US') : '—')

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export function utc(iso: string | null | undefined, withTime = true): string {
  if (!iso) return '—'
  const d = new Date(iso)
  const s = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
  if (!withTime) return s
  return `${s} ${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')} UTC`
}
export const shortDay = (iso: string) => {
  const d = new Date(iso)
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
}

export const shortAddr = (a: string | null | undefined) => (a ? `${a.slice(0, 4)}…${a.slice(-4)}` : '—')

export function capLabel(v: number | null | undefined, status?: string | null): string {
  if (status === 'under $1k' || status === 'below first rung') return 'under $1k'
  if (!isNum(v)) return '—'
  return (status === 'at least' ? '≥ ' : '') + usd(v, { compact: true })
}

/** stable tint from a ticker */
export function tint(s: string): string {
  let h = 0
  for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360
  return `hsl(${h} 55% 42%)`
}

/** raw venue units (CoinGecko /derivatives funding and basis), never rescaled */
export const raw = (v: number | null | undefined, d = 4) => (isNum(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(d) : '—')
