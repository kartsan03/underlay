import { PageHead } from '../components/AppShell'
import { csv } from '../components/StocksTable'
import { Card, Kpi, Loading } from '../components/ui'
import { useData } from '../lib/data'
import type { Meta, Token } from '../lib/data'
import { int, pct, utc } from '../lib/format'
import { SITE } from '../lib/names'
import { FooterLine } from './Overview'

const ENDPOINTS: [string, string][] = [
  ['/rwas/markets, /rwas/{id}?tokens=true', 'Which real-world assets exist and which Solana mints track each one.'],
  ['/derivatives?rwa_ids=', 'Perpetual-futures index prices for each stock. Their median across venues is the stock price every cost is measured against.'],
  ['/onchain/networks/solana/tokens/multi', 'Last trade, pool reserve and 24h volume for each token (GeckoTerminal data).'],
  ['/coins/{id}/tickers?depth=true', 'Pool depth: dollars that move each pool’s price by 2%.'],
  ['/key', 'Remaining API credits, read before and after each run so the budget is visible.'],
]
const RULES: [string, string][] = [
  ['Stock price', 'Median of the perp index prices CoinGecko reports for the stock. Venues older than the freshness limit, or far from the others, are dropped and listed.'],
  ['Cost to sell', 'An executable Jupiter quote to sell the token for USDC, compared with the stock price times the shares received. Token-2022 share multipliers are applied first.'],
  ['Largest sale within 1%', 'The biggest sale whose cost stays at or under 1%, found by bisecting Jupiter quotes between $1,000 and $1,000,000.'],
  ['Issuer powers', 'Read from the mint account on Solana: freeze authority, pausable, permanent delegate, mint authority, transfer hook and default account state. Unknown is never shown as none.'],
  ['Onchain stock price', 'Kamino and Pyth oracle accounts read on Solana. They hold Friday’s close over the weekend, which the weekend page shows.'],
  ['Weekends', 'The test was committed on 4 December before the first weekend; both weekends are reported as written, including results we did not expect.'],
]

export default function Method() {
  const { data: meta, error } = useData<Meta>('meta.json')
  const { data: tok } = useData<{ tokens: Token[] }>('tokens.json')
  if (!meta) return <Loading error={error} />
  return (
    <div>
      <PageHead title="Method & Audit" sub="Where every number on Underlay comes from, and how you can check it yourself. The engine is open source, uses only the Python standard library and needs one CoinGecko API key." />
      <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
        <Kpi label="Values Rechecked" help="A separately written checker, run by every collection, recomputes the latest run’s published values from its raw snapshot." value={meta.recheck ? int(meta.recheck.checks) : '—'} sub={<span className="text-[15px] text-app-muted">{meta.recheck ? `${meta.recheck.mismatches} mismatches` : 'run it from GitHub'}</span>} />
        <Kpi label="Quote Runs" value={meta.runs} sub={<span className="text-[15px] text-app-muted">About every 2 hours, 3 to 14 December</span>} />
        <Kpi label="Latest Run" value={<span className="text-[24px]">{utc(meta.as_of)}</span>} sub={<span className="text-[15px] text-app-muted">US market {meta.session.state}</span>} />
        <Kpi label="Median Stock Price Age" value={`${meta.median_ref_age_min} min`} sub={<span className="text-[15px] text-app-muted">across {meta.scope_n} tokens</span>} />
      </div>

      <Card className="mt-8" title="How CoinGecko API Is Used" pad={false}>
        <div className="overflow-x-auto"><table className="tbl mt-3 w-full min-w-[520px]"><thead><tr><th>Endpoint</th><th>What it gives Underlay</th></tr></thead>
          <tbody>{ENDPOINTS.map(([e, w]) => <tr key={e}><td className="font-mono text-[13px]">{e}</td><td className="!whitespace-normal">{w}</td></tr>)}</tbody></table></div>
        <p className="px-5 py-4 text-[13px] text-app-muted md:px-6">Every number on these pages comes from the latest run; each page shows when that run was. The CoinGecko API key stays with the pipeline and never reaches your browser.</p>
      </Card>

      <Card className="mt-6" title="Rules">
        <div className="grid gap-x-10 gap-y-5 md:grid-cols-2">
          {RULES.map(([t, d]) => <div key={t}><div className="text-[15px] text-app-text">{t}</div><p className="mt-1 text-[14px] leading-relaxed text-app-muted">{d}</p></div>)}
        </div>
      </Card>

      <Card className="mt-6" title="Check It Yourself">
        <div className="grid gap-6 md:grid-cols-2">
          <div className="min-w-0">
            <div className="text-[15px]">Download</div>
            <div className="mt-3 flex flex-wrap gap-2">
              {tok && <button onClick={() => csv(tok.tokens)} className="rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">↓ Tokens CSV</button>}
              {['meta', 'series', 'pairs', 'issuers', 'weekend'].map((f) => <a key={f} href={`/data/${f}.json`} download className="rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">↓ {f}.json</a>)}
            </div>
            <p className="mt-3 text-[13px] text-app-muted">Published results, not the raw snapshot. Costs are fractions: 0.0156 means 1.56%.</p>
          </div>
          <div className="min-w-0">
            <div className="text-[15px]">Collect and check a fresh snapshot</div>
            <pre className="mt-3 overflow-x-auto rounded-lg bg-[#0b1220] p-4 text-[13px] leading-relaxed text-[#dbe4f3]">{`git clone ${SITE.github}
cd underlay
python3 -m rwadesk.run --out out/   # needs COINGECKO_API_KEY
cat out/recheck.json                # the checker's result for this run`}</pre>
          </div>
        </div>
      </Card>

      <Card className="mt-6" title="Limits">
        <ul className="list-disc space-y-2 pl-5 text-[14px] leading-relaxed text-app-text/90">
          <li>The stock price is a perp index, not an exchange quote. Typical age is a few minutes.</li>
          <li>Costs between quoted sizes are not shown as measurements; the ladder only plots sizes that were actually quoted.</li>
          <li>Funding intervals differ between venues, so funding is shown as reported and never annualised.</li>
          <li>Medians over 12 days include nights and weekends, when US markets are closed and pools are thinner.</li>
          <li>Not investment advice. Tokenized stocks are issued by third parties under their own terms.</li>
        </ul>
      </Card>
      <FooterLine />
    </div>
  )
}
