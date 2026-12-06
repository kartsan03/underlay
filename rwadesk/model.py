"""Pure snapshot model. All *_pct values are fractions, not percentage points."""

import argparse
from collections import Counter
import copy
import math

from .calendar import session_at
from .common import med, number, percentile, read_json, timestamp, write_json
from .reference import build_reference
from .oracles import published_at


def multiplier_in_force(scaled, at_epoch):
    """The scheduled newMultiplier once its effective time has passed, else the current one."""
    effective = scaled.get("new_multiplier_effective_timestamp")
    if scaled.get("new_multiplier") is not None and isinstance(effective, int) and at_epoch is not None \
            and effective <= at_epoch:
        return scaled.get("new_multiplier")
    return scaled.get("multiplier")


def share_conversion(price, reference, controls, at_epoch=None):
    """Return the per-share price; fills always use the mint multiplier in force."""
    scaled = controls.get("scaled_ui_amount") or {}
    multiplier = number(multiplier_in_force(scaled, at_epoch), 1 if not scaled else None)
    known = controls.get("status") == "ok" and multiplier is not None and multiplier > 0
    effective = multiplier if known else 1
    flag = None
    converted = price / effective if price is not None else None
    if price and reference and known and abs(converted / reference - 1) > .10 + 1e-12 \
            and abs(price / reference - 1) <= .10 + 1e-12:
        converted = price
        flag = "price source already applies the multiplier"
    return {"multiplier": multiplier if known else None, "share_multiplier": effective,
            "multiplier_known": known, "per_share_price": converted, "multiplier_flag": flag}


def comparability(rwa, price, reference, units_known=True):
    ratio = price / reference if price is not None and reference and reference > 0 else None
    if rwa["id"].endswith("-pre-ipo"):
        return False, "pre-IPO, no exchange price", ratio
    if price is None or price <= 0:
        return False, "no positive token price", ratio
    if not reference:
        return False, "no fresh reference", ratio
    if not units_known:
        return False, "multiplier unknown", ratio
    if rwa.get("asset_type") in ("commodity", "gold") and abs(ratio * 31.1035 - 1) <= .05 + 1e-12:
        return False, "priced per gram", ratio
    if abs(ratio - 1) > .10 + 1e-12:
        candidate = ratio if ratio >= 1 else 1 / ratio
        k = round(candidate)
        if k >= 2 and abs(candidate / k - 1) <= .05 + 1e-12:
            factor = f"x{k}" if ratio >= 1 else f"1/{k}"
            return False, f"looks like a share split or ratio ({factor})", ratio
        return False, "unit or reference mismatch beyond ±10%", ratio
    return True, None, ratio


def token_depth(mint, entry):
    """Both full tickers and recorder-filtered rows are supported.

    The latter omit base: their envelope mint attests that fetch filtered base.
    Never accept an unscoped row with no base and no matching envelope.
    """
    pools = []
    if not entry or (entry.get("mint") and entry["mint"].upper() != mint.upper()):
        return {"down_usd": None, "up_usd": None, "pools": []}
    for row in entry.get("tickers", []):
        base = row.get("base")
        if base is not None and str(base).upper() != mint.upper():
            continue
        if base is None and entry.get("mint", "").upper() != mint.upper():
            continue
        if row.get("is_stale") or row.get("is_anomaly"):
            continue
        market = row.get("market")
        market_id = row.get("market_id")
        if isinstance(market, dict):
            market_id = market.get("identifier")
            market = market.get("name")
        def nonnegative(key):
            value = number(row.get(key))
            return value if value is not None and value >= 0 else None
        pools.append({"market": market or market_id or "Unknown pool", "market_id": market_id,
                      "target": row.get("target"),
                      "down_usd": nonnegative("cost_to_move_down_usd"),
                      "up_usd": nonnegative("cost_to_move_up_usd")})
    def total(key):
        vals = [p[key] for p in pools if p[key] is not None and p[key] >= 0]
        return math.fsum(vals) if vals else None
    return {"down_usd": total("down_usd"), "up_usd": total("up_usd"), "pools": pools,
            "complete": bool(pools) and all(p["down_usd"] is not None and p["up_usd"] is not None
                                             for p in pools)}


