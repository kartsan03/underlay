"""Recorder port with depth, mint controls, and reference-relative exit bisection."""

import argparse
import math
from pathlib import Path
import time

from .common import PERP_FIELDS, number, read_json, utc_now, write_json
from .http import CallCapReached, RateLimitedHttpClient, USDC
from .mint import parse_mint_controls
from .model import build, quote_cost
from .oracles import decode_reserve, decode_scope_chain, decode_pyth, published_at


def fetch_oracles(client, config=None):
    """Two batched RPC reads at most; persist decoded values only, including failure reasons."""
    config = config if config is not None else read_json(Path(__file__).with_name("oracle_sources.json"))
    reserves = config["reserves"]
    addresses = [r["account"] for r in reserves] + [config["gold"]["account"]]
    result = {"tokens": {}, "gold": None, "errors": []}
    def accounts(keys):
        status, response = client.rpc_call("getMultipleAccounts", [keys, {"encoding": "base64"}])
        rows = ((response or {}).get("result") or {}).get("value") or [] if status == 200 else []
        return {key: rows[i] if i < len(rows) else None for i, key in enumerate(keys)}
    first = accounts(addresses)
    decoded = []
    for row in reserves:
        reserve = decode_reserve(first.get(row["account"]), row["mint"])
        if isinstance(reserve, str):
            result["errors"].append({"account": row["account"], "reason": reserve})
        else:
            decoded.append((row, reserve))
    feeds = accounts(sorted({r["price_feed"] for _, r in decoded})) if decoded else {}
    for row, reserve in decoded:
        price = decode_scope_chain(feeds.get(reserve["price_feed"]), reserve["price_chain"])
        if isinstance(price, str) or not published_at(price["unix_timestamp"]):
            result["errors"].append({"account": row["account"], "reason": price if isinstance(price, str) else "invalid timestamp"})
            continue
        result["tokens"][row["mint"]] = dict(price, symbol=row["symbol"], account=reserve["price_feed"],
                                                 reserve_account=row["account"], reserve=reserve)
    gold = decode_pyth(first.get(config["gold"]["account"]))
    if isinstance(gold, str) or not published_at(gold["unix_timestamp"]):
        result["errors"].append({"account": config["gold"]["account"], "reason": gold if isinstance(gold, str) else "invalid timestamp"})
    elif gold["verification"] != "Full":
        result["errors"].append({"account": config["gold"]["account"], "reason": "partial verification"})
    else:
        result["gold"] = dict(gold, account=config["gold"]["account"], symbol="XAU/USD")
    return result


def quote(client, mint, price, decimals, side, size):
    if side == "sell":
        status, data = client.jup_quote(mint, USDC, max(1, int(size / price * 10 ** decimals)))
    else:
        status, data = client.jup_quote(USDC, mint, int(size * 1e6))
    ok = status == 200 and isinstance(data, dict) and data.get("outAmount") and data.get("inAmount")
    return {"side": side, "size_usd": size, "status": status,
            "out_amount": data.get("outAmount") if ok else None,
            "in_amount": data.get("inAmount") if ok else None,
            "price_impact_pct": data.get("priceImpactPct") if ok else None,
            "route": [h.get("swapInfo", {}).get("label") for h in data.get("routePlan", [])] if ok else [],
            "error": None if ok else "no route at this size", "at": utc_now()}


def bisect_exit_ladder(client, token, source, max_quotes=5):
    """Adapt LTVProof's geometric bisection to <=1% cost vs the perp reference.

    Failed routes form an upper bound. Never claim capacity beyond the first
    failing rung, even if a larger rung happens to recover.
    """
    rows = sorted([q for q in token["ladder"] if q["side"] == "sell"], key=lambda q: q["size_usd"])
    result = {"largest_sale_within_1pct_usd": None, "lower_usd": None, "upper_usd": None,
              "status": "unavailable", "quotes": []}
    if not rows:
        return result
    def passes(row):
        return row["cost_pct"] is not None and row["cost_pct"] <= .01 + 1e-12
    if not passes(rows[0]):
        return dict(result, upper_usd=rows[0]["size_usd"], status="under $1k")
    lo, hi = rows[-1]["size_usd"], None
    for previous, current in zip(rows, rows[1:]):
        if not passes(current):
            lo, hi = previous["size_usd"], current["size_usd"]
            break
    if hi is None:
        return dict(result, largest_sale_within_1pct_usd=lo, lower_usd=lo, status="at least")
    for _ in range(min(5, max_quotes)):
        if hi / lo <= 1.05:
            break
        size = float(round(math.sqrt(lo * hi)))
        if not lo < size < hi:
            break
        row = quote(client, token["mint"], source["price_used"], source["decimals"], "sell", size)
        result["quotes"].append(row)
        cost = quote_cost(row, source["decimals"], token["share_multiplier"], token["reference_price"])
        if passes(cost):
            lo = size
        else:
            hi = size
    return dict(result, largest_sale_within_1pct_usd=lo, lower_usd=lo, upper_usd=hi, status="bracket")


