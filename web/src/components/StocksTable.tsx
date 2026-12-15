import { Fragment, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Token } from '../lib/data'
import { TYPE_LABEL } from '../lib/data'
import { capLabel, isNum, pct, price, shortAddr } from '../lib/format'
import { shortName } from '../lib/names'
import { Monogram, PowerGlyphs, Spark, POWER_EXPLAIN } from './ui'

type Col = { key: string; label: string; sub?: string; num?: boolean; get: (t: Token) => number | string | null }
const COLS: Col[] = [
  { key: 'sell_10k', label: 'Sell $10k', num: true, get: (t) => t.sell_10k },
  { key: 'buy_10k', label: 'Buy $10k', num: true, get: (t) => t.buy_10k },
  { key: 'round_trip_10k', label: 'Round Trip', num: true, get: (t) => t.round_trip_10k },
  { key: 'cap_1pct', label: 'Largest Sale', sub: 'within 1%', num: true, get: (t) => t.cap_1pct },
  { key: 'reference', label: 'Stock Price', sub: 'reference', num: true, get: (t) => t.reference },
]

export function csv(tokens: Token[]) {
  const head = ['symbol', 'issuer', 'asset', 'mint', 'reference_usd', 'sell_10k_pct', 'buy_10k_pct', 'round_trip_10k_pct', 'largest_sale_within_1pct_usd', 'freeze', 'pause', 'move', 'mint_authority', 'transfer_hook']
  const rows = tokens.map((t) => [t.symbol, t.issuer, t.asset, t.mint, t.reference, t.sell_10k === null ? '' : (t.sell_10k * 100).toFixed(4),
    t.buy_10k === null ? '' : (t.buy_10k * 100).toFixed(4), t.round_trip_10k === null ? '' : (t.round_trip_10k * 100).toFixed(4), t.cap_1pct ?? '',
    t.powers.freeze, t.powers.pause, t.powers.move, t.powers.mint, t.powers.hook])
  const body = [head, ...rows].map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\n')
  const url = URL.createObjectURL(new Blob([body], { type: 'text/csv' }))
  const a = document.createElement('a'); a.href = url; a.download = 'underlay-tokens.csv'; a.click(); URL.revokeObjectURL(url)
}

function change7d(t: Token, idx7: number) {
  const now = t.sell_10k
  const then = t.spark.find((p) => p[0] >= idx7)?.[1]
  return isNum(now) && isNum(then) ? now - then : null
}

const Sel = ({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: [string, string][]; label: string }) => (
  <label className="relative">
    <span className="sr-only">{label}</span>
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className="appearance-none rounded-lg border border-app-line bg-white py-2 pl-3 pr-9 text-[14px] text-app-text">
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
    <svg className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-app-muted" width="12" height="12" viewBox="0 0 12 12"><path d="M3 4.5 6 7.5 9 4.5" fill="none" stroke="currentColor" strokeWidth="1.4" /></svg>
  </label>
)

