import { ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Wordmark, Monogram } from './ui'
import { GitHubIcon } from './Marketing'
import { useData } from '../lib/data'
import type { Meta } from '../lib/data'
import { utc } from '../lib/format'
import { SITE, shortName } from '../lib/names'
import { useWallet } from '../lib/wallet'

type AssetIdx = { slug: string; name: string; symbol: string; type: string; mints: string[]; issuers: string[] }

const I = {
  home: 'M3 10.5 12 4l9 6.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
  swap: 'M7 7h12l-3-3M17 17H5l3 3',
  stock: 'M4 19V9M10 19V5M16 19v-7M22 19H2',
  etf: 'M4 6h16v12H4zM4 10h16M10 10v8',
  gold: 'M4 18h16l-3-7H7zM8 11l2-5h4l2 5',
  issuer: 'M4 21V8l8-5 8 5v13M9 21v-6h6v6',
  weekend: 'M7 3v3M17 3v3M4 8h16M5 6h14a1 1 0 0 1 1 1v13H4V7a1 1 0 0 1 1-1z',
  method: 'M9 12l2 2 4-4M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z',
  wallet: 'M3 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 7l12-4 2 4M16 13.5h2',
}
const Ico = ({ d }: { d: string }) => (
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
)

const GROUPS: { label: string; items: { to: string; label: string; icon: string; end?: boolean }[] }[] = [
  { label: 'Latest', items: [
    { to: '/app', label: 'Market Overview', icon: I.home, end: true },
    { to: '/app/stocks', label: 'Stock Screener', icon: I.search },
    { to: '/app/swaps', label: 'Real Swaps', icon: I.swap },
  ] },
  { label: 'Asset Classes', items: [
    { to: '/app/stocks?type=stock', label: 'Stocks', icon: I.stock },
    { to: '/app/stocks?type=etf', label: 'ETFs', icon: I.etf },
    { to: '/app/asset/gold', label: 'Gold', icon: I.gold },
  ] },
  { label: 'Research', items: [
    { to: '/app/issuers', label: 'Issuers', icon: I.issuer },
    { to: '/app/weekends', label: 'Weekends', icon: I.weekend },
    { to: '/app/method', label: 'Method & Audit', icon: I.method },
  ] },
  { label: 'Your Desk', items: [{ to: '/app/portfolio', label: 'Portfolio', icon: I.wallet }] },
]

