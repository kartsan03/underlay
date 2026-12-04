"""Weekend test, exactly as pre-registered in docs/weekend/prereg-2026-12-05.md.

Which price is closer to Monday's US open: the Solana token (executable mid) or CoinGecko's perp index?
Input: dense samples (mini snapshots) replayed through rwadesk.model.build. Output: ratios and counts only.
"""
import argparse
import glob
import gzip
import json

from .common import med, percentile, read_json, timestamp, write_json
from .model import build

THRESHOLD = .01      # headline 1: more than 1% from the Monday open
NO_DIFFERENCE = .001  # medians within 0.1 percentage point -> "no difference"
MIN_SAMPLES = 3


def windows(friday, monday):
    """Market-data times (fetched_at), inclusive to the second; the robustness window starts after the open window."""
    return {"fri_close": (f"{friday}T20:30:00Z", f"{friday}T20:55:59Z"),
            "pre_open": (f"{monday}T14:00:00Z", f"{monday}T14:25:59Z"),
            "open": (f"{monday}T14:50:00Z", f"{monday}T15:20:59Z"),
            "robust": (f"{monday}T15:21:00Z", f"{monday}T15:35:59Z")}


def in_window(derived, window):
    t = timestamp(derived["fetched_at"]).timestamp()
    return timestamp(window[0]).timestamp() <= t <= timestamp(window[1]).timestamp()


def is_stock(asset_type, rwa_id):
    return asset_type not in ("commodity", "gold") and not str(rwa_id).endswith("-pre-ipo")


def asset_prices(samples, rwa_id):
    return [r["reference"]["price"] for d in samples for r in d["rwas"]
            if r["id"] == rwa_id and r["reference"]["quality"] == "ok" and r["reference"]["price"]]


def token_rows(samples, mint):
    return [t for d in samples for t in d["tokens"] if t["mint"] == mint]


def executable_price(t):
    """Mean of the $1k sell and buy effective per-share prices = reference x (1 + executable mid gap)."""
    if not t.get("comparable") or t.get("exec_mid_gap_pct") is None or not t.get("reference_price"):
        return None
    return t["reference_price"] * (1 + t["exec_mid_gap_pct"])


def summary(values):
    return {"median": med(values), "p25": percentile(values, .25), "p75": percentile(values, .75), "n": len(values)}


