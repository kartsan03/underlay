"""Swaps built by the site's swap card, read back from Solana.

Every swap transaction the swap card builds carries one fixed read-only marker account (Jupiter's
trackingAccount). /api/swaps lists the newest successful transactions that touch the marker, straight from
Solana RPC, 25 per page, newest first. The swaps made through the site before the marker existed follow them,
listed from their signatures (they are graded in docs/fills/fills.json).

Amounts are the signer's net balance changes, as a wallet shows them: raw / 10^decimals, times the mint's
scaled-UI multiplier in force at the block time (xStocks). Transport and mutable state are supplied by the caller.

The seed rows never change, so they are fetched once (`python3 -m rwadesk.feed --seed-out web/public/data/feed_seed.json`)
and shipped with the site: the API needs no RPC call for them, still lists them when Solana does not answer
("degraded"), and the page falls back to the same file if the API itself fails.
"""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Lock
from urllib.parse import parse_qsl

from .mint import multiplier_in_force, parse_mint_controls

MARKER = "CR7DcTZLhVXxv7Xjw6qRPrLFfRUv9e8QxTukzPT76u8K"
SEEDS = (  # newest first
    "2WtgF6HVGcBQ7QgKyT52FAgr6S9ocN3XopqoMaL7Ps3GcdBJdFd9sNCAjs3AR1XewHmfxCBqPZNJEYqjgyr1DFzc",
    "3bBbgdDEY6VamMM7NR9H7NuR5CQSQbpGsfwNn1HLcpPbMPfgnfupYBae2YKw5FLnCnmdNHpo4CkK9CGa5P93ZrxE",
    "41M9ZsbpuqtzGYK1h1DP8LDut5ZExzG2ag4qVizxUR47A7SbScpPcC66jfxdmR1vLMCThdyEjCfBNjStjyLJLrn7",
    "4UahJPUtP3VLKBuTrRfpcsiwRcwBPvLLiz3cBmyP8Kk3EQDn5t9TeRvbY8Vrq7JpAwtMJtuWMSxAfcx42chfuQqp",
)
PAGE = 25
SOL = "So11111111111111111111111111111111111111112"
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
DUST_LAMPORTS = 10_000
PAGE_TTL, CONTROLS_TTL, TX_CACHE = 15, 300, 500
_SIG = re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}")
_LOCK = Lock()


def response(status, body, ttl=30):
    return status, {"Content-Type": "application/json", "Cache-Control": (
        f"public, max-age=0, s-maxage={ttl}, stale-while-revalidate=60" if status == 200 else "no-store")}, body


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _key(k):
    return k.get("pubkey") if isinstance(k, dict) else k


def changes(tx):
    """The signer's net changes: (wallet, block_time, {mint: (raw_delta, decimals, program)}, lamports) or None."""
    meta = (tx or {}).get("meta") or {}
    if not tx or meta.get("err") is not None or not tx.get("blockTime"):
        return None
    keys = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
    pre_l, post_l = meta.get("preBalances") or [], meta.get("postBalances") or []
    if not keys or not pre_l or len(pre_l) != len(post_l):
        return None
    wallet = _key(keys[0])
    pre = {b.get("accountIndex"): b for b in meta.get("preTokenBalances") or []}
    post = {b.get("accountIndex"): b for b in meta.get("postTokenBalances") or []}
    tokens = {}
    lamports = post_l[0] - pre_l[0] + (meta.get("fee") or 0)  # the network fee is not part of the swap
    for idx in set(pre) | set(post):
        a, b = pre.get(idx) or {}, post.get(idx) or {}
        row = b or a
        if row.get("owner") != wallet or not isinstance(idx, int) or idx >= len(pre_l):
            continue
        amount = lambda r: int(((r.get("uiTokenAmount") or {}).get("amount")) or 0)
        decimals = (row.get("uiTokenAmount") or {}).get("decimals")
        mint = row.get("mint")
        delta = amount(b) - amount(a)
        if pre_l[idx] == 0 and post_l[idx] > 0:
            lamports += post_l[idx]  # rent moved into a new token account
        elif post_l[idx] == 0 and pre_l[idx] > 0:
            lamports -= pre_l[idx]   # rent returned from a closed token account
        if mint == SOL:              # wrapped SOL counts as SOL
            lamports += delta
            continue
        if delta and isinstance(decimals, int):
            raw, _, _ = tokens.get(mint, (0, decimals, None))
            tokens[mint] = (raw + delta, decimals, row.get("programId"))
    return wallet, tx["blockTime"], tokens, lamports


