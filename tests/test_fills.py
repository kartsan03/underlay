import unittest

from rwadesk import fills
from rwadesk.http import USDC

OWNER, OTHER = "Owner111", "Pool222"
A, B = "MintA", "MintB"
TOKENS = {A: {"mint": A, "symbol": "aaax", "issuer": "Issuer A", "rwa_id": "acme"},
          B: {"mint": B, "symbol": "aaa", "issuer": "Issuer B", "rwa_id": "acme"}}
SCALED = {"status": "ok", "scaled_ui_amount": {"multiplier": "1.25", "new_multiplier": "1.25",
                                               "new_multiplier_effective_timestamp": 0}}
PLAIN = {"status": "ok", "scaled_ui_amount": None}
AT = 1796400000


def bal(owner, mint, raw, decimals):
    return {"owner": owner, "mint": mint, "uiTokenAmount": {"amount": str(raw), "decimals": decimals}}


def tx(pre, post, err=None):
    return {"blockTime": AT, "meta": {"err": err, "preTokenBalances": pre, "postTokenBalances": post}}


REF = {"acme": {"price": 100., "quality": "ok", "venue_count": 9, "age_minutes": 10.,
                "fetched_at": fills.iso(AT + 60)}}


class FillTests(unittest.TestCase):
    def test_buy_uses_shares_at_the_multiplier_and_grades_against_index_and_pool(self):
        # 50.25 USDC buys 0.4 raw-UI units of a token with multiplier 1.25 = 0.5 shares -> 100.50 per share.
        t = tx([bal(OWNER, USDC, 60_000_000, 6), bal(OTHER, A, 10**9, 8)],
               [bal(OWNER, USDC, 9_750_000, 6), bal(OWNER, A, 40_000_000, 8), bal(OTHER, A, 10**9 - 40_000_000, 8)])
        candles = {A: ("PoolX", [[AT - 30, 0, 0, 0, 124.0, 1], [AT - 5, 0, 0, 0, 125.0, 1], [AT, 0, 0, 0, 126, 1],
                                 [AT + 3, 0, 0, 0, 125.5, 1]])}
        r = fills.grade("sig1", t, OWNER, TOKENS, {A: SCALED}, REF, candles)
        self.assertEqual((r["status"], r["side"], r["symbol"]), ("graded", "buy", "aaax"))
        self.assertAlmostEqual(r["shares"], .5)
        self.assertAlmostEqual(r["usdc"], 50.25)
        self.assertAlmostEqual(r["price_per_share"], 100.5)
        self.assertAlmostEqual(r["cost_vs_index_pct"], .005)
        # Candles are per unscaled unit: 125 / 1.25 = 100 per share, 5 s before; the fill's own second is skipped.
        self.assertAlmostEqual(r["pool_before_price"], 100.)
        self.assertEqual(r["pool_before_seconds"], 5)
        self.assertAlmostEqual(r["pool_after_price"], 100.4)
        self.assertEqual(r["pool_after_seconds"], 3)
        self.assertAlmostEqual(r["cost_vs_pool_before_pct"], .005)
        # Index time = fetch time (AT + 60 s) minus its 10-minute age: 9 minutes before the fill.
        self.assertAlmostEqual(r["index_minutes_from_fill"], -9.)

    def test_sell_cost_has_the_sell_sign(self):
        t = tx([bal(OWNER, A, 10**8, 8), bal(OWNER, USDC, 0, 6)], [bal(OWNER, A, 0, 8), bal(OWNER, USDC, 99_000_000, 6)])
        r = fills.grade("sig2", t, OWNER, TOKENS, {A: PLAIN}, REF, {})
        self.assertEqual(r["side"], "sell")
        self.assertAlmostEqual(r["cost_vs_index_pct"], .01)
        self.assertIsNone(r["pool_before_price"])

    def test_switch_between_issuers_of_one_stock_is_the_share_ratio(self):
        t = tx([bal(OWNER, A, 10**8, 8)], [bal(OWNER, A, 0, 8), bal(OWNER, B, 990_000, 6)])
        r = fills.grade("sig3", t, OWNER, TOKENS, {A: PLAIN, B: PLAIN}, REF, {})
        self.assertEqual((r["side"], r["symbol"], r["to_symbol"], r["to_issuer"]), ("switch", "aaax", "aaa", "Issuer B"))
        self.assertAlmostEqual(r["cost_vs_index_pct"], .01)

    def test_failed_unrelated_and_unknown_multiplier_transactions(self):
        self.assertEqual(fills.grade("s", tx([], [], err={"x": 1}), OWNER, TOKENS, {}, REF, {})["status"],
                         "transaction failed")
        t = tx([bal(OWNER, USDC, 10**6, 6)], [bal(OWNER, USDC, 0, 6), bal(OWNER, "Other", 5, 0)])
        self.assertEqual(fills.grade("s", t, OWNER, TOKENS, {}, REF, {})["status"],
                         "not a single swap between USDC and a covered token")
        t = tx([bal(OWNER, USDC, 10**6, 6)], [bal(OWNER, USDC, 0, 6), bal(OWNER, A, 10**6, 8)])
        r = fills.grade("s", t, OWNER, TOKENS, {A: {"status": "unknown"}}, REF, {})
        self.assertIsNone(r["shares"])
        self.assertIsNone(r["cost_vs_index_pct"])

    def test_other_owners_balances_are_ignored(self):
        t = tx([bal(OTHER, USDC, 10**8, 6)], [bal(OTHER, USDC, 0, 6)])
        self.assertEqual(fills.owner_deltas(t, OWNER), {})

    def test_candles_outside_the_window_are_not_used(self):
        before, after = fills.candle_around([[AT - 601, 0, 0, 0, 1, 1], [AT + 601, 0, 0, 0, 1, 1]], AT)
        self.assertIsNone(before)
        self.assertIsNone(after)


