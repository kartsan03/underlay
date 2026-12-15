import json
import os
import tempfile
import unittest

from rwadesk import export, study


def derived(tokens):
    return {"fetched_at": "2026-12-15T17:25:40Z", "headline": {"session": {"state": "open"}}, "tokens": tokens}


class StudyCompact(unittest.TestCase):
    def test_ladder_keys_are_strings_and_only_ok_sells_kept(self):
        t = {"in_scope": True, "mint": "m", "symbol": "spyx", "issuer": "xStocks", "rwa_id": "spy", "asset": "S&P",
             "sell_10k_cost_pct": 0.0016, "largest_sale_within_1pct_usd": 100000,
             "ladder": [{"side": "sell", "size_usd": 10000.0, "cost_pct": 0.0016, "status": "ok"},
                        {"side": "sell", "size_usd": 100000.0, "cost_pct": None, "status": "no route"},
                        {"side": "buy", "size_usd": 10000.0, "cost_pct": 0.002, "status": "ok"}]}
        row = study.compact(derived([t, dict(t, in_scope=False, mint="x")]))
        self.assertEqual(row["session"], "open")
        self.assertEqual(len(row["tokens"]), 1)
        self.assertEqual(row["tokens"][0]["sell"], {"10000": 0.0016})
        # survives a JSON round trip unchanged (int keys would not)
        self.assertEqual(json.loads(json.dumps(row))["tokens"][0]["sell"], {"10000": 0.0016})


class DisplaySymbol(unittest.TestCase):
    def test_issuer_aware_case(self):
        self.assertEqual(export.display_symbol("nvdax", "xStocks"), "NVDAx")
        self.assertEqual(export.display_symbol("spy", "Backpack Securities"), "SPY")
        self.assertEqual(export.display_symbol("rblx", "Backpack Securities"), "RBLX")
        self.assertEqual(export.display_symbol("nflx", "Backpack Securities"), "NFLX")


class ExportGuard(unittest.TestCase):
    def test_refuses_when_recheck_reports_mismatches(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "recheck.json")
            with open(bad, "w") as fh:
                json.dump({"checks": 10, "mismatches": 1}, fh)
            with self.assertRaises(SystemExit) as cm:
                export.main(["--derived", "x", "--study", "x", "--panel", "x", "--recheck", bad, "--out", d])
            self.assertIn("mismatches", str(cm.exception))

    def test_refuses_when_named_recheck_file_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as cm:
                export.main(["--derived", "x", "--study", "x", "--panel", "x", "--recheck", os.path.join(d, "none.json"), "--out", d])
            self.assertIn("not found", str(cm.exception))

    def test_refuses_recheck_without_checks(self):
        with tempfile.TemporaryDirectory() as d:
            empty = os.path.join(d, "recheck.json")
            with open(empty, "w") as fh:
                json.dump({"checks": 0, "mismatches": 0}, fh)
            with self.assertRaises(SystemExit):
                export.main(["--derived", "x", "--study", "x", "--panel", "x", "--recheck", empty, "--out", d])

    def test_only_graded_swaps_are_published(self):
        rows = [{"signature": "a", "status": "graded"}, {"signature": "b", "status": "transaction not found"},
                {"signature": "c", "status": "not a single swap between USDC and a covered token"}, "junk"]
        self.assertEqual([r["signature"] for r in export.published_fills(rows)], ["a"])



class StudyGate(unittest.TestCase):
    def test_partial_or_failed_snapshots_are_not_used(self):
        from rwadesk.study import usable
        self.assertTrue(usable({"errors": []}))
        self.assertTrue(usable({"errors": [{"stage": "coins", "error": "depth unknown"}]}))
        self.assertFalse(usable({"stopped_reason": "CoinGecko call cap reached"}))
        self.assertFalse(usable({"errors": [{"stage": "perps", "error": "HTTP 500"}]}))


if __name__ == "__main__":
    unittest.main()