def fetch_snapshot(universe, client, *, no_jupiter=False, no_depth=False, no_rpc=False, fetched_at=None):
    started = time.monotonic()
    rwas = universe["rwas"]
    ids = [r["id"] for r in rwas]
    tokens = {t["mint"]: t for r in rwas for t in r.get("solana_tokens", [])}
    mints = sorted(tokens)
    snapshot = {"fetched_at": fetched_at or utc_now(), "universe_built_at": universe["built_at"],
                "rwa_count": len(ids), "mint_count": len(mints), "rwas_market": {}, "tokens": {},
                "perps": {}, "jupiter": {}, "depth": {}, "mint_controls": {}, "exit_bisect": {}, "errors": []}
    def cg(path, **params):
        status, data = client.cg(path, **params)
        if status != 200:
            snapshot["errors"].append({"stage": path.split("/")[1], "status": status})
            return None
        return data
    def fetch_tokens():
        fresh = {}
        for offset in range(0, len(mints), 50):
            data = cg(f"/onchain/networks/solana/tokens/multi/{','.join(mints[offset:offset + 50])}",
                      include="top_pools")
            snapshot["fetched_at"] = fetched_at or utc_now()
            for row in (data or {}).get("data", []):
                attrs = row.get("attributes") or {}
                pools = ((row.get("relationships") or {}).get("top_pools") or {}).get("data") or []
                fresh[attrs.get("address")] = {
                    "price_usd": attrs.get("price_usd"), "decimals": attrs.get("decimals"),
                    "total_reserve_in_usd": attrs.get("total_reserve_in_usd"),
                    "volume_usd_h24": (attrs.get("volume_usd") or {}).get("h24"),
                    "market_cap_usd": attrs.get("market_cap_usd"), "fdv_usd": attrs.get("fdv_usd"),
                    "top_pools": [p.get("id") for p in pools[:3]]}
            snapshot["tokens"] = fresh
    try:
        for page in range(1, 40):
            data = cg("/rwas/markets", per_page=250, page=page)
            snapshot["fetched_at"] = fetched_at or utc_now()
            if not isinstance(data, list):
                break
            for row in data:
                if row.get("id") in ids:
                    snapshot["rwas_market"][row["id"]] = row.get("tokenized_market_data")
            if len(data) < 250:
                break
        fetch_tokens()
        tradeable = [m for m in mints if number(snapshot["tokens"].get(m, {}).get("price_usd"), 0) > 0
                     and number(snapshot["tokens"].get(m, {}).get("total_reserve_in_usd"), 0) >= 5000]
        if not no_depth:
            for mint in tradeable:
                coin_id = tokens[mint].get("coin_id")
                if not coin_id or coin_id in snapshot["depth"]:
                    continue
                entry = {"mint": mint, "tickers": []}
                for page in range(1, 4):
                    data = cg(f"/coins/{coin_id}/tickers", depth="true", page=page)
                    rows = (data or {}).get("tickers") or []
                    entry["tickers"].extend(row for row in rows if str(row.get("base", "")).upper() == mint.upper())
                    if len(rows) < 100:
                        break
                snapshot["depth"][coin_id] = entry
        if not no_rpc:
            for offset in range(0, len(tradeable), 10):
                batch = tradeable[offset:offset + 10]
                status, data = client.rpc(batch)
                accounts = ((data or {}).get("result") or {}).get("value") or []
                for i, mint in enumerate(batch):
                    snapshot["mint_controls"][mint] = parse_mint_controls(accounts[i] if status == 200 and i < len(accounts) else None)
        if not no_jupiter:
            snapshot["quotes_started_at"] = utc_now()
            # Size the ladder from the initial token fetch; keep price_used for bisection.
            for mint in mints:
                market = snapshot["tokens"].get(mint) or {}
                price = number(market.get("price_usd"), 0)
                reserve = number(market.get("total_reserve_in_usd"), 0)
                decimals = number(market.get("decimals"))
                if price <= 0 or reserve < 1000 or decimals is None or not 0 <= decimals <= 30 or not decimals.is_integer():
                    continue
                decimals = int(decimals)
                sizes = [1000] + ([10000, 50000, 100000] if reserve >= 5000 else [])
                if reserve >= 500000:
                    sizes += [250000, 1000000]
                rows = [quote(client, mint, price, decimals, "sell", size) for size in sizes]
                rows.insert(1, quote(client, mint, price, decimals, "buy", 1000))
                if reserve >= 5000:
                    rows.append(quote(client, mint, price, decimals, "buy", 10000))
                snapshot["jupiter"][mint] = {"price_used": price, "decimals": decimals, "quotes": rows}
            snapshot["quotes_finished_at"] = utc_now()
            fetch_tokens()
        for offset in range(0, len(ids), 50):
            for page in range(1, 30):
                data = cg("/derivatives", rwa_ids=",".join(ids[offset:offset + 50]), per_page=250, page=page)
                snapshot["fetched_at"] = fetched_at or utc_now()
                if not isinstance(data, list):
                    break
                for row in data:
                    snapshot["perps"].setdefault(row.get("rwa_id"), []).append({k: row.get(k) for k in PERP_FIELDS})
                if len(data) < 250:
                    break
        snapshot["fetched_at"] = fetched_at or utc_now()
        if not no_rpc:
            snapshot["oracles"] = fetch_oracles(client)
            snapshot["fetched_at"] = fetched_at or utc_now()
        if not no_jupiter:
            preliminary = build(snapshot, universe)
            resized = False
            for token in preliminary["tokens"]:
                source = snapshot["jupiter"].get(token["mint"])
                if token["multiplier_flag"] and source:
                    price = token["price_usd"] * token["share_multiplier"]
                    snapshot["jupiter"][token["mint"]] = {
                        "price_used": price, "decimals": source["decimals"], "resized_for_multiplier": True,
                        "quotes": [quote(client, token["mint"], price, source["decimals"], q["side"], q["size_usd"])
                                   for q in source["quotes"]]}
                    resized = True
            if resized:
                preliminary = build(snapshot, universe)
            for token in preliminary["tokens"]:
                if token["in_scope"] and token["mint"] in snapshot["jupiter"]:
                    snapshot["exit_bisect"][token["mint"]] = bisect_exit_ladder(
                        client, token, snapshot["jupiter"][token["mint"]])
    except CallCapReached:
        snapshot["stopped_reason"] = "coingecko_call_cap_reached"
    snapshot["finished_at"] = utc_now()
    snapshot["calls"] = dict(client.calls)
    snapshot["seconds"] = round(time.monotonic() - started, 1)
    return snapshot


def fatal_errors(snapshot):
    """Core stages only. A failed tickers call leaves that token's depth unknown (null), not the run."""
    return [e for e in snapshot.get("errors", []) if e.get("stage") != "coins"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cg-call-cap", type=int, default=1500)
    for name in ("jupiter", "depth", "rpc"):
        parser.add_argument(f"--no-{name}", action="store_true")
    args = parser.parse_args(argv)
    result = fetch_snapshot(read_json(args.universe), RateLimitedHttpClient(cg_call_cap=args.cg_call_cap),
                            no_jupiter=args.no_jupiter, no_depth=args.no_depth, no_rpc=args.no_rpc)
    write_json(args.out, result)
    print(f"Fetch: {len(result['tokens'])} tokens; calls={result['calls']} -> {args.out}")
    if result.get("stopped_reason"):
        print("Stopped: CoinGecko run call cap reached; partial snapshot saved")
        return 1
    if fatal_errors(result):
        print("Stopped: provider errors; partial snapshot saved")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
