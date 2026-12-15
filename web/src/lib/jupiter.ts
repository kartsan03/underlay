/* Jupiter quote/swap + pre-sign guards. Browser-only: no RPC, no keys, no storage. Ported from rwadesk/assets/wallet.js. */
export const JUP = 'https://lite-api.jup.ag'
export const SOL_MINT = 'So11111111111111111111111111111111111111112'
export const USDC_MINT = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
export const FEE_RESERVE_SOL = 0.01
export const QUOTE_TTL_MS = 30_000
export const SLIPPAGE_BPS = 50
// Read-only marker in every swap this card builds (Jupiter trackingAccount): /api/swaps lists them from Solana.
// A bare public address: no key exists for it and it never signs.
export const TRACKING_ACCOUNT = 'CR7DcTZLhVXxv7Xjw6qRPrLFfRUv9e8QxTukzPT76u8K'

export type Leg = { mint: string; symbol: string; decimals: number; multiplier: number; usd: number | null }
export type Quote = { inputMint: string; outputMint: string; inAmount: string; outAmount: string; slippageBps: number
  swapMode: string; priceImpactPct?: string; routePlan?: { swapInfo?: { label?: string } }[] }
export type Preview = { quote: Quote; input: Leg; output: Leg; createdAt: number; sent: number; received: number
  inUsd: number | null; outUsd: number | null; cost: number | null; route: string }

type Fetcher = typeof fetch

export async function jget<T>(path: string, init: RequestInit = {}, f: Fetcher = fetch): Promise<T> {
  const r = await f(JUP + path, { credentials: 'omit', referrerPolicy: 'no-referrer', ...init })
  let d: any
  try { d = await r.json() } catch { d = {} }
  if (r.status < 200 || r.status >= 300) throw new Error(`Jupiter HTTP ${r.status}: ${d.error || d.message || 'request failed'}`)
  return d as T
}

/** exact decimal string -> raw integer units, floor, BigInt-safe */
export function toRaw(amount: number, decimals: number, multiplier = 1): string {
  if (!(amount > 0) || !(multiplier > 0) || !Number.isInteger(decimals) || decimals < 0 || decimals > 30) throw new Error('Enter a positive amount')
  const [a, ad] = ratio(amount), [m, md] = ratio(multiplier)
  const raw = (a * md * 10n ** BigInt(decimals)) / (ad * m)
  if (raw <= 0n) throw new Error('Amount is below one raw unit')
  return raw.toString()
}
function ratio(v: number): [bigint, bigint] {
  const s = v.toFixed(12).replace(/0+$/, '').replace(/\.$/, '')
  const [i, f = ''] = s.split('.')
  return [BigInt(i + f), 10n ** BigInt(f.length)]
}

export async function usdPrices(mints: string[], f: Fetcher = fetch): Promise<Record<string, number>> {
  const d = await jget<Record<string, { usdPrice?: number }>>(`/price/v3?ids=${mints.join(',')}`, {}, f)
  const out: Record<string, number> = {}
  for (const [k, v] of Object.entries(d || {})) if (v && Number.isFinite(v.usdPrice)) out[k] = Number(v.usdPrice)
  return out
}

export async function preview(input: Leg, output: Leg, amountRaw: string, f: Fetcher = fetch, now = Date.now): Promise<Preview> {
  const q = new URLSearchParams({ inputMint: input.mint, outputMint: output.mint, amount: amountRaw, slippageBps: String(SLIPPAGE_BPS) })
  const quote = await jget<Quote>(`/swap/v1/quote?${q}`, {}, f)
  if (quote.inputMint !== input.mint || quote.outputMint !== output.mint || quote.inAmount !== amountRaw || !/^\d+$/.test(quote.outAmount) ||
      BigInt(quote.outAmount) <= 0n || quote.slippageBps !== SLIPPAGE_BPS || quote.swapMode !== 'ExactIn') throw new Error('No matching exact-input route')
  const sent = (Number(quote.inAmount) / 10 ** input.decimals) * input.multiplier
  const received = (Number(quote.outAmount) / 10 ** output.decimals) * output.multiplier
  const inUsd = input.usd !== null ? sent * input.usd : null
  const outUsd = output.usd !== null ? received * output.usd : null
  const cost = inUsd && outUsd ? 1 - outUsd / inUsd : null
  const route = [...new Set((quote.routePlan || []).map((r) => r.swapInfo?.label).filter(Boolean))].join(' + ')
  return { quote, input, output, createdAt: now(), sent, received, inUsd, outUsd, cost, route }
}

