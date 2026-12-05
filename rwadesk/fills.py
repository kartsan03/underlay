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

from .common import read_json, utc_now, timestamp
from .http import USDC, RateLimitedHttpClient
from .mint import parse_mint_controls
from .model import share_conversion, alternative_reference
from .reference import build_reference
from .fetch import PERP_FIELDS, fetch_oracles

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


def owner_balances(tx, owner, controls=None):
    """Aggregate all owner accounts, including created/closed accounts and zero balances."""
    result = {}
    for key, name in (("preTokenBalances", "before_raw"), ("postTokenBalances", "after_raw")):
        for row in (tx.get("meta") or {}).get(key) or []:
            if row.get("owner") != owner:
                continue
            amount = row.get("uiTokenAmount") or {}
            balance = result.setdefault(row["mint"], {"before_raw": 0, "after_raw": 0, "decimals": amount.get("decimals")})
            balance[name] += int(amount.get("amount") or 0)
    for mint, balance in result.items():
        for side in ("before", "after"):
            raw = balance[side + "_raw"]
            balance[side + "_raw"] = str(raw)
            balance[side + "_shares"] = shares_of(raw, balance["decimals"],
                {"status": "ok"} if mint == USDC else (controls or {}).get(mint, {}), tx.get("blockTime"))[0]
    return result


def recorded_proof(record, recorded_quote):
    """Keep derived proof fields, never a raw quote response or serialized transaction."""
    supplied = recorded_quote or {}
    q = supplied.get("quote") or supplied
    created = supplied.get("quoted_at") or supplied.get("created_at") or supplied.get("createdAt")
    signed = supplied.get("signed_at") or supplied.get("signedAt")
    def seconds(value):
        if isinstance(value, (int, float)):
            return value / 1000 if value > 1e11 else value
        return timestamp(value).timestamp()
    try:
        age = seconds(signed) - seconds(created) if signed is not None and created is not None else None
        if age is not None and age < 0:
            age = None
    except (ValueError, TypeError):
        age = None
    quoted = None
    try:
        amount = float(q.get("outAmount", q.get("out_amount")))
        quoted = amount / 1e6 if record["side"] == "sell" else amount / 10**record["output_decimals"] * record["output_multiplier"]
    except (TypeError, ValueError, KeyError, OverflowError):
        pass
    actual = record.get("usdc") if record["side"] == "sell" else record.get("to_shares", record.get("shares"))
    record.update(quote_age_at_signing_seconds=age, quoted_proceeds=quoted, actual_proceeds=actual,
                  actual_minus_quoted_proceeds=actual - quoted if actual is not None and quoted is not None else None,
                  proceeds_unit="USDC" if record["side"] == "sell" else "shares",
                  replay=[{"stage": "Quote", "details": {"quoted_at": created, "proceeds": quoted, "unit": "USDC" if record["side"] == "sell" else "shares"}},
                          {"stage": "Simulation", "details": {k: supplied["simulation"].get(k) for k in ("status", "error", "at")} if isinstance(supplied.get("simulation"), dict) else "not recorded"},
                          {"stage": "Signature", "details": {"signature": record["signature"], "block_time": record["block_time"], "status": record["status"]}}])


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


def grade(signature, tx, owner, tokens, controls, references, candles, recorded_quote=None, alt_references=None):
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
                  index_minutes_from_fill=None, balances={m: b for m, b in owner_balances(tx, owner, controls).items()
                    if m in (mint, other, USDC)}, markouts=[])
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
        record.update(output_decimals=deltas[other][1], output_multiplier=multiplier2)
        recorded_proof(record, recorded_quote)
        return record
    price = usdc / shares if shares else None
    alt = (alt_references or {}).get(t["rwa_id"]) or {}
    alt_price = alt.get("price_per_share") if not alt.get("stale") else None
    record.update(price_per_share=price, cost_vs_index_pct=cost(side, price, ref.get("price")),
                  alt_reference=alt or None, cost_vs_alt_pct=cost(side, price, alt_price),
                  output_decimals=deltas[mint][1], output_multiplier=multiplier)
    recorded_proof(record, recorded_quote)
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


def run(client, signatures, owner, universe, recorded_quotes=None):
    txs, tokens, controls, references, candles = fetch_inputs(client, signatures, owner, universe)
    alt = fetch_alt_references(client, universe, {rid: ref.get("price") for rid, ref in references.items()}) if references else {}
    out = []
    for sig in signatures:
        if not txs.get(sig):
            out.append({"signature": sig, "status": "transaction not found"})
            continue
        out.append(grade(sig, txs[sig], owner, tokens, controls, references, candles, (recorded_quotes or {}).get(sig), alt))
    return out


