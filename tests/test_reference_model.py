from rwadesk.calendar import session_at
from rwadesk.model import build, comparability, quote_cost, sale_capacity, share_conversion, token_depth
from rwadesk.reference import build_reference
from tests.support import OfflineTest


class ReferenceTests(OfflineTest):
    def ref(self, rows=None, rwa=None):
        return build_reference(rwa or self.universe["rwas"][0], rows if rows is not None else self.snapshot["perps"]["acme"], self.snapshot["fetched_at"])

    def test_reference_filters(self):
        base = self.snapshot["perps"]["acme"][0]
        rows = [dict(base, market="fresh"), dict(base, market="stale", last_traded_at=base["last_traded_at"]-7200),
                dict(base, market="expired", expired_at=1), dict(base, market="future contract", contract_type="futures"),
                dict(base, market="bad index", index=0), dict(base, market="future time", last_traded_at=base["last_traded_at"]+120)]
        result = self.ref(rows)
        self.assertEqual(result["venue_count"], 1)
        self.assertEqual({v["reason"] for v in result["dropped"]}, {"stale or invalid trade time", "expired", "not perpetual", "no positive index"})

    def test_token_perp_exclusion_trailing_digits(self):
        rwa = dict(self.universe["rwas"][2], solana_tokens=[{"symbol": "xaut0"}, {"symbol": "paxg"}])
        base = self.snapshot["perps"]["gold"][0]
        rows = [dict(base, market=s, symbol=s) for s in ("XAUT-USDT", "PAXG_USDT", "PF_XAUTUSD", "XAUUSDT", "GOLDUSDT")]
        result = self.ref(rows, rwa)
        self.assertEqual({v["symbol"] for v in result["kept"]}, {"XAUUSDT", "GOLDUSDT"})
        self.assertEqual(len(result["dropped"]), 3)

    def test_own_symbol_and_short_symbols_kept(self):
        rwa = dict(self.universe["rwas"][0], solana_tokens=[{"symbol": "acme"}, {"symbol": "abc"}])
        self.assertEqual(self.ref(rwa=rwa)["venue_count"], 2)

    def test_outlier_removed_once_then_median(self):
        base = self.snapshot["perps"]["acme"][0]
        result = self.ref([dict(base, market=str(i), index=x) for i, x in enumerate([99, 100, 101, 140])])
        self.assertEqual(result["first_median"], 100.5)
        self.assertEqual(result["price"], 100)
        self.assertEqual(result["venue_count"], 3)
        self.assertAlmostEqual(result["venue_spread"], .02)
        self.assertEqual(result["quality"], "ok")

    def test_quality_levels(self):
        base = self.snapshot["perps"]["acme"][0]
        self.assertEqual(self.ref([base])["quality"], "single venue")
        self.assertEqual(self.ref([dict(base, open_interest=999999)])["quality"], "weak")
        self.assertEqual(self.ref([base, dict(base, market="other", index=104)])["quality"], "weak")
        self.assertEqual(self.ref([])["quality"], "weak")
        self.assertIsNone(self.ref([])["price"])

    def test_quality_uses_interquartile_spread(self):
        # 10 tight venues and one 3.8% away (kept: within 5%) is a well-covered asset, not a weak one.
        base = self.snapshot["perps"]["acme"][0]
        rows = [dict(base, market=str(i), index=100 + i * .02) for i in range(10)]
        result = self.ref(rows + [dict(base, market="odd venue", index=103.8)])
        self.assertEqual(result["venue_count"], 11)
        self.assertGreater(result["venue_spread"], .02)
        self.assertLess(result["venue_iqr"], .01)
        self.assertEqual(result["quality"], "ok")

    def test_exact_five_percent_is_not_an_outlier(self):
        base = self.snapshot["perps"]["acme"][0]
        result = self.ref([dict(base, market=str(i), index=x) for i, x in enumerate([100, 100, 105])])
        self.assertEqual(result["venue_count"], 3)
        self.assertEqual(result["dropped"], [])

    def test_duplicate_contracts_do_not_inflate_quality(self):
        base = self.snapshot["perps"]["acme"][0]
        result = self.ref([base, dict(base, index=101, last_traded_at=base["last_traded_at"]+1)])
        self.assertEqual(result["venue_count"], 1)
        self.assertEqual(result["price"], 101)
        self.assertEqual(result["dropped"][0]["reason"], "duplicate venue contract")

    def test_hedge_kept_only_funding_unchanged(self):
        base = self.snapshot["perps"]["acme"][0]
        result = self.ref([base, dict(base, market="other", funding_rate=-.004, basis=.3),
                           dict(base, market="outlier", index=200, open_interest=999999999)])
        self.assertEqual(result["hedge"]["total_open_interest_usd"], 4000000)
        self.assertAlmostEqual(result["hedge"]["median_basis"], .2)
        self.assertEqual([v["funding_rate"] for v in result["hedge"]["funding"]], ["0.0123", -.004])

    def test_missing_open_interest_disclosed(self):
        result = self.ref([dict(self.snapshot["perps"]["acme"][0], open_interest=None)])
        self.assertEqual(result["quality"], "weak")
        self.assertFalse(result["hedge"]["open_interest_complete"])