def quote_cost(quote, decimals, share_multiplier, reference, comparable=True):
    """A quote's cost relative to the reference, with token amounts in shares."""
    result = {"side": quote.get("side"), "size_usd": number(quote.get("size_usd")),
              "status": "no route at this size", "cost_pct": None,
              "shares": None, "cash_usd": None, "at": quote.get("at")}
    incoming, outgoing = number(quote.get("in_amount")), number(quote.get("out_amount"))
    if quote.get("status") not in (200, "ok") or not incoming or not outgoing or outgoing <= 0:
        return result
    if decimals is None or not 0 <= decimals <= 30 or incoming <= 0:
        return result
    sell = quote.get("side") == "sell"
    shares = (incoming if sell else outgoing) / 10 ** decimals * share_multiplier
    cash = (outgoing if sell else incoming) / 1e6
    result.update(status="ok" if comparable and reference else "not comparable", shares=shares, cash_usd=cash)
    if comparable and reference and shares > 0:
        result["cost_pct"] = 1 - cash / (shares * reference) if sell else cash / (shares * reference) - 1
    return result


def sale_capacity(ladder, bisect=None):
    """First crossing only; no-route is a failing rung, never bridged by interpolation."""
    if bisect is not None:
        if isinstance(bisect, (int, float)):
            bisect = {"largest_sale_within_1pct_usd": bisect, "status": "bracket"}
        return {"largest_sale_within_1pct_usd": number(bisect.get("largest_sale_within_1pct_usd")),
                "method": "quoted bisection", "status": bisect.get("status", "bracket"),
                "lower_usd": number(bisect.get("lower_usd")), "upper_usd": number(bisect.get("upper_usd"))}
    rows = sorted([q for q in ladder if q["side"] == "sell" and q.get("size_usd")],
                  key=lambda q: q["size_usd"])
    empty = {"largest_sale_within_1pct_usd": None, "method": "ladder estimate",
             "status": "unavailable", "lower_usd": None, "upper_usd": None}
    if not rows or rows[0]["status"] == "not comparable":
        return empty
    previous = None
    for row in rows:
        cost = row.get("cost_pct")
        if cost is None or cost > .01 + 1e-12:
            if previous is None:
                return dict(empty, status="under $1k" if row["size_usd"] == 1000 else "below first rung",
                            upper_usd=row["size_usd"])
            lo, hi = previous["size_usd"], row["size_usd"]
            # Only interpolate successful fills. A no-route provides a bound only.
            value = (lo + (hi - lo) * (.01 - previous["cost_pct"]) / (cost - previous["cost_pct"])
                     if cost is not None else lo)
            return dict(empty, largest_sale_within_1pct_usd=value, lower_usd=lo, upper_usd=hi,
                        status="interpolated" if cost is not None else "route bound")
        previous = row
    return dict(empty, largest_sale_within_1pct_usd=previous["size_usd"],
                lower_usd=previous["size_usd"], status="at least")


def comparison(tokens):
    rows = [{"mint": t["mint"], "symbol": t["symbol"], "issuer": t["issuer"],
             "gap_pct": t["gap_pct"], "buy_10k_cost_pct": t["buy_10k_cost_pct"],
             "sell_10k_cost_pct": t["sell_10k_cost_pct"], "in_scope": t["in_scope"]}
            for t in tokens if t["tradeable"] and t["comparable"]]
    # Issuer gap spread only between headline-scope tokens: thin pools carry stale prices.
    scoped = [r for r in rows if r["in_scope"]]
    pairs = [abs(a["gap_pct"] - b["gap_pct"]) for i, a in enumerate(scoped) for b in scoped[i + 1:]
             if a["issuer"] != b["issuer"]]
    def best(key):
        available = [r for r in rows if r[key] is not None]
        return min(available, key=lambda r: r[key]) if available else None
    return {"issuers": rows, "gap_spread": max(pairs) if pairs else None,
            "cheapest_buy_10k": best("buy_10k_cost_pct"), "best_sell_10k": best("sell_10k_cost_pct")}


