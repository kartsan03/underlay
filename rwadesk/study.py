"""Twelve-day studies from the hourly recorder snapshots (derived values only).

panel:     replay every hourly snapshot through rwadesk.model.build (the site's own model) into a compact panel.
summarize: panel -> docs/study/{series,pairs,issuers}.json (what the site and README show).
weekends:  weekend-1.json + weekend-2.json -> weekend-pooled.json (rows of both weekends, same metrics, as the
           pre-registration says: "reported separately and pooled").
"""
import argparse
import glob
import gzip
import json

from .common import med, percentile, read_json, write_json
from .fetch import fatal_errors
from .model import build

SIZES = (1000, 10000, 50000, 100000, 250000)
THRESHOLD = .01


def compact(derived):
    tokens = []
    for t in derived["tokens"]:
        if not t.get("in_scope"):
            continue
        sell = {str(int(r["size_usd"])): r.get("cost_pct") for r in t.get("ladder") or []
                if r.get("side") == "sell" and int(r["size_usd"]) in SIZES and r.get("status") == "ok"}
        tokens.append({"mint": t["mint"], "symbol": t["symbol"], "issuer": t["issuer"], "rwa_id": t["rwa_id"],
                       "asset": t["asset"], "type": t.get("asset_type"), "sell_10k": t.get("sell_10k_cost_pct"),
                       "cap": t.get("largest_sale_within_1pct_usd"), "sell": sell})
    session = (derived["headline"].get("session") or {}).get("state")
    return {"at": derived["fetched_at"], "session": session, "headline": derived["headline"], "tokens": tokens}


def usable(snap):
    """The same gate the live run uses: a stopped or partially fetched snapshot is never published."""
    return not snap.get("stopped_reason") and not fatal_errors(snap)


def panel(paths, universe):
    out = []
    for path in paths:
        with gzip.open(path, "rt") as fh:
            snap = json.load(fh)
        if not usable(snap):
            continue
        d = build(snap, universe)
        if not any(t.get("ladder") for t in d["tokens"]):
            continue  # odd hours carry no Jupiter ladder
        out.append(compact(d))
    return out


def iqr(values):
    return {"median": med(values), "p25": percentile(values, .25), "p75": percentile(values, .75), "n": len(values)}


def summarize(rows):
    series = [{"at": r["at"], "session": r["session"], "scope_n": len(r["tokens"]),
               "sell_10k_over_1pct_n": sum(1 for t in r["tokens"] if t["sell_10k"] is not None and t["sell_10k"] > THRESHOLD),
               "no_route_10k_n": sum(1 for t in r["tokens"] if t["sell_10k"] is None),
               "median_sell_10k_pct": med([t["sell_10k"] for t in r["tokens"] if t["sell_10k"] is not None]),
               "median_cap_usd": med([t["cap"] for t in r["tokens"] if t["cap"] is not None]),
               "by_issuer": {i: med([t["sell_10k"] for t in r["tokens"] if t["issuer"] == i and t["sell_10k"] is not None])
                             for i in sorted({t["issuer"] for t in r["tokens"]})}}
              for r in rows]
    # same asset, two or more issuers in scope in the same run
    pairs = {}
    for r in rows:
        by = {}
        for t in r["tokens"]:
            by.setdefault(t["rwa_id"], []).append(t)
        for rwa_id, ts in by.items():
            if len({t["issuer"] for t in ts}) < 2:
                continue
            p = pairs.setdefault(rwa_id, {"asset": ts[0]["asset"], "type": ts[0]["type"], "runs": 0, "mints": {}})
            p["runs"] += 1
            for t in ts:
                m = p["mints"].setdefault(t["mint"], {"symbol": t["symbol"], "issuer": t["issuer"], "cap": [],
                                                      **{f"sell_{s}": [] for s in SIZES}})
                if t["cap"] is not None:
                    m["cap"].append(t["cap"])
                for s in SIZES:
                    if t["sell"].get(str(s)) is not None:
                        m[f"sell_{s}"].append(t["sell"][str(s)])
    pair_rows = []
    for rwa_id, p in pairs.items():
        mints = []
        for mint, m in p["mints"].items():
            mints.append({"mint": mint, "symbol": m["symbol"], "issuer": m["issuer"], "cap_1pct_usd": iqr(m["cap"]),
                          **{f"sell_{s}_pct": iqr(m[f"sell_{s}"]) for s in SIZES},
                          **{f"no_route_{s}_runs": p["runs"] - len(m[f"sell_{s}"]) for s in SIZES}})
        caps = sorted((x["cap_1pct_usd"]["median"] or 0) for x in mints)
        pair_rows.append({"rwa_id": rwa_id, "asset": p["asset"], "type": p["type"], "runs": p["runs"], "mints": mints,
                          "cap_ratio": (caps[-1] / caps[0]) if caps and caps[0] else None})
    pair_rows.sort(key=lambda x: -(x["cap_ratio"] or 0))
    issuers = {}
    for r in rows:
        for t in r["tokens"]:
            issuers.setdefault(t["issuer"], {"sell": [], "over": 0, "obs": 0, "tokens": set()})
            i = issuers[t["issuer"]]
            i["obs"] += 1
            i["tokens"].add(t["mint"])
            if t["sell_10k"] is not None:
                i["sell"].append(t["sell_10k"])
                i["over"] += t["sell_10k"] > THRESHOLD
    issuer_rows = [{"issuer": k, "tokens": len(v["tokens"]), "observations": v["obs"],
                    "sell_10k_pct": iqr(v["sell"]), "share_over_1pct": v["over"] / len(v["sell"]) if v["sell"] else None}
                   for k, v in sorted(issuers.items(), key=lambda kv: -len(kv[1]["tokens"]))]
    meta = {"runs": len(rows), "first": rows[0]["at"] if rows else None, "last": rows[-1]["at"] if rows else None,
            "open_runs": sum(1 for r in rows if r["session"] == "open")}
    return {"series": {"meta": meta, "series": series}, "pairs": {"meta": meta, "pairs": pair_rows},
            "issuers": {"meta": meta, "issuers": issuer_rows}}


