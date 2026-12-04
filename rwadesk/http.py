"""Paced stdlib client, adapted from LTVProof; no cache or credential persistence."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CG_BASE = "https://pro-api.coingecko.com/api/v3"
JUPITER_URL = "https://lite-api.jup.ag/swap/v1/quote"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
PACING = {"cg": .3, "jup": 1.05, "rpc": .5}


class CallCapReached(RuntimeError):
    pass


class RateLimitedHttpClient:
    def __init__(self, *, cg_call_cap=1500, opener=None, sleep=time.sleep, clock=time.monotonic):
        self.cg_call_cap = cg_call_cap
        self.calls = {kind: 0 for kind in PACING}
        self._opener = opener or urllib.request.urlopen
        self._sleep, self._clock = sleep, clock
        self._last = {}
        self._key = os.environ.get("COINGECKO_API_KEY", "").strip()

    def _redact(self, value):
        # A provider or fake transport may echo a credential in its response.
        if isinstance(value, str):
            return value.replace(self._key, "[redacted]") if self._key else value
        if isinstance(value, list):
            return [self._redact(v) for v in value]
        if isinstance(value, dict):
            return {self._redact(k): self._redact(v) for k, v in value.items()}
        return value

    def _request(self, kind, url, body=None):
        headers = {"accept": "application/json", "User-Agent": "rwa-desk/1"}
        if kind == "cg":
            if not self._key:
                raise RuntimeError("COINGECKO_API_KEY is required for live fetches")
            headers["x-cg-pro-api-key"] = self._key
        if body is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(5):  # Initial attempt plus at most four retries.
            if kind == "cg" and self.calls[kind] >= self.cg_call_cap:
                raise CallCapReached("CoinGecko run call cap reached")
            delay = self._last.get(kind, -1e20) + PACING[kind] - self._clock()
            if delay > 0:
                self._sleep(delay)
            self._last[kind] = self._clock()
            self.calls[kind] += 1
            request = urllib.request.Request(url, data=body, headers=headers)
            retry_after = None
            try:
                with self._opener(request, timeout=40) as response:
                    status = int(getattr(response, "status", 200))
                    data = json.loads(response.read().decode("utf-8"))
                if status != 429 and not 500 <= status <= 599:
                    return status, self._redact(data)
            except urllib.error.HTTPError as error:
                status = error.code
                if status != 429 and not 500 <= status <= 599:
                    return status, None  # Do not log or persist error bodies/URLs.
                try:
                    retry_after = float(error.headers.get("Retry-After"))
                except (AttributeError, TypeError, ValueError):
                    pass
            except (OSError, ValueError):
                status = "error"
            if attempt < 4:
                self._sleep(min(60, max(2 ** attempt, retry_after or 0)))
        return status, None

    def cg(self, path, **params):
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        return self._request("cg", CG_BASE + path + ("?" + query if query else ""))

    def jup_quote(self, input_mint, output_mint, amount_raw):
        query = urllib.parse.urlencode({"inputMint": input_mint, "outputMint": output_mint,
                                        "amount": str(int(amount_raw)), "slippageBps": "5000"})
        return self._request("jup", JUPITER_URL + "?" + query)

    def rpc(self, mints):
        return self.rpc_call("getMultipleAccounts", [mints, {"encoding": "jsonParsed"}])

    def rpc_call(self, method, params):
        url = os.environ.get("SOLANA_RPC_URL") or "https://api.mainnet-beta.solana.com"
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        return self._request("rpc", url, json.dumps(payload).encode())