def compute(derived_samples, friday, monday, window_override=None):
    w = window_override or windows(friday, monday)
    by = {k: [d for d in derived_samples if in_window(d, v)] for k, v in w.items()}
    assets = {}
    for d in derived_samples:
        for r in d["rwas"]:
            if is_stock(r.get("asset_type"), r["id"]):
                assets[r["id"]] = r.get("name") or r["id"]
    rows, excluded, open_price, idx_error, moves = [], [], {}, {}, {}
    for rwa_id in sorted(assets):
        prices = {k: asset_prices(by[k], rwa_id) for k in ("fri_close", "pre_open", "open")}
        short = [k for k, v in prices.items() if len(v) < MIN_SAMPLES]
        if short:
            excluded.append({"rwa_id": rwa_id, "reason": "reference quality ok in fewer than 3 samples: " + ", ".join(short)})
            continue
        p_open, p_pre, p_fri = med(prices["open"]), med(prices["pre_open"]), med(prices["fri_close"])
        open_price[rwa_id] = p_open
        idx_error[rwa_id] = abs(p_pre / p_open - 1)
        moves[rwa_id] = p_open / p_fri - 1
        mints = sorted({t["mint"] for d in by["pre_open"] for t in d["tokens"] if t["rwa_id"] == rwa_id})
        for mint in mints:
            pre = token_rows(by["pre_open"], mint)
            quoted = [p for p in map(executable_price, pre) if p is not None]
            last = [t["per_share_price"] for t in pre if t.get("comparable") and t.get("per_share_price")]
            span = token_rows(by["fri_close"] + by["pre_open"] + by["open"], mint)
            multipliers = {round(t["share_multiplier"], 12) for t in span if t.get("share_multiplier") is not None}
            meta = pre[0]
            if len(multipliers) > 1:
                excluded.append({"mint": mint, "symbol": meta.get("symbol"), "reason": "multiplier changed"})
                continue
            if len(quoted) < MIN_SAMPLES:
                excluded.append({"mint": mint, "symbol": meta.get("symbol"),
                                 "reason": "both $1k quotes in fewer than 3 pre-open samples"})
                continue
            p_tok = med(quoted)
            offsets = [t["exec_mid_gap_pct"] for t in token_rows(by["open"], mint)
                       if t.get("comparable") and t.get("exec_mid_gap_pct") is not None]
            b = med(offsets) if len(offsets) >= MIN_SAMPLES else None
            rows.append({"mint": mint, "symbol": meta.get("symbol"), "issuer": meta.get("issuer"), "rwa_id": rwa_id,
                         "asset": assets[rwa_id], "d_tok": p_tok / p_open - 1, "d_idx": p_pre / p_open - 1,
                         "e_tok": abs(p_tok / p_open - 1), "e_idx": idx_error[rwa_id],
                         "e_last": abs(med(last) / p_open - 1) if len(last) >= MIN_SAMPLES else None,
                         "e_adj": abs(p_tok / (p_open * (1 + b)) - 1) if b is not None else None,
                         "open_offset": b, "weekend_move": moves[rwa_id],
                         "pre_open_samples": len(quoted)})
    e_tok = [r["e_tok"] for r in rows]
    e_idx = [r["e_idx"] for r in rows]
    e_last = [r["e_last"] for r in rows if r["e_last"] is not None]
    e_adj = [r["e_adj"] for r in rows if r["e_adj"] is not None]
    gap = (med(e_tok) - med(e_idx)) if rows else None
    verdict = (None if gap is None else "no difference" if abs(gap) <= NO_DIFFERENCE + 1e-12
               else "index closer" if gap > 0 else "token closer")
    headline = {
        "M": len(rows),
        "N_over_1pct": sum(e > THRESHOLD + 1e-12 for e in e_tok),
        "e_tok": summary(e_tok), "e_idx_tokens": summary(e_idx), "e_idx_assets": summary(list(idx_error.values())),
        "K_token_closer": sum(r["e_tok"] < r["e_idx"] for r in rows),
        "usd_off_on_10k_median": med(e_tok) * 10000 if rows else None,
        "last_trade": {"M": len(e_last), "N_over_1pct": sum(e > THRESHOLD + 1e-12 for e in e_last),
                       "e_last": summary(e_last),
                       "K_token_closer": sum(r["e_last"] < r["e_idx"] for r in rows if r["e_last"] is not None)},
        "weekend_move_abs": summary([abs(m) for m in moves.values()]),
        "offset_adjusted": {"M": len(e_adj), "N_over_1pct": sum(e > THRESHOLD + 1e-12 for e in e_adj),
                            "e_adj": summary(e_adj),
                            "K_token_closer": sum(r["e_adj"] < r["e_idx"] for r in rows if r["e_adj"] is not None)},
        "verdict": verdict,
    }
    robust = {}
    for rwa_id in open_price:
        p = asset_prices(by["robust"], rwa_id)
        if len(p) >= MIN_SAMPLES:
            robust[rwa_id] = med(p)
    robust_rows = [r for r in rows if r["rwa_id"] in robust]
    def against_robust(r, key):
        return abs((1 + r[key]) * open_price[r["rwa_id"]] / robust[r["rwa_id"]] - 1)
    headline["robustness_open_15_21_to_15_35"] = {
        "M": len(robust_rows),
        "e_tok_median": med([against_robust(r, "d_tok") for r in robust_rows]),
        "e_idx_median": med([against_robust(r, "d_idx") for r in robust_rows]),
        "K_token_closer": sum(against_robust(r, "d_tok") < against_robust(r, "d_idx") for r in robust_rows),
        "median_shift_of_open_price": med([robust[r] / open_price[r] - 1 for r in robust]) if robust else None,
    }
    return {"prereg": "docs/weekend/prereg-2026-12-05.md", "friday": friday, "monday": monday, "windows": w,
            "samples": {k: len(v) for k, v in by.items()}, "headline": headline, "rows": rows, "excluded": excluded}


def load(dense_dirs, universe):
    out = []
    for directory in dense_dirs:
        for path in sorted(glob.glob(f"{directory}/*.json.gz")):
            with gzip.open(path, "rt") as fh:
                sample = json.load(fh)
            out.append(build(sample, universe))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dense", nargs="+", required=True, help="dense sample directories (Friday and Monday)")
    parser.add_argument("--universe", required=True)
    parser.add_argument("--friday", required=True)
    parser.add_argument("--monday", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    result = compute(load(args.dense, read_json(args.universe)), args.friday, args.monday)
    write_json(args.out, result)
    h = result["headline"]
    print(f"samples {result['samples']}; M={h['M']}; over 1%: {h['N_over_1pct']}; median e_tok {h['e_tok']['median']}; "
          f"median e_idx {h['e_idx_tokens']['median']}; token closer {h['K_token_closer']}; verdict {h['verdict']}")


if __name__ == "__main__":
    main()
