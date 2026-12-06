import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import urllib.error

from rwadesk.common import utc_now, write_json
from rwadesk.fetch import bisect_exit_ladder, fatal_errors, fetch_snapshot
from rwadesk.http import CallCapReached, PACING, RateLimitedHttpClient, USDC
from rwadesk.mint import parse_mint_controls
from rwadesk.model import build, quote_cost
from rwadesk.run import run
from rwadesk.universe import build_universe
from tests.support import FakeClient, FakeClock, OfflineTest, Response, SECRET


class HttpTests(OfflineTest):
    def client(self, opener, cap=1500):
        patch.dict(os.environ, {"COINGECKO_API_KEY": SECRET}).start()
        self.clock = FakeClock()
        return RateLimitedHttpClient(opener=opener, cg_call_cap=cap, sleep=self.clock.sleep, clock=self.clock.now)

    def test_key_only_in_header_and_pacing_all_services(self):
        requests = []
        def opener(request, **kwargs):
            requests.append((self.clock.now(), request))
            return Response({})
        client = self.client(opener)
        for _ in range(2):
            client.cg("/derivatives")
        for _ in range(2):
            client.jup_quote("M", USDC, 100)
        for _ in range(2):
            client.rpc(["M"])
        for offset, kind in ((0, "cg"), (2, "jup"), (4, "rpc")):
            self.assertGreaterEqual(requests[offset+1][0] - requests[offset][0] + 1e-12, PACING[kind])
        for i, (_, request) in enumerate(requests):
            self.assertNotIn(SECRET, request.full_url)
            self.assertNotIn(SECRET, str(request.data))
            header_values = dict((k.lower(), v) for k, v in request.header_items())
            self.assertEqual(header_values.get("x-cg-pro-api-key"), SECRET if i < 2 else None)

    def test_retries_four_times_with_backoff(self):
        statuses = iter([429, 500, 502, 503, 200])
        def opener(request, **kwargs):
            code = next(statuses)
            if code != 200:
                raise urllib.error.HTTPError(request.full_url, code, SECRET, {"Retry-After": "2"}, io.BytesIO(SECRET.encode()))
            return Response({"ok": True})
        client = self.client(opener)
        self.assertEqual(client.cg("/derivatives"), (200, {"ok": True}))
        self.assertEqual(client.calls["cg"], 5)
        self.assertEqual(self.clock.sleeps, [2, 2, 4, 8])

    def test_retry_exhaustion_and_secret_not_logged(self):
        def opener(request, **kwargs):
            raise urllib.error.HTTPError(SECRET, 500, SECRET, {}, io.BytesIO(SECRET.encode()))
        client = self.client(opener)
        logs = io.StringIO()
        with contextlib.redirect_stdout(logs), contextlib.redirect_stderr(logs):
            result = client.cg("/test")
        self.assertEqual(result, (500, None))
        self.assertEqual(client.calls["cg"], 5)
        self.assertNotIn(SECRET, logs.getvalue() + json.dumps(result))

    def test_nonretryable_error(self):
        def opener(request, **kwargs):
            raise urllib.error.HTTPError(request.full_url, 400, SECRET, {}, io.BytesIO(SECRET.encode()))
        client = self.client(opener)
        self.assertEqual(client.cg("/test"), (400, None))
        self.assertEqual(client.calls["cg"], 1)

    def test_call_cap_counts_retries(self):
        client = self.client(lambda request, **kwargs: Response({}, 429), cap=2)
        with self.assertRaises(CallCapReached):
            client.cg("/test")
        self.assertEqual(client.calls["cg"], 2)

    def test_response_echo_redacted(self):
        client = self.client(lambda request, **kwargs: Response({SECRET: {"list": [SECRET, "prefix" + SECRET]}}))
        result = client.cg("/test")
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertIn("[redacted]", json.dumps(result))

    def test_transport_exception_is_not_printed(self):
        def opener(request, **kwargs):
            raise urllib.error.URLError(SECRET)
        client = self.client(opener)
        self.assertEqual(client.cg("/test"), ("error", None))
        self.assertEqual(client.calls["cg"], 5)

    def test_missing_key_before_transport(self):
        with patch.dict(os.environ, {"COINGECKO_API_KEY": ""}):
            client = RateLimitedHttpClient(opener=lambda *a, **k: self.fail("must not fetch"))
            with self.assertRaisesRegex(RuntimeError, "COINGECKO_API_KEY"):
                client.cg("/test")


