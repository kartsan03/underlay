"""Small derived-only observations; no raw snapshots are copied into history."""

import argparse
from pathlib import Path

from .common import read_json, timestamp, write_json


def summarize(derived, out):
    h = derived["headline"]
    row = {k: h[k] for k in ("fetched_at", "session", "scope_n", "over_1pct_n", "median_abs_gap", "p90_abs_gap")}
    row.update({k: h[k] for k in ("sell_10k_over_1pct_n", "median_sell_10k_pct", "median_reference_age_min",
                                     "depth_known_n", "depth_10k_n", "depth_10k_confirmed_n") if k in h})
    name = timestamp(row["fetched_at"]).strftime("%Y%m%dT%H%M%SZ") + ".json"
    write_json(Path(out) / name, row)
    return row


def build_history(directory):
    rows = {}
    for path in sorted(Path(directory).glob("*.json")):
        row = read_json(path)
        if isinstance(row, dict) and "fetched_at" in row and "scope_n" in row:
            stamp = timestamp(row["fetched_at"]).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows[stamp] = dict(row, fetched_at=stamp)
    return [rows[k] for k in sorted(rows)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    summary = subs.add_parser("summarize")
    summary.add_argument("--derived", required=True)
    summary.add_argument("--out", required=True)
    collect = subs.add_parser("build")
    collect.add_argument("--dir", required=True)
    collect.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "summarize":
        summarize(read_json(args.derived), args.out)
    else:
        write_json(args.out, build_history(args.dir))


if __name__ == "__main__":
    main()
