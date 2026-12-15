import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import { Card, IssuerChip, Kpi, Loading } from '../components/ui'
import { useData } from '../lib/data'
import type { Fill, Token } from '../lib/data'
import { SOL_MINT, TRACKING_ACCOUNT } from '../lib/jupiter'
import { pct, price, shortAddr, usd, utc } from '../lib/format'
import { FooterLine } from './Overview'

const SIDE: Record<string, string> = { buy: 'Buy', sell: 'Sell', switch: 'Switch token', setup: 'Setup buy' }
const sol = (s: string) => `https://solscan.io/tx/${s}`
const USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
// token amount as a wallet shows it: the grader's share count (scaled-UI multiplier applied),
// else raw base units / 10^decimals
const num = (x: number, d: number) => x.toLocaleString('en-US', { maximumFractionDigits: Math.min(d, 8) })
const tokenAmt = (shares: unknown, raw: unknown, d: unknown) => typeof shares === 'number' ? num(shares, typeof d === 'number' ? d : 8)
  : raw == null ? '—' : typeof d !== 'number' ? String(raw) : num(Number(raw) / 10 ** d, d)

function what(f: Fill) {
  const d = (x?: string, iss?: string) => (x ? (iss === 'xStocks' && /x$/i.test(x) ? x.slice(0, -1).toUpperCase() + 'x' : x.toUpperCase()) : '—')
  const g = f as any
  if (f.side === 'switch') return `${d(f.symbol, f.issuer)} → ${d(f.to_symbol, g.to_issuer)}`
  if (f.side === 'sell') return `${d(f.symbol, f.issuer)} → USDC`
  if (f.side === 'buy') return `USDC → ${d(f.symbol, f.issuer)}`
  return f.label || f.symbol || '—'
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex items-start justify-between gap-4 border-b border-app-line py-2.5 text-[14px] last:border-0"><span className="text-app-muted">{k}</span><span className="text-right">{v}</span></div>
}

