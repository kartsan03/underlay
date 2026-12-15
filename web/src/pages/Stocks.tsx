import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import { PageHead } from '../components/AppShell'
import StocksTable, { csv } from '../components/StocksTable'
import { Loading } from '../components/ui'
import { useData } from '../lib/data'
import type { Meta, Token } from '../lib/data'
import { FooterLine } from './Overview'

export default function Stocks() {
  const { data: meta } = useData<Meta>('meta.json')
  const { data: tok, error } = useData<{ times: string[]; tokens: Token[] }>('tokens.json')
  const [params] = useSearchParams()
  const type = params.get('type') || ''
  const idx7 = useMemo(() => {
    if (!tok || !meta) return 0
    const t = new Date(meta.as_of).getTime() - 7 * 86400e3
    let i = 0
    tok.times.forEach((at, k) => { if (new Date(at).getTime() <= t) i = k * 3 })
    return i
  }, [tok, meta])
  if (!tok) return <Loading error={error} />
  const title = type === 'etf' ? 'Tokenized ETFs' : type === 'stock' ? 'Tokenized Single Stocks' : 'Stock Screener'
  return (
    <div>
      <PageHead title={title} sub="Every stock, ETF and gold token on Solana that has a market. Sort by what it costs to get out, filter by issuer, open any row for the mint and what its issuer can do."
        right={<button onClick={() => csv(tok.tokens)} className="rounded-md border border-[#131e2e]/70 px-3 py-1.5 text-[13px] hover:bg-app-bg">↓ Download Data</button>} />
      <div className="mt-8"><StocksTable key={type} tokens={tok.tokens} idx7={idx7} initialType={type} /></div>
      <FooterLine />
    </div>
  )
}
