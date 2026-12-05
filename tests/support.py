"""Synthetic inputs and fake clients. No test can use an actual HTTP transport."""

import copy
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from rwadesk.common import read_json

FIXTURES = Path(__file__).parent / "fixtures"
SECRET = "synthetic-test-secret-NEVER-PUBLISH"


def fixture():
    return read_json(FIXTURES / "snapshot.json"), read_json(FIXTURES / "universe.json")


class OfflineTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden in tests")).start()
        self.snapshot, self.universe = fixture()


class Response:
    def __init__(self, value, status=200):
        self.value, self.status = value, status

    def read(self):
        return json.dumps(self.value).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeClient:
    def __init__(self, snapshot=None, universe=None, cap=1500):
        from rwadesk.http import CallCapReached
        self.Cap = CallCapReached
        s, u = fixture()
        self.snapshot = copy.deepcopy(snapshot or s)
        self.universe = copy.deepcopy(universe or u)
        self.calls = {"cg": 0, "jup": 0, "rpc": 0}
        self.cap, self.requests, self.rpc_batches, self.quotes = cap, [], [], []

    def cg(self, path, **params):
        if self.calls["cg"] >= self.cap:
            raise self.Cap("CoinGecko run call cap reached")
        self.calls["cg"] += 1
        self.requests.append((path, params))
        if path == "/rwas/markets":
            return 200, [dict(r, tokenized_market_data={"current_price": 100}) for r in self.universe["rwas"]]
        if path == "/derivatives":
            return 200, [dict(v, rwa_id=r) for r, rows in self.snapshot["perps"].items() for v in rows]
        if path.startswith("/rwas/"):
            rwa = next(r for r in self.universe["rwas"] if r["id"] == path.split("/")[-1])
            return 200, {"tokens": [dict(id=t["coin_id"], symbol=t["symbol"], name=t["name"],
                                         issuer_details={"name": t["issuer"]}, platforms={"solana": t["mint"]})
                                        for t in rwa["solana_tokens"]]}
        if "/tokens/multi/" in path:
            return 200, {"data": [{"attributes": dict(d, address=m, volume_usd={"h24": d["volume_usd_h24"]})}
                                   for m, d in self.snapshot["tokens"].items() if m in path.split("/")[-1].split(",")]}
        if path.startswith("/coins/"):
            entry = self.snapshot["depth"].get(path.split("/")[2]) or {}
            return 200, {"tickers": entry.get("tickers", []) + [{"base": "NOT_THIS_MINT", "cost_to_move_down_usd": 1e9}]}
        raise AssertionError(path)

    def rpc(self, mints):
        self.calls["rpc"] += 1
        self.rpc_batches.append(mints)
        accounts = []
        for mint in mints:
            c = self.snapshot["mint_controls"].get(mint) or {}
            info = {"mintAuthority": None, "freezeAuthority": c.get("freeze_authority"), "isInitialized": True,
                    "extensions": [{"extension": "scaledUiAmountConfig", "state": c.get("scaled_ui_amount") or {"multiplier": "1", "authority": None}}]}
            accounts.append({"owner": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", "data": {"parsed": {"type": "mint", "info": info}}})
        return 200, {"result": {"value": accounts}}

    def rpc_call(self, method, params):
        self.calls["rpc"] += 1
        return 200, {"result": {"value": [None for _ in params[0]]}}

    def jup_quote(self, incoming, outgoing, amount):
        from rwadesk.http import USDC
        self.calls["jup"] += 1
        self.quotes.append((incoming, outgoing, amount))
        mint = outgoing if incoming == USDC else incoming
        multiplier = float((self.snapshot["mint_controls"].get(mint, {}).get("scaled_ui_amount") or {}).get("multiplier", 1))
        if incoming == USDC:
            out = int(amount / 1e6 / 100 / multiplier * 100)
        else:
            notional = amount / 100 * multiplier * 100
            if notional > 30000:
                return 400, {"error": "No routes found"}
            out = int(notional * (1 - notional / 500000) * 1e6)
        return 200, {"inAmount": str(amount), "outAmount": str(out), "priceImpactPct": "0.01", "routePlan": []}


class FakeClock:
    def __init__(self):
        self.value, self.sleeps = 0., []

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += seconds