def headlines(tokens, rwas, fetched_at):
    scope = [t for t in tokens if t["in_scope"]]
    assets = {t["rwa_id"] for t in scope}
    gaps = [t["gap_pct"] for t in scope]
    caps = [t["largest_sale_within_1pct_usd"] for t in scope
            if t["largest_sale_within_1pct_usd"] is not None]
    excluded = [t for t in tokens if t["tradeable"] and not t["comparable"]]
    return {"scope_n": len(scope), "over_1pct_n": sum(abs(g) > .01 + 1e-12 for g in gaps),
            "sell_10k_over_1pct_n": sum(t["sell_10k_cost_pct"] is None or t["sell_10k_cost_pct"] > .01 + 1e-12 for t in scope),
            "sell_10k_no_route_n": sum(t["sell_10k_cost_pct"] is None for t in scope),
            "median_sell_10k_pct": med([t["sell_10k_cost_pct"] for t in scope]),
            "median_buy_10k_pct": med([t["buy_10k_cost_pct"] for t in scope]),
            "median_round_trip_10k_pct": med([t["round_trip_10k_pct"] for t in scope]),
            "median_reference_age_min": med([r["reference"]["age_minutes"] for r in rwas if r["id"] in assets]),
            "median_depth_down_usd": med([t["depth"]["down_usd"] for t in scope]),
            "median_quote_index_skew_min": med([t["quote_index_skew_min"] for t in scope]),
            "p90_quote_index_skew_min": percentile([t["quote_index_skew_min"] for t in scope
                                                    if t["quote_index_skew_min"] is not None], .9),
            "depth_known_n": sum(t["depth"]["down_usd"] is not None for t in scope),
            "depth_10k_n": sum(t["depth"]["down_usd"] is not None and t["depth"]["down_usd"] >= 10000 for t in scope),
            "depth_10k_confirmed_n": sum(
                t["depth"]["down_usd"] is not None and t["depth"]["down_usd"] >= 10000
                and t["sell_10k_cost_pct"] is not None and t["sell_10k_cost_pct"] <= .02 + 1e-12 for t in scope),
            "last_trade_holds_1k_n": sum(
                t["gap_pct"] > .01 + 1e-12 and t["exec_sell_1k_pct"] is not None and t["exec_sell_1k_pct"] > .01 + 1e-12
                or t["gap_pct"] < -.01 - 1e-12 and t["exec_buy_1k_pct"] is not None and t["exec_buy_1k_pct"] < -.01 - 1e-12
                for t in scope),
            "median_gap": med(gaps), "p10_gap": percentile(gaps, .1), "p90_gap": percentile(gaps, .9),
            "median_abs_gap": med([abs(g) for g in gaps]),
            "p90_abs_gap": percentile([abs(g) for g in gaps], .9),
            "median_largest_sale_within_1pct_usd": med(caps), "sale_capacity_n": len(caps),
            "sale_under_1k_n": sum(t["sale_capacity"]["status"] == "under $1k" for t in scope),
            "issuer_pairs_apart_n": sum((r["comparison"]["gap_spread"] or 0) > .005 + 1e-12 for r in rwas),
            "not_comparable_n": len(excluded),
            "not_comparable_reasons": dict(sorted(Counter(t["not_comparable_reason"] for t in excluded).items())),
            "fetched_at": fetched_at, "session": session_at(fetched_at)}


MAX_QUOTE_INDEX_SKEW_MIN = 30
MAX_REFERENCE_AGE_MIN = 60


def alternative_reference(rwa, snapshot, reference):
    oracles = snapshot.get("oracles") or {}
    source, multiplier = None, None
    gold = rwa.get("asset_type") in ("commodity", "gold")
    if gold:
        source = oracles.get("gold")
        multiplier = 1
        # The existing gold rule flags grams against an ounce reference. Do not mix units.
        if source and reference and abs(reference / source["raw_price"] * 31.1035 - 1) <= .05 + 1e-12:
            return None
    else:
        for token in rwa.get("solana_tokens", []):
            candidate = oracles.get("tokens", {}).get(token["mint"])
            if candidate:
                controls = snapshot.get("mint_controls", {}).get(token["mint"], {})
                conversion = share_conversion(None, None, controls, timestamp(snapshot["fetched_at"]).timestamp())
                if conversion["multiplier_known"]:
                    source, multiplier = candidate, conversion["share_multiplier"]
                    break
    if not source or not multiplier:
        return None
    when = published_at(source["unix_timestamp"])
    if not when:
        return None
    age = (timestamp(snapshot["fetched_at"]).timestamp() - source["unix_timestamp"]) / 60
    stale = age > 26 * 60 or age < -5  # a few minutes of clock skew is not stale
    price = source["raw_price"] / multiplier
    return {"source": "Pyth XAU/USD (onchain)" if gold else "Kamino onchain stock price",
            "account": source["account"], "symbol": source["symbol"], "price_per_share": price,
            "raw_price": source["raw_price"], "multiplier": multiplier,
            "unit": "per_troy_ounce" if gold else "per_raw_unit_assumed", "published_at": when,
            "age_minutes": age, "stale": stale,
            "gap_pct": price / reference - 1 if reference and not stale else None}