def _amount(mint, raw, decimals, program, controls, at):
    """(amount as a wallet shows it, multiplier known)."""
    x = abs(raw) / 10 ** decimals
    if program != TOKEN_2022:
        return x, True
    c = controls.get(mint) or {}
    if c.get("status") != "ok":
        return x, False
    scaled = c.get("scaled_ui_amount")
    if not scaled:
        return x, True
    try:
        m = float(multiplier_in_force(scaled, at))
    except (TypeError, ValueError):
        return x, False
    return (x * m, True) if m > 0 else (x, False)


def parse_swap(signature, tx, controls, tagged):
    """One row for a simple swap (one asset out, one asset in), else None."""
    got = changes(tx)
    if not got:
        return None
    wallet, at, tokens, lamports = got
    out = [(m, *v) for m, v in tokens.items() if v[0] < 0]
    inn = [(m, *v) for m, v in tokens.items() if v[0] > 0]
    if not out and lamports < -DUST_LAMPORTS:
        out = [(SOL, lamports, 9, None)]
    if not inn and lamports > DUST_LAMPORTS:
        inn = [(SOL, lamports, 9, None)]
    if len(out) != 1 or len(inn) != 1:
        return None
    (pm, praw, pdec, pprog), (rm, rraw, rdec, rprog) = out[0], inn[0]
    paid, ok1 = _amount(pm, praw, pdec, pprog, controls, at)
    got_, ok2 = _amount(rm, rraw, rdec, rprog, controls, at)
    return {"signature": signature, "block_time": iso(at), "wallet": wallet, "tagged": tagged,
            "paid": {"mint": pm, "amount": round(paid, 9)}, "received": {"mint": rm, "amount": round(got_, 9)},
            "multiplier_known": ok1 and ok2}


def _page_signatures(rpc, before):
    """[(signature, tagged)], next cursor."""
    if before in SEEDS:
        i = SEEDS.index(before) + 1
        chunk = SEEDS[i:i + PAGE]
        return [(s, False) for s in chunk], (chunk[-1] if i + PAGE < len(SEEDS) else None)
    opts = {"limit": PAGE, "commitment": "confirmed"}
    if before:
        opts["before"] = before
    raw = rpc("getSignaturesForAddress", [MARKER, opts])
    if not isinstance(raw, list):
        raise ValueError("bad signature list")
    ok = [(r["signature"], True) for r in raw if isinstance(r, dict) and r.get("err") is None and r.get("signature")]
    if len(raw) >= PAGE:
        return ok, raw[-1]["signature"]
    fill = SEEDS[:PAGE - len(ok)]
    return ok + [(s, False) for s in fill], (fill[-1] if fill and len(fill) < len(SEEDS) else None)


def _transactions(rpc, sigs, state):
    cache = state.setdefault("tx", {})
    missing = [s for s in sigs if s not in cache]

    def one(sig):
        try:
            return sig, rpc("getTransaction", [sig, {"encoding": "jsonParsed", "commitment": "confirmed",
                                                     "maxSupportedTransactionVersion": 0}])
        except Exception:
            return sig, None
    if missing:
        with ThreadPoolExecutor(max_workers=min(13, len(missing))) as pool:
            for sig, tx in pool.map(one, missing):
                if tx:
                    with _LOCK:
                        if len(cache) >= TX_CACHE:
                            cache.clear()
                        cache[sig] = tx
    return {s: cache.get(s) for s in sigs}


def _controls(rpc, mints, state, now):
    cache = state.setdefault("controls", {})
    stale = [m for m in mints if now - cache.get(m, (0, None))[0] > CONTROLS_TTL]
    if stale:
        try:
            value = ((rpc("getMultipleAccounts", [stale, {"encoding": "jsonParsed", "commitment": "confirmed"}]) or {})
                     .get("value")) or []
        except Exception:
            value = []
        for i, m in enumerate(stale):
            if i < len(value):
                cache[m] = (now, parse_mint_controls(value[i]))
    return {m: cache[m][1] for m in mints if m in cache}