class ModelTests(OfflineTest):
    def model(self):
        return build(self.snapshot, self.universe)

    def test_multiplier_conversion_and_sndk_exception(self):
        control = {"status": "ok", "scaled_ui_amount": {"multiplier": "2"}}
        ordinary = share_conversion(202, 100, control)
        self.assertEqual(ordinary["per_share_price"], 101)
        self.assertEqual(ordinary["share_multiplier"], 2)
        control["scaled_ui_amount"]["multiplier"] = "8"
        exception = share_conversion(99.8, 100, control)
        self.assertEqual(exception["per_share_price"], 99.8)
        self.assertEqual(exception["multiplier"], 8)
        self.assertEqual(exception["share_multiplier"], 1)
        self.assertEqual(exception["multiplier_flag"], "price source already applies the multiplier")

    def test_scheduled_multiplier_applies_after_its_effective_time(self):
        # Real case 12-03: TQQQx multiplier 2.00898 with newMultiplier 2.01169 effective since 2026-09-23.
        scaled = {"multiplier": "2", "new_multiplier": "2.5", "new_multiplier_effective_timestamp": 1000}
        control = {"status": "ok", "scaled_ui_amount": scaled}
        self.assertEqual(share_conversion(250, 100, control, at_epoch=1000)["share_multiplier"], 2.5)
        self.assertEqual(share_conversion(200, 100, control, at_epoch=999)["share_multiplier"], 2)
        snap = self.snapshot
        mint = next(m for m, c in snap["mint_controls"].items() if (c.get("scaled_ui_amount") or {}).get("multiplier") not in (None, "1"))
        snap["mint_controls"][mint]["scaled_ui_amount"].update(new_multiplier="1", new_multiplier_effective_timestamp=0)
        token = next(t for t in self.model()["tokens"] if t["mint"] == mint)
        self.assertEqual(token["share_multiplier"], 1)

    def test_unknown_and_malformed_multiplier(self):
        for controls in ({}, {"status": "unknown"}, {"status": "ok", "scaled_ui_amount": {"multiplier": "NaN"}},
                         {"status": "ok", "scaled_ui_amount": {"multiplier": "0"}}):
            self.assertFalse(share_conversion(100, 100, controls)["multiplier_known"])
        self.assertTrue(share_conversion(100, 100, {"status": "ok"})["multiplier_known"])

    def test_preipo_pergram_and_split_reasons(self):
        rwa = self.universe["rwas"][0]
        cases = [(self.universe["rwas"][1], 150, "pre-IPO, no exchange price"),
                 (self.universe["rwas"][2], 100/31.1035, "priced per gram"),
                 (rwa, 1000, "looks like a share split or ratio (x10)"),
                 (rwa, 10, "looks like a share split or ratio (1/10)"),
                 (rwa, 140, "unit or reference mismatch beyond ±10%")]
        for r, price, reason in cases:
            with self.subTest(reason=reason):
                comparable, actual, ratio = comparability(r, price, 100)
                self.assertFalse(comparable)
                self.assertEqual(actual, reason)
                self.assertAlmostEqual(ratio, price/100)

    def test_comparability_ten_percent_boundary(self):
        for price in (90, 110):
            self.assertTrue(comparability(self.universe["rwas"][0], price, 100)[0])
        self.assertFalse(comparability(self.universe["rwas"][0], 110.001, 100)[0])

    def test_jupiter_sell_and_buy_multiplier_math(self):
        d = self.model()
        a = next(t for t in d["tokens"] if t["mint"] == "MintA")
        self.assertAlmostEqual(a["sell_10k_cost_pct"], .02)
        self.assertAlmostEqual(a["buy_10k_cost_pct"], 10000/9800-1)
        self.assertEqual(a["ladder"][1]["shares"], 100)
        self.assertEqual(a["ladder"][1]["cash_usd"], 9800)

    def test_jupiter_exception_uses_effective_multiplier(self):
        conversion = share_conversion(100, 100, {"status": "ok", "scaled_ui_amount": {"multiplier": "8"}})
        q = {"side": "sell", "size_usd": 1000, "status": 200, "in_amount": "1000", "out_amount": "995000000"}
        self.assertAlmostEqual(quote_cost(q, 2, conversion["share_multiplier"], 100)["cost_pct"], .005)

    def test_failed_quote_no_route(self):
        q = {"side": "sell", "size_usd": 10000, "status": 400}
        result = quote_cost(q, 6, 2, 100)
        self.assertEqual(result["status"], "no route at this size")
        self.assertIsNone(result["cost_pct"])

    def test_depth_filters_and_missing_values(self):
        rows = [dict(base="MINTA", market="pool", cost_to_move_down_usd=100, cost_to_move_up_usd=200),
                dict(base="minta", market="pool2", cost_to_move_down_usd=25, cost_to_move_up_usd=50),
                dict(base="MINTA", is_stale=True, cost_to_move_down_usd=999),
                dict(base="MINTA", is_anomaly=True, cost_to_move_down_usd=999),
                dict(base="OTHER", cost_to_move_down_usd=999)]
        result = token_depth("MintA", {"mint": "MintA", "tickers": rows})
        self.assertEqual(result["down_usd"], 125)
        self.assertEqual(result["up_usd"], 250)
        self.assertEqual(len(result["pools"]), 2)
        for entry in (None, {}, {"mint": "Other", "tickers": rows}, {"tickers": [{"cost_to_move_down_usd": 1}]}):
            self.assertIsNone(token_depth("MintA", entry)["down_usd"])
        self.assertEqual(token_depth("MintA", {"mint": "MintA", "tickers": [{"cost_to_move_down_usd": 0}]})["down_usd"], 0)

    def test_recorder_depth_envelope(self):
        entry = self.snapshot["depth"]["minta"]
        del entry["tickers"][0]["base"]
        self.assertEqual(token_depth("MintA", entry)["down_usd"], 100)

    def test_ladder_estimate_and_recorded_bisection(self):
        a = self.model()["tokens"][0]
        self.assertAlmostEqual(a["largest_sale_within_1pct_usd"], 4000)
        self.assertEqual(a["sale_capacity"]["method"], "ladder estimate")
        self.snapshot["exit_bisect"] = {"MintA": {"largest_sale_within_1pct_usd": 3500, "lower_usd": 3500, "upper_usd": 3600, "status": "bracket"}}
        a = self.model()["tokens"][0]
        self.assertEqual(a["largest_sale_within_1pct_usd"], 3500)
        self.assertEqual(a["sale_capacity"]["method"], "quoted bisection")

    def test_capacity_under_1k_and_no_route_bounds(self):
        rows = [{"side": "sell", "size_usd": 1000, "cost_pct": .02, "status": "ok"}]
        result = sale_capacity(rows)
        self.assertIsNone(result["largest_sale_within_1pct_usd"])
        self.assertEqual(result["status"], "under $1k")
        rows[0]["cost_pct"] = .005
        rows += [{"side": "sell", "size_usd": 10000, "cost_pct": None, "status": "no route at this size"},
                 {"side": "sell", "size_usd": 50000, "cost_pct": 0, "status": "ok"}]
        result = sale_capacity(rows)
        self.assertEqual(result["largest_sale_within_1pct_usd"], 1000)
        self.assertEqual(result["status"], "route bound")

    def test_capacity_highest_passing_is_lower_bound(self):
        result = sale_capacity([{"side": "sell", "size_usd": 1000, "cost_pct": 0, "status": "ok"}])
        self.assertEqual(result["status"], "at least")
        self.assertEqual(result["largest_sale_within_1pct_usd"], 1000)

    def test_issuer_comparison(self):
        comp = self.model()["rwas"][0]["comparison"]
        self.assertEqual(len(comp["issuers"]), 3)  # low-liquidity but tradeable included
        # The spread pairs headline-scope tokens only (A vs B); the thin token's stale price is left out.
        self.assertAlmostEqual(comp["gap_spread"], .03)
        self.assertEqual(comp["cheapest_buy_10k"]["mint"], "MintB")
        self.assertEqual(comp["best_sell_10k"]["mint"], "MintB")

    def test_headline_counts_and_percentiles(self):
        h = self.model()["headline"]
        self.assertEqual((h["over_1pct_n"], h["scope_n"]), (1, 2))
        self.assertAlmostEqual(h["median_gap"], .005)
        self.assertAlmostEqual(h["p10_gap"], -.007)
        self.assertAlmostEqual(h["p90_gap"], .017)
        self.assertEqual(h["not_comparable_n"], 3)
        self.assertEqual(h["issuer_pairs_apart_n"], 1)
        self.assertEqual(h["not_comparable_reasons"]["priced per gram"], 1)

    def test_scope_reserve_volume_and_reference_quality(self):
        self.snapshot["tokens"]["MintA"]["volume_usd_h24"] = 0
        self.snapshot["tokens"]["MintB"]["total_reserve_in_usd"] = 24999
        self.assertEqual(self.model()["headline"]["scope_n"], 0)
        self.snapshot["tokens"]["MintB"]["total_reserve_in_usd"] = 25000
        self.assertEqual(self.model()["headline"]["scope_n"], 1)
        self.snapshot["perps"]["acme"] = [dict(self.snapshot["perps"]["acme"][0], open_interest=100)]
        self.assertEqual(self.model()["headline"]["scope_n"], 0)

    def test_controls_unknown_does_not_mean_none(self):
        del self.snapshot["mint_controls"]["MintA"]
        a = self.model()["tokens"][0]
        self.assertEqual(a["controls"]["status"], "unknown")
        self.assertFalse(a["in_scope"])
        self.assertEqual(a["not_comparable_reason"], "multiplier unknown")

    def test_empty_snapshot_and_no_raw_rows(self):
        result = build({"fetched_at": self.snapshot["fetched_at"]}, self.universe)
        self.assertEqual(result["headline"]["scope_n"], 0)
        self.assertIsNone(result["headline"]["median_gap"])
        self.assertEqual(result["headline"]["not_comparable_n"], 0)
        token = self.model()["tokens"][0]
        self.assertNotIn("in_amount", token["ladder"][0])
        self.assertNotIn("out_amount", token["ladder"][0])
        self.assertNotIn("rwas_market", result)


class CalendarTests(OfflineTest):
    def test_open_and_boundary(self):
        self.assertEqual(session_at("2026-12-03T14:30:00Z")["state"], "open")
        self.assertEqual(session_at("2026-12-03T20:59:59Z")["state"], "open")
        self.assertEqual(session_at("2026-12-03T21:00:00Z")["state"], "closed")

    def test_overnight(self):
        self.assertEqual(session_at("2026-12-03T12:25:01Z")["reason"], "overnight")

    def test_weekend(self):
        self.assertEqual(session_at("2026-12-05T15:00:00Z")["reason"], "weekend")

    def test_holidays(self):
        for day in ("2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18"):
            self.assertEqual(session_at(day + "T15:00:00Z")["reason"], "holiday")

    def test_early_close(self):
        for day in ("2026-11-27", "2026-12-24"):
            self.assertEqual(session_at(day + "T17:59:59Z")["state"], "open")
            self.assertEqual(session_at(day + "T18:00:00Z")["reason"], "early close")

    def test_gold_and_outside_coverage(self):
        self.assertEqual(session_at("2026-12-03T15:00:00Z", "commodity")["label"], "n/a")
        self.assertEqual(session_at("2027-02-01T15:00:00Z")["state"], "unknown")
