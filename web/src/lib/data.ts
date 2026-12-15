import { useEffect, useState } from 'react'

export type Powers = {
  known: boolean; program: string | null; freeze: boolean; pause: boolean; move: boolean; mint: boolean; hook: boolean
  frozen_default: boolean; fee_bps: number; scaled_ui: boolean
  authorities: Record<string, string | null>; hook_program: string | null; pause_authority: string | null
}

export type Token = {
  mint: string; symbol: string; issuer: string; issuer_full: string; asset: string; rwa_id: string; slug: string
  type: string; reference: number | null; price: number | null; gap: number | null
  sell_1k: number | null; buy_1k: number | null; sell_10k: number | null; buy_10k: number | null
  round_trip_10k: number | null; cap_1pct: number | null; cap_status: string | null
  depth_down: number | null; reserve: number | null; volume_24h: number | null
  multiplier: number | null; multiplier_flag: string | null; ref_age_min: number | null; ref_venues: number | null
  powers: Powers; spark: [number, number | null, number | null][]
}

export type Rung = { usd: number; cost: number | null; ok: boolean; status: string }
export type AssetMint = Omit<Token, 'spark'> & {
  ladder: { sell: Rung[]; buy: Rung[] }; history: [number, number | null, number | null][]
  decimals: number | null; capacity: any; pools: { market: string; down: number | null; up: number | null }[]
}
export type Venue = { market: string; symbol: string; index: number | null; price: number | null; basis: number | null
  funding: number | null; oi: number | null; age_s: number | null }
export type Asset = {
  rwa_id: string; slug: string; name: string; symbol: string; type: string
  session: { state: string; label: string } | null
  reference: { price: number | null; venues: number | null; age_min: number | null; quality: string | null; iqr: number | null; kept: Venue[] }
  onchain: { source: string; account: string; price: number | null; gap: number | null; age_min: number | null; stale: boolean; published_at: string } | null
  hedge: { oi_usd: number | null; median_basis: number | null }
  mints: AssetMint[]; times: string[]; sessions: string[]; as_of: string
}

export type Meta = {
  as_of: string; session: { state: string; label: string }; commit: string | null
  recheck: { checks: number; mismatches: number; status?: string } | null
  scope_n: number; sell_10k_over_1pct_n: number; no_route_10k_n: number; under_1k_n: number
  median_sell_10k: number; median_buy_10k: number; median_round_trip_10k: number; median_cap: number
  median_ref_age_min: number; depth_known_n: number; runs: number; first: string; last: string
  issuers: { issuer: string; n: number; median_sell_10k: number; over_1pct: number; no_route: number }[]
}

export type SeriesRow = { at: string; session: string; scope_n: number; sell_10k_over_1pct_n: number; no_route_10k_n: number
  median_sell_10k_pct: number; median_cap_usd: number; by_issuer: Record<string, number> }
export type Series = { meta: { runs: number; first: string; last: string; open_runs: number }; series: SeriesRow[] }

export type Stat = { median: number | null; p25: number | null; p75: number | null; n: number }
export type PairMint = { mint: string; symbol: string; issuer: string; cap_1pct_usd: Stat
  sell_1000_pct: Stat; sell_10000_pct: Stat; sell_50000_pct: Stat; sell_100000_pct: Stat; sell_250000_pct: Stat
  [k: string]: any }
export type Pair = { rwa_id: string; slug: string; asset: string; type: string; runs: number; mints: PairMint[] }

export type WeekendRow = { mint: string; symbol: string; issuer: string; rwa_id: string; asset: string
  d_tok: number; d_idx: number; e_tok: number; e_idx: number; e_last: number | null; e_adj: number | null
  open_offset: number | null; weekend_move: number | null }
export type WeekendHeadline = { M: number; N_over_1pct: number; e_tok: Stat; e_idx_tokens: Stat; K_token_closer: number
  usd_off_on_10k_median: number; verdict: string; weekend_move_abs?: Stat; [k: string]: any }
export type ChartPoint = { at: string; assets: Record<string, { index: number | null; quality: string | null; onchain: number | null
  tokens: Record<string, { last: number | null; mid: number | null; issuer: string }> }> }
export type Weekend = {
  pooled: { prereg: string; weekends: string[]; M: number; N_over_1pct: number; e_tok: Stat; e_idx_tokens: Stat
    K_token_closer: number; usd_off_on_10k_median: number; verdict: string }
  weekends: { friday: string; monday: string; windows: Record<string, [string, string]>; samples: Record<string, number>
    headline: WeekendHeadline; rows: WeekendRow[]; excluded_n: number }[]
  chart: { assets: string[]; weekends: { friday: string; monday: string; points: ChartPoint[] }[] } | null
}

export type Fill = { signature: string; [k: string]: any }

const cache = new Map<string, Promise<any>>()
export function load<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    cache.set(path, fetch(`/data/${path}`).then((r) => {
      if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
      return r.json()
    }))
  }
  return cache.get(path)!
}

export function useData<T>(path: string | null): { data: T | null; error: string | null } {
  const [state, set] = useState<{ data: T | null; error: string | null }>({ data: null, error: null })
  useEffect(() => {
    if (!path) return
    let alive = true
    set({ data: null, error: null })
    load<T>(path).then((d) => alive && set({ data: d, error: null }), (e) => alive && set({ data: null, error: String(e.message || e) }))
    return () => { alive = false }
  }, [path])
  return state
}

export const ISSUER_COLORS: Record<string, string> = {
  xStocks: '#316ccd', Backpack: '#e2574c', Ondo: '#7c5cd6', Paxos: '#1f9d74', Tether: '#26a17b',
  'MKS PAMP': '#b08a2e', Matrixdock: '#d9822b', Securitize: '#0f766e',
}
export const issuerColor = (i: string) => ISSUER_COLORS[i] || '#64748b'

export const TYPE_LABEL: Record<string, string> = { stock: 'Stock', etf: 'ETF', commodity: 'Gold', fund: 'Fund' }
