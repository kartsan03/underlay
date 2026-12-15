import { Area, AreaChart, Brush, CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Mark } from './ui'
import { shortDay } from '../lib/format'

export type TPoint = { at: string; session?: string; [k: string]: number | string | null | undefined }

/** contiguous US-open stretches, shaded (most of the 12 days are nights and weekends) */
export function openBands(rows: TPoint[]) {
  const out: [string, string][] = []
  let start: string | null = null
  rows.forEach((r, i) => {
    const closed = r.session === 'open'
    if (closed && start === null) start = r.at
    if ((!closed || i === rows.length - 1) && start !== null) { out.push([start, closed ? r.at : rows[i - 1].at]); start = null }
  })
  return out
}

function Watermark() {
  return (
    <div className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-[.07]" aria-hidden="true">
      <Mark size={64} /><span className="ml-3 text-[56px] font-medium tracking-[-0.03em] text-ink">underlay</span>
    </div>
  )
}

const tick = { fill: '#64748b', fontSize: 13 }

export function TimeChart({ rows, series, fmt, height = 300, area = true, brush = true, bands = true }: {
  rows: TPoint[]; series: { key: string; label: string; color: string }[]; fmt: (v: number) => string
  height?: number; area?: boolean; brush?: boolean; bands?: boolean
}) {
  const b = bands ? openBands(rows) : []
  const Chart: any = area && series.length === 1 ? AreaChart : LineChart
  return (
    <div className="relative" style={{ height }}>
      <Watermark />
      <ResponsiveContainer width="100%" height="100%">
        <Chart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 4 }}>
          <defs>
            <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="#f1f5f9" /><line x1="0" y1="0" x2="0" y2="6" stroke="#e2e8f0" strokeWidth="2" />
            </pattern>
            {series.map((s) => (
              <linearGradient key={s.key} id={`g-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color} stopOpacity={0.35} /><stop offset="100%" stopColor={s.color} stopOpacity={0.02} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid stroke="#cbd5e1" strokeDasharray="4 4" vertical />
          {b.map(([x1, x2], i) => <ReferenceArea key={i} x1={x1} x2={x2} fill="#e8f0fd" fillOpacity={0.9} ifOverflow="extendDomain" />)}
          <XAxis dataKey="at" tickFormatter={(v) => shortDay(v)} tick={tick} axisLine={false} tickLine={false} minTickGap={48} />
          <YAxis tickFormatter={fmt} tick={tick} axisLine={false} tickLine={false} width={64} />
          <Tooltip
            content={({ active, payload, label }) => active && payload?.length ? (
              <div className="rounded-lg border border-app-line bg-white px-3 py-2 text-[13px] shadow-pop">
                <div className="text-app-muted">{new Date(label as string).toUTCString().slice(5, 22)} UTC · US market {(payload[0].payload as TPoint).session === 'open' ? 'open' : 'closed'}</div>
                {payload.map((p: any) => <div key={p.dataKey} className="mt-1 flex items-center gap-2"><span className="h-2 w-2 rounded-full" style={{ background: p.color }} />{series.find((s) => s.key === p.dataKey)?.label}: <b className="font-medium">{p.value === null ? '—' : fmt(p.value)}</b></div>)}
              </div>
            ) : null} />
          {series.map((s) => area && series.length === 1
            ? <Area key={s.key} type="monotone" dataKey={s.key} stroke={s.color} strokeWidth={1.8} fill={`url(#g-${s.key})`} connectNulls isAnimationActive={false} />
            : <Line key={s.key} type="monotone" dataKey={s.key} stroke={s.color} strokeWidth={1.8} dot={false} connectNulls isAnimationActive={false} />)}
          {brush && <Brush dataKey="at" height={34} stroke="#93b4ea" fill="#f5f8fe" travellerWidth={8} tickFormatter={(v) => shortDay(v)} />}
        </Chart>
      </ResponsiveContainer>
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string; value?: string }[] }) {
  return (
    <ul className="space-y-1.5 text-[14px]">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-2 truncate text-app-text">
          <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: i.color }} />{i.label}
          {i.value && <span className="ml-auto pl-3 text-app-muted tabular">{i.value}</span>}
        </li>
      ))}
    </ul>
  )
}