class FetchTests(OfflineTest):

    def setUp(self):
        super().setUp()
        # Quotes are stamped with the fixture's own time, as in a real run where fetched_at is "now".
        clock = patch('rwadesk.fetch.utc_now', return_value=self.snapshot['fetched_at'])
        clock.start()
        self.addCleanup(clock.stop)
    def test_fetch_recorder_shape_depth_controls_and_quotes(self):
        client = FakeClient()
        result = fetch_snapshot(self.universe, client, fetched_at=self.snapshot["fetched_at"])
        self.assertEqual(result["mint_count"], 6)
        self.assertEqual(set(result["tokens"]), set(self.snapshot["tokens"]))
        self.assertEqual(set(result["perps"]), {r["id"] for r in self.universe["rwas"]})
        self.assertEqual(result["mint_controls"]["MintA"]["scaled_ui_amount"]["multiplier"], "2")
        self.assertEqual(len(result["depth"]["minta"]["tickers"]), 1)
        self.assertEqual(result["mint_controls"]["MintA"]["status"], "ok")
        self.assertIn("MintA", result["exit_bisect"])
        self.assertNotIn("MintLow", result["exit_bisect"])
        self.assertNotIn("MintPre", result["exit_bisect"])
        sizes = [q["size_usd"] for q in result["jupiter"]["MintA"]["quotes"] if q["side"] == "sell"]
        self.assertEqual(sizes, [1000, 10000, 50000, 100000, 250000, 1000000])
        self.assertLessEqual(len(result["exit_bisect"]["MintA"]["quotes"]), 5)

    def test_fetch_with_fake_http_transport(self):
        high = FakeClient()
        def opener(request, **kwargs):
            from urllib.parse import parse_qs, urlparse
            url = urlparse(request.full_url)
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            if "coingecko" in url.netloc:
                status, data = high.cg(url.path.removeprefix("/api/v3"), **params)
            elif "jup.ag" in url.netloc:
                status, data = high.jup_quote(params["inputMint"], params["outputMint"], int(params["amount"]))
            else:
                status, data = high.rpc(json.loads(request.data)["params"][0])
            return Response(data, status)
        clock = FakeClock()
        logs = io.StringIO()
        with patch.dict(os.environ, {"COINGECKO_API_KEY": SECRET}), contextlib.redirect_stdout(logs), contextlib.redirect_stderr(logs):
            client = RateLimitedHttpClient(opener=opener, sleep=clock.sleep, clock=clock.now)
            result = fetch_snapshot(self.universe, client, fetched_at=self.snapshot["fetched_at"])
        self.assertNotIn(SECRET, json.dumps(result) + logs.getvalue())
        self.assertEqual(build(result, self.universe)["headline"]["scope_n"], 2)

    def test_fetch_skip_flags(self):
        client = FakeClient()
        result = fetch_snapshot(self.universe, client, no_jupiter=True, no_depth=True, no_rpc=True)
        self.assertEqual((client.calls["jup"], client.calls["rpc"]), (0, 0))
        self.assertEqual(result["depth"], {})
        self.assertEqual(result["mint_controls"], {})
        self.assertEqual(result["exit_bisect"], {})

    def test_fetch_clean_stop_at_cap(self):
        result = fetch_snapshot(self.universe, FakeClient(cap=2))
        self.assertEqual(result["calls"]["cg"], 2)
        self.assertEqual(result["stopped_reason"], "coingecko_call_cap_reached")
        self.assertEqual(len(result["tokens"]), 6)

    def test_parser_keeps_scheduled_multiplier(self):
        account = {"owner": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", "data": {"program": "spl-token-2022", "parsed": {
            "type": "mint", "info": {"decimals": 8, "mintAuthority": None, "freezeAuthority": None, "supply": "1",
                                     "isInitialized": True, "extensions": [{"extension": "scaledUiAmountConfig", "state": {
                                         "authority": None, "multiplier": "2.008976295242212",
                                         "newMultiplier": "2.0116905979372675", "newMultiplierEffectiveTimestamp": 1790136000}}]}}}}
        scaled = parse_mint_controls(account)["scaled_ui_amount"]
        self.assertEqual(scaled["new_multiplier"], "2.0116905979372675")
        self.assertEqual(scaled["new_multiplier_effective_timestamp"], 1790136000)

    def test_failed_tickers_call_is_not_fatal(self):
        # One coin's tickers call failing leaves its depth unknown; core-stage errors still stop the run.
        snap = {"errors": [{"stage": "coins", "status": 404}]}
        self.assertEqual(fatal_errors(snap), [])
        snap["errors"].append({"stage": "derivatives", "status": 404})
        self.assertEqual(fatal_errors(snap), [{"stage": "derivatives", "status": 404}])

    def test_depth_threshold_and_rpc_batches_of_ten(self):
        u, s = self.universe, self.snapshot
        for i in range(11):
            mint = "Extra" + str(i)
            u["rwas"][0]["solana_tokens"].append(dict(mint=mint, coin_id=mint.lower(), symbol=mint))
            s["tokens"][mint] = dict(s["tokens"]["MintB"])
        s["tokens"]["MintLow"]["total_reserve_in_usd"] = 4999
        client = FakeClient(s, u)
        result = fetch_snapshot(u, client, no_jupiter=True)
        self.assertEqual([len(batch) for batch in client.rpc_batches], [10, 6])
        self.assertNotIn("mintlow", result["depth"])
        self.assertNotIn("MintLow", result["mint_controls"])

    def test_bisection_bracket_is_passing_and_upper_fails(self):
        client = FakeClient()
        result = fetch_snapshot(self.universe, client, fetched_at=self.snapshot["fetched_at"])
        record = result["exit_bisect"]["MintA"]
        self.assertEqual(record["status"], "bracket")
        self.assertLessEqual(len(record["quotes"]), 5)
        self.assertLessEqual(record["lower_usd"], 5100)
        self.assertGreater(record["upper_usd"], record["lower_usd"])
        d = build(result, self.universe)
        token = d["tokens"][0]
        for q in record["quotes"]:
            if q["size_usd"] == record["lower_usd"]:
                self.assertLessEqual(quote_cost(q, 2, token["share_multiplier"], 100)["cost_pct"], .01 + 1e-12)

    def test_bisection_under_first_rung_and_all_pass(self):
        token = build(self.snapshot, self.universe)["tokens"][0]
        client = FakeClient()
        token["ladder"] = [dict(side="sell", size_usd=1000, cost_pct=.02)]
        self.assertEqual(bisect_exit_ladder(client, token, self.snapshot["jupiter"]["MintA"])["status"], "under $1k")
        token["ladder"][0]["cost_pct"] = .001
        record = bisect_exit_ladder(client, token, self.snapshot["jupiter"]["MintA"])
        self.assertEqual(record["status"], "at least")
        self.assertEqual(record["largest_sale_within_1pct_usd"], 1000)
        self.assertEqual(client.calls["jup"], 0)

    def test_rpc_parser_unknown_and_extensions(self):
        self.assertEqual(parse_mint_controls(None)["status"], "unknown")
        client = FakeClient()
        account = client.rpc(["MintA"])[1]["result"]["value"][0]
        extensions = account["data"]["parsed"]["info"]["extensions"]
        extensions += [{"extension": "permanentDelegate", "state": {"delegate": "D"}},
                       {"extension": "pausableConfig", "state": {"authority": "P", "paused": True}},
                       {"extension": "transferHook", "state": {"programId": "H", "authority": None}}]
        result = parse_mint_controls(account)
        self.assertEqual(result["permanent_delegate"], "D")
        self.assertTrue(result["pausable"]["paused"])
        self.assertIn("transfer hook active", result["controls"])
        extensions.append({"extension": "unparseableExtension", "state": {}})
        self.assertEqual(parse_mint_controls(account)["status"], "unknown")

    def test_universe_format_and_perp_coverage(self):
        result = build_universe(FakeClient())
        self.assertEqual(result["with_solana_token"], 3)
        self.assertEqual(result["solana_mints"], 6)
        self.assertEqual(result["with_perp_index"], 3)
        self.assertEqual(result["rwas"][0]["solana_tokens"][0]["issuer"], "Issuer A")
        self.assertNotIn("index", result["rwas"][0])

    def test_universe_cap_stops_cleanly(self):
        result = build_universe(FakeClient(cap=2))
        self.assertEqual(result["calls"]["cg"], 2)
        self.assertEqual(result["stopped_reason"], "coingecko_call_cap_reached")

    def test_one_command_pipeline_reuses_fresh_universe(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.universe["built_at"] = utc_now()
            write_json(Path(tmp)/"universe.json", self.universe)
            client, output = FakeClient(), io.StringIO()
            with contextlib.redirect_stdout(output):
                status = run(tmp, client)
            self.assertEqual(status, 0)
            self.assertTrue((Path(tmp)/"site/index.html").exists())
            self.assertTrue((Path(tmp)/"derived/latest.json").exists())
            self.assertTrue((Path(tmp)/"history.json").exists())
            self.assertIn("Reusing universe", output.getvalue())
            self.assertIn("PASS recheck:", output.getvalue())
            self.assertIn("Site: ", output.getvalue())
            self.assertFalse(any(path.startswith("/rwas/") and path!="/rwas/markets" for path, _ in client.requests))

    def test_one_command_refreshes_old_universe_and_stops_at_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = dict(self.universe, built_at="2000-01-01T00:00:00Z")
            write_json(Path(tmp)/"universe.json", old)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = run(tmp, FakeClient(cap=2))
            self.assertEqual(status, 1)
            self.assertIn("partial universe saved", output.getvalue())
            self.assertFalse((Path(tmp)/"site").exists())
