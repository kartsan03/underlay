import { describe, expect, it } from 'vitest'
import { build, checks, FEE_RESERVE_SOL, preview, quoteMatches, SLIPPAGE_BPS, SOL_MINT, toRaw, TRACKING_ACCOUNT, USDC_MINT } from './jupiter'
import type { Leg, Preview } from './jupiter'

const SPY = 'SPYBo66VJPFjh1pXMb9Le53kDYWTK1zzYVDeVRWtsbi'
const SPYX = 'XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W'
const usdc: Leg = { mint: USDC_MINT, symbol: 'USDC', decimals: 6, multiplier: 1, usd: 1 }
const spy: Leg = { mint: SPY, symbol: 'SPY', decimals: 6, multiplier: 1, usd: 694 }
const quote = (over: Record<string, unknown> = {}) => ({ inputMint: USDC_MINT, outputMint: SPY, inAmount: '5000000', outAmount: '7207',
  slippageBps: SLIPPAGE_BPS, swapMode: 'ExactIn', routePlan: [{ swapInfo: { label: 'Pool' } }], ...over })
const fetcherFor = (body: unknown, seen: { url?: string; init?: RequestInit } = {}) =>
  (async (url: string, init?: RequestInit) => { seen.url = url; seen.init = init; return new Response(JSON.stringify(body), { status: 200 }) }) as unknown as typeof fetch
const pv = (over: Partial<Preview> = {}): Preview => ({ quote: quote(), input: usdc, output: spy, createdAt: 1_000_000, sent: 5, received: 0.007207,
  inUsd: 5, outUsd: 5.0017, cost: -0.0003, route: 'Pool', ...over })

describe('toRaw', () => {
  it('converts dollars of USDC to base units', () => expect(toRaw(5, 6)).toBe('5000000'))
  it('divides by a scaled-UI multiplier', () => expect(toRaw(1, 8, 1.00747)).toBe('99258538'))
  it('refuses zero, negative and dust amounts', () => {
    expect(() => toRaw(0, 6)).toThrow()
    expect(() => toRaw(-1, 6)).toThrow()
    expect(() => toRaw(0.0000001, 6)).toThrow()
  })
})

describe('preview', () => {
  it('accepts only the exact-input route it asked for', async () => {
    const p = await preview(usdc, spy, '5000000', fetcherFor(quote()), () => 42)
    expect([p.sent, p.received, p.createdAt, p.route]).toEqual([5, 0.007207, 42, 'Pool'])
  })
  for (const [name, over] of [['another output mint', { outputMint: SPYX }], ['another amount', { inAmount: '5000001' }],
    ['another slippage', { slippageBps: 300 }], ['exact-out mode', { swapMode: 'ExactOut' }], ['zero out', { outAmount: '0' }]] as const) {
    it(`rejects a quote with ${name}`, async () => {
      await expect(preview(usdc, spy, '5000000', fetcherFor(quote(over)))).rejects.toThrow('No matching exact-input route')
    })
  }
})

describe('build', () => {
  it('sends the previewed quote for the connected wallet', async () => {
    const seen: { url?: string; init?: RequestInit } = {}
    await build(pv(), 'Owner1111111111111111111111111111111111111', fetcherFor({ swapTransaction: 'AQID', simulationError: null }, seen))
    const body = JSON.parse(String(seen.init?.body))
    expect(body.quoteResponse.outputMint).toBe(SPY)
    expect(body.userPublicKey).toBe('Owner1111111111111111111111111111111111111')
    expect(body.trackingAccount).toBe(TRACKING_ACCOUNT)
  })
  it('refuses a transaction whose simulation failed', async () => {
    await expect(build(pv(), 'o', fetcherFor({ swapTransaction: 'AQID', simulationError: { err: 'x' } }))).rejects.toThrow('Simulation failed')
  })
  it('refuses a response without a transaction', async () => {
    await expect(build(pv(), 'o', fetcherFor({ simulationError: null }))).rejects.toThrow('Missing swap transaction')
  })
})

describe('checks gate Sign', () => {
  const built = { swapTransaction: 'AQID' }
  const ok = (cs: ReturnType<typeof checks>) => cs.slice(0, 3).every((c) => c.ok)
  it('passes a fresh, simulated quote with SOL for fees', () => expect(ok(checks(pv(), built, 0.05, 1_000_000 + 29_000))).toBe(true))
  it('fails at 30 seconds', () => expect(ok(checks(pv(), built, 0.05, 1_000_000 + 30_000))).toBe(false))
  it('fails a quote from the future', () => expect(ok(checks(pv(), built, 0.05, 1_000_000 - 1))).toBe(false))
  it('fails without a simulated transaction', () => expect(ok(checks(pv(), null, 0.05, 1_000_000))).toBe(false))
  it('needs the fee reserve even when paying with USDC', () => {
    expect(ok(checks(pv(), built, FEE_RESERVE_SOL - 0.0001, 1_000_000))).toBe(false)
    expect(ok(checks(pv(), built, null, 1_000_000))).toBe(false)
  })
  it('needs the SOL being spent on top of the reserve', () => {
    const p = pv({ input: { ...usdc, mint: SOL_MINT, symbol: 'SOL', decimals: 9 }, sent: 0.03 })
    expect(ok(checks(p, built, 0.035, 1_000_000))).toBe(false)
    expect(ok(checks(p, built, 0.041, 1_000_000))).toBe(true)
  })
})

describe('quoteMatches', () => {
  it('matches the pair the form shows', () => expect(quoteMatches(pv(), USDC_MINT, SPY)).toBe(true))
  it('rejects a quote for another token', () => expect(quoteMatches(pv(), USDC_MINT, SPYX)).toBe(false))
  it('rejects when the form has no source or target', () => {
    expect(quoteMatches(pv(), undefined, SPY)).toBe(false)
    expect(quoteMatches(null, USDC_MINT, SPY)).toBe(false)
  })
  it('checks the quote sent to Jupiter, not only the labels', () =>
    expect(quoteMatches(pv({ quote: quote({ outputMint: SPYX }) }), USDC_MINT, SPY)).toBe(false))
})
