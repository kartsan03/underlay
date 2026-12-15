import { useEffect, useMemo, useRef, useState } from 'react'
import type { AssetMint } from '../lib/data'
import { capLabel, pct, usd } from '../lib/format'
import { build, Built, checks, Leg, preview, Preview, quoteMatches, SOL_MINT, toRaw, USDC_MINT, usdPrices } from '../lib/jupiter'
import { useWallet } from '../lib/wallet'
import { IssuerChip, Segmented } from './ui'

type Mode = 'buy' | 'switch' | 'sell'
const leg = (m: AssetMint): Leg => ({ mint: m.mint, symbol: m.symbol, decimals: m.decimals ?? 8, multiplier: m.multiplier ?? 1, usd: m.reference })

export default function SwapCard({ mints, market, defaultMode = 'buy' }: { mints: AssetMint[]; market?: string; defaultMode?: Mode }) {
  const w = useWallet()
  // deepest exit first: the largest sale within 1%, then the cheaper $10k sale
  const ranked = useMemo(() => [...mints].filter((m) => m.decimals !== null).sort((a, b) => (b.cap_1pct ?? -1) - (a.cap_1pct ?? -1) || (a.sell_10k ?? 9) - (b.sell_10k ?? 9)), [mints])
  const cheapest = ranked[0]
  const [mode, setMode] = useState<Mode>(defaultMode)
  const [pay, setPay] = useState<'SOL' | 'USDC'>('USDC')
  const [amt, setAmt] = useState('5')
  const [target, setTarget] = useState(cheapest?.mint || '')
  const [from, setFrom] = useState('')
  const [share, setShare] = useState(100)
  const [p, setP] = useState<Preview | null>(null)
  const [built, setBuilt] = useState<Built | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [sig, setSig] = useState('')
  const [signing, setSigning] = useState(false)
  const [, tick] = useState(0)
  useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(t) }, [])
  const held = ranked.filter((m) => w.holdings?.tokens[m.mint])
  const fromMint = mints.find((m) => m.mint === (from || held[0]?.mint))
  const switchTo = fromMint ? ranked.find((m) => m.mint !== fromMint.mint) : undefined
  // every input change starts a new generation; a review still running for older inputs is dropped.
  // The resolved source and target count as inputs too: a holdings refresh can change them while `from` stays ''.
  const gen = useRef(0)
  useEffect(() => { gen.current += 1; setP(null); setBuilt(null); setErr(''); setBusy('') },
    [mode, pay, amt, target, from, share, w.account?.address, fromMint?.mint, switchTo?.mint])
  // the mints the form shows right now; a quote for any other pair is never signed
  const wantIn = mode === 'buy' ? (pay === 'SOL' ? SOL_MINT : USDC_MINT) : fromMint?.mint
  const wantOut = mode === 'buy' ? target : mode === 'switch' ? switchTo?.mint : USDC_MINT
  if (!cheapest) return null

  async function review() {
    const my = ++gen.current
    const live = () => gen.current === my
    setErr(''); setSig(''); setP(null); setBuilt(null)
    try {
      if (!w.account) { w.openPicker(); return }
      setBusy('Getting a quote…')
      let input: Leg, output: Leg, raw: string
      if (mode === 'buy') {
        const t = mints.find((m) => m.mint === target)!
        const pmint = pay === 'SOL' ? SOL_MINT : USDC_MINT
        const px = await usdPrices([pmint])
        const unit = px[pmint]
        if (!unit) throw new Error(`No ${pay} price from Jupiter`)
        input = { mint: pmint, symbol: pay, decimals: pay === 'SOL' ? 9 : 6, multiplier: 1, usd: unit }
        output = leg(t)
        const dollars = Number(amt)
        if (!(dollars > 0)) throw new Error('Enter a dollar amount')
        raw = toRaw(dollars / unit, input.decimals)
      } else {
        const src = mode === 'switch' ? fromMint : mints.find((m) => m.mint === (from || held[0]?.mint))
        if (!src) throw new Error('This wallet holds none of these tokens')
        const h = w.holdings?.tokens[src.mint]
        if (!h) throw new Error('This wallet holds none of this token')
        raw = ((BigInt(h.raw) * BigInt(share)) / 100n).toString()
        if (raw === '0') throw new Error('Amount is below one raw unit')
        input = leg(src)
        if (mode === 'switch') { if (!switchTo) throw new Error('No other token of this stock'); output = leg(switchTo) }
        else output = { mint: USDC_MINT, symbol: 'USDC', decimals: 6, multiplier: 1, usd: 1 }
      }
      const pv = await preview(input, output, raw)
      if (!live()) return
      setP(pv)
      setBusy('Simulating the transaction…')
      const tx = await build(pv, w.account.address)
      if (!live()) return
      setBuilt(tx)
      await w.refresh().catch(() => null)
    } catch (e: any) { if (live()) setErr(e?.message || String(e)) } finally { if (live()) setBusy('') }
  }

  async function sign() {
    if (!p || !built) return
    setErr('')
    if (!quoteMatches(p, wantIn, wantOut)) {
      setP(null); setBuilt(null); setErr('The form changed after this quote. Review again.'); return
    }
    const cs = checks(p, built, w.holdings?.sol ?? null, Date.now(), market)
    const bad = cs.slice(0, 3).find((c) => !c.ok)
    if (bad) { setErr(`${bad.label}: ${bad.detail}. Review again.`); return }
    const my = gen.current
    const live = () => gen.current === my
    try {
      setSigning(true)
      setBusy('Waiting for your wallet…')
      const tx = Uint8Array.from(atob(built.swapTransaction), (c) => c.charCodeAt(0))
      setBuilt(null)
      const s = await w.signAndSend(tx)
      setSig(s)  // a sent transaction is always shown, whatever changed meanwhile
      if (live()) setP(null)
      setTimeout(() => w.refresh().catch(() => null), 6000)
    } catch (e: any) { if (live()) setErr(e?.message || String(e)) } finally { setSigning(false); if (live()) setBusy('') }
  }

  const cs = checks(p, built, w.holdings?.sol ?? null, Date.now(), market)
  const ready = !!p && !!built && quoteMatches(p, wantIn, wantOut) && cs.slice(0, 3).every((c) => c.ok)
  return (
    <div className="rounded-2xl border border-app-line bg-white p-5" id="swap">
      <div className="flex items-center justify-between"><div className="text-[18px] text-app-text">Swap</div><span className="text-[12px] text-app-muted">via Jupiter · your wallet signs</span></div>
      <fieldset disabled={signing} className="min-w-0">
      <div className="mt-4"><Segmented value={mode} onChange={setMode} options={[{ value: 'buy', label: 'Buy' }, { value: 'switch', label: 'Switch token' }, { value: 'sell', label: 'Sell' }]} /></div>

      {mode === 'buy' && (
        <div className="mt-4 space-y-3">
          <label className="block text-[13px] text-app-muted">Token
            <select value={target} onChange={(e) => setTarget(e.target.value)} className="mt-1 w-full rounded-lg border border-app-line bg-white px-3 py-2 text-[15px] text-app-text">
              {ranked.map((m, i) => <option key={m.mint} value={m.mint}>{m.symbol} · {m.issuer} · sells up to {capLabel(m.cap_1pct, m.cap_status)} within 1%{i === 0 ? ' (deepest exit)' : ''}</option>)}
            </select>
          </label>
          <div className="flex items-end gap-2">
            <label className="block flex-1 text-[13px] text-app-muted">Spend (USD)
              <input inputMode="decimal" value={amt} onChange={(e) => setAmt(e.target.value.replace(/[^0-9.]/g, ''))} className="mt-1 w-full rounded-lg border border-app-line px-3 py-2 text-[15px] text-app-text" aria-label="Amount in US dollars" />
            </label>
            <select value={pay} onChange={(e) => setPay(e.target.value as any)} aria-label="Pay with" className="rounded-lg border border-app-line bg-white px-2 py-2 text-[15px]"><option>SOL</option><option>USDC</option></select>
          </div>
          <div className="flex gap-2">{['5', '50', '500'].map((v) => <button key={v} onClick={() => setAmt(v)} className={`rounded-full border px-3 py-1 text-[13px] ${amt === v ? 'border-brand bg-brand-50 text-brand' : 'border-app-line text-app-muted'}`}>${v}</button>)}</div>
        </div>
      )}
      {mode !== 'buy' && (
        <div className="mt-4 space-y-3">
          {!w.account && <p className="text-[14px] text-app-muted">Connect a wallet to see which of these tokens you hold.</p>}
          {w.account && held.length === 0 && <p className="text-[14px] text-app-muted">This wallet holds none of these tokens. Use Buy, or open another stock.</p>}
          {held.length > 0 && (
            <>
              <label className="block text-[13px] text-app-muted">From
                <select value={fromMint?.mint} onChange={(e) => setFrom(e.target.value)} className="mt-1 w-full rounded-lg border border-app-line bg-white px-3 py-2 text-[15px] text-app-text">
                  {held.map((m) => <option key={m.mint} value={m.mint}>{m.symbol} · {m.issuer} · you hold {w.holdings!.tokens[m.mint].ui.toPrecision(4)}</option>)}
                </select>
              </label>
              {mode === 'switch' && switchTo && fromMint && (
                <div className="rounded-xl bg-app-bg p-3 text-[14px]">
                  <div className="flex items-center justify-between"><span>To {switchTo.symbol}</span><IssuerChip issuer={switchTo.issuer} small /></div>
                  <div className="mt-1 text-app-muted">Sell $10k: {pct(fromMint.sell_10k)} now → {pct(switchTo.sell_10k)} after the switch</div>
                </div>
              )}
              <div className="flex gap-2">{[25, 50, 100].map((v) => <button key={v} onClick={() => setShare(v)} className={`rounded-full border px-3 py-1 text-[13px] ${share === v ? 'border-brand bg-brand-50 text-brand' : 'border-app-line text-app-muted'}`}>{v}%</button>)}</div>
            </>
          )}
        </div>
      )}
      </fieldset>

      {p && (
        <div className="mt-4 space-y-1.5 rounded-xl bg-app-bg p-3 text-[14px]">
          <div className="flex justify-between"><span className="text-app-muted">You pay</span><span className="tabular">{p.sent.toPrecision(5)} {p.input.symbol} {p.inUsd !== null && <span className="text-app-muted">({usd(p.inUsd, { cents: true })})</span>}</span></div>
          <div className="flex justify-between"><span className="text-app-muted">You get</span><span className="tabular">{p.received.toPrecision(5)} {p.output.symbol === 'USDC' ? 'USDC' : `${p.output.symbol} shares`} {p.outUsd !== null && <span className="text-app-muted">({usd(p.outUsd, { cents: true })})</span>}</span></div>
          <div className="flex justify-between"><span className="text-app-muted">Cost vs stock price</span><span className="tabular">{pct(p.cost)}</span></div>
          <div className="flex justify-between"><span className="text-app-muted">Route</span><span className="truncate pl-4">{p.route || '—'}</span></div>
        </div>
      )}
      {(p || built) && !signing && (
        <ul className="mt-3 space-y-1 text-[13px]">
          {cs.map((c) => <li key={c.label} className="flex items-start gap-2"><span className={c.ok ? 'text-up' : 'text-down'}>{c.ok ? '✓' : '✕'}</span><span><span className="text-app-text">{c.label}</span> <span className="text-app-muted">· {c.detail}</span></span></li>)}
        </ul>
      )}
      {err && <p className="mt-3 text-[13px] text-down">{err}</p>}
      {sig && (
        <div className="mt-3 rounded-xl bg-[#eaf6ef] p-3 text-[14px]">
          <div className="text-app-text">Sent. Your wallet returned the signature.</div>
          <a className="break-all text-brand hover:underline" href={`https://solscan.io/tx/${sig}`} target="_blank" rel="noreferrer">{sig.slice(0, 20)}…  view on Solscan ↗</a>
        </div>
      )}
      <div className="mt-4 flex gap-2">
        <button onClick={review} disabled={!!busy || signing} className="flex-1 rounded-lg border border-[#131e2e] py-2.5 text-[14px] text-app-text hover:bg-app-bg disabled:opacity-50">{!w.account ? 'Connect wallet' : busy && !ready ? busy : p ? 'Refresh quote' : 'Review'}</button>
        <button onClick={sign} disabled={!ready || !!busy} className="flex-1 rounded-lg bg-[#131e2e] py-2.5 text-[14px] text-white disabled:opacity-40">{busy && ready ? busy : 'Sign in wallet'}</button>
      </div>
      <p className="mt-3 text-[12px] leading-snug text-app-muted">Quotes expire after 30 seconds. Underlay never holds keys or funds. Tokenized stocks carry issuer terms and may be restricted where you live.</p>
    </div>
  )
}
