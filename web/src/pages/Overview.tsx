import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import { Legend, TimeChart } from '../components/charts'
import StocksTable, { csv } from '../components/StocksTable'
import { Card, Delta, Kpi, Loading, Segmented } from '../components/ui'
import { issuerColor, useData } from '../lib/data'
import type { Meta, Series, Token } from '../lib/data'
import { pct, usd } from '../lib/format'
import { SITE } from '../lib/names'

type Metric = 'sell' | 'over' | 'cap' | 'scope'
const METRICS: { value: Metric; label: string }[] = [
  { value: 'sell', label: 'Median Sell $10k' }, { value: 'over', label: 'Tokens Over 1%' },
  { value: 'cap', label: 'Largest Sale in 1%' }, { value: 'scope', label: 'Tokens Measured' },
]
const ISSUER_FULL: Record<string, string> = { 'Backpack Securities': 'Backpack', 'Ondo Finance': 'Ondo', 'Paxos Global': 'Paxos' }

export function useSevenDays(series: Series | null, asOf?: string) {
  return useMemo(() => {
    if (!series) return null
    const t = new Date(asOf || series.meta.last).getTime() - 7 * 86400e3
    let best = series.series[0]
    for (const r of series.series) if (new Date(r.at).getTime() <= t) best = r
    return best
  }, [series, asOf])
}

export function FooterLine() {
  return (
    <div className="mt-16 flex flex-wrap items-center justify-between gap-4 border-t border-app-line pt-6 text-[14px] text-app-muted">
      <span>© 2026 Underlay · Data from the CoinGecko API · Not investment advice</span>
      <span className="flex gap-6"><a href={SITE.github} className="hover:text-app-text">Documentation</a><Link to="/app/method" className="hover:text-app-text">Method</Link><Link to="/app/weekends" className="hover:text-app-text">Weekends</Link><a href={SITE.x} className="hover:text-app-text">X</a></span>
    </div>
  )
}