def fetch_alt_references(client, universe, references, clock=time.time):
    oracles = fetch_oracles(client)
    mints = sorted({t["mint"] for r in universe["rwas"] if r["id"] in references
                    for t in r.get("solana_tokens", []) if t["mint"] in oracles["tokens"]})
    controls = {}
    if mints:
        status, response = client.rpc(mints)
        accounts = ((response or {}).get("result") or {}).get("value") or [] if status == 200 else []
        controls = {m: parse_mint_controls(accounts[i] if i < len(accounts) else None) for i, m in enumerate(mints)}
    snap = {"oracles": oracles, "mint_controls": controls, "fetched_at": iso(clock())}
    return {r["id"]: alternative_reference(r, snap, references[r["id"]])
            for r in universe["rwas"] if r["id"] in references}


def sample_markouts(client, records, universe, clock=time.time):
    """One derivatives call per due horizon; records mutate with timestamped, explicitly late observations."""
    rwas = {r["id"]: r for r in universe["rwas"]}
    changed = {}
    for minutes in (1, 5, 30):
        now = clock()
        due = [r for r in records if r.get("status") == "graded" and r.get("block_time")
               and timestamp(r["block_time"]).timestamp() + minutes * 60 <= now
               and not any(m.get("minutes") == minutes for m in r.get("markouts", []))]
        if not due:
            continue
        ids = sorted({r["rwa_id"] for r in due})
        status, rows = client.cg("/derivatives", rwa_ids=",".join(ids), per_page=250)
        observed = iso(clock())
        refs = {rid: build_reference(rwas[rid], [v for v in rows if v.get("rwa_id") == rid], observed)
                for rid in ids} if status == 200 and isinstance(rows, list) else {}
        alt = fetch_alt_references(client, universe, {rid: ref["price"] for rid, ref in refs.items()}, clock=clock) if refs else {}
        for record in due:
            ref, other = refs.get(record["rwa_id"], {}), alt.get(record["rwa_id"]) or {}
            target = timestamp(record["block_time"]).timestamp() + minutes * 60
            other_price = other.get("price_per_share") if not other.get("stale") else None
            record.setdefault("markouts", []).append({"minutes": minutes, "target_at": iso(target),
                "observed_at": observed, "delay_seconds": timestamp(observed).timestamp() - target,
                "reference_price": ref.get("price"), "reference_quality": ref.get("quality"),
                "reference_age_minutes": ref.get("age_minutes"), "alt_price_per_share": other_price,
                "alt_reference": other or None,
                "cost_vs_reference_pct": cost(record["side"], record.get("price_per_share"), ref.get("price")),
                "cost_vs_alt_pct": cost(record["side"], record.get("price_per_share"), other_price),
                "status": "observed" if ref.get("price") else "reference unavailable"})
            changed[record["signature"]] = record
    return list(changed.values())


def watch(client, owner, universe, until, emit, *, records=None, settle=60, clock=time.time, sleep=time.sleep, recorded_quotes=None):
    """Poll signatures and markout deadlines together. Injectable wall clock for offline verification."""
    records = list(records or [])
    seen = set(new_signatures(client, owner, set()))
    seen.update(r["signature"] for r in records)
    pending = {}
    while clock() < until:
        for signature in new_signatures(client, owner, seen):
            seen.add(signature)
            pending[signature] = clock() + settle
        ready = [sig for sig, at in pending.items() if at <= clock()]
        if ready:
            graded = run(client, ready, owner, universe, recorded_quotes)
            records.extend(graded)
            emit(graded)
            for sig in ready:
                del pending[sig]
        changed = sample_markouts(client, records, universe, clock)
        if changed:
            emit(changed)
        deadlines = [timestamp(r["block_time"]).timestamp() + m * 60 for r in records if r.get("status") == "graded" and r.get("block_time")
                     for m in (1, 5, 30) if not any(x.get("minutes") == m for x in r.get("markouts", []))]
        next_at = min([until, clock() + 15] + list(pending.values()) + [at for at in deadlines if at > clock()])
        if next_at > clock():
            sleep(next_at - clock())
    return records


def new_signatures(client, owner, seen):
    status, data = client.rpc_call("getSignaturesForAddress", [owner, {"limit": 20, "commitment": "confirmed"}])
    rows = (data or {}).get("result") or [] if status == 200 else []
    return [r["signature"] for r in reversed(rows) if r.get("err") is None and r["signature"] not in seen]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="the wallet that made the swaps (public address)")
    parser.add_argument("--universe", required=True)
    parser.add_argument("--out", required=True, help="JSON lines, one graded fill per line (appended)")
    parser.add_argument("--quotes", help="JSON object keyed by signature: quote, quoted_at, signed_at, simulation")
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
    quotes = read_json(args.quotes) if args.quotes else {}
    records = run(client, args.sig, args.owner, universe, quotes) if args.sig else []
    if records:
        emit(records)
    if args.watch_until:
        until = timestamp(args.watch_until).timestamp()
        print(f"{utc_now()} watching {args.owner}", flush=True)
        watch(client, args.owner, universe, until, emit, records=records, settle=args.settle, recorded_quotes=quotes)
        print(f"{utc_now()} watch done", flush=True)


if __name__ == "__main__":
    main()
