import { Link, useParams } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import { Card, IssuerChip, Kpi, Loading } from '../components/ui'
import { useData } from '../lib/data'
import type { Fill } from '../lib/data'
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
          {(f.replay || []).map((s: any) => (
            <div key={s.stage} className="flex gap-4 border-b border-app-line py-3 last:border-0">
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-50 text-[12px] text-brand">✓</span>
              <div className="min-w-0"><div className="text-[15px]">{s.stage}</div>
                <div className="mt-1 break-all font-mono text-[12px] text-app-muted">{typeof s.details === 'string' ? s.details : Object.entries(s.details || {}).map(([k, v]) => `${k}: ${v ?? '—'}`).join(' · ')}</div></div>
            </div>
          ))}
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
      <PageHead title="Real Swaps" sub="Swaps made through Underlay’s own swap card on Solana mainnet, each graded against the stock price. Open one to replay it: the quote, the checks before signing, the signature, and the price after." />
      <Card className="mt-8" title="Swaps" pad={false}>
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
      <FooterLine />
    </div>
  )
}