def pool_weekends(results):
    rows = [r for w in results for r in w["rows"]]
    e_tok = [r["e_tok"] for r in rows]
    e_idx = [r["e_idx"] for r in rows]
    gap = (med(e_tok) - med(e_idx)) if rows else None
    verdict = (None if gap is None else "no difference" if abs(gap) <= .001 + 1e-12
               else "index closer" if gap > 0 else "token closer")
    return {"prereg": "docs/weekend/prereg-2026-12-05.md", "weekends": [w["friday"] for w in results],
            "M": len(rows), "N_over_1pct": sum(e > THRESHOLD + 1e-12 for e in e_tok), "e_tok": iqr(e_tok),
            "e_idx_tokens": iqr(e_idx), "K_token_closer": sum(r["e_tok"] < r["e_idx"] for r in rows),
            "usd_off_on_10k_median": med(e_tok) * 10000 if rows else None, "verdict": verdict}


CHART_ASSETS = ("spdr-s-p-500-etf-trust", "nvidia", "tesla")


def weekend_chart(paths, universe, weekends):
    """Hourly reference (perp index), onchain stock price (Kamino/Pyth) and token prices from Friday 20:00 to
    Monday 16:00 UTC, for a few large assets: the picture behind the pre-registered weekend test."""
    out = {"assets": list(CHART_ASSETS), "weekends": []}
    for friday, monday in weekends:
        lo, hi = f"{friday}T20:00:00Z", f"{monday}T16:00:00Z"
        pts = []
        for path in paths:
            day = path.split("/")[-2]
            if not (friday <= day <= monday):
                continue
            with gzip.open(path, "rt") as fh:
                snap = json.load(fh)
            if not usable(snap):
                continue
            d = build(snap, universe)
            if not (lo <= d["fetched_at"] <= hi):
                continue
            row = {"at": d["fetched_at"], "assets": {}}
            for r in d["rwas"]:
                if r["id"] not in CHART_ASSETS:
                    continue
                alt = r.get("alt_reference") or {}
                toks = {}
                for t in d["tokens"]:
                    if t["rwa_id"] == r["id"] and t.get("comparable"):
                        mid = (t["reference_price"] * (1 + t["exec_mid_gap_pct"])
                               if t.get("exec_mid_gap_pct") is not None and t.get("reference_price") else None)
                        toks[t["symbol"]] = {"last": t.get("per_share_price"), "mid": mid, "issuer": t["issuer"]}
                row["assets"][r["id"]] = {"index": (r.get("reference") or {}).get("price"),
                                          "quality": (r.get("reference") or {}).get("quality"),
                                          "onchain": alt.get("price_per_share"), "tokens": toks}
            pts.append(row)
        out["weekends"].append({"friday": friday, "monday": monday, "points": sorted(pts, key=lambda x: x["at"])})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("panel")
    a.add_argument("--snapshots", required=True, help="directory of day folders with hourly *.json.gz")
    a.add_argument("--universe", required=True)
    a.add_argument("--out", required=True)
    b = sub.add_parser("summarize")
    b.add_argument("--panel", required=True)
    b.add_argument("--out-dir", required=True)
    e = sub.add_parser("weekend-chart")
    e.add_argument("--snapshots", required=True)
    e.add_argument("--universe", required=True)
    e.add_argument("--out", required=True)
    c = sub.add_parser("weekends")
    c.add_argument("--inputs", nargs="+", required=True)
    c.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "panel":
        paths = sorted(glob.glob(f"{args.snapshots}/*/*.json.gz"))
        write_json(args.out, panel(paths, read_json(args.universe)))
    elif args.cmd == "summarize":
        for name, body in summarize(read_json(args.panel)).items():
            write_json(f"{args.out_dir}/{name}.json", body)
    elif args.cmd == "weekend-chart":
        paths = sorted(glob.glob(f"{args.snapshots}/*/*.json.gz"))
        write_json(args.out, weekend_chart(paths, read_json(args.universe),
                                           [("2026-12-04", "2026-12-07"), ("2026-12-11", "2026-12-14")]))
    else:
        write_json(args.out, pool_weekends([read_json(p) for p in args.inputs]))


if __name__ == "__main__":
    main()
