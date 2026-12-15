import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { AnnouncementBar, Arrow, Eyebrow, MarketingFooter, MarketingHeader } from '../components/Marketing'
import { IssuerChip, Monogram } from '../components/ui'
import { useData } from '../lib/data'
import type { Meta, Pair, PairMint, Token } from '../lib/data'
import { capLabel, pct, usd, utc } from '../lib/format'
import { HERO_SLUG, SITE, shortName } from '../lib/names'

type WeekendSummary = { pooled: { M: number; N_over_1pct: number; e_tok: { median: number }; e_idx_tokens: { median: number }; verdict: string } }

const SIZES = [1000, 10000, 50000, 100000] as const
const sizeKey = (s: number) => `sell_${s}_pct`

const reveal = { initial: { opacity: 0, y: 28 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true, margin: '-60px' }, transition: { duration: 0.6, ease: [0.2, 0.7, 0.2, 1] } }

/** Pairs where both tokens have a 12-day median at $100k: the honest comparison set. */
function twinPairs(pairs: Pair[]) {
  return pairs
    .filter((p) => p.mints.length >= 2 && p.mints.filter((m) => (m.sell_100000_pct?.n || 0) >= 100).length >= 2)
    .map((p) => {
      const ms = [...p.mints].filter((m) => (m.sell_100000_pct?.n || 0) >= 100)
        .sort((a, b) => (a.sell_100000_pct.median ?? 9) - (b.sell_100000_pct.median ?? 9))
      return { p, good: ms[0], bad: ms[ms.length - 1], ratio: (ms[ms.length - 1].sell_100000_pct.median ?? 0) / (ms[0].sell_100000_pct.median || 1) }
    })
    .sort((a, b) => b.ratio - a.ratio)
}

const TILE_COLORS = [
  ['#2aa36b', '#0f6b43'], ['#4a4d55', '#24262c'], ['#f0642a', '#b8360c'], ['#3c5687', '#1c2d52'], ['#3a5486', '#1a2a4d'],
  ['#9b2450', '#5c0f2b'], ['#2a62c4', '#0f3a86'], ['#c99a2e', '#8a6413'], ['#3d6f8f', '#1b4560'], ['#6b4fc2', '#3c2786'], ['#2aa36b', '#0f6b43'],
]

