import { ReactNode, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Legend, TimeChart } from '../components/charts'
import SwapCard from '../components/SwapCard'
import { Help, IssuerChip, Kpi, Loading, Monogram, PowerGlyphs, POWER_EXPLAIN } from '../components/ui'
import { issuerColor, TYPE_LABEL, useData } from '../lib/data'
import type { Asset as A, AssetMint } from '../lib/data'
import { capLabel, int, isNum, pct, price, raw, shortAddr, shortDay, usd, utc } from '../lib/format'
import { shortName } from '../lib/names'
import { FooterLine } from './Overview'

const LINE = ['#316ccd', '#e2574c', '#7c5cd6', '#1f9d74', '#d9822b']
const TABS = [['overview', 'Overview'], ['exit', 'Exit Cost'], ['ladder', 'Exit Ladder'], ['powers', 'Tokens & Powers'], ['reference', 'Reference Price'], ['hedge', 'Hedge']]

function Box({ id, title, right, children }: { id?: string; title: ReactNode; right?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-24 rounded-xl border border-app-line bg-white p-5 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-[20px] text-app-text">{title}</h2>{right}</div>
      <div className="mt-4">{children}</div>
    </section>
  )
}
function Row({ k, v, help }: { k: string; v: ReactNode; help?: string }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-app-line py-2.5 text-[14px] last:border-0">
      <span className="text-app-text underline decoration-app-line decoration-dotted underline-offset-4" title={help}>{k}</span>
      <span className="text-right text-app-text">{v}</span>
    </div>
  )
}
const Sol = ({ a }: { a: string | null | undefined }) => a ? <a className="font-mono text-[13px] text-brand hover:underline" href={`https://solscan.io/account/${a}`} target="_blank" rel="noreferrer">{shortAddr(a)} ↗</a> : <span className="text-app-muted">none</span>

function heat(v: number | null) {
  if (!isNum(v)) return '#f1f5f9'
  if (v <= 0.005) return '#cdebd9'
  if (v <= 0.01) return '#e6f4ec'
  if (v <= 0.02) return '#fde4e1'
  if (v <= 0.05) return '#f9b8b0'
  return '#ee7b6d'
}

