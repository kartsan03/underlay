"""Port of the coordinator's universe recorder. Only main() opens a live client."""

import argparse

from .common import utc_now, write_json
from .http import CallCapReached, RateLimitedHttpClient


def build_universe(client):
    markets, rwas, errors, perps = [], [], [], {}
    stopped = None
    try:
        for page in range(1, 40):
            status, data = client.cg("/rwas/markets", per_page=250, page=page)
            if status != 200 or not isinstance(data, list):
                errors.append({"stage": "markets", "status": status})
                break
            markets.extend(data)
            if len(data) < 250:
                break
        for market in markets:
            status, data = client.cg(f"/rwas/{market['id']}", tokens="true", tokenized_market_data="true",
                                     perps_market_data="true")
            if status != 200 or not isinstance(data, dict):
                errors.append({"id": market["id"], "status": status})
                continue
            tokens = data.get("tokens") or []
            solana = [{"coin_id": t.get("id"), "symbol": t.get("symbol"), "name": t.get("name"),
                       "issuer": (t.get("issuer_details") or {}).get("name"),
                       "mint": t["platforms"]["solana"]}
                      for t in tokens if (t.get("platforms") or {}).get("solana")]
            if solana:
                rwas.append({"id": market["id"], "name": market.get("name"), "symbol": market.get("symbol"),
                             "asset_type": market.get("asset_type"), "tokens_total": len(tokens),
                             "solana_tokens": solana, "perps_market_data": data.get("perps_market_data")})
        ids = [r["id"] for r in rwas]
        for offset in range(0, len(ids), 50):
            for page in range(1, 30):
                status, data = client.cg("/derivatives", rwa_ids=",".join(ids[offset:offset + 50]),
                                         per_page=250, page=page)
                if status != 200 or not isinstance(data, list):
                    errors.append({"stage": "perps", "status": status})
                    break
                for row in data:
                    perps.setdefault(row.get("rwa_id"), []).append(row)
                if len(data) < 250:
                    break
    except CallCapReached:
        stopped = "coingecko_call_cap_reached"
    for rwa in rwas:
        rows = perps.get(rwa["id"], [])
        rwa.update(perps=len(rows), perps_with_index=sum(bool(r.get("index")) for r in rows),
                   perp_venues=sorted({r.get("market") or "Unknown venue" for r in rows})[:40])
    return {"built_at": utc_now(), "tokenized_rwas": len(markets), "with_solana_token": len(rwas),
            "solana_mints": sum(len(r["solana_tokens"]) for r in rwas),
            "with_perp_index": sum(r["perps_with_index"] > 0 for r in rwas),
            "calls": dict(client.calls), "rwas": rwas, "errors": errors, "stopped_reason": stopped}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cg-call-cap", type=int, default=1500)
    args = parser.parse_args(argv)
    result = build_universe(RateLimitedHttpClient(cg_call_cap=args.cg_call_cap))
    write_json(args.out, result)
    print(f"Universe: {result['with_solana_token']} RWAs, {result['solana_mints']} mints -> {args.out}")
    if result["stopped_reason"]:
        print("Stopped: CoinGecko run call cap reached; partial universe saved")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