function HeroArc({ tiles }: { tiles: { sym: string; sub: string }[] }) {
  const R = 1180
  const n = tiles.length
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-0 h-[330px] overflow-hidden md:h-[520px]" aria-hidden="true">
      <div className="absolute left-1/2 top-[40px] scale-[.5] md:top-[110px] md:scale-100" style={{ width: 0, height: 0, transformOrigin: "0 0" }}>
        <div className="arc-spin absolute left-0 top-0" style={{ transformOrigin: `0 ${R}px` }}>
          {tiles.map((t, i) => {
            const a = (i - (n - 1) / 2) * 9.2
            const rad = (a * Math.PI) / 180
            const x = R * Math.sin(rad), y = R - R * Math.cos(rad)
            const [c1, c2] = TILE_COLORS[i % TILE_COLORS.length]
            return (
              <div key={t.sym + i} className="absolute" style={{ left: x - 84, top: y, transform: `rotate(${a}deg)`, perspective: 900 }}>
                <div className="flap flip-in" style={{ background: `linear-gradient(155deg, ${c1}, ${c2})`, animationDelay: `${0.25 + Math.abs(i - (n - 1) / 2) * 0.09}s`, position: 'relative' }}>
                  <span className="hinge" style={{ left: -3 }} /><span className="hinge" style={{ right: -3 }} />
                  <span className="sub">{t.sub}</span>
                  <span className="lbl">{t.sym}</span>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

function Hero({ twins, meta }: { twins: ReturnType<typeof twinPairs>; meta: Meta | null }) {
  const hero = twins.find((t) => t.p.slug === HERO_SLUG) || twins[0]
  const tiles = useMemo(() => {
    const out: { sym: string; sub: string }[] = []
    for (const t of twins.slice(0, 6)) {
      out.push({ sym: t.good.symbol, sub: t.good.issuer }, { sym: t.bad.symbol, sub: t.bad.issuer })
    }
    return out.slice(0, 11)
  }, [twins])
  return (
    <section className="sweep grain relative overflow-hidden">
      <MarketingHeader />
      <div className="relative z-10 mx-auto max-w-[1100px] px-5 pb-[300px] pt-14 text-center md:pb-[470px] md:pt-[88px]">
        {hero && (
          <Link to={`/app/asset/${hero.p.slug}`}
            className="group mx-auto inline-flex items-center gap-3 rounded-full bg-gradient-to-r from-[#1f6bff] to-[#2b5cff] p-1 pr-5 text-left text-white shadow-[0_14px_30px_-12px_rgba(31,107,255,.65)] ring-2 ring-white/60">
            <span className="rounded-full bg-white px-5 py-1.5 text-[26px] font-normal leading-none tracking-[-0.02em] text-[#1f5bff]">SPY</span>
            <span className="text-[13px] leading-[1.25]">One ETF, two tokens.<br />{hero.ratio.toFixed(1)}× apart to sell $100k.</span>
            <span className="text-[12px] transition group-hover:translate-x-0.5"><Arrow /></span>
          </Link>
        )}
        <h1 className="mx-auto mt-7 max-w-[760px] text-[44px] font-light leading-[1] tracking-hero text-ink md:text-[68px]">
          See what's under your stock token.
        </h1>
        <p className="mx-auto mt-6 max-w-[620px] text-[18px] font-light leading-snug text-ink/70 md:text-[20px]">
          Same stock, different token, different exit. Underlay shows what each one costs to sell, and what its issuer can do to your balance.
        </p>
        <div className="mt-8 flex justify-center gap-3 md:hidden">
          <Link to="/app" className="rounded-full bg-black px-5 py-2.5 text-[14px] text-white">Open the app</Link>
        </div>
      </div>
      <HeroArc tiles={tiles} />
      {meta && <div className="absolute bottom-4 right-6 z-10 hidden text-[12px] text-ink/45 md:block">Tiles: tokens in the comparison set below</div>}
    </section>
  )
}

function Picker({ twins }: { twins: ReturnType<typeof twinPairs> }) {
  const [slug, setSlug] = useState(HERO_SLUG)
  const [size, setSize] = useState<number>(100000)
  const t = twins.find((x) => x.p.slug === slug) || twins[0]
  if (!t) return null
  const rows = [...t.p.mints]
    .map((m) => ({ m, cost: (m[sizeKey(size)] as any)?.median as number | null, n: (m[sizeKey(size)] as any)?.n as number }))
    .sort((a, b) => (a.cost ?? 9) - (b.cost ?? 9))
  const best = rows.find((r) => r.cost !== null && r.n > 0)
  return (
    <div className="rounded-[20px] bg-white p-6 shadow-card ring-1 ring-black/5 md:p-8">
      <div className="flex flex-wrap items-center gap-3 text-[22px] font-light tracking-[-0.02em] text-ink md:text-[28px]">
        <span>Sell</span>
        <div className="flex rounded-full bg-paper p-1">
          {SIZES.map((s) => (
            <button key={s} onClick={() => setSize(s)} aria-pressed={size === s}
              className={`rounded-full px-3 py-1 text-[15px] md:px-4 md:text-[16px] ${size === s ? 'bg-ink text-white' : 'text-ink/70 hover:text-ink'}`}>
              {usd(s, { compact: true })}
            </button>
          ))}
        </div>
        <span>of</span>
        <select value={slug} onChange={(e) => setSlug(e.target.value)} aria-label="Stock"
          className="rounded-full border border-ink/15 bg-white px-4 py-1.5 text-[16px] text-ink md:text-[18px]">
          {twins.map((x) => <option key={x.p.slug} value={x.p.slug}>{shortName(x.p.asset)}</option>)}
        </select>
      </div>
      <div className="mt-6 grid gap-3 md:grid-cols-2">
        {rows.map(({ m, cost, n }) => (
          <div key={m.mint} className={`rounded-2xl p-5 ${best && m.mint === best.m.mint ? 'bg-[#eaf6ef]' : 'bg-paper'}`}>
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-3"><Monogram text={m.symbol} size={36} /><div><div className="text-[18px] text-ink">{m.symbol}</div><IssuerChip issuer={m.issuer} small /></div></div>
              {best && m.mint === best.m.mint && <span className="rounded-full bg-[#1a7f5a] px-3 py-1 text-[12px] text-white">Cheapest</span>}
            </div>
            <div className="mt-5 flex items-end gap-4">
              <div className="tabular text-[44px] font-light leading-none tracking-[-0.03em] text-ink">{n ? pct(cost) : '—'}</div>
              <div className="pb-1 text-[16px] text-ink/60">{n && cost !== null ? `${usd(cost * size)} on ${usd(size)}` : 'no route at this size'}</div>
            </div>
            <div className="mt-3 text-[14px] text-ink/60">Largest sale within 1%: {capLabel(m.cap_1pct_usd?.median)}</div>
          </div>
        ))}
      </div>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-[13px] text-ink/50">
        <span>Median of {t.p.runs} Jupiter quote runs, about every 2 hours, 3–14 Dec, against CoinGecko's perp index for the stock.</span>
        <Link to={`/app/asset/${t.p.slug}`} className="text-[14px] text-ink hover:underline">Open {shortName(t.p.asset)} <Arrow /></Link>
      </div>
    </div>
  )
}

function TwinCard({ t }: { t: ReturnType<typeof twinPairs>[number] }) {
  return (
    <Link to={`/app/asset/${t.p.slug}`} className="group flex flex-col rounded-[18px] bg-white p-5 ring-1 ring-black/5 transition hover:-translate-y-0.5 hover:shadow-pop">
      <div className="text-[13px] text-ink/50">Sell $100,000</div>
      <div className="mt-1 text-[20px] text-ink">{shortName(t.p.asset)}</div>
      <div className="mt-5 space-y-2.5">
        {[t.good, t.bad].map((m, i) => (
          <div key={m.mint} className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-[15px] text-ink"><span className="h-2 w-2 rounded-full" style={{ background: i ? '#c8382e' : '#1a7f5a' }} />{m.symbol} <span className="text-ink/45">{m.issuer}</span></span>
            <span className="tabular text-[15px] text-ink">{pct(m.sell_100000_pct.median)}</span>
          </div>
        ))}
      </div>
      <div className="mt-auto pt-6 text-[28px] font-light tracking-[-0.02em] text-ink">{t.ratio.toFixed(1)}× <span className="text-[14px] text-ink/50">the exit cost</span></div>
      <div className="mt-2 text-[14px] text-ink group-hover:underline">See both tokens <Arrow /></div>
    </Link>
  )
}

function Icon({ d }: { d: string }) {
  return <svg width="22" height="22" viewBox="0 0 24 24" className="text-[#2b5cff]" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
}

export default function Landing() {
  const { data: meta } = useData<Meta>('meta.json')
  const { data: pairsDoc } = useData<{ pairs: Pair[] }>('pairs.json')
  const { data: wk } = useData<WeekendSummary>('weekend-summary.json')
  const { data: toks } = useData<{ tokens: Token[] }>('tokens.json')
  const twins = useMemo(() => twinPairs(pairsDoc?.pairs || []), [pairsDoc])
  const hero = twins.find((t) => t.p.slug === HERO_SLUG)
  const moveN = toks?.tokens.filter((t) => t.powers.move).length
  const issuers = meta?.issuers || []
  const bp = issuers.find((i) => i.issuer === 'Backpack'), xs = issuers.find((i) => i.issuer === 'xStocks')

  return (
    <div className="bg-white text-ink">
      <AnnouncementBar />
      <Hero twins={twins} meta={meta} />

      {/* Same stock. Different exit. */}
      <section className="bg-paper">
        <div className="mx-auto max-w-[1280px] px-5 py-24 md:px-10 md:py-28">
          <motion.div {...reveal} className="grid gap-8 md:grid-cols-[1fr_1.1fr] md:items-end">
            <h2 className="text-[40px] font-light leading-[1.02] tracking-h2 md:text-[48px]">Same stock.<br />Different exit.</h2>
            <p className="max-w-[520px] text-[17px] leading-relaxed text-ink/65">Many US stocks trade on Solana as two or more tokens from different issuers. They track the same share, but their markets are not the same depth. Pick a size and see what each one costs to sell.</p>
          </motion.div>
          <motion.div {...reveal} className="mt-12"><Picker twins={twins} /></motion.div>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {twins.slice(0, 4).map((t, i) => <motion.div key={t.p.slug} {...reveal} transition={{ ...reveal.transition, delay: i * 0.06 }}><TwinCard t={t} /></motion.div>)}
          </div>
        </div>
      </section>

      {/* Built on (dark band) */}
      <section className="bg-[#000026] py-12 text-white">
        <div className="mx-auto max-w-[1280px] px-5 text-center md:px-10">
          <div className="text-[13px] text-white/70">Built on open market data</div>
          <div className="mt-7 flex flex-wrap items-center justify-center gap-x-14 gap-y-6 text-[22px] font-light tracking-[-0.02em] text-white/90 md:text-[26px]">
            <img src="/brand/coingecko-lockup-dark-bg.svg" alt="CoinGecko API" className="h-9" />
            <img src="/brand/geckoterminal-lockup-dark-bg.svg" alt="GeckoTerminal" className="h-8" />
            <span>Jupiter</span><span>Solana</span><span>Kamino</span><span>Pyth</span>
          </div>
        </div>
      </section>

      {/* What it does: left panel + 2x2 */}
      <section className="bg-white">
        <div className="mx-auto grid max-w-[1280px] gap-3 px-5 py-24 md:grid-cols-[1fr_2fr] md:px-10 md:py-28">
          <motion.div {...reveal} className="flex flex-col rounded-[6px] bg-paper p-8 md:p-10">
            <Eyebrow>For traders</Eyebrow>
            <h2 className="mt-4 text-[40px] font-light leading-[1.02] tracking-h2 md:text-[44px]">Know what<br />you hold.</h2>
            <p className="mt-5 text-[16px] leading-relaxed text-ink/70">Before you buy a stock token, see what it costs to get out at your size, what its issuer can do, and whether a cheaper twin exists.</p>
            <Link to="/app" className="mt-8 self-start rounded-full bg-black px-5 py-2.5 text-[14px] text-white hover:bg-ink">Open the app <Arrow /></Link>
          </motion.div>
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { icon: 'M3 17l5-5 4 4 8-9M15 7h5v5', t: 'Exit cost at real sizes', p: 'Jupiter quotes from $1,000 to $1,000,000, priced against CoinGecko’s perp index for the stock, about every 2 hours from 3 to 14 December.', to: `/app/asset/${HERO_SLUG}`, l: 'See the S&P 500 ladder' },
              { icon: 'M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z', t: 'What the issuer can do', p: moveN ? `${moveN} of ${toks?.tokens.length} tokens let the issuer move tokens out of your account. Read from each mint on Solana.` : 'Freeze, pause and move powers, read from each token’s mint account on Solana.', to: '/app/issuers', l: 'See issuer powers' },
              { icon: 'M4 6h16M4 12h10M4 18h7M17 15l3 3-3 3', t: 'Weekends', p: 'What tokens do while Wall Street is closed, tested against a plan written down before the data existed.', to: '/app/weekends', l: 'See both weekends' },
              { icon: 'M5 12l4 4 10-10', t: 'Check every number', p: meta?.recheck ? `${meta.recheck.checks.toLocaleString('en-US')} published values recomputed from the raw data, ${meta.recheck.mismatches} mismatches.` : 'Every published value is recomputed from the raw snapshot by an independent checker.', to: '/app/method', l: 'Read the method' },
            ].map((c, i) => (
              <motion.div key={c.t} {...reveal} transition={{ ...reveal.transition, delay: i * 0.05 }}>
                <Link to={c.to} className="group flex h-full flex-col rounded-[6px] border border-black/10 p-7 hover:border-black/25">
                  <Icon d={c.icon} />
                  <div className="mt-10 text-[19px] text-ink">{c.t}</div>
                  <p className="mt-2 text-[15px] leading-relaxed text-ink/60">{c.p}</p>
                  <div className="mt-6 text-[14px] text-ink group-hover:underline">{c.l} <Arrow /></div>
                </Link>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Research: H2 left + two pastel cards */}
      <section className="bg-paper">
        <div className="mx-auto grid max-w-[1280px] gap-10 px-5 py-24 md:grid-cols-[1fr_2fr] md:px-10 md:py-28">
          <motion.div {...reveal}>
            <Eyebrow>Research</Eyebrow>
            <h2 className="mt-4 text-[40px] font-light leading-[1.02] tracking-h2 md:text-[44px]">Tested, not<br />just shown.</h2>
            <p className="mt-5 max-w-[300px] text-[16px] leading-relaxed text-ink/65">A weekend test written down in advance, and real swaps on Solana mainnet with public receipts.</p>
          </motion.div>
          <div className="grid gap-3 sm:grid-cols-2">
            <motion.div {...reveal}>
              <Link to="/app/weekends" className="group relative flex h-full min-h-[340px] flex-col justify-end overflow-hidden rounded-[6px] bg-[#e4e3f3] p-7">
                <svg className="absolute -right-10 -top-10 opacity-60" width="320" height="220" viewBox="0 0 320 220" aria-hidden="true"><path d="M0 160 C 60 160, 80 60, 140 80 S 240 40, 320 20" fill="none" stroke="#c9c6ea" strokeWidth="2" /><path d="M0 170 L 320 170" stroke="#c9c6ea" strokeDasharray="4 6" /></svg>
                {wk && <div className="tabular text-[56px] font-light leading-none tracking-[-0.03em] text-ink">{wk.pooled.N_over_1pct}<span className="text-[24px] text-ink/50"> of {wk.pooled.M}</span></div>}
                <div className="mt-4 text-[19px] text-ink">token prices were more than 1% off Monday's open.</div>
                <p className="mt-2 text-[15px] text-ink/60">{wk ? `Two weekends. CoinGecko's perp index was closer: ${pct(wk.pooled.e_idx_tokens.median)} typical miss vs ${pct(wk.pooled.e_tok.median)} for the token.` : ''}</p>
                <div className="mt-6 text-[14px] text-ink group-hover:underline">See the weekend test <Arrow /></div>
              </Link>
            </motion.div>
            <motion.div {...reveal}>
              <Link to="/app/swaps" className="group relative flex h-full min-h-[340px] flex-col justify-end overflow-hidden rounded-[6px] bg-[#dcefe6] p-7">
                <svg className="absolute -right-6 -top-6 opacity-70" width="260" height="200" viewBox="0 0 260 200" aria-hidden="true"><rect x="60" y="40" width="160" height="44" rx="10" fill="none" stroke="#b5dcc8" strokeWidth="2" /><rect x="40" y="100" width="160" height="44" rx="10" fill="#c6e6d5" /></svg>
                <div className="text-[19px] text-ink">Switch to the cheaper token.</div>
                <p className="mt-2 text-[15px] text-ink/60">Connect your own wallet, compare both tokens of a stock and swap through Jupiter. Swaps made through this site get a public receipt: the confirmed fill and its cost against the stock's price.</p>
                <div className="mt-6 text-[14px] text-ink group-hover:underline">See real swaps <Arrow /></div>
              </Link>
            </motion.div>
          </div>
        </div>
      </section>

      {/* Stats row */}
      <section className="bg-white">
        <div className="grid grid-cols-2 border-y border-black/10 md:grid-cols-5">
          {[
            [meta ? String(meta.scope_n) : '—', 'Stock, ETF and gold tokens measured'],
            [meta ? String(meta.runs) : '—', 'Quote runs, about every 2 h, 3 to 14 December'],
            [meta ? String(meta.sell_10k_over_1pct_n) : '—', `Cost over 1% to sell $10,000, or no route (${meta ? utc(meta.as_of, false) : ''})`],
            [wk ? `${wk.pooled.N_over_1pct}` : '—', `Of ${wk?.pooled.M ?? '—'} weekend prices off Monday's open by over 1%`],
            [hero ? `${hero.ratio.toFixed(1)}×` : '—', 'Exit-cost gap between the two S&P 500 ETF tokens at $100k'],
          ].map(([v, l], i) => (
            <div key={i} className={`flex min-h-[200px] flex-col justify-between border-black/10 p-6 md:min-h-[230px] ${i ? 'md:border-l' : ''} ${i % 2 ? 'border-l' : ''} ${i >= 2 ? 'border-t md:border-t-0' : ''}`}>
              <div className="tabular text-[52px] font-light leading-none tracking-[-0.04em] text-ink md:text-[64px]">{v}</div>
              <div className="max-w-[220px] text-[15px] leading-snug text-ink/60">{l}</div>
            </div>
          ))}
        </div>
      </section>

      {/* Findings list */}
      <section className="bg-paper">
        <div className="mx-auto max-w-[1280px] px-5 py-24 md:px-10 md:py-28">
          <div className="flex items-end justify-between gap-6">
            <h2 className="text-[36px] font-light leading-[1.05] tracking-h2 md:text-[48px]">What the data says.</h2>
            <Link to="/app" className="hidden rounded-full bg-white px-5 py-2.5 text-[14px] text-ink shadow-card ring-1 ring-black/5 hover:ring-black/20 md:inline-block">Open the app</Link>
          </div>
          <div className="mt-12 divide-y divide-black/10 border-y border-black/10">
            {[
              ['Exit size', '12 days', hero ? `${hero.good.symbol} takes a $100,000 sale for ${pct(hero.good.sell_100000_pct.median)}. ${hero.bad.symbol} from ${hero.bad.issuer} costs ${pct(hero.bad.sell_100000_pct.median)}.` : '', `/app/asset/${HERO_SLUG}`],
              ['Issuers', 'Latest run', bp && xs ? `${bp.issuer} tokens: median ${pct(bp.median_sell_10k)} to sell $10,000. ${xs.issuer}: ${pct(xs.median_sell_10k)}.` : '', '/app/issuers'],
              ['Weekends', '2 weekends', wk ? `${wk.pooled.N_over_1pct} of ${wk.pooled.M} token prices were more than 1% off Monday's open. The perp index was closer.` : '', '/app/weekends'],
              ['Issuer powers', 'Latest run', moveN ? `${moveN} of ${toks?.tokens.length} tokens let their issuer move tokens out of your account.` : '', '/app/issuers'],
            ].map(([tag, when, title, to]) => (
              <Link key={tag} to={to} className="group grid grid-cols-[1fr_auto] items-center gap-6 py-6 md:grid-cols-[180px_1fr_auto]">
                <div className="hidden md:block"><div className="text-[13px] text-[#2b5cff]">{tag}</div><div className="mt-1 text-[13px] text-ink/45">{when}</div></div>
                <div className="text-[17px] text-ink md:text-[19px]">{title}</div>
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-ink ring-1 ring-black/5 transition group-hover:translate-x-1"><Arrow /></span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Ready */}
      <section className="bg-white">
        <div className="mx-auto grid max-w-[1280px] gap-3 px-5 py-24 md:grid-cols-[1fr_1.1fr_1.1fr] md:px-10 md:py-28">
          <h2 className="text-[40px] font-light leading-[1.02] tracking-h2 md:text-[44px]">Ready to<br />check yours?</h2>
          <Link to="/app/portfolio" className="group flex min-h-[260px] flex-col rounded-[4px] bg-[#03060d] p-7 text-white">
            <Eyebrow dark>For holders</Eyebrow>
            <div className="mt-3 text-[20px]">Check your wallet.</div>
            <p className="mt-3 text-[15px] text-white/65">Paste an address or connect a wallet. See what each stock token costs to sell, what its issuer can do, and whether a cheaper twin exists.</p>
            <span className="mt-auto self-start rounded-full bg-white px-5 py-2 text-[14px] text-ink">Check a wallet <Arrow /></span>
          </Link>
          <a href={SITE.github} className="group flex min-h-[260px] flex-col rounded-[4px] border border-black/10 bg-paper p-7">
            <Eyebrow>For builders</Eyebrow>
            <div className="mt-3 text-[20px]">Rerun every number.</div>
            <p className="mt-3 text-[15px] text-ink/60">Open source. Python standard library only, one CoinGecko key, and a separate checker that recomputes each run’s published values from its raw snapshot.</p>
            <span className="mt-auto self-start rounded-full border border-ink/30 px-5 py-2 text-[14px] text-ink">View on GitHub <Arrow /></span>
          </a>
        </div>
      </section>

      <MarketingFooter />
    </div>
  )
}
