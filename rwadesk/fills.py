"""Grade real swaps: what a fill paid per share against CoinGecko's perp index and the pool's 1-second candles.

For each transaction signature: the owner's token balance changes (Solana RPC getTransaction), shares at the mint
multiplier in force at the block time, the fill price per share, and its cost against
(a) the site's perp-index reference built from /derivatives?rwa_ids= fetched right after the swap, and
(b) the token's top token/USDC pool: the last 1-second candle before the fill and the first one after
    (/onchain/networks/solana/pools/{pool}/ohlcv/second, priced in USDC with currency=token: the USD variant carries
    GeckoTerminal's own USDC price, seen at 0.993-0.998 on 2026-12-04, while fills are in USDC). Candle prices are per
    unscaled token unit (GeckoTerminal amounts equal raw / 10^decimals), so they are converted to per share with the
    mint multiplier like every other price on the site.
Output: derived numbers per fill (costs, shares, the fill and reference prices, timings); no raw API responses.
"""
import argparse
import json
import time
from datetime import datetime, timezone

from .common import read_json, utc_now
from .http import USDC, RateLimitedHttpClient
from .mint import parse_mint_controls
from .model import share_conversion
from .reference import build_reference
from .fetch import PERP_FIELDS

CANDLE_WINDOW = 600  # seconds searched on each side of the fill


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def owner_deltas(tx, owner):
    """Raw token balance change per mint for accounts owned by `owner` (Token and Token-2022 alike)."""
    meta = tx.get("meta") or {}
    out = {}
    for sign, key in ((-1, "preTokenBalances"), (1, "postTokenBalances")):
        for row in meta.get(key) or []:
            if row.get("owner") != owner:
                continue
            amount = row.get("uiTokenAmount") or {}
            mint = row["mint"]
            delta, _ = out.get(mint, (0, None))
            out[mint] = (delta + sign * int(amount.get("amount") or 0), amount.get("decimals"))
    return {m: v for m, v in out.items() if v[0] != 0}


def legs(deltas, tokens):
    """Classify the swap: buy (USDC -> token), sell (token -> USDC) or switch (token -> token)."""
    usdc = deltas.get(USDC, (0, 6))[0] / 1e6
    ours = {m: v for m, v in deltas.items() if m in tokens}
    gained = [m for m, v in ours.items() if v[0] > 0]
    lost = [m for m, v in ours.items() if v[0] < 0]
    if usdc < 0 and len(gained) == 1 and not lost:
        return "buy", gained[0], None, -usdc
    if usdc > 0 and len(lost) == 1 and not gained:
        return "sell", lost[0], None, usdc
    if len(lost) == 1 and len(gained) == 1:
        return "switch", lost[0], gained[0], None
    return None, None, None, None


def shares_of(raw, decimals, controls, at_epoch):
    conv = share_conversion(None, None, controls, at_epoch)
    if not conv["multiplier_known"] or decimals is None:
        return None, None
    return abs(raw) / 10 ** decimals * conv["share_multiplier"], conv["share_multiplier"]


def candle_around(candles, at_epoch):
    """Last candle strictly before the fill second and first strictly after, within CANDLE_WINDOW."""
    before = [c for c in candles if at_epoch - CANDLE_WINDOW <= c[0] < at_epoch]
    after = [c for c in candles if at_epoch < c[0] <= at_epoch + CANDLE_WINDOW]
    return (max(before, key=lambda c: c[0]) if before else None,
            min(after, key=lambda c: c[0]) if after else None)


def cost(side, paid_per_share, against):
    if not paid_per_share or not against:
        return None
    return paid_per_share / against - 1 if side == "buy" else 1 - paid_per_share / against