export default function Overview() {
  const { data: meta, error } = useData<Meta>('meta.json')
  const { data: series } = useData<Series>('series.json')
  const { data: tok } = useData<{ times: string[]; tokens: Token[] }>('tokens.json')
  const [metric, setMetric] = useState<Metric>('sell')
  const [scope, setScope] = useState<'all' | 'xStocks' | 'Backpack'>('all')
  const [group, setGroup] = useState<'none' | 'issuer'>('none')
  const [league, setLeague] = useState<'issuers' | 'stocks'>('issuers')
  const wk = useSevenDays(series, meta?.as_of)

  const rows = useMemo(() => (series?.series || []).map((r) => {
    const by: Record<string, number | null> = {}
    for (const [k, v] of Object.entries(r.by_issuer)) by[ISSUER_FULL[k] || k] = v
    const v = metric === 'sell' ? (scope === 'all' ? r.median_sell_10k_pct : by[scope] ?? null)
      : metric === 'over' ? r.sell_10k_over_1pct_n + (r.no_route_10k_n ?? 0) : metric === 'cap' ? r.median_cap_usd : r.scope_n
    return { at: r.at, session: r.session, v, xStocks: by.xStocks ?? null, Backpack: by.Backpack ?? null }
  }), [series, metric, scope])

  const idx7 = useMemo(() => {
    if (!tok || !meta) return 0
    const t = new Date(meta.as_of).getTime() - 7 * 86400e3
    // spark index points into the 12-day panel run list; tokens.json carries every 3rd run time
    let i = 0
    tok.times.forEach((at, k) => { if (new Date(at).getTime() <= t) i = k * 3 })
    return i
  }, [tok, meta])

  if (!meta || !series || !tok) return <Loading error={error} />
  const fmt = metric === 'sell' ? (v: number) => pct(v, 1) : metric === 'cap' ? (v: number) => usd(v, { compact: true }) : (v: number) => String(Math.round(v))
  const grouped = metric === 'sell' && group === 'issuer'
  const ser = grouped ? [{ key: 'xStocks', label: 'xStocks', color: issuerColor('xStocks') }, { key: 'Backpack', label: 'Backpack', color: issuerColor('Backpack') }]
    : [{ key: 'v', label: METRICS.find((m) => m.value === metric)!.label, color: '#3b82f6' }]
  const total = meta.issuers.reduce((s, i) => s + i.n, 0)
  const stocks = Object.values(tok.tokens.reduce((acc, t) => {
    const a = (acc[t.rwa_id] ||= { slug: t.slug, name: t.asset, n: 0, best: null as number | null, worst: null as number | null })
    a.n++
    if (t.sell_10k !== null) { a.best = a.best === null ? t.sell_10k : Math.min(a.best, t.sell_10k); a.worst = a.worst === null ? t.sell_10k : Math.max(a.worst, t.sell_10k) }
    return acc
  }, {} as Record<string, { slug: string; name: string; n: number; best: number | null; worst: number | null }>)).filter((a) => a.n > 1).sort((a, b) => ((b.worst ?? 0) - (b.best ?? 0)) - ((a.worst ?? 0) - (a.best ?? 0)))

  return (
    <div>
      <PageHead title="Tokenized Stocks on Solana"
        sub="What it costs to get out of every tokenized stock, ETF and gold token on Solana, measured with real Jupiter quotes against the stock’s own market price." />

      <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
        <Kpi label="Tokens Measured" help="Stock, ETF and gold tokens on Solana with a tradeable market and a reference price." value={meta.scope_n}
          sub={<Delta value={wk ? meta.scope_n - wk.scope_n : null} goodWhenDown={false} fmt={(v) => String(v)} />} />
        <Kpi label="Median Cost to Sell $10k" help="Half of all tokens cost more than this to sell $10,000, measured against the stock’s reference price." value={pct(meta.median_sell_10k)}
          sub={<Delta value={wk ? meta.median_sell_10k - wk.median_sell_10k_pct : null} fmt={(v) => pct(v)} />} />
        <Kpi label="Over 1% to Sell $10k or No Route" help="Tokens where selling $10,000 loses more than 1% against the stock’s price, or has no route." value={meta.sell_10k_over_1pct_n}
          sub={<Delta value={wk ? meta.sell_10k_over_1pct_n - (wk.sell_10k_over_1pct_n + (wk.no_route_10k_n ?? 0)) : null} fmt={(v) => String(v)} />} />
        <Kpi label="Median Largest Sale in 1%" help="The largest sale that costs at most 1%, found by bisecting Jupiter quotes. Half of tokens take less." value={usd(meta.median_cap, { compact: true })}
          sub={<Delta value={wk ? meta.median_cap - wk.median_cap_usd : null} goodWhenDown={false} fmt={(v) => usd(v, { compact: true })} />} />
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-3 rounded-xl border border-brand-100 bg-brand-50/70 px-4 py-3 text-[15px]">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-100 text-brand">✓</span>
        <span className="font-medium text-app-text">Every number on this page is recomputed from raw data</span>
        <span className="text-app-muted">· Download it, or rerun the checker from GitHub.</span>
        <Link to="/app/method" className="ml-auto text-brand hover:underline">How we check →</Link>
      </div>

      <Card className="mt-6" title="Exit Cost Metrics" actions={<>
        <a href={SITE.github} className="inline-flex items-center gap-2 rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">⌘ Code Samples</a>
        <button onClick={() => csv(tok.tokens)} className="inline-flex items-center gap-2 rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">↓ Download CSV</button>
      </>}>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <Segmented label="Metric" value={metric} options={METRICS} onChange={setMetric} />
          {metric === 'sell' && <Segmented label="Issuer" value={scope} onChange={setScope} options={[{ value: 'xStocks', label: 'xStocks' }, { value: 'Backpack', label: 'Backpack' }, { value: 'all', label: 'All' }]} />}
        </div>
        {metric === 'sell' && (
          <div className="mt-4 flex items-center gap-3 text-[15px]">
            <span className="font-medium">Group By</span>
            <select value={group} onChange={(e) => setGroup(e.target.value as any)} className="rounded-lg border border-app-line bg-white px-3 py-2 text-[14px]"><option value="none">None</option><option value="issuer">Issuer</option></select>
          </div>
        )}
        <div className="mt-5 grid gap-6 lg:grid-cols-[1fr_200px]">
          <TimeChart rows={rows} series={ser} fmt={fmt} height={340} />
          <div className="lg:pt-2">
            <Legend items={grouped ? ser.map((s) => ({ label: s.label, color: s.color })) : [{ label: ser[0].label, color: '#3b82f6' }]} />
            <div className="mt-4 flex items-center gap-2 text-[13px] text-app-muted"><span className="inline-block h-3 w-5 rounded-sm bg-[#e8f0fd]" />US market open</div>
            <p className="mt-4 text-[13px] leading-snug text-app-muted">{series.meta.runs} runs about 2 hours apart, 3–14 Dec. Weekends and nights included.</p>
          </div>
        </div>
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_1fr]">
        <Card title="Exit Cost League Table" pad={false}>
          <div className="mt-3 grid grid-cols-2 border-b border-app-line text-center text-[15px]">
            {(['issuers', 'stocks'] as const).map((k) => (
              <button key={k} onClick={() => setLeague(k)} className={`py-2.5 ${league === k ? 'border-b-2 border-brand text-brand' : 'text-app-muted'}`}>{k === 'issuers' ? 'Issuers' : 'Underlying Stock'}</button>
            ))}
          </div>
          <div className="overflow-x-auto"><table className="tbl w-full min-w-[520px]">
            {league === 'issuers' ? (<>
              <thead><tr><th>#</th><th>Issuer</th><th className="num">Count</th><th className="num">Median Sell $10k</th><th className="num">Over 1%</th><th className="num">Share</th></tr></thead>
              <tbody>{meta.issuers.map((i, k) => (
                <tr key={i.issuer}><td>{k + 1}</td><td><Link className="text-brand hover:underline" to="/app/issuers">{i.issuer}</Link></td><td className="num">{i.n}</td>
                  <td className="num tabular">{pct(i.median_sell_10k)}</td><td className="num">{i.over_1pct}</td><td className="num">{pct(i.n / total, 1)}</td></tr>
              ))}</tbody>
            </>) : (<>
              <thead><tr><th>#</th><th>Stock</th><th className="num">Tokens</th><th className="num">Cheapest</th><th className="num">Priciest</th></tr></thead>
              <tbody>{stocks.slice(0, 10).map((a, k) => (
                <tr key={a.slug}><td>{k + 1}</td><td><Link className="text-brand hover:underline" to={`/app/asset/${a.slug}`}>{a.name}</Link></td><td className="num">{a.n}</td>
                  <td className="num tabular">{pct(a.best)}</td><td className="num tabular">{pct(a.worst)}</td></tr>
              ))}</tbody>
            </>)}
          </table></div>
        </Card>
        <Card title="Median Sell $10k by Issuer">
          <div className="space-y-4">
            {meta.issuers.map((i) => {
              const max = Math.max(...meta.issuers.map((x) => Math.min(x.median_sell_10k, 0.1)))
              return (
                <div key={i.issuer}>
                  <div className="flex justify-between text-[14px]"><span>{i.issuer} <span className="text-app-muted">· {i.n} tokens</span></span><span className="tabular">{pct(i.median_sell_10k)}</span></div>
                  <div className="mt-1.5 h-2.5 rounded-full bg-app-head"><div className="h-2.5 rounded-full" style={{ width: `${Math.max(2, (Math.min(i.median_sell_10k, 0.1) / max) * 100)}%`, background: issuerColor(i.issuer) }} /></div>
                </div>
              )
            })}
          </div>
          <p className="mt-6 text-[13px] text-app-muted">Latest run. Bars cap at 10%. Issuers with one or two tokens are thin samples.</p>
        </Card>
      </div>

      <div className="mt-12 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3"><h2 className="text-[28px] font-light tracking-[-0.02em]">Tokenized Stocks</h2><span className="rounded-md bg-brand-50 px-2 py-0.5 text-[13px] text-brand">{tok.tokens.length} Total</span></div>
        <div className="flex gap-2">
          <a href={SITE.github} className="rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">⌘ Code Samples</a>
          <button onClick={() => csv(tok.tokens)} className="rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">↓ Download Data</button>
        </div>
      </div>
      <div className="mt-4"><StocksTable tokens={tok.tokens} idx7={idx7} /></div>
      <FooterLine />
    </div>
  )
}
