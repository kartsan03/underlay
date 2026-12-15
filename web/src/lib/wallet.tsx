import { createContext, ReactNode, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { base58, holdings as fetchHoldings, Holdings } from './jupiter'

export const CHAIN = 'solana:mainnet'
const SIGN = 'solana:signAndSendTransaction'

type Account = { address: string; chains: readonly string[]; features: readonly string[] }
type StdWallet = { name: string; icon?: string; chains: readonly string[]; accounts: readonly Account[]
  features: Record<string, any> }

type Ctx = {
  wallets: StdWallet[]; wallet: StdWallet | null; account: Account | null; holdings: Holdings | null
  openPicker: () => void; connect: (w: StdWallet) => Promise<void>; disconnect: () => void
  refresh: () => Promise<Holdings | null>; signAndSend: (tx: Uint8Array) => Promise<string>
}
const WalletCtx = createContext<Ctx | null>(null)
export const useWallet = () => useContext(WalletCtx)!

function discover(onChange: (w: StdWallet[]) => void) {
  const list: StdWallet[] = []
  const register = (...ws: StdWallet[]) => {
    const added = ws.filter((w) => w.chains?.includes(CHAIN) && w.features?.['standard:connect'] && !list.includes(w))
    list.push(...added); onChange([...list])
    return () => { for (const w of added) { const i = list.indexOf(w); if (i >= 0) list.splice(i, 1) } onChange([...list]) }
  }
  const api = { register }
  const onReg = (e: Event) => { const d = (e as CustomEvent).detail; if (typeof d === 'function') d(api) }
  window.addEventListener('wallet-standard:register-wallet', onReg)
  try { window.dispatchEvent(new CustomEvent('wallet-standard:app-ready', { detail: api })) } catch { /* ignore */ }
  return () => window.removeEventListener('wallet-standard:register-wallet', onReg)
}

export function WalletProvider({ children }: { children: ReactNode }) {
  const [wallets, setWallets] = useState<StdWallet[]>([])
  const [wallet, setWallet] = useState<StdWallet | null>(null)
  const [account, setAccount] = useState<Account | null>(null)
  const [hold, setHold] = useState<Holdings | null>(null)
  const [picker, setPicker] = useState(false)
  const [err, setErr] = useState('')
  const acct = useRef<Account | null>(null)
  useEffect(() => discover(setWallets), [])

  const refresh = useCallback(async () => {
    const a = acct.current
    if (!a) return null
    const h = await fetchHoldings(a.address)
    if (acct.current?.address === a.address) setHold(h)
    return h
  }, [])

  const connect = useCallback(async (w: StdWallet) => {
    setErr('')
    try {
      const res = await w.features['standard:connect'].connect()
      const accs: Account[] = (res?.accounts || w.accounts || []).filter((a: Account) => a.chains?.includes(CHAIN) || !a.chains?.length)
      if (!accs.length) throw new Error('This wallet shared no Solana mainnet account')
      acct.current = accs[0]; setWallet(w); setAccount(accs[0]); setPicker(false)
      fetchHoldings(accs[0].address).then(setHold).catch(() => setHold(null))
    } catch (e: any) { setErr(e?.message || String(e)) }
  }, [])

  const disconnect = useCallback(() => {
    try { wallet?.features['standard:disconnect']?.disconnect() } catch { /* ignore */ }
    acct.current = null; setWallet(null); setAccount(null); setHold(null)
  }, [wallet])

  const signAndSend = useCallback(async (tx: Uint8Array) => {
    if (!wallet || !account) throw new Error('Connect a wallet to sign')
    const f = wallet.features[SIGN]
    if (!f || !(account.features || []).includes(SIGN)) throw new Error('This wallet cannot sign and send transactions')
    const out = await f.signAndSendTransaction({ account, transaction: tx, chain: CHAIN })
    const sig = out?.[0]?.signature
    if (!(sig instanceof Uint8Array) || sig.length !== 64) throw new Error('Wallet returned an invalid signature')
    return base58(sig)
  }, [wallet, account])

  return (
    <WalletCtx.Provider value={{ wallets, wallet, account, holdings: hold, openPicker: () => setPicker(true), connect, disconnect, refresh, signAndSend }}>
      {children}
      {picker && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/40 p-4" onClick={() => setPicker(false)}>
          <div className="w-full max-w-[400px] rounded-2xl bg-white p-6 shadow-pop" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Connect a wallet">
            <div className="text-[20px] text-app-text">Connect a wallet</div>
            <p className="mt-1 text-[14px] text-app-muted">Your keys stay in your wallet. Underlay only asks it to sign swaps you review.</p>
            <div className="mt-5 space-y-2">
              {wallets.length === 0 && <div className="rounded-xl bg-app-bg p-4 text-[14px] text-app-muted">No Solana wallet found in this browser. Install Phantom, Solflare or Backpack, then reload.</div>}
              {wallets.map((w) => (
                <button key={w.name} onClick={() => connect(w)} className="flex w-full items-center gap-3 rounded-xl border border-app-line px-4 py-3 text-left hover:bg-app-bg">
                  {w.icon ? <img src={w.icon} alt="" className="h-7 w-7 rounded-md" /> : <span className="h-7 w-7 rounded-md bg-app-head" />}
                  <span className="text-[15px] text-app-text">{w.name}</span>
                </button>
              ))}
            </div>
            {err && <p className="mt-3 text-[13px] text-down">{err}</p>}
          </div>
        </div>
      )}
    </WalletCtx.Provider>
  )
}
