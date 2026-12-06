"""Round 11: freshness limits on the headline scope, gap direction in words, the first-screen cost label."""
import copy
from datetime import timedelta
import unittest
import unittest.mock

from rwadesk import model, render
from rwadesk.common import timestamp
from rwadesk.recheck import recheck

from tests.support import OfflineTest


def set_quote_times(snapshot, minutes, mints=None):
    """Stamp every quote `minutes` after fetched_at (the fixture index is 1 min old, so skew = minutes + 1)."""
    at = (timestamp(snapshot["fetched_at"]) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for mint, source in snapshot["jupiter"].items():
        if mints is None or mint in mints:
            for q in source.get("quotes", []):
                q["at"] = at


class FreshnessScopeTests(OfflineTest):
    def in_scope_mint(self):
        set_quote_times(self.snapshot, 2)
        d = model.build(self.snapshot, self.universe)
        t = next(t for t in d["tokens"] if t["in_scope"] and t["quote_index_skew_min"] is not None)
        return t["mint"], t["quote_index_skew_min"]

    def test_quotes_far_from_the_index_time_leave_the_headline_and_recheck_agrees(self):
        mint, skew = self.in_scope_mint()
        before = model.build(self.snapshot, self.universe)["headline"]["scope_n"]
        set_quote_times(self.snapshot, 31, {mint})
        d = model.build(self.snapshot, self.universe)
        t = next(t for t in d["tokens"] if t["mint"] == mint)
        self.assertGreater(t["quote_index_skew_min"], 30)
        self.assertFalse(t["in_scope"])
        self.assertEqual(d["headline"]["scope_n"], before - 1)
        self.assertIn("quotes over 30 min from the index time", render.outside_reason(t))
        mismatches, checks = recheck(self.snapshot, self.universe, d)
        self.assertEqual(mismatches, [])
        self.assertGreater(checks, 0)

    def test_quotes_within_30_min_stay_in_scope(self):
        mint, skew = self.in_scope_mint()
        set_quote_times(self.snapshot, 29, {mint})
        t = next(t for t in model.build(self.snapshot, self.universe)["tokens"] if t["mint"] == mint)
        self.assertLessEqual(t["quote_index_skew_min"], 30)
        self.assertTrue(t["in_scope"])

    def test_old_index_leaves_the_headline_and_recheck_agrees(self):
        d = model.build(self.snapshot, self.universe)
        t = next(t for t in d["tokens"] if t["in_scope"])
        with unittest.mock.patch.object(model, "MAX_REFERENCE_AGE_MIN", -1):
            # The model limit alone changes: the recheck keeps 60 min, so it must report the difference.
            changed = model.build(self.snapshot, self.universe)
            self.assertFalse(next(x for x in changed["tokens"] if x["mint"] == t["mint"])["in_scope"])
            mismatches, _ = recheck(self.snapshot, self.universe, changed)
            self.assertTrue(any("in_scope" in m for m in mismatches))
        self.assertEqual(t["reference_age_min"], next(r for r in d["rwas"] if r["id"] == t["rwa_id"])["reference"]["age_minutes"])


class WordingTests(OfflineTest):
    def test_direction_in_words(self):
        self.assertEqual(render.direction(.0363, "the perp index"), "3.63% above the perp index")
        self.assertEqual(render.direction(-.0414, "Kamino"), "4.14% below Kamino")
        self.assertEqual(render.direction(0, "Kamino"), "equal to Kamino")
        self.assertEqual(render.direction(None, "Kamino"), "—")
        self.assertEqual(render.alt_names({"unit": "per_troy_ounce"}), ("Pyth's onchain gold price", "Pyth"))
        self.assertEqual(render.alt_names({"unit": "per_raw_unit_assumed"}), ("Kamino's onchain stock price", "Kamino"))

    def test_first_screen_cost_label_names_side_size_reference_and_times(self):
        set_quote_times(self.snapshot, 2)
        d = model.build(self.snapshot, self.universe)
        html = render.index_page(d)
        self.assertRegex(html, r'id="decision-quote-label" class="meta">Sell \$10,000: cost vs the perp index · quoted \d\d:\d\d UTC · index \d\d:\d\d UTC<')
        t = next(t for t in d["tokens"] if t["in_scope"])
        estimate = render.quote_label(t, "sell", 5500, {"label": "between quoted sizes"}, d["fetched_at"])
        self.assertEqual(estimate, "Sell $5,500: cost vs the perp index · estimate between quoted sizes, not a quote")
        visible = html.split('id="decision"')[1].split('<script type="application/json"')[0]
        self.assertNotIn("oracle", visible.lower())


class PhoneTableTests(OfflineTest):
    def test_phone_desk_table_keeps_token_sell_buy_and_capacity_columns(self):
        rule = next(line for line in render.CSS.splitlines() if "#desk-table th:nth-child(2)" in line)
        self.assertTrue(rule.startswith("@media(max-width:599px)"))
        hidden = rule.split("{display:none}")[0]
        for kept in (1, 3, 4, 6):
            self.assertNotIn(f"nth-child({kept})", hidden)
        for gone in (2, 5, 7, 8, 9, 10):
            self.assertIn(f"#desk-table td:nth-child({gone})", hidden)
        self.assertIn("#desk-table{table-layout:fixed;width:100%}", rule)


if __name__ == "__main__":
    unittest.main()