class FetchInputsTests(unittest.TestCase):
    def test_candles_requested_in_usdc_and_non_usdc_pools_skipped(self):
        t = tx([bal(OWNER, USDC, 60_000_000, 6)], [bal(OWNER, USDC, 9_750_000, 6), bal(OWNER, A, 40_000_000, 8)])
        universe = {"rwas": [{"id": "acme", "name": "Acme", "asset_type": "stock", "symbol": "ACME",
                              "solana_tokens": [TOKENS[A]]}]}
        calls = []

        class Client:
            def rpc_call(self, method, params):
                calls.append(method)
                return 200, {"result": t if len(calls) > 1 else None}  # first answer null: retried

            def rpc(self, mints):
                return 200, {"result": {"value": [None]}}

            def cg(self, path, **params):
                calls.append((path, params.get("currency")))
                if path == "/derivatives":
                    return 200, []
                if path.startswith("/onchain/networks/solana/tokens/multi/"):
                    return 200, {"data": [{"attributes": {"address": A}, "relationships": {"top_pools": {"data": [
                        {"id": "solana_PoolSol"}, {"id": "solana_PoolUsdc"}]}}}]}
                quote = "So11111111111111111111111111111111111111112" if "PoolSol" in path else USDC
                return 200, {"meta": {"base": {"address": A}, "quote": {"address": quote}},
                             "data": {"attributes": {"ohlcv_list": [[AT - 2, 0, 0, 0, 1.0, 1]]}}}
        txs, tokens, controls, refs, candles = fills.fetch_inputs(Client(), ["sig"], OWNER, universe, sleep=lambda s: None)
        self.assertIs(txs["sig"], t)
        self.assertEqual(calls.count("getTransaction"), 2)
        self.assertEqual(candles[A][0], "PoolUsdc")
        self.assertTrue(all(c[1] == "token" for c in calls if isinstance(c, tuple) and "ohlcv" in c[0]))


if __name__ == "__main__":
    unittest.main()