export default function StocksTable({ tokens, idx7, initialType = '' }: { tokens: Token[]; idx7: number; initialType?: string }) {
  const [q, setQ] = useState('')
  const [issuer, setIssuer] = useState('')
  const [type, setType] = useState(initialType)
  const [cost, setCost] = useState('')
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 }>({ key: 'reserve', dir: -1 })
  const [page, setPage] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const issuers = useMemo(() => [...new Set(tokens.map((t) => t.issuer))], [tokens])
  const types = useMemo(() => [...new Set(tokens.map((t) => t.type))], [tokens])
  const rows = useMemo(() => {
    const s = q.trim().toLowerCase()
    const get = (t: Token) => sort.key === 'reserve' ? t.reserve : sort.key === 'name' ? shortName(t.asset) : COLS.find((c) => c.key === sort.key)!.get(t)
    return tokens
      .filter((t) => !s || t.symbol.toLowerCase().includes(s) || t.asset.toLowerCase().includes(s) || t.mint.toLowerCase().includes(s))
      .filter((t) => !issuer || t.issuer === issuer)
      .filter((t) => !type || t.type === type)
      .filter((t) => !cost || (cost === 'over' ? (t.sell_10k ?? 1) > 0.01 : t.sell_10k !== null && t.sell_10k <= 0.01))
      .sort((a, b) => {
        const x = get(a), y = get(b)
        if (x === null || x === undefined) return 1
        if (y === null || y === undefined) return -1
        return (x > y ? 1 : x < y ? -1 : 0) * sort.dir
      })
  }, [tokens, q, issuer, type, cost, sort])
  const PER = 25
  const shown = rows.slice(page * PER, page * PER + PER)
  const th = (key: string, label: string, sub?: string, num = true) => (
    <th className={num ? 'num' : ''}>
      <button onClick={() => setSort({ key, dir: sort.key === key ? (-sort.dir as 1 | -1) : num ? 1 : 1 })} className="inline-flex items-center gap-1 underline decoration-dotted underline-offset-4 hover:text-app-text">
        <span className="text-left leading-tight">{label}{sub && <span className="block text-[11px] font-normal no-underline">{sub}</span>}</span>
        <span className="text-[10px]">{sort.key === key ? (sort.dir === 1 ? '▲' : '▼') : '↕'}</span>
      </button>
    </th>
  )
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 rounded-lg border border-app-line bg-white px-3 py-2">
          <svg width="14" height="14" viewBox="0 0 24 24" className="text-app-muted"><path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4" fill="none" stroke="currentColor" strokeWidth="2" /></svg>
          <input value={q} onChange={(e) => { setQ(e.target.value); setPage(0) }} placeholder="Search" aria-label="Search tokens" className="w-36 bg-transparent text-[14px] outline-none" />
        </div>
        <Sel label="Issuer" value={issuer} onChange={(v) => { setIssuer(v); setPage(0) }} options={[['', 'Issuer'], ...issuers.map((i) => [i, i] as [string, string])]} />
        <Sel label="Type" value={type} onChange={(v) => { setType(v); setPage(0) }} options={[['', 'Underlying Asset Type'], ...types.map((t) => [t, TYPE_LABEL[t] || t] as [string, string])]} />
        <Sel label="Cost" value={cost} onChange={(v) => { setCost(v); setPage(0) }} options={[['', 'Cost to Sell $10k'], ['over', 'Over 1%'], ['under', '1% or less']]} />
        <button onClick={() => { setQ(''); setIssuer(''); setType(''); setCost(''); setPage(0) }} className="text-[14px] text-app-muted hover:text-app-text">Clear Filters</button>
      </div>
      <div className="mt-4 overflow-x-auto rounded-xl border border-app-line">
        <table className="tbl w-full min-w-[1020px] border-collapse">
          <thead>
            <tr>
              <th className="w-10" />
              <th className="!pl-1">{th('name', 'Name', 'Ticker', false).props.children}</th>
              {COLS.map((c) => <Fragment key={c.key}>{th(c.key, c.label, c.sub)}</Fragment>)}
              <th>Issuer Powers</th>
              <th className="num">12D Sell $10k</th>
            </tr>
            <tr><td colSpan={9} className="!border-t !py-3 text-[14px] text-app-muted">
              <div className="flex items-center justify-between">
                <span>Showing {rows.length ? page * PER + 1 : 0} to {Math.min(rows.length, page * PER + PER)} of {rows.length} results</span>
                <button onClick={() => csv(rows)} className="text-brand hover:underline">Download these rows as CSV →</button>
              </div>
            </td></tr>
          </thead>
          <tbody>
            {shown.map((t) => {
              const ch = change7d(t, idx7)
              const isOpen = open === t.mint
              return (
                <Fragment key={t.mint}>
                  <tr>
                    <td className="!pr-0 text-center"><button aria-label="Details" onClick={() => setOpen(isOpen ? null : t.mint)} className="text-app-muted hover:text-app-text">{isOpen ? '⌄' : '›'}</button></td>
                    <td className="!pl-1">
                      <div className="flex items-center gap-2.5">
                        <Monogram text={t.symbol} size={22} />
                        <div>
                          <Link to={`/app/asset/${t.slug}`} className="text-[15px] text-brand hover:underline">{shortName(t.asset)} ({t.issuer})</Link>
                          <div className="font-mono text-[12px] text-app-muted">{t.symbol}</div>
                        </div>
                      </div>
                    </td>
                    <td className="num tabular">
                      {t.sell_10k === null ? <span className="text-app-muted">no route</span> : pct(t.sell_10k)}
                      {ch !== null && Math.abs(ch) >= 0.0005 && <span className={`ml-1 text-[11px] ${ch < 0 ? 'text-up' : 'text-down'}`}>{ch < 0 ? '▼' : '▲'}</span>}
                    </td>
                    <td className="num tabular">{t.buy_10k === null ? <span className="text-app-muted">no route</span> : pct(t.buy_10k)}</td>
                    <td className="num tabular">{pct(t.round_trip_10k)}</td>
                    <td className="num tabular">{capLabel(t.cap_1pct, t.cap_status)}</td>
                    <td className="num tabular">{price(t.reference)}</td>
                    <td><PowerGlyphs powers={t.powers} /></td>
                    <td className="num"><Spark values={t.spark.map((p) => p[1])} color={(t.sell_10k ?? 0) > 0.01 ? '#dc2626' : '#316ccd'} /></td>
                  </tr>
                  {isOpen && (
                    <tr><td colSpan={9} className="!bg-app-bg !py-4">
                      <div className="grid gap-4 text-[14px] md:grid-cols-3">
                        <div><div className="text-app-muted">Mint</div><a className="font-mono text-brand hover:underline" href={`https://solscan.io/token/${t.mint}`} target="_blank" rel="noreferrer">{shortAddr(t.mint)} ↗</a></div>
                        <div><div className="text-app-muted">Pool depth −2% (GeckoTerminal)</div>{t.depth_down !== null ? `$${Math.round(t.depth_down).toLocaleString('en-US')}` : '—'}</div>
                        <div><div className="text-app-muted">Shares per token</div>{t.multiplier ?? '—'}</div>
                        <div className="md:col-span-3"><div className="text-app-muted">What the issuer can do</div>
                          <ul className="mt-1 space-y-0.5">{(['freeze', 'pause', 'move', 'mint', 'hook'] as const).filter((k) => t.powers[k]).map((k) => <li key={k}>{POWER_EXPLAIN[k][1]}</li>)}</ul>
                        </div>
                      </div>
                    </td></tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
      {rows.length > PER && (
        <div className="mt-4 flex items-center justify-end gap-2 text-[14px]">
          <button disabled={page === 0} onClick={() => setPage(page - 1)} className="rounded-md border border-app-line px-3 py-1.5 disabled:opacity-40">Previous</button>
          <span className="text-app-muted">Page {page + 1} of {Math.ceil(rows.length / PER)}</span>
          <button disabled={(page + 1) * PER >= rows.length} onClick={() => setPage(page + 1)} className="rounded-md border border-app-line px-3 py-1.5 disabled:opacity-40">Next</button>
        </div>
      )}
    </div>
  )
}
