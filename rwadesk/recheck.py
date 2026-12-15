"""Independent offline replay. Deliberately imports neither model nor reference."""

import argparse
from collections import Counter
from datetime import datetime
import math
import re
from statistics import median

from .calendar import session_at
from .common import read_json, write_json


def numeric(value, default=None):
    try:
        value = float(value)
        return value if math.isfinite(value) else default
    except (ValueError, TypeError, OverflowError):
        return default


def middle(values):
    values = [v for v in values if v is not None]
    return median(values) if values else None


def quantile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    p = (len(ordered) - 1) * q
    i = math.floor(p)
    return ordered[i] + (ordered[min(i + 1, len(ordered) - 1)] - ordered[i]) * (p - i)


def clean(value):
    return re.sub("[^A-Z0-9]", "", str(value or "").upper())


def replay_reference(rwa, rows, fetched_at):
    now = datetime.fromisoformat(fetched_at.replace("Z", "+00:00")).timestamp()
    exclusions = {re.sub(r"\d+$", "", clean(t.get("symbol"))) for t in rwa.get("solana_tokens", [])}
    exclusions = {s for s in exclusions if len(s) >= 4 and s != clean(rwa.get("symbol"))}
    candidates, dropped, chosen = [], [], {}
    for row in rows:
        trade_time = numeric(row.get("last_traded_at"))
        age = now - trade_time if trade_time is not None else None
        v = {"market": row.get("market") or "Unknown venue", "symbol": row.get("symbol") or "—",
             "index": numeric(row.get("index")), "price": numeric(row.get("price")),
             "basis": numeric(row.get("basis")), "funding_rate": row.get("funding_rate"),
             "open_interest": numeric(row.get("open_interest")), "age_seconds": age}
        if row.get("contract_type") != "perpetual":
            reason = "not perpetual"
        elif row.get("expired_at"):
            reason = "expired"
        elif not v["index"] or v["index"] < 0:
            reason = "no positive index"
        elif age is None or age < 0 or age > 7200:
            reason = "stale or invalid trade time"
        elif any(s in clean(row.get("symbol")) for s in exclusions):
            reason = "perp on tokenized asset"
        else:
            reason = None
        if reason:
            dropped.append(dict(v, reason=reason))
        else:
            candidates.append(v)
    for v in sorted(candidates, key=lambda x: (x["age_seconds"], -(x["open_interest"] or 0))):
        if v["market"] in chosen:
            dropped.append(dict(v, reason="duplicate venue contract"))
        else:
            chosen[v["market"]] = v
    first = middle([v["index"] for v in chosen.values()])
    kept = []
    for v in chosen.values():
        if first and abs(v["index"] / first - 1) > .05 + 1e-12:
            dropped.append(dict(v, reason="index more than 5% from first median"))
        else:
            kept.append(dict(v, reason="kept"))
    price = middle([v["index"] for v in kept])
    spread = (max(v["index"] for v in kept) - min(v["index"] for v in kept)) / price if price else None
    values = [v["index"] for v in kept]
    iqr = (quantile(values, .75) - quantile(values, .25)) / price if price else None
    quality = "weak"
    if len(kept) >= 2 and iqr <= .01 + 1e-12:
        quality = "ok"
    elif len(kept) == 1 and (kept[0]["open_interest"] or 0) >= 1e6:
        quality = "single venue"
    return {"price": price, "first_median": first, "venue_count": len(kept), "venue_spread": spread, "venue_iqr": iqr,
            "age_minutes": middle([v["age_seconds"] / 60 for v in kept]),
            "quality": quality, "kept": kept, "dropped": dropped,
            "hedge": {"total_open_interest_usd": sum(v["open_interest"] or 0 for v in kept),
                      "open_interest_complete": all(v["open_interest"] is not None for v in kept),
                      "median_basis": middle([v["basis"] for v in kept]),
                      "funding": [{"market": v["market"], "symbol": v["symbol"], "funding_rate": v["funding_rate"]}
                                  for v in kept]}}


