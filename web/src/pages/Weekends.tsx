import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { PageHead } from '../components/AppShell'
import { Legend } from '../components/charts'
import { Card, Kpi, Loading, Segmented } from '../components/ui'
import { issuerColor, useData } from '../lib/data'
import type { Weekend } from '../lib/data'
import { pct, price, usd } from '../lib/format'
import { SITE } from '../lib/names'
import { FooterLine } from './Overview'

type Chart = NonNullable<Weekend['chart']>
const ASSET_LABEL: Record<string, string> = { 'spdr-s-p-500-etf-trust': 'S&P 500 ETF', nvidia: 'NVIDIA', tesla: 'Tesla' }
const DAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const tickFmt = (v: string) => { const d = new Date(v); return `${DAY[d.getUTCDay()]} ${String(d.getUTCHours()).padStart(2, '0')}:00` }
const disp = (s: string, iss: string) => (iss === 'xStocks' && /x$/i.test(s) ? s.slice(0, -1).toUpperCase() + 'x' : s.toUpperCase())
const VERDICT: Record<string, string> = { 'index closer': "CoinGecko's perp index was closer", 'token closer': 'The token price was closer', 'no difference': 'No clear difference' }

export default function Weekends() {
  const { data: w, error } = useData<Weekend>('weekend.json')
  const { data: chart } = useData<Chart>('weekend-chart.json')
  const { data: assetIdx } = useData<{ slug: string }[]>('assets.json')
  // same rule as rwadesk.export.slug: lower case, every run of other characters becomes one dash
  const slug = (id: string) => id.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  const hasPage = useMemo(() => new Set((assetIdx || []).map((x) => x.slug)), [assetIdx])
  const [asset, setAsset] = useState('spdr-s-p-500-etf-trust')
  const [wi, setWi] = useState<'0' | '1'>('1')
  const [all, setAll] = useState(false)

  const view = useMemo(() => {
    if (!chart) return null
    const wk = chart.weekends[Number(wi)]
    const toks = new Map<string, string>()
    wk.points.forEach((p) => Object.entries(p.assets[asset]?.tokens || {}).forEach(([s, t]) => toks.set(s, t.issuer)))
    const rows = wk.points.map((p) => {
      const a = p.assets[asset]
      const r: Record<string, any> = { at: p.at, index: a?.index ?? null, onchain: a?.onchain ?? null }
      toks.forEach((_, s) => { r[s] = a?.tokens[s]?.last ?? null })
      return r
    })
    return { wk, rows, toks: [...toks.entries()] }
  }, [chart, asset, wi])

  if (!w) return <Loading error={error} />
  const P = w.pooled
  const short = (iso: string) => new Date(iso + 'T12:00:00Z').toUTCString().slice(5, 11)
  return (
    <div>
      <PageHead title="Weekends" sub="Stock tokens on Solana trade all weekend while Wall Street is closed. Which price lands closer to Monday’s opening price: the token’s own, or CoinGecko’s perp index? We wrote the test down on Friday 4 December, before the data existed, and ran it on the next two weekends." />
      <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
        <Kpi label="Token Prices Tested" help="Tokens with a Friday-close and a Monday-open price on each weekend, counted once per weekend." value={P.M} sub={<span className="text-[15px] text-app-muted">over 2 weekends</span>} />
        <Kpi label="Over 1% Off Monday's Open" value={P.N_over_1pct} sub={<span className="text-[15px] text-app-muted">{pct(P.N_over_1pct / P.M, 0)} of prices</span>} />
        <Kpi label="Typical Token Miss" help="Median distance between the token’s Monday pre-open price and the stock’s Monday opening price." value={pct(P.e_tok.median)} sub={<span className="text-[15px] text-app-muted">≈ {usd(P.usd_off_on_10k_median)} on $10,000</span>} />
        <Kpi label="Typical Perp Index Miss" help="Same distance for CoinGecko’s perp index, sampled at the same minutes." value={pct(P.e_idx_tokens.median)} sub={<span className="text-[15px] text-app-muted">{VERDICT[P.verdict] || P.verdict}</span>} />
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-3 rounded-xl border border-brand-100 bg-brand-50/70 px-4 py-3 text-[15px]">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-100 text-brand">✓</span>
        <span className="font-medium text-app-text">The plan was committed on 4 December, before the first weekend</span>
        <span className="text-app-muted">· Results are reported as the plan defined them.</span>
        <a href={`${SITE.github}/blob/main/docs/weekend/prereg-2026-12-05.md`} className="ml-auto text-brand hover:underline">Read the plan →</a>
      </div>

      <Card className="mt-6" title="Weekend Prices" actions={<span className="text-[13px] text-app-muted">Hourly, Friday close to Monday afternoon (UTC)</span>}>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <Segmented label="Asset" value={asset} onChange={setAsset} options={Object.entries(ASSET_LABEL).map(([value, label]) => ({ value, label }))} />
          {chart && <Segmented label="Weekend" value={wi} onChange={setWi} options={chart.weekends.map((k, i) => ({ value: String(i) as '0' | '1', label: `${short(k.friday)} – ${short(k.monday)}` }))} />}
        </div>
        {view ? (
          <div className="mt-5 grid gap-6 lg:grid-cols-[1fr_220px]">
            <div className="h-[340px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={view.rows} margin={{ top: 8, right: 8, bottom: 0, left: 4 }}>
                  <CartesianGrid stroke="#cbd5e1" strokeDasharray="4 4" />
                  <XAxis dataKey="at" tickFormatter={tickFmt} tick={{ fill: '#64748b', fontSize: 13 }} axisLine={false} tickLine={false} minTickGap={50} />
                  <YAxis domain={['auto', 'auto']} tickFormatter={(v) => '$' + Math.round(v)} tick={{ fill: '#64748b', fontSize: 13 }} axisLine={false} tickLine={false} width={60} />
                  <Tooltip formatter={(v: any) => price(v)} labelFormatter={(v) => new Date(v as string).toUTCString().slice(0, 22) + ' UTC'} />
                  <ReferenceLine x={view.rows.find((r) => r.at >= `${view.wk.monday}T14:30`)?.at} stroke="#131e2e" strokeDasharray="3 3" label={{ value: 'Monday open', position: 'insideTopRight', fill: '#465873', fontSize: 12 }} />
                  <Line dataKey="index" name="Perp index (CoinGecko)" stroke="#131e2e" strokeWidth={2.2} dot={false} connectNulls isAnimationActive={false} />
                  {view.toks.map(([s, iss]) => <Line key={s} dataKey={s} name={disp(s, iss)} stroke={issuerColor(iss === 'Backpack Securities' ? 'Backpack' : iss === 'Ondo Finance' ? 'Ondo' : iss)} strokeWidth={1.6} dot={false} connectNulls isAnimationActive={false} />)}
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div>
              <Legend items={[{ label: 'Perp index (CoinGecko)', color: '#131e2e' },
                ...view.toks.map(([s, iss]) => ({ label: disp(s, iss), color: issuerColor(iss === 'Backpack Securities' ? 'Backpack' : iss === 'Ondo Finance' ? 'Ondo' : iss) }))]} />
              <p className="mt-4 text-[13px] leading-snug text-app-muted">The perp index keeps trading through the weekend. Token prices are each token’s last trade on GeckoTerminal, so a flat stretch means nobody traded it.</p>
            </div>
          </div>
        ) : <div className="py-16 text-center text-app-muted">Loading chart…</div>}
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {w.weekends.map((k, i) => {
          const H = k.headline
          return (
            <Card key={k.friday} title={`Weekend ${i + 1}: ${short(k.friday)} – ${short(k.monday)}`} pad={false}>
              <div className="grid grid-cols-3 gap-4 px-5 pb-4 pt-3 md:px-6">
                <div><div className="text-[13px] text-app-muted">Over 1% off</div><div className="text-[24px] font-light">{H.N_over_1pct} <span className="text-[15px] text-app-muted">of {H.M}</span></div></div>
                <div><div className="text-[13px] text-app-muted">Token miss</div><div className="text-[24px] font-light">{pct(H.e_tok.median)}</div></div>
                <div><div className="text-[13px] text-app-muted">Index miss</div><div className="text-[24px] font-light">{pct(H.e_idx_tokens.median)}</div></div>
              </div>
              <div className="px-5 pb-3 text-[14px] text-app-muted md:px-6">Result as pre-registered: <span className="text-app-text">{VERDICT[H.verdict] || H.verdict}</span>. Weekend move of the stocks (median): {pct(H.weekend_move_abs?.median)}.</div>
              <div className="overflow-x-auto"><table className="tbl w-full min-w-[520px]">
                <thead><tr><th>#</th><th>Token</th><th>Issuer</th><th className="num">Token miss</th><th className="num">Index miss</th></tr></thead>
                <tbody>{k.rows.slice(0, all ? 999 : 8).map((r, j) => (
                  <tr key={r.mint}><td>{j + 1}</td><td>{hasPage.has(slug(r.rwa_id)) ? <Link className="text-brand hover:underline" to={`/app/asset/${slug(r.rwa_id)}`}>{r.asset}</Link> : r.asset}</td><td className="text-app-muted">{r.issuer.replace(' Securities', '').replace(' Finance', '')}</td>
                    <td className={`num tabular ${r.e_tok > 0.01 ? 'text-down' : ''}`}>{pct(r.e_tok)}</td><td className="num tabular">{pct(r.e_idx)}</td></tr>
                ))}</tbody>
              </table></div>
              <div className="px-5 py-3 text-[14px] md:px-6"><button onClick={() => setAll(!all)} className="text-brand hover:underline">{all ? 'Show top 8' : `Show all ${k.rows.length}`}</button></div>
            </Card>
          )
        })}
      </div>
      <p className="mt-6 max-w-[860px] text-[13px] leading-relaxed text-app-muted">How it is measured, as written in the plan: the call is the median price from 14:00 to 14:25 UTC on Monday (token: executable $1k Jupiter quotes; index: CoinGecko’s perp index). The answer, Monday’s opening price, is the median of the perp index from 14:50 to 15:20 UTC. Because the answer uses the same index, a constant gap between index and exchange favours the index; the plan’s offset-adjusted check is in the downloadable results. Pooled across both weekends: {P.N_over_1pct} of {P.M} token prices over 1% off, token {pct(P.e_tok.median)} vs index {pct(P.e_idx_tokens.median)}, token closer in {P.K_token_closer} of {P.M}.</p>
      <FooterLine />
    </div>
  )
}