def grade(signature, tx, owner, tokens, controls, references, candles):
    """tokens: {mint: universe token + rwa_id}; references: {rwa_id: build_reference output};
    candles: {mint: (pool, [[ts, o, h, l, c, v], ...])}."""
    at = tx.get("blockTime")
    record = {"signature": signature, "block_time": iso(at) if at else None, "status": "not graded"}
    if (tx.get("meta") or {}).get("err") is not None:
        record["status"] = "transaction failed"
        return record
    deltas = owner_deltas(tx, owner)
    side, mint, other, usdc = legs(deltas, tokens)
    if side is None:
        record["status"] = "not a single swap between USDC and a covered token"
        return record
    t = tokens[mint]
    ref = references.get(t["rwa_id"]) or {}
    shares, multiplier = shares_of(deltas[mint][0], deltas[mint][1], controls.get(mint) or {}, at)
    record.update(status="graded", side=side, rwa_id=t["rwa_id"], symbol=t.get("symbol"), issuer=t.get("issuer"),
                  mint=mint, shares=shares, multiplier=multiplier, usdc=usdc,
                  reference_price=ref.get("price"), reference_quality=ref.get("quality"),
                  reference_venue_count=ref.get("venue_count"),
                  index_minutes_from_fill=None)
    if ref.get("age_minutes") is not None and ref.get("fetched_at") and at:
        index_time = datetime.fromisoformat(ref["fetched_at"].replace("Z", "+00:00")).timestamp() - ref["age_minutes"] * 60
        record["index_minutes_from_fill"] = (index_time - at) / 60
    if side == "switch":
        t2 = tokens[other]
        shares2, multiplier2 = shares_of(deltas[other][0], deltas[other][1], controls.get(other) or {}, at)
        same = t2["rwa_id"] == t["rwa_id"]
        record.update(to_symbol=t2.get("symbol"), to_issuer=t2.get("issuer"), to_mint=other, to_shares=shares2,
                      to_multiplier=multiplier2,
                      # Same stock: value out vs value in at one reference is the share ratio.
                      cost_vs_index_pct=(1 - shares2 / shares) if same and shares and shares2 else None)
        return record
    price = usdc / shares if shares else None
    record.update(price_per_share=price, cost_vs_index_pct=cost(side, price, ref.get("price")))
    pool, rows = candles.get(mint, (None, []))
    before, after = candle_around(rows, at) if at else (None, None)
    conv = lambda c: share_conversion(c[4], ref.get("price"), controls.get(mint) or {}, at)["per_share_price"] if c else None
    record.update(pool=pool,
                  pool_before_price=conv(before), pool_before_seconds=(at - before[0]) if before else None,
                  pool_after_price=conv(after), pool_after_seconds=(after[0] - at) if after else None,
                  cost_vs_pool_before_pct=cost(side, price, conv(before)))
    return record