def replay_token(rwa, token, snapshot, ref):
    mint = token["mint"]
    data = snapshot.get("tokens", {}).get(mint) or {}
    ctrl = snapshot.get("mint_controls", {}).get(mint) or {}
    price = numeric(data.get("price_usd"))
    reserve = numeric(data.get("total_reserve_in_usd"), 0)
    volume = numeric(data.get("volume_usd_h24"), 0)
    scale = ctrl.get("scaled_ui_amount") or {}
    raw_multiplier = scale.get("multiplier")
    when = scale.get("new_multiplier_effective_timestamp")
    if scale.get("new_multiplier") is not None and type(when) is int and \
            when <= datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00")).timestamp():
        raw_multiplier = scale.get("new_multiplier")
    multiplier = numeric(raw_multiplier, 1 if not scale else None)
    known = ctrl.get("status") == "ok" and multiplier is not None and multiplier > 0
    effective = multiplier if known else 1
    per_share = price / effective if price is not None else None
    flag = None
    reference = ref["price"]
    if price and reference and known and abs(per_share / reference - 1) > .10 + 1e-12 and abs(price / reference - 1) <= .10 + 1e-12:
        per_share, flag = price, "price source already applies the multiplier"
    ratio = per_share / reference if per_share is not None and reference else None
    reason = None
    if rwa["id"].endswith("-pre-ipo"):
        reason = "pre-IPO, no exchange price"
    elif not per_share or per_share <= 0:
        reason = "no positive token price"
    elif not reference:
        reason = "no fresh reference"
    elif not known:
        reason = "multiplier unknown"
    elif rwa.get("asset_type") in ("commodity", "gold") and abs(ratio * 31.1035 - 1) <= .05 + 1e-12:
        reason = "priced per gram"
    elif abs(ratio - 1) > .10 + 1e-12:
        candidate = max(ratio, 1 / ratio)
        k = round(candidate)
        reason = (f"looks like a share split or ratio ({'x' + str(k) if ratio >= 1 else '1/' + str(k)})"
                  if k >= 2 and abs(candidate / k - 1) <= .05 + 1e-12 else "unit or reference mismatch beyond ±10%")
    comparable = reason is None
    tradeable = bool(price and price > 0 and reserve >= 5000)
    scope = bool(tradeable and reserve >= 25000 and volume > 0 and comparable and ref["quality"] in ("ok", "single venue"))
    source = snapshot.get("jupiter", {}).get(mint) or {}
    decimals = numeric(source.get("decimals"), numeric(data.get("decimals")))
    ladder = []
    for raw in source.get("quotes", []):
        cost = None
        a, b = numeric(raw.get("in_amount")), numeric(raw.get("out_amount"))
        if raw.get("status") in (200, "ok") and a and b and a > 0 and b > 0 and decimals is not None \
                and decimals.is_integer() and 0 <= decimals <= 30 and comparable:
            shares = (a if raw["side"] == "sell" else b) / 10 ** int(decimals) * effective
            dollars = (b if raw["side"] == "sell" else a) / 1e6
            cost = 1 - dollars / (shares * reference) if raw["side"] == "sell" else dollars / (shares * reference) - 1
        ladder.append({"size": numeric(raw.get("size_usd")), "side": raw.get("side"), "cost": cost})
    index_time = (datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00")).timestamp()
                  - ref["age_minutes"] * 60 if ref.get("age_minutes") is not None else None)
    skew_minutes = []
    for raw in source.get("quotes", []):
        a, b = numeric(raw.get("in_amount")), numeric(raw.get("out_amount"))
        if index_time is not None and raw.get("at") and raw.get("status") in (200, "ok") and a and b and a > 0 and b > 0:
            when = datetime.fromisoformat(raw["at"].replace("Z", "+00:00")).timestamp()
            skew_minutes.append(abs(when - index_time) / 60)
    capacity, capacity_status = None, "unavailable"
    recorded = snapshot.get("exit_bisect", {}).get(mint)
    if comparable and recorded is not None:
        capacity = numeric(recorded if isinstance(recorded, (float, int)) else recorded.get("largest_sale_within_1pct_usd"))
        capacity_status = "bracket" if isinstance(recorded, (float, int)) else recorded.get("status", "bracket")
    elif comparable:
        prev = None
        for rung in sorted([q for q in ladder if q["side"] == "sell" and q["size"]], key=lambda q: q["size"]):
            if rung["cost"] is None or rung["cost"] > .01 + 1e-12:
                if prev:
                    capacity = (prev["size"] + (rung["size"] - prev["size"]) * (.01 - prev["cost"]) / (rung["cost"] - prev["cost"])
                                if rung["cost"] is not None else prev["size"])
                    capacity_status = "interpolated" if rung["cost"] is not None else "route bound"
                else:
                    capacity_status = "under $1k" if rung["size"] == 1000 else "below first rung"
                break
            prev = rung
        else:
            if prev:
                capacity, capacity_status = prev["size"], "at least"
    if not comparable:
        capacity_status = "not comparable"
    costs = {side: next((q["cost"] for q in ladder if q["side"] == side and q["size"] == 10000), None)
             for side in ("buy", "sell")}
    sell_1k = next((q["cost"] for q in ladder if q["side"] == "sell" and q["size"] == 1000), None)
    buy_1k = next((q["cost"] for q in ladder if q["side"] == "buy" and q["size"] == 1000), None)
    # Written separately from the model: quotes over 30 min from the index time, or an index over 60 min old,
    # keep a token out of the headline.
    if scope and ((skew_minutes and middle(skew_minutes) > 30) or (ref.get("age_minutes") or 0) > 60):
        scope = False
    entry = snapshot.get("depth", {}).get(token.get("coin_id")) or {}
    depths = []
    if not entry.get("mint") or entry["mint"].upper() == mint.upper():
        for row in entry.get("tickers", []):
            base = row.get("base")
            if base is None:
                base = entry.get("mint", "")
            if str(base).upper() != mint.upper() or row.get("is_stale") or row.get("is_anomaly"):
                continue
            value = numeric(row.get("cost_to_move_down_usd"))
            if value is not None and value >= 0:
                depths.append(value)
    return {"multiplier": multiplier if known else None, "multiplier_known": known,
            "share_multiplier": effective, "per_share_price": per_share, "multiplier_flag": flag,
            "raw_ratio": price / reference if price is not None and reference else None,
            "ratio": ratio, "gap_pct": ratio - 1 if comparable else None,
            "comparable": comparable, "not_comparable_reason": reason, "tradeable": tradeable, "in_scope": scope,
            "reference_price": reference, "reference_venue_count": ref["venue_count"], "reference_quality": ref["quality"], "reference_age_min": ref.get("age_minutes"),
            "largest_sale_within_1pct_usd": capacity, "sale_capacity": {"status": capacity_status},
            "buy_10k_cost_pct": costs["buy"], "sell_10k_cost_pct": costs["sell"],
            "exec_sell_1k_pct": -sell_1k if sell_1k is not None else None,
            "exec_buy_1k_pct": buy_1k,
            "exec_mid_gap_pct": (buy_1k - sell_1k) / 2 if buy_1k is not None and sell_1k is not None else None,
            "round_trip_10k_pct": costs["buy"] + costs["sell"] if all(v is not None for v in costs.values()) else None,
            "quote_index_skew_min": middle(skew_minutes),
            "depth": {"down_usd": math.fsum(depths) if depths else None},
            "session": session_at(snapshot["fetched_at"], rwa.get("asset_type"))}


