import { ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import { Wordmark } from './ui'
import { SITE } from '../lib/names'

const NAV: { label: string; items: { to: string; title: string; text: string }[] }[] = [
  { label: 'Product', items: [
    { to: '/app', title: 'Market overview', text: 'Exit cost for every tokenized stock on Solana' },
    { to: '/app/stocks', title: 'Stock screener', text: 'Sort 84 tokens by cost, size and issuer' },
    { to: '/app/portfolio', title: 'Your wallet', text: 'What your tokens cost to sell, and a cheaper twin' },
  ] },
  { label: 'Research', items: [
    { to: '/app/weekends', title: 'Weekends', text: 'Two weekends, tested against a plan written in advance' },
    { to: '/app/issuers', title: 'Issuers', text: 'Who lists what, and what it costs to leave' },
  ] },
  { label: 'Proof', items: [
    { to: '/app/swaps', title: 'Real swaps', text: 'Mainnet swaps made through this site, with receipts' },
    { to: '/app/method', title: 'Method', text: 'Where every number comes from, and how it is checked' },
  ] },
]

function Chevron() {
  return <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" strokeWidth="1.2" /></svg>
}

export function GitHubIcon({ size = 18 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0a8 8 0 0 0-2.53 15.59c.4.07.55-.17.55-.38v-1.33c-2.23.48-2.7-1.07-2.7-1.07-.36-.92-.89-1.17-.89-1.17-.73-.5.06-.49.06-.49.8.06 1.23.83 1.23.83.72 1.22 1.87.87 2.33.67.07-.52.28-.87.5-1.07-1.78-.2-3.65-.89-3.65-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.28.82 2.15 0 3.07-1.87 3.75-3.66 3.95.29.25.54.73.54 1.48v2.2c0 .21.15.46.55.38A8 8 0 0 0 8 0Z" /></svg>
}
export function XIcon({ size = 16 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M12.2 1.5h2.2L9.6 7l5.6 7.5h-4.4L7.4 10l-3.9 4.5H1.3l5.1-5.9L1 1.5h4.5l3.1 4.1 3.6-4.1Zm-.8 11.7h1.2L4.7 2.7H3.4l8 10.5Z" /></svg>
}
export const Arrow = () => <span aria-hidden="true">→</span>

export function AnnouncementBar() {
  return (
    <Link to="/app/weekends" className="block bg-[#eef1f6] py-2.5 text-center text-[14px] text-ink hover:underline">
      Weekend test results are in: two weekends, checked against a plan written on 4 December
    </Link>
  )
}

export function MarketingHeader() {
  const [open, setOpen] = useState<string | null>(null)
  const [sheet, setSheet] = useState(false)
  return (
    <header className="relative z-40">
      <div className="mx-auto flex h-[92px] max-w-[1440px] items-center justify-between px-5 md:px-9">
        <Link to="/" aria-label="Underlay home"><Wordmark /></Link>
        <nav className="hidden items-center gap-12 lg:flex" onMouseLeave={() => setOpen(null)}>
          {NAV.map((g) => (
            <div key={g.label} className="relative" onMouseEnter={() => setOpen(g.label)}>
              <button className="flex items-center gap-1.5 py-3 text-[15px] text-ink/80 hover:text-ink" aria-expanded={open === g.label}
                onClick={() => setOpen(open === g.label ? null : g.label)}>
                {g.label} <Chevron />
              </button>
              {open === g.label && (
                <div className="absolute left-1/2 top-full w-[340px] -translate-x-1/2 rounded-2xl border border-black/5 bg-white p-2 shadow-pop">
                  {g.items.map((it) => (
                    <Link key={it.to} to={it.to} className="block rounded-xl px-4 py-3 hover:bg-paper">
                      <div className="text-[15px] text-ink">{it.title}</div>
                      <div className="text-[13px] text-ink/60">{it.text}</div>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ))}
          <a href={SITE.github} className="py-3 text-[15px] text-ink/80 hover:text-ink">GitHub</a>
        </nav>
        <div className="hidden items-center gap-2 lg:flex">
          <Link to="/app" className="rounded-full bg-black px-5 py-2.5 text-[14px] text-white hover:bg-ink">Open the app</Link>
          <Link to="/app/swaps" className="rounded-full border border-ink/25 px-5 py-2.5 text-[14px] text-ink hover:border-ink/60">Real swaps</Link>
          <a href={SITE.github} aria-label="GitHub" className="ml-4 p-2 text-ink hover:opacity-70"><GitHubIcon /></a>
          <a href={SITE.x} aria-label="X" className="p-2 text-ink hover:opacity-70"><XIcon /></a>
        </div>
        <button className="rounded-full border border-ink/20 px-4 py-2 text-[14px] lg:hidden" onClick={() => setSheet(true)}>Menu</button>
      </div>
      {sheet && (
        <div className="fixed inset-0 z-50 bg-white px-6 py-6 lg:hidden">
          <div className="flex items-center justify-between"><Wordmark /><button className="text-[15px]" onClick={() => setSheet(false)}>Close</button></div>
          <div className="mt-8 space-y-8">
            {NAV.map((g) => (
              <div key={g.label}>
                <div className="text-[13px] text-ink/50">{g.label}</div>
                {g.items.map((it) => <Link key={it.to} to={it.to} className="mt-3 block text-[22px] font-light text-ink" onClick={() => setSheet(false)}>{it.title}</Link>)}
              </div>
            ))}
            <Link to="/app" className="block rounded-full bg-black px-5 py-3 text-center text-white">Open the app</Link>
          </div>
        </div>
      )}
    </header>
  )
}

export function Eyebrow({ children, dark = false }: { children: ReactNode; dark?: boolean }) {
  return <div className={`text-[13px] ${dark ? 'text-navy-3' : 'text-[#2b5cff]'}`}>{children}</div>
}

export function MarketingFooter() {
  return (
    <footer className="bg-[#03060d] text-white/70">
      <div className="mx-auto max-w-[1280px] px-5 py-16 md:px-10">
        <div className="grid gap-12 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <Wordmark dark />
            <p className="mt-5 max-w-sm text-[14px] leading-relaxed text-white/60">See what's under your stock token. Exit cost, issuer powers and weekend gaps for every tokenized stock on Solana.</p>
            <div className="mt-8 flex flex-wrap items-center gap-6">
              <a href="https://www.coingecko.com/en/api" aria-label="Data from CoinGecko API"><img src="/brand/coingecko-lockup-dark-bg.svg" alt="Data from CoinGecko" className="h-8" /></a>
              <a href="https://www.geckoterminal.com" aria-label="GeckoTerminal"><img src="/brand/geckoterminal-lockup-dark-bg.svg" alt="GeckoTerminal" className="h-7" /></a>
            </div>
          </div>
          {[
            ['Product', [['Market overview', '/app'], ['Stock screener', '/app/stocks'], ['Issuers', '/app/issuers'], ['Your wallet', '/app/portfolio']]],
            ['Research', [['Weekends', '/app/weekends'], ['Method', '/app/method'], ['Real swaps', '/app/swaps']]],
            ['Elsewhere', [['GitHub', SITE.github], ['X', SITE.x], ['CoinGecko API', 'https://www.coingecko.com/en/api']]],
          ].map(([h, links]) => (
            <div key={h as string}>
              <div className="text-[13px] text-white/40">{h as string}</div>
              <ul className="mt-4 space-y-3 text-[15px]">
                {(links as string[][]).map(([t, to]) => (
                  <li key={t}>{to.startsWith('http') ? <a className="hover:text-white" href={to}>{t}</a> : <Link className="hover:text-white" to={to}>{t}</Link>}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-16 border-t border-white/10 pt-8 text-[12px] leading-relaxed text-white/45">
          <p>Disclosures</p>
          <p className="mt-2">Not investment advice. Tokenized stocks are issued by third parties under their own terms, which may restrict who can hold them. Costs are measured against a reference price built from perpetual-futures indexes and can differ from any exchange quote.</p>
          <p className="mt-2">Market data from the CoinGecko API and GeckoTerminal. Swap quotes from Jupiter. Token rules read from Solana mint accounts. Typeface Geist (SIL Open Font License).</p>
          <p className="mt-6">© 2026 Underlay</p>
        </div>
      </div>
    </footer>
  )
}