function Receipt({ f }: { f: Fill }) {
  const marks: any[] = f.markouts || []
  return (
    <div>
      <div className="flex items-center gap-2 text-[14px]"><Link to="/app/swaps" className="text-brand hover:underline">Real Swaps</Link><span className="text-app-muted">›</span><span className="font-mono">{shortAddr(f.signature)}</span></div>
      <PageHead title={`${SIDE[f.side] || 'Swap'}: ${what(f)}`} sub={<>{f.signer || 'Signed in the browser'} on {utc(f.block_time)}. Finalized on Solana mainnet. <a className="text-brand hover:underline" href={sol(f.signature)} target="_blank" rel="noreferrer">View on Solscan ↗</a></>} />
      <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
        <Kpi label="Cost vs Stock Price" help="What the fill paid per share against CoinGecko's perp index price, fetched right after the swap." value={pct(f.cost_vs_index_pct)} sub={<span className="text-[15px] text-app-muted">{f.reference_venue_count ? `${f.reference_venue_count} perp venues` : 'perp index'}</span>} />
        {f.side === 'switch'
          ? <Kpi label="Shares Out / In" value={f.shares && f.to_shares ? (f.to_shares / f.shares).toFixed(4) : '—'} sub={<span className="text-[15px] text-app-muted">{f.shares?.toFixed(5)} → {f.to_shares?.toFixed(5)}</span>} />
          : <Kpi label="Fill Price per Share" value={price(f.price_per_share)} sub={<span className="text-[15px] text-app-muted">stock {price(f.reference_price)}</span>} />}
        <Kpi label="Size" value={f.usdc ? usd(Math.abs(f.usdc)) : f.reference_price && f.shares ? usd(f.reference_price * Math.abs(f.shares)) : '—'} sub={<span className="text-[15px] text-app-muted">{f.issuer}{f.to_issuer ? ` → ${f.to_issuer}` : ''}</span>} />
        <Kpi label="Cost vs Pool Before" help="Against the pool's last 1-second candle before the fill (GeckoTerminal)." value={pct(f.cost_vs_pool_before_pct)} sub={<span className="text-[15px] text-app-muted">{f.pool_before_seconds != null ? `${Math.round(f.pool_before_seconds)} s before` : 'no candle'}</span>} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Replay">
          {(f.replay || []).map((s: any) => {
            // a stage with nothing recorded (e.g. a swap signed by hand in the wallet) gets no tick
            const recorded = typeof s.details === 'string' ? s.details !== 'not recorded'
              : Object.entries(s.details || {}).some(([k, v]) => k !== 'unit' && v != null)
            return (
              <div key={s.stage} className="flex gap-4 border-b border-app-line py-3 last:border-0">
                <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[12px] ${recorded ? 'bg-brand-50 text-brand' : 'bg-app-bg text-app-muted'}`}>{recorded ? '✓' : '–'}</span>
                <div className="min-w-0"><div className="text-[15px]">{s.stage}</div>
                  <div className="mt-1 break-all font-mono text-[12px] text-app-muted">{!recorded ? 'not recorded: this step ran in the signer’s browser and was not logged'
                    : typeof s.details === 'string' ? s.details : Object.entries(s.details || {}).map(([k, v]) => `${k}: ${v ?? '—'}`).join(' · ')}</div></div>
              </div>
            )
          })}
          {!f.replay?.length && <p className="text-app-muted">No recorded quote for this swap.</p>}
        </Card>
        <Card title="After the Swap">
          {marks.length ? marks.map((m) => <Row key={m.minutes} k={`+${m.minutes} min`} v={<span className="tabular">{m.cost_vs_reference_pct != null ? `${pct(m.cost_vs_reference_pct)} vs stock price then` : `stock price ${price(m.reference_price)}`}<span className="ml-2 text-app-muted">checked {utc(m.observed_at)}</span></span>} />) : <p className="text-app-muted">Price checks at +1, +5 and +30 minutes appear here once taken.</p>}
          <div className="mt-4 text-[15px]">Balances</div>
          {Object.entries(f.balances || {}).map(([m, b]: [string, any]) => <Row key={m} k={m === USDC ? 'USDC' : shortAddr(m)} v={<span className="tabular">{tokenAmt(b.before_shares, b.before_raw, b.decimals)} → {tokenAmt(b.after_shares, b.after_raw, b.decimals)}</span>} />)}
        </Card>
      </div>
    </div>
  )
}

type FeedLeg = { mint: string; amount: number }
type FeedRow = { signature: string; block_time: string; wallet: string; tagged: boolean; paid: FeedLeg; received: FeedLeg; multiplier_known: boolean }
type Feed = { marker: string; swaps: FeedRow[]; next: string | null; fetched_at: string; degraded?: boolean }
const btn = 'rounded-lg border border-app-line bg-white px-3 py-1.5 text-[13px] hover:bg-app-bg disabled:opacity-40'

// Every swap the swap card builds, read back from Solana by /api/swaps: 25 per page, newest first.
function LiveFeed({ graded }: { graded: Set<string> }) {
  const { data: tok } = useData<{ tokens: Token[] }>('tokens.json')
  const sym = useMemo(() => {
    const m: Record<string, string> = { [USDC]: 'USDC', [SOL_MINT]: 'SOL' }
    for (const t of tok?.tokens || []) m[t.mint] = t.symbol
    return m
  }, [tok])
  const [stack, setStack] = useState<(string | null)[]>([])
  const [cur, setCur] = useState<string | null>(null)
  const [feed, setFeed] = useState<Feed | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let live = true
    const load = () => fetch('/api/swaps' + (cur ? `?before=${encodeURIComponent(cur)}` : ''))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: Feed) => { if (live) { setFeed(d); setErr('') } })
      .catch(() => cur ? Promise.reject(new Error('page')) : fetch('/data/feed_seed.json')  // API down: page 1 still lists the shipped seed swaps
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
        .then((rows: FeedRow[]) => { if (live) setFeed((prev) => prev ?? { marker: TRACKING_ACCOUNT, swaps: rows, next: null, fetched_at: '', degraded: true }) }))
      .catch(() => { if (live) setErr('Solana did not answer. Try again in a minute.') })
    load()
    const t = cur ? 0 : window.setInterval(load, 60_000)  // page 1 refreshes every minute
    return () => { live = false; if (t) window.clearInterval(t) }
  }, [cur])
  const amt = (l: FeedLeg) => `${num(l.amount, l.mint === USDC ? 4 : l.mint === SOL_MINT ? 6 : 8)} ${sym[l.mint] || shortAddr(l.mint)}`
  const per = (r: FeedRow) => r.paid.mint === USDC && r.received.amount ? `${price(r.paid.amount / r.received.amount)} / ${sym[r.received.mint] || 'token'}`
    : r.received.mint === USDC && r.paid.amount ? `${price(r.received.amount / r.paid.amount)} / ${sym[r.paid.mint] || 'token'}` : '—'
  const older = () => { if (feed?.next) { setStack([...stack, cur]); setCur(feed.next); setFeed(null) } }
  const newer = () => { if (stack.length) { setCur(stack[stack.length - 1]); setStack(stack.slice(0, -1)); setFeed(null) } }
  return (
    <Card className="mt-6" title="Swaps Through the Site, Read from Solana" pad={false} actions={
      <div className="flex items-center gap-2"><span className="mr-1 text-[13px] text-app-muted">Page {stack.length + 1}</span>
        <button className={btn} onClick={newer} disabled={!stack.length}>Newer</button>
        <button className={btn} onClick={older} disabled={!feed?.next}>Older</button></div>}>
      {feed?.degraded && <p className="mx-6 mt-4 rounded-lg bg-app-bg px-4 py-3 text-[13px] text-app-muted">Solana did not answer just now, so this shows the swaps made before the marker. Newer swaps appear when it answers.</p>}
      {!feed ? <p className="px-6 py-12 text-center text-app-muted">{err || 'Reading Solana…'}</p>
        : feed.swaps.length === 0 ? <p className="px-6 py-12 text-center text-app-muted">No swaps on this page.</p> : (
        <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[860px]">
          <thead><tr><th>Time (UTC)</th><th>Swap</th><th className="num">Price per token</th><th>Wallet</th><th>Transaction</th></tr></thead>
          <tbody>{feed.swaps.map((r) => (
            <tr key={r.signature}>
              <td>{utc(r.block_time)}</td>
              <td className="tabular">{graded.has(r.signature) ? <Link to={`/app/swaps/${r.signature}`} className="text-brand hover:underline">{amt(r.paid)} → {amt(r.received)}</Link> : <>{amt(r.paid)} → {amt(r.received)}</>}
                {!r.multiplier_known && <span className="ml-1 text-app-muted" title="Issuer multiplier unknown: raw token units">*</span>}</td>
              <td className="num tabular">{per(r)}</td>
              <td><a href={`https://solscan.io/account/${r.wallet}`} target="_blank" rel="noreferrer" className="font-mono text-[13px] text-brand hover:underline">{shortAddr(r.wallet)}</a></td>
              <td><a href={sol(r.signature)} target="_blank" rel="noreferrer" className="font-mono text-[13px] text-brand hover:underline">{shortAddr(r.signature)} ↗</a>
                {!r.tagged && <span className="ml-2 text-[12px] text-app-muted">listed by signature</span>}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="px-6 pb-5 pt-4 text-[13px] leading-relaxed text-app-muted">
        Every swap the swap card builds carries the read-only marker <a href={`https://solscan.io/account/${TRACKING_ACCOUNT}`} target="_blank" rel="noreferrer" className="font-mono text-brand hover:underline">{shortAddr(TRACKING_ACCOUNT)}</a>, so this list is read straight from Solana: newest first, 25 per page, and page 1 refreshes every minute.
        Swaps marked “listed by signature” were made before the marker existed. Amounts are as a wallet shows them.{feed?.fetched_at ? ` Read ${utc(feed.fetched_at)}.` : ''}
      </p>
    </Card>
  )
}

export default function Swaps() {
  const { sig } = useParams()
  const { data, error } = useData<Fill[]>('swaps.json')
  if (!data) return <Loading error={error} />
  if (sig) {
    const f = data.find((x) => x.signature === sig)
    return <div>{f ? <Receipt f={f} /> : <PageHead title="Swap not found" sub={<Link className="text-brand" to="/app/swaps">Back to Real Swaps</Link>} />}<FooterLine /></div>
  }
  return (
    <div>
      <PageHead title="Real Swaps" sub="Swaps made through Underlay’s own swap card on Solana mainnet, each graded against the stock price. The three scripted swaps keep their recorded quote, pre-sign simulation and signature. The hand-signed Phantom buy ran its quote and simulation in the signer’s browser, so its receipt starts at the confirmed fill. Every receipt prices the fill and records later price checks aimed at 1, 5 and 30 minutes." />
      <Card className="mt-8" title="Graded Swaps" pad={false}>
        {data.length === 0 ? <p className="px-6 py-12 text-center text-app-muted">The first mainnet swaps are being made through the site today. Receipts appear here once graded.</p> : (
          <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[860px]">
            <thead><tr><th>Time (UTC)</th><th>Swap</th><th>Issuer</th><th>Signed by</th><th className="num">Size</th><th className="num">Cost vs stock price</th><th>Transaction</th></tr></thead>
            <tbody>{data.map((f) => (
              <tr key={f.signature}>
                <td>{utc(f.block_time)}</td>
                <td><Link to={`/app/swaps/${f.signature}`} className="text-brand hover:underline">{SIDE[f.side] || 'Swap'}: {what(f)}</Link></td>
                <td>{f.issuer ? <IssuerChip issuer={f.issuer} small /> : '—'}</td>
                <td className="text-app-muted">{f.signer || 'Browser wallet'}</td>
                <td className="num tabular">{f.usdc ? usd(Math.abs(f.usdc)) : f.reference_price && f.shares ? usd(f.reference_price * Math.abs(f.shares)) : '—'}</td>
                <td className="num tabular">{pct(f.cost_vs_index_pct)}</td>
                <td><a href={sol(f.signature)} target="_blank" rel="noreferrer" className="font-mono text-[13px] text-brand hover:underline">{shortAddr(f.signature)} ↗</a></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
      <LiveFeed graded={new Set(data.map((f) => f.signature))} />
      <FooterLine />
    </div>
  )
}