def respond(query_string, now, rpc, state, seed_rows=None):
    """GET /api/swaps[?before=<signature>] -> (status, headers, body). seed_rows: {signature: row} shipped with the site."""
    seed_rows = seed_rows or {}
    try:
        params = parse_qsl(query_string or "", keep_blank_values=True, strict_parsing=True, max_num_fields=1)
    except ValueError:
        params = None
    if params is None or (params and (params[0][0] != "before" or not _SIG.fullmatch(params[0][1]))):
        return response(400, {"error": "bad cursor"})
    before = params[0][1] if params else None
    pages = state.setdefault("pages", {})
    hit = pages.get(before)
    if hit and now - hit[0] < PAGE_TTL:
        return response(200, hit[1])
    degraded = False
    try:
        sigs, nxt = _page_signatures(rpc, before)
    except Exception:
        if before is not None and before not in SEEDS:
            return response(502, {"error": "Solana RPC unavailable"})
        # Solana did not answer: still list the shipped seed swaps, flagged, and retry sooner
        i = SEEDS.index(before) + 1 if before else 0
        sigs, nxt, degraded = [(s, False) for s in SEEDS[i:i + PAGE]], (SEEDS[i + PAGE - 1] if i + PAGE < len(SEEDS) else None), True
    known = {s: seed_rows[s] for s, tagged in sigs if not tagged and s in seed_rows}
    txs = _transactions(rpc, [s for s, _ in sigs if s not in known], state) if not degraded else {}
    mints = sorted({b.get("mint") for tx in txs.values() if tx
                    for b in ((tx.get("meta") or {}).get("postTokenBalances") or []) + ((tx.get("meta") or {}).get("preTokenBalances") or [])
                    if b.get("programId") == TOKEN_2022 and b.get("mint")})
    controls = _controls(rpc, mints, state, now) if mints else {}
    rows = [r for r in (known.get(s) or parse_swap(s, txs.get(s), controls, tagged) for s, tagged in sigs) if r]
    body = {"marker": MARKER, "swaps": rows, "next": nxt, "fetched_at": iso(now), "degraded": degraded}
    if degraded:
        return response(200, body, ttl=15)
    pages[before] = (now, body)
    if len(pages) > 50:
        pages.clear()
    return response(200, body)


def rpc_over(urls, timeout=4):
    """An rpc(method, params) that tries each URL in turn (public RPCs rate-limit shared IPs)."""
    from urllib.request import Request, urlopen

    def rpc(method, params):
        last = None
        for url in urls:
            try:
                request = Request(url, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
                                  headers={"Content-Type": "application/json", "User-Agent": "underlay-feed/1"})
                with urlopen(request, timeout=timeout) as upstream:
                    data = json.loads(upstream.read().decode("utf-8"))
                if isinstance(data, dict) and "error" not in data:
                    return data.get("result")
                last = RuntimeError("rpc error")
            except Exception as exc:  # next URL
                last = exc
        raise last or RuntimeError("no rpc")
    return rpc


PUBLIC_RPCS = ("https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write the seed rows (swaps made before the marker) as a JSON list.")
    parser.add_argument("--seed-out", required=True)
    args = parser.parse_args(argv)
    rpc, state = rpc_over(PUBLIC_RPCS, timeout=20), {}
    txs = _transactions(rpc, list(SEEDS), state)
    if any(not txs.get(s) for s in SEEDS):
        raise SystemExit("a seed transaction was not found")
    mints = sorted({b["mint"] for tx in txs.values() for b in (tx["meta"].get("postTokenBalances") or []) +
                    (tx["meta"].get("preTokenBalances") or []) if b.get("programId") == TOKEN_2022})
    import time
    controls = _controls(rpc, mints, state, time.time())
    rows = [parse_swap(s, txs[s], controls, False) for s in SEEDS]
    if any(r is None or not r["multiplier_known"] for r in rows):
        raise SystemExit("a seed swap did not parse cleanly")
    with open(args.seed_out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(len(rows), "seed rows ->", args.seed_out)


if __name__ == "__main__":
    main()
