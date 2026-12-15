import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import { Legend, TimeChart } from '../components/charts'
import { Card, IssuerChip, Kpi, Loading, POWER_EXPLAIN } from '../components/ui'
import { issuerColor, useData } from '../lib/data'
import type { Meta, Series, Token } from '../lib/data'
import { pct } from '../lib/format'
import { FooterLine } from './Overview'

type IssuerStudy = { meta: { runs: number }; issuers: { issuer: string; tokens: number; observations: number; sell_10k_pct: { median: number; p25: number; p75: number; n: number }; share_over_1pct: number }[] }
const SHORT: Record<string, string> = { 'Backpack Securities': 'Backpack', 'Ondo Finance': 'Ondo', 'Paxos Global': 'Paxos' }
const sh = (i: string) => SHORT[i] || i
const POWERS = ['freeze', 'pause', 'move', 'mint', 'hook'] as const

export default function Issuers() {
  const { data: meta, error } = useData<Meta>('meta.json')
  const { data: st } = useData<IssuerStudy>('issuers.json')
  const { data: series } = useData<Series>('series.json')
  const { data: tok } = useData<{ tokens: Token[] }>('tokens.json')
  const rows = useMemo(() => (series?.series || []).map((r) => ({ at: r.at, session: r.session, xStocks: r.by_issuer.xStocks ?? null, Backpack: r.by_issuer['Backpack Securities'] ?? null })), [series])
  const matrix = useMemo(() => {
    const m: Record<string, { n: number } & Record<string, number>> = {}
    for (const t of tok?.tokens || []) {
      const r = (m[t.issuer] ||= { n: 0, freeze: 0, pause: 0, move: 0, mint: 0, hook: 0 } as any)
      r.n++
      POWERS.forEach((k) => { if (t.powers[k]) r[k]++ })
    }
    return Object.entries(m).sort((a, b) => b[1].n - a[1].n)
  }, [tok])
  if (!meta || !st || !series) return <Loading error={error} />
  const bp = st.issuers.find((i) => i.issuer.startsWith('Backpack')), xs = st.issuers.find((i) => i.issuer === 'xStocks')
  return (
    <div>
      <PageHead title="Issuers" sub="Who issues the stock tokens on Solana, what it costs to leave each one, and what each issuer can do to your balance. Exit costs are medians over every quote run (about every 2 hours) from 3 to 14 December." />
      <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
        <Kpi label="Issuers" value={meta.issuers.length} sub={<span className="text-[15px] text-app-muted">with a token in scope</span>} />
        <Kpi label="Backpack Median Sell $10k" help="Median over all Backpack token-hours from 3 to 14 December." value={pct(bp?.sell_10k_pct.median)} sub={<span className="text-[15px] text-app-muted">{bp?.tokens} tokens · {pct(bp?.share_over_1pct, 0)} over 1%</span>} />
        <Kpi label="xStocks Median Sell $10k" value={pct(xs?.sell_10k_pct.median)} sub={<span className="text-[15px] text-app-muted">{xs?.tokens} tokens · {pct(xs?.share_over_1pct, 0)} over 1%</span>} />
        <Kpi label="Tokens the Issuer Can Move" help={POWER_EXPLAIN.move[1]} value={`${tok?.tokens.filter((t) => t.powers.move).length ?? '—'} of ${tok?.tokens.length ?? '—'}`} sub={<span className="text-[15px] text-app-muted">permanent delegate set</span>} />
      </div>
      <p className="mt-6 max-w-[860px] rounded-xl border border-brand-100 bg-brand-50/70 px-4 py-3 text-[15px] text-app-text">Backpack lists many smaller stocks with thin pools, which raises its median. For the same stock, the gap shows up at size: see the <Link to="/app/asset/spdr-s-p-500-etf-trust" className="text-brand hover:underline">S&P 500 ETF</Link> exit ladder.</p>

      <Card className="mt-6" title="Median Sell $10k by Issuer" actions={<span className="text-[13px] text-app-muted">{series.meta.runs} runs, about 2 h apart</span>}>
        <div className="grid gap-6 lg:grid-cols-[1fr_200px]">
          <TimeChart rows={rows} series={[{ key: 'xStocks', label: 'xStocks', color: issuerColor('xStocks') }, { key: 'Backpack', label: 'Backpack', color: issuerColor('Backpack') }]} fmt={(v) => pct(v, 1)} height={300} />
          <Legend items={[{ label: 'xStocks', color: issuerColor('xStocks') }, { label: 'Backpack', color: issuerColor('Backpack') }]} />
        </div>
      </Card>

      <Card className="mt-6" title="Issuer League Table" pad={false}>
        <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[760px]">
          <thead><tr><th>#</th><th>Issuer</th><th className="num">Tokens</th><th className="num">12-day median sell $10k</th><th className="num">Middle half</th><th className="num">Quotes over 1%</th><th className="num">Latest median</th></tr></thead>
          <tbody>{st.issuers.map((i, k) => {
            const now = meta.issuers.find((x) => x.issuer === sh(i.issuer))
            return (
              <tr key={i.issuer}><td>{k + 1}</td><td><IssuerChip issuer={sh(i.issuer)} /></td><td className="num">{i.tokens}</td><td className="num tabular">{pct(i.sell_10k_pct.median)}</td>
                <td className="num tabular text-app-muted">{pct(i.sell_10k_pct.p25)} – {pct(i.sell_10k_pct.p75)}</td><td className="num tabular">{pct(i.share_over_1pct, 0)}</td><td className="num tabular">{now ? pct(now.median_sell_10k) : '—'}</td></tr>
            )
          })}</tbody>
        </table></div>
      </Card>

      <Card className="mt-6" title="What Each Issuer Can Do" pad={false}>
        <p className="px-5 pt-2 text-[14px] text-app-muted md:px-6">Read from each token’s mint account on Solana (Token-2022 extensions and authorities). Counts are tokens with the power set.</p>
        <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[760px]">
          <thead><tr><th>Issuer</th><th className="num">Tokens</th>{POWERS.map((k) => <th key={k} className="num" title={POWER_EXPLAIN[k][1]}>{POWER_EXPLAIN[k][0]}</th>)}</tr></thead>
          <tbody>{matrix.map(([iss, r]) => (
            <tr key={iss}><td><IssuerChip issuer={iss} /></td><td className="num">{r.n}</td>{POWERS.map((k) => <td key={k} className={`num tabular ${k === 'move' && r[k] ? 'text-down' : ''}`}>{r[k]}</td>)}</tr>
          ))}</tbody>
        </table></div>
        <ul className="grid gap-x-8 gap-y-1 px-5 py-4 text-[13px] text-app-muted md:grid-cols-2 md:px-6">{POWERS.map((k) => <li key={k}><span className="text-app-text">{POWER_EXPLAIN[k][0]}:</span> {POWER_EXPLAIN[k][1]}</li>)}</ul>
      </Card>
      <FooterLine />
    </div>
  )
}
