"""One-command live pipeline; never invoked by offline model/render commands."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from .common import read_json, timestamp, write_json
from .fetch import fatal_errors, fetch_snapshot
from .history import build_history, summarize
from .http import RateLimitedHttpClient
from .model import build
from .recheck import recheck, summary as recheck_summary
from .render import render
from .universe import build_universe

FILLS_PATH = Path(__file__).resolve().parents[1] / "docs" / "fills" / "fills.json"


def load_fills(path=None):
    path = FILLS_PATH if path is None else Path(path)
    if not path.exists():
        return None
    try:
        data = read_json(path)
        fills = data["fills"] if isinstance(data, dict) else None
        if not isinstance(fills, list) or not all(isinstance(row, dict) for row in fills):
            raise ValueError("expected an object with a 'fills' list")
        return fills
    except (OSError, ValueError, KeyError, TypeError) as error:
        reason = str(error).splitlines()[0] if str(error) else type(error).__name__
        print(f"Warning: skipping fills ({path}): {reason}")
        return None


def run(out, client=None, alt_scope=False):
    out = Path(out)
    universe_path = out / "universe.json"
    universe = None
    print("1/5 Universe")
    if universe_path.exists():
        candidate = read_json(universe_path)
        age = (datetime.now(timezone.utc) - timestamp(candidate["built_at"])).total_seconds()
        if 0 <= age < 86400 and not candidate.get("stopped_reason") and not candidate.get("errors"):
            universe = candidate
            print("  Reusing universe younger than 24 hours")
    client = client or RateLimitedHttpClient()
    if universe is None:
        universe = build_universe(client)
        write_json(universe_path, universe)
    if universe.get("stopped_reason") or universe.get("errors"):
        print("Stopped: partial universe saved; resolve fetch limits/errors before continuing")
        return 1
    print("2/5 Fetch")
    snapshot = fetch_snapshot(universe, client)
    stamp = timestamp(snapshot["fetched_at"])
    snapshot_path = out / "snapshots" / stamp.strftime("%Y-%m-%d") / (stamp.strftime("%H%M") + ".json.gz")
    write_json(snapshot_path, snapshot)
    if snapshot.get("stopped_reason") or fatal_errors(snapshot):
        print("Stopped: partial snapshot saved; resolve fetch limits/errors before continuing")
        return 1
    print("3/5 Model")
    derived = build(snapshot, universe)
    write_json(out / "derived" / "latest.json", derived)
    print("4/5 Recheck")
    mismatches, checks = recheck(snapshot, universe, derived)
    write_json(out / "recheck.json", recheck_summary(mismatches, checks))
    for mismatch in mismatches:
        print("Mismatch: " + mismatch)
    print(f"{'FAIL' if mismatches else 'PASS'} recheck: {checks} checks, {len(mismatches)} mismatches")
    if mismatches:
        return 1
    print("5/5 Render")
    summarize(derived, out / "history")
    history = build_history(out / "history")
    write_json(out / "history.json", history)
    fills = load_fills()
    site, new, old = out / "site", out / "site.new", out / "site.old"
    if new.exists():
        shutil.rmtree(new)
    try:
        render(derived, new, history, fills, alt_scope=alt_scope)
        if old.exists():
            shutil.rmtree(old)
        if site.exists():
            site.rename(old)
        try:
            new.rename(site)
        except OSError:
            if old.exists():
                old.rename(site)
            raise
    finally:
        if new.exists():
            shutil.rmtree(new)
    if old.exists():
        shutil.rmtree(old)
    print(f"Site: {site.resolve()}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--alt-scope", action="store_true")
    parser.add_argument("--cg-call-cap", type=int, default=1500)
    args = parser.parse_args(argv)
    try:
        return run(args.out, RateLimitedHttpClient(cg_call_cap=args.cg_call_cap), alt_scope=args.alt_scope)
    except RuntimeError as error:
        # Client messages are fixed text and never contain request headers/URLs.
        print(f"Stopped: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