function Search() {
  const { data } = useData<AssetIdx[]>('assets.json')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const nav = useNavigate()
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); ref.current?.focus() } }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [])
  const hits = useMemo(() => {
    if (!data || !q.trim()) return []
    const s = q.trim().toLowerCase()
    return data.filter((a) => a.name.toLowerCase().includes(s) || a.symbol.toLowerCase().includes(s) ||
      a.mints.some((m) => m.toLowerCase().includes(s)) || a.issuers.some((i) => i.toLowerCase().includes(s))).slice(0, 8)
  }, [data, q])
  return (
    <div className="relative w-full max-w-[380px]">
      <div className="flex items-center gap-2 rounded-lg border border-app-line bg-white px-3 py-2.5">
        <svg width="16" height="16" viewBox="0 0 24 24" className="text-app-muted" aria-hidden="true"><path d={I.search} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
        <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => { if (e.key === 'Enter' && hits[0]) { nav(`/app/asset/${hits[0].slug}`); setQ(''); setOpen(false) } }}
          placeholder="Search any stock, ticker or issuer" aria-label="Search" className="w-full bg-transparent text-[15px] outline-none placeholder:text-app-muted/80" />
        <kbd className="hidden shrink-0 rounded-md bg-brand-50 px-1.5 py-0.5 text-[11px] text-brand sm:inline">⌘ K</kbd>
      </div>
      {open && hits.length > 0 && (
        <div className="absolute left-0 right-0 top-full z-50 mt-1 rounded-xl border border-app-line bg-white p-1 shadow-pop">
          {hits.map((a) => (
            <Link key={a.slug} to={`/app/asset/${a.slug}`} onClick={() => { setQ(''); setOpen(false) }} className="flex items-center gap-3 rounded-lg px-3 py-2 hover:bg-app-bg">
              <Monogram text={a.symbol} size={26} />
              <span className="text-[14px] text-app-text">{shortName(a.name)}</span>
              <span className="ml-auto text-[12px] text-app-muted">{a.mints.join(' · ')}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

export function WalletButton() {
  const w = useWallet()
  if (w.account) return (
    <button onClick={w.disconnect} className="rounded-md bg-[#131e2e] px-4 py-2 text-[14px] text-white" title="Disconnect">
      {w.account.address.slice(0, 4)}…{w.account.address.slice(-4)}
    </button>
  )
  return <button onClick={() => w.openPicker()} className="rounded-md bg-[#131e2e] px-4 py-2 text-[14px] text-white hover:bg-black">Connect wallet</button>
}

export default function AppShell() {
  const { data: meta } = useData<Meta>('meta.json')
  const [menu, setMenu] = useState(false)
  const loc = useLocation()
  useEffect(() => { setMenu(false); window.scrollTo(0, 0) }, [loc.pathname])
  const side = (
    <nav className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-2 py-4 no-scrollbar">
        {GROUPS.map((g) => (
          <div key={g.label} className="mb-5">
            <div className="px-2 pb-2 text-[13px] text-app-muted">{g.label}</div>
            {g.items.map((it) => (
              <NavLink key={it.label} to={it.to} end={it.end}
                className={({ isActive }) => `flex items-center gap-2.5 rounded-lg px-2 py-2 text-[15px] ${isActive && !it.to.includes('?') ? 'bg-brand-50 text-brand' : 'text-app-text hover:bg-app-bg'}`}>
                <Ico d={it.icon} />{it.label}
              </NavLink>
            ))}
          </div>
        ))}
      </div>
      <div className="border-t border-app-line p-4">
        <div className="text-[15px] text-app-text">Check every number</div>
        <p className="mt-1 text-[13px] leading-snug text-app-muted">Each value is recomputed from the raw snapshot. Download it all as CSV.</p>
        <Link to="/app/method" className="mt-3 block rounded-md bg-brand py-2 text-center text-[13px] text-white hover:bg-[#2a5db3]">How we check →</Link>
        {meta && <div className="mt-4 text-[12px] text-app-muted">Data as of {utc(meta.as_of)}<br />US market {meta.session.state}</div>}
      </div>
    </nav>
  )
  return (
    <div className="min-h-screen bg-white text-app-text">
      <header className="sticky top-0 z-40 flex h-16 items-center gap-6 border-b border-app-line bg-white px-4 md:px-6">
        <button className="lg:hidden" onClick={() => setMenu(!menu)} aria-label="Menu">
          <svg width="22" height="22" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="1.8" /></svg>
        </button>
        <Link to="/" className="shrink-0" aria-label="Underlay home"><Wordmark /></Link>
        <div className="ml-6 hidden flex-1 md:block"><Search /></div>
        <div className="ml-auto flex items-center gap-6 md:ml-0">
          <Link to="/app/weekends" className="hidden text-[15px] text-app-text hover:text-brand xl:block">Weekends</Link>
          <Link to="/app/method" className="hidden text-[15px] text-app-text hover:text-brand xl:block">Method</Link>
          <a href={SITE.github} className="hidden items-center gap-1.5 text-[15px] text-app-text hover:text-brand lg:flex"><GitHubIcon size={16} />GitHub</a>
          <Link to="/app/swaps" className="hidden rounded-full bg-[#3b82f6] px-4 py-1.5 text-[14px] text-white hover:bg-brand sm:block">Real swaps</Link>
          <WalletButton />
        </div>
      </header>
      <div className="flex">
        <aside className="sticky top-16 hidden h-[calc(100vh-64px)] w-[256px] shrink-0 border-r border-app-line lg:block">{side}</aside>
        {menu && <div className="fixed inset-0 top-16 z-30 bg-white lg:hidden">{side}</div>}
        <main className="min-w-0 flex-1">
          <div className="mx-auto max-w-[1220px] px-4 pb-24 pt-6 md:px-6 md:pt-8"><Outlet /></div>
        </main>
      </div>
    </div>
  )
}

export function PageHead({ title, sub, right }: { title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="max-w-[720px]">
        <h1 className="text-[32px] font-light leading-tight tracking-[-0.02em] text-app-text md:text-[39px]">{title}</h1>
        {sub && <p className="mt-2 text-[15px] leading-relaxed text-app-text/90">{sub}</p>}
      </div>
      {right}
    </div>
  )
}