export default function Asset() {
  const { slug } = useParams()
  const { data: a, error } = useData<A>(`assets/${slug}.json`)
  const [metric, setMetric] = useState<'sell' | 'cap'>('sell')
  const [range, setRange] = useState<'3' | '7' | 'all'>('all')

  const hist = useMemo(() => {
    if (!a) return []
    const n = a.times.length
    const from = range === 'all' ? 0 : Math.max(0, n - (range === '3' ? 36 : 84))
    return a.times.slice(from).map((at, k) => {
      const i = from + k
      const row: { at: string; session: string; [k: string]: any } = { at, session: a.sessions[i] }
      a.mints.forEach((m) => { const h = m.history.find((x) => x[0] === i); row[m.symbol] = h ? (metric === 'sell' ? h[1] : h[2]) : null })
      return row
    })
  }, [a, metric, range])

  const days = useMemo(() => {
    if (!a) return []
    const byDay: Record<string, Record<string, number[]>> = {}
    a.times.forEach((at, i) => {
      const d = at.slice(0, 10)
      a.mints.forEach((m) => { const h = m.history.find((x) => x[0] === i); if (h && isNum(h[1])) ((byDay[d] ||= {})[m.symbol] ||= []).push(h[1]) })
    })
    const med = (xs: number[]) => { const s = [...xs].sort((x, y) => x - y); return s.length ? (s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : null }
    return Object.keys(byDay).sort().map((d) => ({ d, v: Object.fromEntries(a.mints.map((m) => [m.symbol, byDay[d][m.symbol] ? med(byDay[d][m.symbol]) : null])) }))
  }, [a])

  const ladder = useMemo(() => {
    if (!a) return []
    const sizes = [...new Set(a.mints.flatMap((m) => m.ladder.sell.map((r) => r.usd)))].sort((x, y) => x - y)
    return sizes.map((s) => {
      const row: Record<string, any> = { usd: s }
      a.mints.forEach((m) => { const r = m.ladder.sell.find((x) => x.usd === s); row[m.symbol] = r && r.ok ? r.cost : null })
      return row
    })
  }, [a])

  if (!a) return <Loading error={error} />
  const best = [...a.mints].filter((m) => m.sell_10k !== null).sort((x, y) => x.sell_10k! - y.sell_10k!)[0]
  const bigCap = [...a.mints].sort((x, y) => (y.cap_1pct ?? -1) - (x.cap_1pct ?? -1))[0]
  const worst = [...a.mints].filter((m) => m.sell_10k !== null).sort((x, y) => y.sell_10k! - x.sell_10k!)[0]
  const ser = a.mints.map((m, i) => ({ key: m.symbol, label: `${m.symbol} · ${m.issuer}`, color: a.mints.length === 2 ? issuerColor(m.issuer) : LINE[i % LINE.length] }))
  const STD = [1000, 10000, 50000, 100000, 250000, 1000000]
  const at = (m: AssetMint, s: number) => { const r = m.ladder.sell.find((x) => x.usd === s); return r ? (r.ok ? pct(r.cost) : 'no route') : '—' }
  const name = shortName(a.name)

  return (
    <div className="-mx-4 -mt-6 md:-mx-6 md:-mt-8">
      <div className="flex items-center gap-3 border-b border-app-line bg-[#f5f8fd] px-4 py-3 text-[14px] md:px-6">
        <Link to="/app" aria-label="Home" className="text-brand">⌂</Link><span className="text-app-muted">›</span>
        <Link to="/app/stocks" className="text-app-muted hover:text-app-text">Assets</Link><span className="text-app-muted">›</span>
        <Link to={`/app/stocks?type=${a.type}`} className="text-brand hover:underline">{TYPE_LABEL[a.type] || a.type}</Link><span className="text-app-muted">›</span>
        <span className="text-app-text">{name}</span>
      </div>
      <div className="border-b border-app-line bg-[#eef2f8] px-4 pb-0 pt-6 md:px-6">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div className="flex items-start gap-4">
            <Monogram text={a.symbol} size={64} />
            <div>
              <div className="text-[13px] text-app-muted">${a.symbol}</div>
              <h1 className="text-[32px] font-normal leading-tight tracking-[-0.02em] text-app-text md:text-[39px]">{a.name}</h1>
              <p className="mt-1 text-[15px] text-app-text/80">Trades on Solana as {a.mints.length} token{a.mints.length > 1 ? 's' : ''}: {a.mints.map((m) => `${m.symbol} (${m.issuer})`).join(', ')}.</p>
              <div className="mt-3 flex flex-wrap items-center gap-2 text-[12px]">
                <span className="rounded-md bg-white px-2 py-1 text-app-text ring-1 ring-app-line">{TYPE_LABEL[a.type] || a.type}</span>
                <span className="rounded-md bg-white px-2 py-1 text-app-text ring-1 ring-app-line">{a.mints.length} token{a.mints.length > 1 ? 's' : ''} on Solana</span>
                <span className="text-app-muted">Issued by</span>{[...new Set(a.mints.map((m) => m.issuer))].map((i) => <IssuerChip key={i} issuer={i} small />)}
              </div>
            </div>
          </div>
          <div className="w-full max-w-[260px] rounded-xl border border-app-line bg-white p-4 text-center">
            <a href="#swap" className="block rounded-lg bg-[#131e2e] py-2.5 text-[14px] text-white hover:bg-black">Open swap card</a>
            <p className="mt-2 text-[12px] leading-snug text-app-muted">{bigCap ? `${bigCap.symbol} takes the largest sale within 1%. ` : ''}Compare costs at your size below, then buy or switch in your own wallet.</p>
          </div>
        </div>
        <div className="mt-6 grid grid-cols-2 gap-6 pb-6 md:grid-cols-5">
          <Kpi label="Stock Price" help={`Median of the perpetual-futures index prices CoinGecko reports for this stock, across venues, from the latest run. The index was ${a.reference.age_min} min old when the run quoted the tokens.`} value={price(a.reference.price)} sub={<span className="text-[14px] text-app-muted">{a.reference.venues} perp venues</span>} />
          <Kpi label="Cheapest $10k Exit" help="Cost to sell $10,000 of the token against the stock price, from the latest run's Jupiter quote." value={best ? pct(best.sell_10k) : '—'} sub={<span className="text-[14px] text-app-muted">{best ? `${best.symbol} · ${best.issuer}` : 'no route'}</span>} />
          <Kpi label="Largest Sale in 1%" help="The largest sale that costs at most 1%, found by bisecting Jupiter quotes." value={capLabel(bigCap?.cap_1pct, bigCap?.cap_status)} sub={<span className="text-[14px] text-app-muted">{bigCap?.symbol}</span>} />
          <Kpi label="Onchain Stock Price" help="Stock price published onchain by the oracle that lending markets use. It freezes when the US market closes." value={a.onchain ? price(a.onchain.price) : '—'} sub={<span className="text-[14px] text-app-muted">{a.onchain ? `${pct(a.onchain.gap)} vs stock price` : 'no oracle account'}</span>} />
          <Kpi label="US Market" value={a.session?.state === 'open' ? 'Open' : 'Closed'} sub={<span className="text-[14px] text-app-muted">at {utc(a.as_of)}</span>} />
        </div>
        <nav className="no-scrollbar -mb-px flex gap-7 overflow-x-auto text-[14px]">
          {TABS.map(([id, l], i) => <a key={id} href={`#${id}`} className={`shrink-0 border-b-2 pb-3 ${i === 0 ? 'border-brand text-brand' : 'border-transparent text-app-muted hover:text-app-text'}`}>{l}</a>)}
        </nav>
      </div>

      <div className="grid gap-6 px-4 pt-6 md:px-6 lg:grid-cols-[1fr_340px]">
        <div className="min-w-0 space-y-6">
          <Box id="overview" title="About">
            <p className="text-[15px] leading-relaxed text-app-text/90">
              {best && worst && best.mint !== worst.mint
                ? <>Selling $10,000 costs {pct(best.sell_10k)} with {best.symbol} ({best.issuer}) and {pct(worst.sell_10k)} with {worst.symbol} ({worst.issuer}) right now. The gap usually grows with size: the exit ladder below quotes each token from $1,000 to $1,000,000.</>
                : best ? <>Selling $10,000 of {best.symbol} costs {pct(best.sell_10k)} against the stock price right now. The exit ladder below shows how the cost grows with size.</> : <>No token of this stock had a sell route at $10,000 in the latest run.</>}
            </p>
          </Box>

          <Box id="exit" title={`${name} Exit Cost`} right={
            <div className="flex rounded-lg bg-app-head p-1 text-[13px]">{([['3', '3D'], ['7', '7D'], ['all', 'All']] as const).map(([v, l]) => <button key={v} onClick={() => setRange(v)} className={`rounded-md px-3 py-1 ${range === v ? 'bg-white shadow-sm ring-1 ring-app-line' : 'text-app-muted'}`}>{l}</button>)}</div>}>
            <div className="mb-4 flex items-center gap-3 text-[14px]">
              <span className="text-app-muted">Metric</span>
              <div className="flex rounded-lg bg-app-head p-1 text-[13px]">{([['sell', 'Sell $10k'], ['cap', 'Largest sale in 1%']] as const).map(([v, l]) => <button key={v} onClick={() => setMetric(v)} className={`rounded-md px-3 py-1 ${metric === v ? 'bg-white shadow-sm ring-1 ring-app-line' : 'text-app-muted'}`}>{l}</button>)}</div>
            </div>
            <TimeChart rows={hist} series={ser} fmt={metric === 'sell' ? (v) => pct(v, 1) : (v) => usd(v, { compact: true })} height={300} area={false} brush={false} />
            <div className="mt-3 flex flex-wrap items-center gap-5 text-[13px]">{ser.map((s) => <span key={s.key} className="flex items-center gap-2"><span className="h-0.5 w-4" style={{ background: s.color }} />{s.label}</span>)}<span className="flex items-center gap-2 text-app-muted"><span className="inline-block h-3 w-5 rounded-sm bg-[#e8f0fd]" />US market open</span></div>

            <div className="mt-8 flex items-center justify-between"><div className="text-[15px] text-app-text">Daily median cost to sell $10k</div><div className="flex items-center gap-3 text-[12px] text-app-muted"><span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-[#cdebd9]" />≤ 1%</span><span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-[#f9b8b0]" />over 1%</span></div></div>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-separate border-spacing-[3px] text-center text-[12px]">
                <thead><tr><th className="w-24 text-left font-normal text-app-muted" />{days.map((d) => <th key={d.d} className="font-normal text-app-muted">{shortDay(d.d + 'T12:00:00Z')}</th>)}</tr></thead>
                <tbody>{a.mints.map((m) => (
                  <tr key={m.mint}><td className="text-left text-[13px] text-app-text">{m.symbol}</td>
                    {days.map((d) => <td key={d.d} className="rounded-sm py-1.5 tabular" style={{ background: heat(d.v[m.symbol]) }}>{isNum(d.v[m.symbol]) ? (d.v[m.symbol]! * 100).toFixed(2) : '–'}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          </Box>

          <Box id="ladder" title="Exit Ladder" right={<span className="text-[13px] text-app-muted">Latest run · {utc(a.as_of)}</span>}>
            <div className="relative h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={ladder} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
                  <CartesianGrid stroke="#cbd5e1" strokeDasharray="4 4" />
                  <XAxis dataKey="usd" type="number" scale="log" domain={['dataMin', 'dataMax']} ticks={STD} tickFormatter={(v) => usd(v, { compact: true })} tick={{ fill: '#64748b', fontSize: 13 }} axisLine={false} tickLine={false} />
                  <YAxis tickFormatter={(v) => pct(v, 1)} tick={{ fill: '#64748b', fontSize: 13 }} axisLine={false} tickLine={false} width={60} />
                  <Tooltip formatter={(v: any) => pct(v)} labelFormatter={(v) => `Sell ${usd(v as number)}`} />
                  {ser.map((s) => <Line key={s.key} dataKey={s.key} name={s.label} stroke={s.color} strokeWidth={2} dot={{ r: 3 }} connectNulls isAnimationActive={false} />)}
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-5 overflow-x-auto">
              <table className="tbl w-full min-w-[640px]">
                <thead><tr><th>Token</th>{STD.map((s) => <th key={s} className="num">{usd(s, { compact: true })}</th>)}<th className="num">Largest in 1%</th></tr></thead>
                <tbody>{a.mints.map((m, i) => (
                  <tr key={m.mint}><td><span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: ser[i].color }} />{m.symbol}</span></td>
                    {STD.map((s) => <td key={s} className="num tabular">{at(m, s)}</td>)}<td className="num tabular">{capLabel(m.cap_1pct, m.cap_status)}</td></tr>
                ))}</tbody>
              </table>
            </div>
            <p className="mt-3 text-[13px] text-app-muted">Each point is an executable Jupiter quote for a sale of that size, compared with the stock price. Costs below zero mean the token traded above the stock price.</p>
          </Box>

          <Box id="powers" title="Tokens & Issuer Powers">
            <div className="grid gap-6 md:grid-cols-2">
              {a.mints.map((m) => (
                <div key={m.mint}>
                  <div className="mb-1 flex items-center justify-between"><span className="text-[16px] text-app-text">{m.symbol}</span><IssuerChip issuer={m.issuer} small /></div>
                  <Row k="Mint" v={<a className="font-mono text-[13px] text-brand hover:underline" href={`https://solscan.io/token/${m.mint}`} target="_blank" rel="noreferrer">{shortAddr(m.mint)} ↗</a>} />
                  <Row k="Program" v={m.powers.program === 'spl-token-2022' ? 'Token-2022' : m.powers.program || '—'} />
                  <Row k="Can freeze your account" v={m.powers.freeze ? <Sol a={m.powers.authorities.freeze_authority} /> : 'No'} help={POWER_EXPLAIN.freeze[1]} />
                  <Row k="Can pause transfers" v={m.powers.pause ? <Sol a={m.powers.pause_authority} /> : 'No'} help={POWER_EXPLAIN.pause[1]} />
                  <Row k="Can move your tokens" v={m.powers.move ? <Sol a={m.powers.authorities.permanent_delegate} /> : 'No'} help={POWER_EXPLAIN.move[1]} />
                  <Row k="Can mint more" v={m.powers.mint ? <Sol a={m.powers.authorities.mint_authority} /> : 'No'} help={POWER_EXPLAIN.mint[1]} />
                  <Row k="Transfer hook" v={m.powers.hook ? <Sol a={m.powers.hook_program} /> : 'No'} help={POWER_EXPLAIN.hook[1]} />
                  <Row k="New accounts start frozen" v={m.powers.frozen_default ? 'Yes' : 'No'} />
                  <Row k="Shares per token" v={m.multiplier ?? '—'} help="Token-2022 scaled-amount multiplier. Prices are per share after applying it." />
                  <Row k="Pool depth −2%" v={usd(m.depth_down)} help="GeckoTerminal pool depth: dollars that move the price down 2%." />
                </div>
              ))}
            </div>
          </Box>

          <Box id="reference" title="Reference Price">
            <div className="grid gap-8 md:grid-cols-2">
              <div>
                <div className="text-[15px] text-app-text">Perp venues behind the stock price</div>
                <p className="mt-1 text-[13px] text-app-muted">Median of {a.reference.venues} index prices from CoinGecko's derivatives data. Spread between venues (IQR): {pct(a.reference.iqr, 3)}.</p>
                <div className="mt-3 max-h-[280px] overflow-y-auto">
                  {a.reference.kept.slice(0, 14).map((v) => <Row key={v.market + v.symbol} k={v.market} v={<span className="tabular">{price(v.index)}</span>} />)}
                </div>
              </div>
              <div>
                <div className="text-[15px] text-app-text">Onchain stock price</div>
                {a.onchain ? (<>
                  <Row k="Source" v={a.onchain.source} />
                  <Row k="Account" v={<Sol a={a.onchain.account} />} />
                  <Row k="Price per share" v={price(a.onchain.price)} />
                  <Row k="Gap to stock price" v={pct(a.onchain.gap)} />
                  <Row k="Published" v={utc(a.onchain.published_at)} />
                </>) : <p className="mt-2 text-[14px] text-app-muted">No onchain oracle account for this stock.</p>}
              </div>
            </div>
          </Box>

          <Box id="hedge" title="Hedge">
            <div className="grid grid-cols-2 gap-6 md:grid-cols-3">
              <Kpi label="Perp Open Interest" value={usd(a.hedge.oi_usd, { compact: true })} sub={<span className="text-[13px] text-app-muted">venues that report it</span>} />
              <Kpi label="Median Basis" help="CoinGecko's basis field, median across venues, in the venues' own units." value={raw(a.hedge.median_basis)} />
            </div>
            <div className="mt-5 overflow-x-auto">
              <table className="tbl w-full min-w-[560px]">
                <thead><tr><th>Venue</th><th className="num">Index</th><th className="num">Perp</th><th className="num">Funding (venue units)</th><th className="num">Open interest</th></tr></thead>
                <tbody>{a.reference.kept.slice(0, 10).map((v) => (
                  <tr key={v.market + v.symbol}><td>{v.market}</td><td className="num tabular">{price(v.index)}</td><td className="num tabular">{price(v.price)}</td><td className="num tabular">{raw(v.funding)}</td><td className="num tabular">{v.oi ? usd(v.oi, { compact: true }) : '—'}</td></tr>
                ))}</tbody>
              </table>
            </div>
            <p className="mt-3 text-[13px] text-app-muted">Funding and basis are shown exactly as each venue reports them to CoinGecko. Funding intervals differ between venues, so nothing is annualised.</p>
          </Box>
        </div>

        <aside className="space-y-6 lg:sticky lg:top-24 lg:self-start">
          <div className="rounded-xl border border-app-line bg-white p-5">
            <div className="text-[18px] text-app-text">Key Facts</div>
            <div className="mt-2">
              <Row k="Asset type" v={TYPE_LABEL[a.type] || a.type} />
              <Row k="Tokens on Solana" v={a.mints.map((m) => m.symbol).join(', ')} />
              <Row k="Issuers" v={[...new Set(a.mints.map((m) => m.issuer))].join(', ')} />
              <Row k="Price venues" v={int(a.reference.venues)} />
              <Row k="Price age" v={`${a.reference.age_min} min`} />
              <Row k="12-day runs" v={a.times.length} />
              <Row k="Latest run" v={utc(a.as_of)} />
            </div>
          </div>
          <SwapCard mints={a.mints} market={a.session?.state} />
        </aside>
      </div>
      <div className="px-4 md:px-6"><FooterLine /></div>
    </div>
  )
}