def build(snapshot, universe):
    fetched_at = snapshot["fetched_at"]
    quote_window = ({"start": snapshot["quotes_started_at"], "end": snapshot["finished_at"]}
                    if snapshot.get("quotes_started_at") and snapshot.get("finished_at") else None)
    snapshot_epoch = timestamp(fetched_at).timestamp()
    tokens, rwas = [], []
    for rwa in universe["rwas"]:
        reference = build_reference(rwa, snapshot.get("perps", {}).get(rwa["id"], []), fetched_at)
        these = []
        for token in rwa.get("solana_tokens", []):
            mint = token["mint"]
            market = snapshot.get("tokens", {}).get(mint) or {}
            price = number(market.get("price_usd"))
            reserve = number(market.get("total_reserve_in_usd"), 0)
            volume = number(market.get("volume_usd_h24"), 0)
            controls = snapshot.get("mint_controls", {}).get(mint) or {"status": "unknown"}
            conversion = share_conversion(price, reference["price"], controls, snapshot_epoch)
            comparable, reason, ratio = comparability(rwa, conversion["per_share_price"], reference["price"],
                                                       conversion["multiplier_known"])
            tradeable = bool(price and price > 0 and reserve >= 5000)
            scope = (tradeable and reserve >= 25000 and volume > 0 and comparable
                     and reference["quality"] in ("ok", "single venue"))
            source = snapshot.get("jupiter", {}).get(mint) or {}
            decimals = number(source.get("decimals"), number(market.get("decimals")))
            decimals = int(decimals) if decimals is not None and decimals.is_integer() else None
            ladder = [quote_cost(q, decimals, conversion["share_multiplier"], reference["price"], comparable)
                      for q in source.get("quotes", [])]
            recorded_bisect = snapshot.get("exit_bisect", {}).get(mint)
            capacity = sale_capacity(ladder, recorded_bisect) if comparable else {
                "largest_sale_within_1pct_usd": None, "method": "ladder estimate", "status": "not comparable",
                "lower_usd": None, "upper_usd": None}
            if isinstance(recorded_bisect, dict):
                ladder += [dict(quote_cost(q, decimals, conversion["share_multiplier"], reference["price"], comparable),
                                refine=True) for q in recorded_bisect.get("quotes", [])]
            def cost(side, size=10000):
                return next((q["cost_pct"] for q in ladder if q["side"] == side and q["size_usd"] == size), None)
            sell_1k, buy_1k = cost("sell", 1000), cost("buy", 1000)
            # Minutes between each answered ladder quote and the index's own time (median trade time of its venues).
            index_time = (snapshot_epoch - reference["age_minutes"] * 60
                          if reference.get("age_minutes") is not None else None)
            skews = [abs(timestamp(q["at"]).timestamp() - index_time) / 60 for q in source.get("quotes", [])
                     if index_time is not None and q.get("at") and q.get("status") in (200, "ok")
                     and (number(q.get("in_amount")) or 0) > 0 and (number(q.get("out_amount")) or 0) > 0]
            # Freshness: a quote ladder far from the index time, or an old index, stays out of the headline.
            if scope and ((skews and med(skews) > MAX_QUOTE_INDEX_SKEW_MIN)
                          or (reference.get("age_minutes") or 0) > MAX_REFERENCE_AGE_MIN):
                scope = False
            sell_10k, buy_10k = cost("sell"), cost("buy")
            result = {"mint": mint, "coin_id": token.get("coin_id"), "symbol": token.get("symbol") or "—",
                      "issuer": token.get("issuer") or "Unknown issuer", "rwa_id": rwa["id"],
                      "asset": rwa.get("name") or rwa["id"], "asset_type": rwa.get("asset_type"), "decimals": decimals,
                      "price_usd": price, "last_trade_raw_price": price, "reserve_usd": reserve, "volume_24h_usd": volume, **conversion,
                      "raw_ratio": price / reference["price"] if price is not None and reference["price"] else None,
                      "ratio": ratio, "comparable": comparable, "not_comparable_reason": reason,
                      "tradeable": tradeable, "in_scope": bool(scope),
                      "gap_pct": ratio - 1 if comparable else None,
                      "reference_price": reference["price"], "reference_quality": reference["quality"], "reference_age_min": reference.get("age_minutes"),
                      "reference_venue_count": reference["venue_count"],
                      "depth": token_depth(mint, snapshot.get("depth", {}).get(token.get("coin_id"))),
                      "ladder": ladder, "sale_capacity": capacity,
                      "largest_sale_within_1pct_usd": capacity["largest_sale_within_1pct_usd"],
                      "buy_10k_cost_pct": buy_10k, "sell_10k_cost_pct": sell_10k,
                      "exec_sell_1k_pct": -sell_1k if sell_1k is not None else None,
                      "exec_buy_1k_pct": buy_1k,
                      "exec_mid_gap_pct": (buy_1k - sell_1k) / 2 if buy_1k is not None and sell_1k is not None else None,
                      "round_trip_10k_pct": buy_10k + sell_10k if buy_10k is not None and sell_10k is not None else None,
                      "quote_index_skew_min": med(skews),
                      "controls": {k: controls.get(k) for k in (
                          "status", "program", "mint_authority", "freeze_authority", "permanent_delegate",
                          "pausable", "default_account_state", "transfer_fee", "transfer_hook",
                          "mint_close_authority", "scaled_ui_amount", "confidential_transfer", "controls")},
                      "session": session_at(fetched_at, rwa.get("asset_type"))}
            these.append(result)
            tokens.append(result)
        alt = alternative_reference(rwa, snapshot, reference["price"])
        for token_result in these:
            token_result["alt_reference"] = alt
        rwas.append({"id": rwa["id"], "name": rwa.get("name") or rwa["id"], "symbol": rwa.get("symbol"),
                     "asset_type": rwa.get("asset_type"), "reference": reference, "alt_reference": alt, "hedge": reference["hedge"],
                     "comparison": comparison(these), "mints": [t["mint"] for t in these],
                     "session": session_at(fetched_at, rwa.get("asset_type"))})
    return {"schema_version": 1, "fetched_at": fetched_at, "quote_window": quote_window,
            "headline": headlines(tokens, rwas, fetched_at),
            "tokens": tokens, "rwas": rwas,
            "notes": {"percentage_units": "fraction", "not_comparable_scope": "tradeable tokens",
                      "headline_assets": "stocks, ETFs and gold", "reference": "perp index median, not exchange quote",
                      "sale_median": "numeric capacities only; under-$1k and missing capacities excluded; estimates and lower bounds included",
                      "partial_snapshot": bool(snapshot.get("stopped_reason"))}}


