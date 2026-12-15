"""Export derived numbers for the web app (web/public/data). Derived values only, never raw API payloads.

python3 -m rwadesk.export --derived data/derived/latest.json --study docs/study --panel <panel.json> \
    --fills docs/fills/fills.json --recheck data/recheck.json --out web/public/data

rwadesk.run writes data/recheck.json next to the derived file (or: python3 -m rwadesk.recheck ... --out data/recheck.json).
Export refuses to run without a passing recheck.
"""
import argparse
import json
import os
import re

from .common import med, read_json, write_json

THRESHOLD = .01
ISSUER_SHORT = {"Backpack Securities": "Backpack", "Ondo Finance": "Ondo", "Paxos Global": "Paxos",
                "MKS PAMP": "MKS PAMP", "Matrixdock": "Matrixdock", "Tether": "Tether", "xStocks": "xStocks",
                "Securitize": "Securitize"}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def display_symbol(sym, issuer=None):
    """xStocks tickers end in a lowercase x (NVDAx); everyone else is upper case (NFLX stays NFLX)."""
    sym = str(sym or "")
    if issuer in ("xStocks",) and sym.lower().endswith("x") and len(sym) > 2:
        return sym[:-1].upper() + "x"
    return sym.upper()


def r4(x, n=6):
    return None if x is None else round(float(x), n)


def powers(c):
    c = c or {}
    hook = (c.get("transfer_hook") or {}).get("program_id")
    fee = (c.get("transfer_fee") or {}).get("bps") or 0
    return {"known": c.get("status") == "ok", "program": c.get("program"),
            "freeze": bool(c.get("freeze_authority")), "pause": bool(c.get("pausable")),
            "move": bool(c.get("permanent_delegate")), "mint": bool(c.get("mint_authority")),
            "hook": bool(hook), "frozen_default": c.get("default_account_state") == "frozen",
            "fee_bps": fee, "scaled_ui": bool(c.get("scaled_ui_amount")),
            "authorities": {k: c.get(k) for k in ("mint_authority", "freeze_authority", "permanent_delegate")},
            "hook_program": hook, "pause_authority": (c.get("pausable") or {}).get("authority") if c.get("pausable") else None}


def ladder(t):
    out = {"sell": [], "buy": []}
    for r in t.get("ladder") or []:
        out[r["side"]].append({"usd": r["size_usd"], "cost": r4(r.get("cost_pct")), "ok": r.get("status") == "ok",
                               "status": r.get("status")})
    for k in out:
        out[k].sort(key=lambda r: r["usd"])
    return out


def token_row(t, history):
    cap = t.get("sale_capacity") or {}
    return {
        "mint": t["mint"], "symbol": display_symbol(t["symbol"], t["issuer"]), "issuer": ISSUER_SHORT.get(t["issuer"], t["issuer"]),
        "issuer_full": t["issuer"], "asset": t["asset"], "rwa_id": t["rwa_id"], "slug": slug(t["rwa_id"]),
        "type": t.get("asset_type"), "reference": r4(t.get("reference_price"), 4),
        "price": r4(t.get("per_share_price"), 4), "gap": r4(t.get("gap_pct")),
        "sell_1k": r4(t.get("exec_sell_1k_pct")), "buy_1k": r4(t.get("exec_buy_1k_pct")),
        "sell_10k": r4(t.get("sell_10k_cost_pct")), "buy_10k": r4(t.get("buy_10k_cost_pct")),
        "round_trip_10k": r4(t.get("round_trip_10k_pct")),
        "cap_1pct": t.get("largest_sale_within_1pct_usd"), "cap_status": cap.get("status"),
        "depth_down": r4((t.get("depth") or {}).get("down_usd"), 0), "reserve": r4(t.get("reserve_usd"), 0),
        "volume_24h": r4(t.get("volume_24h_usd"), 0), "multiplier": r4(t.get("share_multiplier") or t.get("multiplier"), 6),
        "multiplier_flag": t.get("multiplier_flag"), "ref_age_min": r4(t.get("reference_age_min"), 1),
        "ref_venues": t.get("reference_venue_count"), "powers": powers(t.get("controls")),
        "spark": history[::3] if history else [],
    }