export type Built = { swapTransaction: string; simulationError?: unknown; lastValidBlockHeight?: number }
export async function build(p: Preview, owner: string, f: Fetcher = fetch): Promise<Built> {
  const swap = await jget<Built>('/swap/v1/swap', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ quoteResponse: p.quote, userPublicKey: owner, dynamicComputeUnitLimit: true, prioritizationFeeLamports: 'auto', trackingAccount: TRACKING_ACCOUNT }),
  }, f)
  if (swap.simulationError !== null && swap.simulationError !== undefined) throw new Error('Simulation failed: ' + JSON.stringify(swap.simulationError))
  if (typeof swap.swapTransaction !== 'string' || !swap.swapTransaction.length) throw new Error('Missing swap transaction')
  return swap
}

/** The quote (and so the transaction built from it) swaps exactly the pair the form shows now. */
export function quoteMatches(p: Preview | null, inMint?: string, outMint?: string): boolean {
  return !!p && !!inMint && !!outMint && p.input.mint === inMint && p.output.mint === outMint &&
    p.quote.inputMint === inMint && p.quote.outputMint === outMint
}

export type Check = { label: string; ok: boolean; detail: string }
export function checks(p: Preview | null, built: Built | null, solBalance: number | null, now = Date.now(), market?: string): Check[] {
  const age = p ? now - p.createdAt : Infinity
  const needSol = FEE_RESERVE_SOL + (p && p.input.mint === SOL_MINT ? p.sent : 0)
  return [
    { label: 'Quote is fresh', ok: !!p && age >= 0 && age < QUOTE_TTL_MS, detail: p ? `${Math.max(0, Math.floor(age / 1000))} s old, valid under 30 s` : 'no quote yet' },
    { label: 'Simulation passed', ok: !!built, detail: built ? 'Jupiter simulated this exact transaction' : 'runs when you review' },
    { label: 'Enough SOL for fees', ok: solBalance !== null && solBalance >= needSol, detail: solBalance === null ? 'balance unknown' : `${solBalance.toFixed(4)} SOL, needs ${needSol.toFixed(4)}` },
    { label: 'Market status', ok: true, detail: market === 'open' ? 'US market open' : 'US market closed: prices can gap at the open' },
  ]
}

export function base58(bytes: Uint8Array): string {
  const A = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
  let v = 0n, z = 0, out = ''
  for (const b of bytes) v = v * 256n + BigInt(b)
  for (const b of bytes) { if (b !== 0) break; z++ }
  while (v > 0n) { out = A[Number(v % 58n)] + out; v /= 58n }
  return '1'.repeat(z) + out
}

export type Holdings = { sol: number | null; tokens: Record<string, { raw: string; ui: number; frozen: boolean }> }
export async function holdings(address: string, f: Fetcher = fetch): Promise<Holdings> {
  if (!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(address)) throw new Error('Enter a valid Solana address')
  const d = await jget<any>(`/ultra/v1/holdings/${address}`, {}, f)
  const tokens: Holdings['tokens'] = {}
  for (const [mint, accts] of Object.entries(d.tokens || {})) {
    if (!Array.isArray(accts)) continue
    let raw = 0n, ui = 0, frozen = false
    for (const a of accts as any[]) {
      if (/^\d+$/.test(String(a.amount))) raw += BigInt(a.amount)
      const u = Number(a.uiAmount ?? a.uiAmountString)
      if (Number.isFinite(u)) ui += u
      if (a.isFrozen === true) frozen = true
    }
    if (raw > 0n) tokens[mint] = { raw: raw.toString(), ui, frozen }
  }
  const native = Number(d.uiAmount ?? d.uiAmountString)
  return { sol: Number.isFinite(native) ? native : /^\d+$/.test(String(d.amount)) ? Number(d.amount) / 1e9 : null, tokens }
}