def slim(derived):
    """Publish pruned token facts and aggregate reference evidence for tradeable assets."""
    result = copy.deepcopy(derived)
    for token in result["tokens"]:
        if not token["tradeable"]:
            identity = {k: token[k] for k in ("mint", "symbol", "issuer", "asset", "rwa_id", "asset_type")}
            token.clear()
            token.update(identity, tradeable=False)
            continue
        if "reserve_usd" in token:
            token["reserve_band"] = "$25k+" if token["reserve_usd"] >= 25000 else "$5k-$25k"
        if "volume_24h_usd" in token:
            token["traded_24h"] = token["volume_24h_usd"] > 0
        for key in ("price_usd", "reserve_usd", "volume_24h_usd"):
            token.pop(key, None)
    public = {t["rwa_id"] for t in result["tokens"] if t["tradeable"]}
    result["rwas"] = [r for r in result["rwas"] if r["id"] in public]
    for rwa in result["rwas"]:
        ref = rwa["reference"]
        for key in ("kept", "dropped"):
            if isinstance(ref[key], list):
                ref[key] = dict(sorted(Counter(row["reason"] for row in ref[key]).items()))
        for hedge in (ref["hedge"], rwa["hedge"]):
            if isinstance(hedge.get("funding"), list):
                hedge["funding_venue_count"] = len(hedge.pop("funding"))
    result.setdefault("notes", {})["slim"] = True
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot")
    parser.add_argument("--universe")
    parser.add_argument("--out")
    parser.add_argument("--slim", nargs=2, metavar=("IN", "OUT"))
    args = parser.parse_args(argv)
    if args.slim:
        if args.snapshot or args.universe or args.out:
            parser.error("--slim IN OUT is separate from snapshot modelling")
        write_json(args.slim[1], slim(read_json(args.slim[0])), compact=True)
        print(f"Slim derived -> {args.slim[1]}")
        return
    if not all((args.snapshot, args.universe, args.out)):
        parser.error("--snapshot, --universe and --out are required unless using --slim IN OUT")
    result = build(read_json(args.snapshot), read_json(args.universe))
    write_json(args.out, result)
    h = result["headline"]
    print(f"Model: {h['sell_10k_over_1pct_n']} of {h['scope_n']} cost >1% to sell $10k; derived -> {args.out}")


if __name__ == "__main__":
    main()