def replay_alternative(rwa, snapshot, reference):
    recorded = snapshot.get("oracles", {})
    source, multiplier = None, None
    gold = rwa.get("asset_type") in ("commodity", "gold")
    if gold:
        source, multiplier = recorded.get("gold"), 1
        if source and reference and abs(31.1035 * reference / source["raw_price"] - 1) <= .05 + 1e-12:
            return None
    else:
        for t in rwa.get("solana_tokens", []):
            candidate = recorded.get("tokens", {}).get(t["mint"])
            controls = snapshot.get("mint_controls", {}).get(t["mint"], {})
            scale = controls.get("scaled_ui_amount") or {}
            selected = scale.get("multiplier", 1 if not scale else None)
            effective = scale.get("new_multiplier_effective_timestamp")
            now = datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00")).timestamp()
            if type(effective) is int and effective <= now and scale.get("new_multiplier") is not None:
                selected = scale["new_multiplier"]
            selected = numeric(selected)
            if candidate and controls.get("status") == "ok" and selected and selected > 0:
                source, multiplier = candidate, selected
                break
    if not source or not multiplier:
        return None
    from datetime import timezone
    try:
        when = datetime.fromtimestamp(source["unix_timestamp"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None
    now = datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00")).timestamp()
    age = (now - source["unix_timestamp"]) / 60
    stale = not -5 <= age <= 1560
    price = source["raw_price"] / multiplier
    return {"source": "Pyth XAU/USD (onchain)" if gold else "Kamino onchain stock price",
            "account": source["account"], "symbol": source["symbol"], "price_per_share": price,
            "raw_price": source["raw_price"], "multiplier": multiplier,
            "unit": "per_troy_ounce" if gold else "per_raw_unit_assumed", "published_at": when,
            "age_minutes": age, "stale": stale, "gap_pct": None if stale or not reference else price / reference - 1}


def recheck(snapshot, universe, derived):
    mismatches, checks = [], 0
    def compare(path, expected, actual):
        nonlocal checks
        if isinstance(expected, dict):
            if not isinstance(actual, dict):
                mismatches.append(f"{path}: expected object")
                return
            for k, v in expected.items():
                if k not in actual:
                    mismatches.append(f"{path}.{k}: missing")
                else:
                    compare(f"{path}.{k}", v, actual[k])
            return
        if isinstance(expected, list):
            if not isinstance(actual, list) or len(expected) != len(actual):
                mismatches.append(f"{path}: list length mismatch")
                return
            for i, (a, b) in enumerate(zip(expected, actual)):
                compare(f"{path}[{i}]", a, b)
            return
        checks += 1
        if isinstance(expected, float):
            equal = isinstance(actual, (float, int)) and not isinstance(actual, bool) and math.isfinite(actual) \
                    and math.isclose(expected, actual, rel_tol=1e-9, abs_tol=0)
        else:
            equal = type(expected) is type(actual) and expected == actual
        if not equal:
            mismatches.append(f"{path}: expected {expected!r}, got {actual!r}")
    actual_tokens = {t["mint"]: t for t in derived.get("tokens", [])}
    actual_rwas = {r["id"]: r for r in derived.get("rwas", [])}
    tokens, spreads, reference_ages = [], [], []
    expected_mints = [t["mint"] for r in universe["rwas"] for t in r.get("solana_tokens", [])]
    compare("token mints", sorted(expected_mints), sorted(t["mint"] for t in derived.get("tokens", [])))
    compare("RWA ids", sorted(r["id"] for r in universe["rwas"]), sorted(r["id"] for r in derived.get("rwas", [])))
    compare("fetched_at", snapshot["fetched_at"], derived.get("fetched_at"))
    for rwa in universe["rwas"]:
        ref = replay_reference(rwa, snapshot.get("perps", {}).get(rwa["id"], []), snapshot["fetched_at"])
        actual = actual_rwas.get(rwa["id"], {})
        compare(f"rwa.{rwa['id']}.reference", ref, actual.get("reference"))
        compare(f"rwa.{rwa['id']}.hedge", ref["hedge"], actual.get("hedge"))
        alt = replay_alternative(rwa, snapshot, ref["price"])
        compare(f"rwa.{rwa['id']}.alt_reference", alt, actual.get("alt_reference"))
        these = []
        for token in rwa.get("solana_tokens", []):
            calculated = replay_token(rwa, token, snapshot, ref)
            calculated["alt_reference"] = alt
            compare(f"token.{token['mint']}", calculated, actual_tokens.get(token["mint"]))
            these.append(dict(calculated, issuer=token.get("issuer") or "Unknown issuer"))
            tokens.append(calculated)
        eligible = [t for t in these if t["in_scope"]]
        if eligible:
            reference_ages.append(ref["age_minutes"])
        pairs = [abs(a["gap_pct"] - b["gap_pct"]) for i, a in enumerate(eligible) for b in eligible[i + 1:]
                 if a["issuer"] != b["issuer"]]
        spread = max(pairs) if pairs else None
        spreads.append(spread)
        compare(f"rwa.{rwa['id']}.comparison.gap_spread", spread, actual.get("comparison", {}).get("gap_spread"))
    scope = [t for t in tokens if t["in_scope"]]
    gaps = [t["gap_pct"] for t in scope]
    caps = [t["largest_sale_within_1pct_usd"] for t in scope if t["largest_sale_within_1pct_usd"] is not None]
    excluded = [t for t in tokens if t["tradeable"] and not t["comparable"]]
    expected = {"scope_n": len(scope), "over_1pct_n": sum(abs(g) > .01 + 1e-12 for g in gaps),
                "sell_10k_over_1pct_n": sum(t["sell_10k_cost_pct"] is None or t["sell_10k_cost_pct"] > .01 + 1e-12 for t in scope),
                "sell_10k_no_route_n": sum(t["sell_10k_cost_pct"] is None for t in scope),
                "median_sell_10k_pct": middle([t["sell_10k_cost_pct"] for t in scope]),
                "median_buy_10k_pct": middle([t["buy_10k_cost_pct"] for t in scope]),
                "median_round_trip_10k_pct": middle([t["round_trip_10k_pct"] for t in scope]),
                "median_reference_age_min": middle(reference_ages),
                "median_depth_down_usd": middle([t["depth"]["down_usd"] for t in scope]),
                "median_quote_index_skew_min": middle([t["quote_index_skew_min"] for t in scope]),
                "p90_quote_index_skew_min": quantile([t["quote_index_skew_min"] for t in scope
                                                      if t["quote_index_skew_min"] is not None], .9),
                "depth_known_n": len([t for t in scope if t["depth"]["down_usd"] is not None]),
                "depth_10k_n": len([t for t in scope if (t["depth"]["down_usd"] or 0) >= 10000]),
                "depth_10k_confirmed_n": len([t for t in scope if (t["depth"]["down_usd"] or 0) >= 10000
                                              and t["sell_10k_cost_pct"] is not None
                                              and t["sell_10k_cost_pct"] <= .02 + 1e-12]),
                "last_trade_holds_1k_n": sum(
                    t["gap_pct"] > .01 + 1e-12 and t["exec_sell_1k_pct"] is not None and t["exec_sell_1k_pct"] > .01 + 1e-12
                    or t["gap_pct"] < -.01 - 1e-12 and t["exec_buy_1k_pct"] is not None and t["exec_buy_1k_pct"] < -.01 - 1e-12
                    for t in scope),
                "median_gap": middle(gaps), "p10_gap": quantile(gaps, .1), "p90_gap": quantile(gaps, .9),
                "median_abs_gap": middle([abs(g) for g in gaps]), "p90_abs_gap": quantile([abs(g) for g in gaps], .9),
                "median_largest_sale_within_1pct_usd": middle(caps), "sale_capacity_n": len(caps),
                "sale_under_1k_n": sum(t["sale_capacity"]["status"] == "under $1k" for t in scope),
                "issuer_pairs_apart_n": sum((v or 0) > .005 + 1e-12 for v in spreads),
                "not_comparable_n": len(excluded),
                "not_comparable_reasons": dict(sorted(Counter(t["not_comparable_reason"] for t in excluded).items())),
                "fetched_at": snapshot["fetched_at"], "session": session_at(snapshot["fetched_at"])}
    compare("headline", expected, derived.get("headline"))
    # Reason maps must have exactly the independently observed categories.
    compare("headline.reason_keys", sorted(expected["not_comparable_reasons"]),
            sorted(derived.get("headline", {}).get("not_comparable_reasons", {})))
    return mismatches, checks


def summary(mismatches, checks):
    """The file rwadesk.export reads before it publishes anything."""
    return {"checks": checks, "mismatches": len(mismatches), "status": "FAIL" if mismatches else "PASS"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "universe", "derived"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--out", default=None, help="write the summary json (checks, mismatches, status) here")
    args = parser.parse_args(argv)
    mismatches, checks = recheck(read_json(args.snapshot), read_json(args.universe), read_json(args.derived))
    for message in mismatches:
        print(f"Mismatch: {message}")
    print(f"{'FAIL' if mismatches else 'PASS'} recheck: {checks} checks, {len(mismatches)} mismatches")
    if args.out:
        write_json(args.out, summary(mismatches, checks))
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