def published_fills(doc):
    """Only graded swaps are published; failed, missing or unclassified transactions stay out.
    Accepts the bare list fills_to_json writes or the {"fills": [...]} file run.load_fills reads."""
    rows = doc.get("fills") if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise SystemExit("fills file must be a list of fills or {\"fills\": [...]}; refusing to export")
    return [f for f in rows if isinstance(f, dict) and f.get("status") == "graded"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--derived", required=True)
    ap.add_argument("--study", required=True)
    ap.add_argument("--panel", required=True, help="private 12-day panel from rwadesk.study panel")
    ap.add_argument("--fills", default=None)
    ap.add_argument("--recheck", required=True, help="recheck summary json (checks, mismatches) from rwadesk.run or rwadesk.recheck --out")
    ap.add_argument("--commit", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    if not os.path.exists(a.recheck):
        raise SystemExit(f"recheck file {a.recheck} not found; refusing to export")
    if a.fills and not os.path.exists(a.fills):
        raise SystemExit(f"fills file {a.fills} not found; refusing to export")
    recheck = read_json(a.recheck)
    if not isinstance(recheck, dict) or recheck.get("mismatches") or not recheck.get("checks"):
        raise SystemExit("recheck reported mismatches or no checks; refusing to export")
    d = read_json(a.derived)
    panel = read_json(a.panel)
    study = {n: read_json(os.path.join(a.study, f"{n}.json")) for n in
             ("series", "pairs", "issuers", "weekend-pooled", "weekend-1", "weekend-2")}
    chart_path = os.path.join(a.study, "weekend-chart.json")
    wchart = read_json(chart_path) if os.path.exists(chart_path) else None

    # per-mint 12-day history: [run index, sell_10k, cap]
    hist = {}
    for i, run in enumerate(panel):
        for t in run["tokens"]:
            hist.setdefault(t["mint"], []).append([i, r4(t["sell_10k"], 5), t["cap"]])
    times = [r["at"] for r in panel]
    sessions = [r["session"] for r in panel]

    scope = [t for t in d["tokens"] if t.get("in_scope")]
    tokens = [token_row(t, hist.get(t["mint"])) for t in scope]
    h = d["headline"]
    by_issuer = {}
    for t in tokens:
        by_issuer.setdefault(t["issuer"], []).append(t)

    os.makedirs(os.path.join(a.out, "assets"), exist_ok=True)
    rw = {r["id"]: r for r in d["rwas"]}
    assets = {}
    for t in tokens:
        assets.setdefault(t["rwa_id"], []).append(t)
    asset_index = []
    for rwa_id, ts in assets.items():
        r = rw.get(rwa_id, {})
        ref = r.get("reference") or {}
        alt = r.get("alt_reference") or None
        hedge = r.get("hedge") or {}
        ts_sorted = sorted(ts, key=lambda t: (t["sell_10k"] is None, t["sell_10k"] if t["sell_10k"] is not None else 9))
        full = []
        for t in ts_sorted:
            src = next(x for x in scope if x["mint"] == t["mint"])
            full.append({**{k: v for k, v in t.items() if k != "spark"}, "ladder": ladder(src),
                         "history": hist.get(t["mint"], []), "decimals": src.get("decimals"),
                         "capacity": src.get("sale_capacity"),
                         "pools": [{"market": p.get("market"), "down": r4(p.get("down_usd"), 0), "up": r4(p.get("up_usd"), 0)}
                                   for p in ((src.get("depth") or {}).get("pools") or [])][:8]})
        body = {"rwa_id": rwa_id, "slug": slug(rwa_id), "name": r.get("name") or ts[0]["asset"],
                "symbol": str(r.get("symbol") or "").upper(), "type": r.get("asset_type"), "session": r.get("session"),
                "reference": {"price": r4(ref.get("price"), 4), "venues": ref.get("venue_count"),
                              "age_min": r4(ref.get("age_minutes"), 1), "quality": ref.get("quality"),
                              "iqr": r4(ref.get("venue_iqr")),
                              "kept": [{"market": k.get("market"), "symbol": k.get("symbol"), "index": r4(k.get("index"), 4),
                                        "price": r4(k.get("price"), 4), "basis": r4(k.get("basis"), 4),
                                        "funding": r4(k.get("funding_rate"), 6), "oi": r4(k.get("open_interest"), 0),
                                        "age_s": k.get("age_seconds")} for k in (ref.get("kept") or [])][:40]},
                "onchain": None if not alt else {"source": alt.get("source"), "account": alt.get("account"),
                                                 "price": r4(alt.get("price_per_share"), 4), "gap": r4(alt.get("gap_pct")),
                                                 "age_min": r4(alt.get("age_minutes"), 1), "stale": alt.get("stale"),
                                                 "published_at": alt.get("published_at")},
                "hedge": {"oi_usd": r4(hedge.get("total_open_interest_usd"), 0), "median_basis": r4(hedge.get("median_basis"), 4)},
                "mints": full, "times": times, "sessions": sessions, "as_of": d["fetched_at"]}
        write_json(os.path.join(a.out, "assets", f"{slug(rwa_id)}.json"), body)
        asset_index.append({"slug": slug(rwa_id), "name": body["name"], "symbol": body["symbol"], "type": body["type"],
                            "mints": [t["symbol"] for t in ts_sorted], "issuers": sorted({t["issuer"] for t in ts})})

    meta = {
        "as_of": d["fetched_at"], "session": h.get("session"), "commit": a.commit,
        "recheck": recheck, "scope_n": h["scope_n"], "sell_10k_over_1pct_n": h["sell_10k_over_1pct_n"],
        "no_route_10k_n": h.get("sell_10k_no_route_n"), "under_1k_n": h.get("sale_under_1k_n"),
        "median_sell_10k": h["median_sell_10k_pct"], "median_buy_10k": h["median_buy_10k_pct"],
        "median_round_trip_10k": h["median_round_trip_10k_pct"], "median_cap": h["median_largest_sale_within_1pct_usd"],
        "median_ref_age_min": h.get("median_reference_age_min"), "depth_known_n": h.get("depth_known_n"),
        "runs": study["series"]["meta"]["runs"], "first": study["series"]["meta"]["first"],
        "last": study["series"]["meta"]["last"],
        "issuers": [{"issuer": k, "n": len(v), "median_sell_10k": med([t["sell_10k"] for t in v if t["sell_10k"] is not None]),
                     "over_1pct": sum(1 for t in v if t["sell_10k"] is not None and t["sell_10k"] > THRESHOLD),
                     "no_route": sum(1 for t in v if t["sell_10k"] is None)}
                    for k, v in sorted(by_issuer.items(), key=lambda kv: -len(kv[1]))],
    }
    write_json(os.path.join(a.out, "meta.json"), meta)
    write_json(os.path.join(a.out, "tokens.json"), {"times": times[::3], "tokens": tokens})
    write_json(os.path.join(a.out, "assets.json"), asset_index)
    write_json(os.path.join(a.out, "series.json"), study["series"])
    pairs = study["pairs"]
    for p in pairs["pairs"]:
        p["slug"] = slug(p["rwa_id"])
        for m in p["mints"]:
            m["symbol"] = display_symbol(m["symbol"], m["issuer"])
            m["issuer"] = ISSUER_SHORT.get(m["issuer"], m["issuer"])
    write_json(os.path.join(a.out, "pairs.json"), pairs)
    write_json(os.path.join(a.out, "issuers.json"), study["issuers"])
    wk = {"pooled": study["weekend-pooled"], "weekends": []}
    for n in ("weekend-1", "weekend-2"):
        w = study[n]
        wk["weekends"].append({"friday": w["friday"], "monday": w["monday"], "windows": w["windows"],
                               "samples": w["samples"], "headline": w["headline"],
                               "rows": [{k: (r4(v) if isinstance(v, float) else v) for k, v in r.items()}
                                        for r in sorted(w["rows"], key=lambda r: -r["e_tok"])],
                               "excluded_n": len(w["excluded"])})
    write_json(os.path.join(a.out, "weekend.json"), wk)
    if wchart:
        write_json(os.path.join(a.out, "weekend-chart.json"), wchart)
    write_json(os.path.join(a.out, "weekend-summary.json"),
               {"pooled": wk["pooled"], "weekends": [{"friday": w["friday"], "monday": w["monday"], "headline": w["headline"]}
                                                     for w in wk["weekends"]]})
    fills = read_json(a.fills) if a.fills else []
    write_json(os.path.join(a.out, "swaps.json"), published_fills(fills))
    print(f"exported {len(tokens)} tokens, {len(asset_index)} assets, {len(times)} runs -> {a.out}")


if __name__ == "__main__":
    main()
