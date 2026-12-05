from rwadesk import history, model, recheck, render
from tests.support import OfflineTest


class DepthHeadlineTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)
        self.scope = [t for t in self.d['tokens'] if t['in_scope']]
        self.assertGreaterEqual(len(self.scope), 2)

    def counts(self):
        h = model.headlines(self.d['tokens'], self.d['rwas'], self.d['fetched_at'])
        return h['depth_known_n'], h['depth_10k_n'], h['depth_10k_confirmed_n']

    def test_counts_known_10k_and_jupiter_confirmed(self):
        a, b = self.scope[:2]
        a['depth']['down_usd'], a['sell_10k_cost_pct'] = 12000, .015
        b['depth']['down_usd'], b['sell_10k_cost_pct'] = 20000, .025  # deep pool, Jupiter says over 2%
        self.assertEqual(self.counts()[1:], (2, 1))
        b['sell_10k_cost_pct'] = None  # a missing route never confirms
        self.assertEqual(self.counts()[1:], (2, 1))
        b['depth']['down_usd'] = 9999.99  # under $10k is known but not counted
        self.assertEqual(self.counts()[1:], (1, 1))
        a['sell_10k_cost_pct'] = .02  # exactly 2% confirms
        self.assertEqual(self.counts()[2], 1)
        a['depth']['down_usd'] = None  # unknown depth leaves every count
        known, deep, confirmed = self.counts()
        self.assertEqual((deep, confirmed), (0, 0))
        self.assertEqual(known, sum(t['depth']['down_usd'] is not None for t in self.scope))

    def test_recheck_replays_each_count_independently(self):
        errors, _ = recheck.recheck(self.snapshot, self.universe, self.d)
        self.assertEqual(errors, [])
        for key in ('depth_known_n', 'depth_10k_n', 'depth_10k_confirmed_n'):
            changed = model.build(self.snapshot, self.universe)
            changed['headline'][key] += 1
            errors, _ = recheck.recheck(self.snapshot, self.universe, changed)
            self.assertEqual(len(errors), 1)
            self.assertIn('headline.' + key, errors[0])

    def test_index_names_coingecko_and_shows_verified_depth_count(self):
        h = self.d['headline']
        h.update(depth_known_n=80, depth_10k_n=26, depth_10k_confirmed_n=25, median_depth_down_usd=3967.2)
        html = render.index_page(self.d)
        self.assertIn("against the real asset&#x27;s perp index on CoinGecko", html)
        self.assertNotIn("with no $10k route", html)
        self.assertIn('<span class="sec">26 of 80</span><span class="meta">CoinGecko depth ≥ $10k within 2% · Jupiter confirms 25</span>', html)
        self.assertIn('Median CoinGecko depth −2% $3,967', html)
        self.assertNotIn('Median depth −2% · CoinGecko', html)

    def test_legacy_derived_without_counts_keeps_median_depth_secondary(self):
        for key in ('depth_known_n', 'depth_10k_n', 'depth_10k_confirmed_n'):
            del self.d['headline'][key]
        html = render.index_page(self.d)
        self.assertIn('Median depth −2% · CoinGecko', html)
        self.assertNotIn('Median CoinGecko depth −2%', html)

    def test_history_rows_keep_the_counts(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            row = history.summarize(self.d, tmp)
        for key in ('depth_known_n', 'depth_10k_n', 'depth_10k_confirmed_n'):
            self.assertEqual(row[key], self.d['headline'][key])

    def test_method_page_explains_the_conservative_depth_count(self):
        self.assertIn("so CoinGecko&#x27;s figure is the conservative one", render.method_page(self.d))