def fetch_inputs(client, signatures, owner, universe, sleep=time.sleep):
    """Live reads for grade(): transactions, mint controls, the reference right now, top pools and candles."""
    tokens = {tok["mint"]: dict(tok, rwa_id=r["id"]) for r in universe["rwas"] for tok in r.get("solana_tokens", [])}
    rwas = {r["id"]: r for r in universe["rwas"]}
    txs = {}
    for sig in signatures:
        for attempt in range(3):  # a public RPC sometimes answers null for a just-confirmed transaction
            status, data = client.rpc_call("getTransaction", [sig, {"encoding": "jsonParsed", "commitment": "confirmed",
                                                                     "maxSupportedTransactionVersion": 1}])
            txs[sig] = (data or {}).get("result") if status == 200 else None
            if txs[sig] or attempt == 2:
                break
            sleep(3)
    involved = sorted({m for sig, tx in txs.items() if tx for m in owner_deltas(tx, owner) if m in tokens})
    controls = {}
    if involved:
        status, data = client.rpc(involved)
        accounts = ((data or {}).get("result") or {}).get("value") or [] if status == 200 else []
        controls = {m: parse_mint_controls(accounts[i] if i < len(accounts) else None) for i, m in enumerate(involved)}
    ids = sorted({tokens[m]["rwa_id"] for m in involved})
    rows, fetched_at = {}, None
    if ids:
        for page in range(1, 30):
            status, data = client.cg("/derivatives", rwa_ids=",".join(ids), per_page=250, page=page)
            fetched_at = utc_now()
            if status != 200 or not isinstance(data, list):
                break
            for row in data:
                rows.setdefault(row.get("rwa_id"), []).append({k: row.get(k) for k in PERP_FIELDS})
            if len(data) < 250:
                break
    references = {}
    for rid in ids:
        ref = build_reference(rwas[rid], rows.get(rid, []), fetched_at)
        references[rid] = dict(ref, fetched_at=fetched_at)
    candles = {}
    if involved:
        status, data = client.cg(f"/onchain/networks/solana/tokens/multi/{','.join(involved)}", include="top_pools")
        top = {}
        for row in (data or {}).get("data", []) if status == 200 else []:
            pools = ((row.get("relationships") or {}).get("top_pools") or {}).get("data") or []
            top[(row.get("attributes") or {}).get("address")] = [p["id"].split("_", 1)[1] for p in pools[:3]]
        for m in involved:
            ats = [tx["blockTime"] for tx in txs.values() if tx and tx.get("blockTime") and m in owner_deltas(tx, owner)]
            if not ats:
                continue
            for pool in top.get(m, []):  # the first top pool that pairs the token with USDC
                status, data = client.cg(f"/onchain/networks/solana/pools/{pool}/ohlcv/second", aggregate=1, limit=1000,
                                         before_timestamp=max(ats) + CANDLE_WINDOW, currency="token", token=m)
                meta = (data or {}).get("meta") or {} if status == 200 else {}
                if (meta.get("base") or {}).get("address") == m and (meta.get("quote") or {}).get("address") == USDC:
                    candles[m] = (pool, ((data or {}).get("data") or {}).get("attributes", {}).get("ohlcv_list") or [])
                    break
    return txs, tokens, controls, references, candles


def run(client, signatures, owner, universe):
    txs, tokens, controls, references, candles = fetch_inputs(client, signatures, owner, universe)
    out = []
    for sig in signatures:
        if not txs.get(sig):
            out.append({"signature": sig, "status": "transaction not found"})
            continue
        out.append(grade(sig, txs[sig], owner, tokens, controls, references, candles))
    return out


def new_signatures(client, owner, seen):
    status, data = client.rpc_call("getSignaturesForAddress", [owner, {"limit": 20, "commitment": "confirmed"}])
    rows = (data or {}).get("result") or [] if status == 200 else []
    return [r["signature"] for r in reversed(rows) if r.get("err") is None and r["signature"] not in seen]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="the wallet that made the swaps (public address)")
    parser.add_argument("--universe", required=True)
    parser.add_argument("--out", required=True, help="JSON lines, one graded fill per line (appended)")
    parser.add_argument("--sig", nargs="*", default=[], help="grade these signatures now")
    parser.add_argument("--watch-until", help="UTC; poll the owner's new transactions and grade each within ~2 min")
    parser.add_argument("--settle", type=int, default=60, help="seconds to wait after a new swap before grading")
    args = parser.parse_args(argv)
    universe = read_json(args.universe)
    client = RateLimitedHttpClient(cg_call_cap=400)

    def emit(records):
        with open(args.out, "a", encoding="utf-8") as fh:
            for r in records:
                fh.write(json.dumps(r, sort_keys=True) + "\n")
                print(json.dumps({k: r.get(k) for k in ("signature", "status", "side", "symbol", "issuer",
                                                        "cost_vs_index_pct", "cost_vs_pool_before_pct")}), flush=True)
    if args.sig:
        emit(run(client, args.sig, args.owner, universe))
    if args.watch_until:
        until = datetime.fromisoformat(args.watch_until.replace("Z", "+00:00")).timestamp()
        seen = set(new_signatures(client, args.owner, set()))  # history before the watch is not graded
        print(f"{utc_now()} watching {args.owner} ({len(seen)} earlier transactions skipped)", flush=True)
        while time.time() < until:
            fresh = new_signatures(client, args.owner, seen)
            if fresh:
                time.sleep(args.settle)
                seen.update(fresh)
                emit(run(client, fresh, args.owner, universe))
            time.sleep(15)
        print(f"{utc_now()} watch done", flush=True)


if __name__ == "__main__":
    main()
