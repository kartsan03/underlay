import contextlib
import io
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



class EndToEnd(unittest.TestCase):
    """The guards above, through the code paths that use them (export.main, study.panel, weekend_chart, recheck.main)."""

    def setUp(self):
        from tests.support import FIXTURES
        from rwadesk.common import read_json
        from rwadesk.model import build
        self.FIXTURES = FIXTURES
        self.snap, self.uni = read_json(FIXTURES / "snapshot.json"), read_json(FIXTURES / "universe.json")
        self.derived = build(self.snap, self.uni)

    def run_export(self, d, fills=None, recheck=None, extra=()):
        from rwadesk.common import write_json
        from rwadesk.study import compact
        write_json(f"{d}/derived.json", self.derived)
        write_json(f"{d}/panel.json", [compact(self.derived)])
        write_json(f"{d}/recheck.json", recheck or {"checks": 10, "mismatches": 0, "status": "PASS"})
        args = ["--derived", f"{d}/derived.json", "--study", "docs/study", "--panel", f"{d}/panel.json",
                "--recheck", f"{d}/recheck.json", "--out", f"{d}/out", *extra]
        if fills is not None:
            write_json(f"{d}/fills.json", fills)
            args += ["--fills", f"{d}/fills.json"]
        with contextlib.redirect_stdout(io.StringIO()):
            export.main(args)
        with open(f"{d}/out/swaps.json") as fh:
            return json.load(fh)

    def test_export_publishes_only_graded_swaps(self):
        rows = [{"signature": "a", "status": "graded"}, {"signature": "b", "status": "transaction not found"},
                {"signature": "c", "status": "not a single swap between USDC and a covered token"}]
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual([r["signature"] for r in self.run_export(d, rows)], ["a"])
        with tempfile.TemporaryDirectory() as d:  # the {"fills": [...]} file run.load_fills reads
            self.assertEqual([r["signature"] for r in self.run_export(d, {"fills": rows})], ["a"])

    def test_export_refuses_odd_fills_file_and_missing_flags(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                self.run_export(d, {"rows": []})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                self.run_export(d, extra=["--fills", os.path.join(d, "missing.json")])
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):  # --recheck is required
                export.main(["--derived", "x", "--study", "x", "--panel", "x", "--out", d])

    def test_export_refuses_failed_recheck(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                self.run_export(d, recheck={"checks": 10, "mismatches": 2, "status": "FAIL"})

    def test_recheck_main_writes_the_summary_export_reads(self):
        from rwadesk.common import write_json
        from rwadesk.recheck import main as recheck_main
        with tempfile.TemporaryDirectory() as d:
            write_json(f"{d}/derived.json", self.derived)
            with contextlib.redirect_stdout(io.StringIO()):
                code = recheck_main(["--snapshot", str(self.FIXTURES / "snapshot.json"), "--universe", str(self.FIXTURES / "universe.json"),
                                     "--derived", f"{d}/derived.json", "--out", f"{d}/recheck.json"])
            self.assertEqual(code, 0)
            with open(f"{d}/recheck.json") as fh:
                summary = json.load(fh)
            self.assertEqual((summary["mismatches"], summary["status"]), (0, "PASS"))
            self.assertGreater(summary["checks"], 100)

    def _gz(self, d, day, name, snap):
        import gzip
        os.makedirs(os.path.join(d, day), exist_ok=True)
        path = os.path.join(d, day, name)
        with gzip.open(path, "wt") as fh:
            json.dump(snap, fh)
        return path

    def test_panel_and_weekend_chart_skip_partial_snapshots(self):
        from unittest import mock
        from rwadesk import study
        stopped = dict(self.snap, stopped_reason="CoinGecko call cap reached")
        failed = dict(self.snap, errors=[{"stage": "perps", "error": "HTTP 500"}])
        with tempfile.TemporaryDirectory() as d:
            paths = [self._gz(d, "2026-12-05", "2100.json.gz", stopped), self._gz(d, "2026-12-05", "2200.json.gz", failed)]
            with mock.patch.object(study, "build", side_effect=AssertionError("a partial snapshot reached the model")):
                self.assertEqual(study.panel(paths, self.uni), [])
                out = study.weekend_chart(paths, self.uni, [("2026-12-05", "2026-12-08")])
            self.assertEqual(sum(len(w.get("points", [])) for w in (out.get("weekends", []) if isinstance(out, dict) else out)), 0)


if __name__ == "__main__":
    unittest.main()
