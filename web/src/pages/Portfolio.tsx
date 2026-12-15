import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import { Card, IssuerChip, Kpi, Loading, Monogram, PowerGlyphs } from '../components/ui'
import { holdings as fetchHoldings, Holdings } from '../lib/jupiter'
import { useData } from '../lib/data'
import type { Token } from '../lib/data'
import { capLabel, pct, usd } from '../lib/format'
import { shortName } from '../lib/names'
import { useWallet } from '../lib/wallet'
import { FooterLine } from './Overview'

export default function Portfolio() {
  const w = useWallet()
  const { data: tok, error } = useData<{ tokens: Token[] }>('tokens.json')
  const [addr, setAddr] = useState('')
  const [pasted, setPasted] = useState<Holdings | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { if (w.account) { setPasted(null); setErr(null) } }, [w.account])
  const hold = w.account ? w.holdings : pasted

  const rows = useMemo(() => {
    if (!tok || !hold) return []
    const byMint = new Map(tok.tokens.map((t) => [t.mint, t]))
    return Object.entries(hold.tokens).flatMap(([mint, h]) => {
      const t = byMint.get(mint)
      if (!t || h.ui <= 0) return []
      const value = t.reference !== null ? h.ui * t.reference : null
      const deeper = tok.tokens.filter((o) => o.rwa_id === t.rwa_id && o.mint !== t.mint && (o.cap_1pct ?? -1) > (t.cap_1pct ?? -1))
        .sort((a, b) => (b.cap_1pct ?? -1) - (a.cap_1pct ?? -1))[0]
      return [{ t, h, value, deeper }]
    }).sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
  }, [tok, hold])

  async function look() {
    setBusy(true); setErr(null)
    try { setPasted(await fetchHoldings(addr.trim())) } catch (e: any) { setErr(e.message || String(e)); setPasted(null) } finally { setBusy(false) }
  }

  if (!tok) return <Loading error={error} />
  const total = rows.reduce((s, r) => s + (r.value ?? 0), 0)
  const move = rows.filter((r) => r.t.powers.move).length
  return (
    <div>
      <PageHead title="Portfolio" sub="Your tokenized stocks on Solana: what they are worth at the stock price, what it costs to sell them, and what each issuer can do to your balance. Read-only. Nothing is stored." />
      {!w.account && (
        <div className="mt-8 flex flex-wrap items-center gap-3 rounded-xl border border-app-line bg-white p-4">
          <button onClick={w.openPicker} className="rounded-lg bg-[#131e2e] px-4 py-2.5 text-[14px] text-white hover:bg-black">Connect wallet</button>
          <span className="text-[14px] text-app-muted">or paste any address</span>
          <input value={addr} onChange={(e) => setAddr(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && look()} placeholder="Paste a Solana wallet address" className="min-w-0 grow basis-full sm:basis-0 rounded-lg border border-app-line px-3 py-2.5 font-mono text-[13px] outline-none focus:border-brand" />
          <button onClick={look} disabled={busy || !addr.trim()} className="rounded-lg border border-[#131e2e]/70 px-4 py-2.5 text-[14px] disabled:opacity-40">{busy ? 'Loading…' : 'Look up'}</button>
          {err && <div className="w-full text-[13px] text-down">{err}</div>}
        </div>
      )}
      {hold && (<>
        <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
          <Kpi label="Value at Stock Price" value={usd(total)} sub={<span className="text-[15px] text-app-muted">{rows.length} stock token{rows.length === 1 ? '' : 's'}</span>} />
          <Kpi label="SOL" value={hold.sol !== null ? hold.sol.toFixed(3) : "—"} sub={<span className="text-[15px] text-app-muted">for fees</span>} />
          <Kpi label="Issuer Can Move" help="Tokens whose issuer holds a permanent delegate: it can move tokens out of your account." value={`${move} of ${rows.length}`} />
          <Kpi label="Deeper Exit Available" help="Another token of the same stock can sell more within 1%." value={rows.filter((r) => r.deeper).length} />
        </div>
        <Card className="mt-6" title="Holdings" pad={false}>
          {rows.length === 0 ? <p className="px-6 py-10 text-center text-app-muted">No tokenized stocks from the measured list in this wallet.</p> : (
            <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[900px]">
              <thead><tr><th>Token</th><th className="num">Amount</th><th className="num">Value</th><th className="num">Sell $10k</th><th className="num">Largest sale in 1%</th><th>Issuer powers</th><th>Deeper exit</th></tr></thead>
              <tbody>{rows.map(({ t, h, value, deeper }) => (
                <tr key={t.mint}>
                  <td><Link to={`/app/asset/${t.slug}`} className="flex items-center gap-3"><Monogram text={t.symbol} size={32} /><span><span className="block text-brand hover:underline">{shortName(t.asset)}</span><span className="text-[12px] text-app-muted">{t.symbol} · {t.issuer}</span></span></Link></td>
                  <td className="num tabular">{h.ui.toLocaleString('en-US', { maximumFractionDigits: 4 })}{h.frozen && <span className="ml-2 rounded bg-red-50 px-1.5 py-0.5 text-[11px] text-down">frozen</span>}</td>
                  <td className="num tabular">{usd(value)}</td>
                  <td className="num tabular">{pct(t.sell_10k)}</td>
                  <td className="num tabular">{capLabel(t.cap_1pct, t.cap_status)}</td>
                  <td><PowerGlyphs powers={t.powers} /></td>
                  <td>{deeper ? <Link to={`/app/asset/${t.slug}#swap`} className="text-brand hover:underline">Switch to {deeper.symbol} <IssuerChip issuer={deeper.issuer} small /></Link> : <span className="text-app-muted">—</span>}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </Card>
        <p className="mt-3 text-[13px] text-app-muted">Values use the latest run’s stock price. Sell costs are from the latest run; live quotes are on each asset page’s swap card.</p>
      </>)}
      <FooterLine />
    </div>
  )
}
