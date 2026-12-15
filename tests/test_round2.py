import contextlib
import copy
import io
import json
from pathlib import Path
import re
import tempfile

from rwadesk import model, render
from rwadesk.common import read_json, write_json
from tests.support import FIXTURES, OfflineTest, SECRET


class RoundTwoTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def test_headline_table_scoped_only_sorted_and_outside_reasons(self):
        self.d['tokens'][1]['gap_pct'] = -.03
        self.d['tokens'][2].update(volume_24h_usd=0, reference_quality='weak')
        html = render.index_page(self.d)
        main = re.search(r'<section id="tokens">(.*?)</section>', html, re.S)[1]
        self.assertNotIn('ACML', main)
        self.assertLess(main.index('ACMB'), main.index('ACMX'))
        outside = re.search(r'<section id="outside-scope">(.*?)</section>', html, re.S)
        self.assertIsNotNone(outside)
        self.assertIn('Outside headline scope', outside[1])
        for reason in ('reserve under $25k', 'no trades in 24 h', 'reference weak'):
            self.assertIn(reason, outside[1])
        self.assertLess(html.index('id="tokens"'), html.index('id="outside-scope"'))
        self.assertLess(html.index('id="outside-scope"'), html.index('id="not-comparable"'))
        self.assertLess(html.index('id="your-holdings"'), html.index('id="tokens"'))

    def test_cost_over_100_capped_on_all_snapshot_surfaces(self):
        token = self.d['tokens'][0]
        token['sell_10k_cost_pct'] = 290.79
        token['buy_10k_cost_pct'] = -1.01
        token['ladder'][0]['cost_pct'] = 290.79
        for html in (render.index_page(self.d), render.asset_page(self.d, self.d['rwas'][0])):
            # Embedded JSON keeps the exact numeric value; the visible cost is capped.
            visible = re.sub(r'<script\b.*?</script>', '', html, flags=re.S)
            self.assertIn('over +100%', visible)
            self.assertIn('over −100%', visible)
            self.assertNotIn('29079', visible)
        self.assertIn('+100.00%', render.badge(1, False))
        self.assertNotIn('bad', render.badge(-1.01, False))

    def test_raw_numbers_plain_and_at_most_six_significant_digits(self):
        cases = {4.4292922617319795e-6: '0.00000443', .123456789: '0.123457',
                 1234567.89: '1234570', 1e-12: '0.000000000001', -1.239e-7: '-0.000000124', 0: '0'}
        for value, expected in cases.items():
            self.assertEqual(render.raw(value), expected)
        rwa = self.d['rwas'][0]
        rwa['hedge']['median_basis'] = 4.4292922617319795e-6
        rwa['reference']['kept'][0].update(basis=4.4292922617319795e-6, funding_rate='0.123456789')
        visible = re.sub(r'<script\b.*?</script>', '', render.asset_page(self.d, rwa), flags=re.S)
        self.assertIn('Median basis: 0.00000443', visible)
        self.assertIn('<td>0.123457</td>', visible)
        self.assertNotIn('e-06', visible)

    def test_phone_wrap_grid_and_scaling_strip_not_forced_wide(self):
        css = render.CSS
        phone = css[css.index('@media(max-width:700px)'):]
        self.assertIn('overflow-wrap:anywhere', css)
        self.assertIn('flex-wrap:wrap', re.search(r'nav\{([^}]+)', css)[1])
        self.assertIn('max-width:100%', phone)
        self.assertIn('grid-template-columns:repeat(2,minmax(0,1fr))', phone)
        self.assertNotIn('min-width:1000px', css)
        self.assertRegex(css, r'\.scroll\{[^}]*overflow-x:auto;max-width:100%')
        self.assertRegex(css, r'\.strip\{[^}]*width:100%;height:auto')
        html = render.index_page(self.d)
        self.assertIn('viewBox="0 0 1200 ', html)
        self.assertIn('viewBox="0 0 343 ', html)
        self.assertEqual(html.count('<svg'), 2)
        self.assertEqual(html.count('<circle'), 2 * self.d['headline']['scope_n'])

    def test_multiplier_future_action_with_utc_date_and_in_force(self):
        scaled = self.snapshot['mint_controls']['MintA']['scaled_ui_amount']
        scaled.update(new_multiplier='3', new_multiplier_effective_timestamp=1796385600)
        d = model.build(self.snapshot, self.universe)
        html = render.asset_page(d, d['rwas'][0])
        self.assertIn('Multiplier in force: 2', html)
        self.assertIn('multiplier changes to 3 on 2026-12-04 12:00:00 UTC', html)

    def test_multiplier_past_action_uses_scheduled_value(self):
        scaled = self.snapshot['mint_controls']['MintA']['scaled_ui_amount']
        scaled.update(new_multiplier='3', new_multiplier_effective_timestamp=1796212800)
        d = model.build(self.snapshot, self.universe)
        html = render.asset_page(d, d['rwas'][0])
        self.assertIn('Multiplier in force: 3', html)
        self.assertIn('in force since 2026-12-02 12:00:00 UTC', html)
        self.assertNotIn('multiplier changes to 3 on', html)

    def test_tokens_data_allowlist_decimals_cheaper_and_no_venues_or_key(self):
        self.d['unexpected_secret'] = SECRET
        html = render.index_page(self.d)
        match = re.search(r'<script type="application/json" id="tokens-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        data = json.loads(match[1])
        self.assertEqual(len(data), len(self.d['tokens']))
        token = data[0]
        self.assertEqual(token['decimals'], 2)
        self.assertEqual(token['share_multiplier'], 2)
        self.assertEqual(token['cheaper_issuer']['mint'], 'MintB')
        self.assertEqual(token['fetched_at'], self.d['fetched_at'])
        self.assertIn('freeze', token['controls']['flags'])
        self.assertTrue(all(rung['side'] == 'sell' for rung in token['ladder']))
        self.assertEqual(set(token['sale_capacity']), set(self.d['tokens'][0]['sale_capacity']))
        for forbidden in ('kept', 'dropped', 'funding', 'Venue A', 'top_pools', 'api_key', SECRET):
            self.assertNotIn(forbidden, match[1])

    def test_tokens_json_cannot_close_script_or_inject_markup(self):
        self.d['tokens'][0]['symbol'] = '</script><img src=x onerror=alert(1)>'
        html = render.index_page(self.d)
        data = re.search(r'<script type="application/json" id="tokens-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(data)
        self.assertNotIn('<', data[1])
        self.assertEqual(json.loads(data[1])[0]['symbol'], self.d['tokens'][0]['symbol'])

    def test_holdings_markup_privacy_hidden_connect_and_hairline_inputs(self):
        html = render.index_page(self.d)
        self.assertIn('<section id="your-holdings" hidden><h2>Your holdings</h2>', html)
        self.assertIn('id="holdings-lookup" type="button">Look up', html)
        self.assertIn('id="wallet-connect" type="button">Connect wallet', html)
        self.assertIn('id="wallet-select" aria-label="Wallet" hidden', html)
        self.assertNotIn("This site has no server.", html)
        self.assertIn("Your address goes from your browser to Jupiter's API only; nothing is stored.", html)
        self.assertRegex(render.CSS, r'button,input,select\{[^}]*border:1px solid var\(--line\)')
        script = re.search(r'<script id="wallet-script">(.*?)</script>', html, re.S)[1]
        for forbidden in ('api.mainnet-beta', 'getTokenAccounts', 'getBalance', 'getLatestBlockhash', 'localStorage', 'sessionStorage', 'https://api.'):
            self.assertNotIn(forbidden, script)

    def test_asset_preview_for_comparable_tokens_only(self):
        html = render.asset_page(self.d, self.d['rwas'][0])
        self.assertIn('id="swap-preview"', html)
        for mint in ('MintA', 'MintB', 'MintLow'):
            self.assertIn(f'data-swap-mint="{mint}"', html)
        self.assertNotIn('data-swap-mint="MintSplit"', html)
        self.assertIn('id="wallet-script"', html)
        data = json.loads(re.search(r'<script type="application/json" id="tokens-data">(.*?)</script>', html, re.S)[1])
        self.assertTrue(all(t['rwa_id'] == 'acme' for t in data))

    def test_capacity_and_failed_route_are_problem_accents(self):
        token = self.d['tokens'][0]
        token['sale_capacity'] = {'status': 'under $1k', 'largest_sale_within_1pct_usd': None}
        self.assertIn('class="bad"', render.capacity_label(token))
        token['sell_10k_cost_pct'] = None
        token['ladder'] = [{'side': 'sell', 'size_usd': 10000, 'cost_pct': None, 'status': 'no route at this size',
                            'shares': None, 'cash_usd': None}]
        self.assertIn('class="bad"', render.fill_label(token, 'sell'))
        html = render.asset_page(self.d, self.d['rwas'][0])
        ladder = re.search(r'<h2>Jupiter ladder</h2>(.*?)</section>', html, re.S)[1]
        self.assertIn('<span class="bad">no route at this size</span>', ladder)

    def test_slim_cli_aggregates_rows_and_preserves_totals_without_mutation(self):
        original = copy.deepcopy(self.d)
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / 'in.json', Path(tmp) / 'out.json'
            write_json(source, self.d)
            with contextlib.redirect_stdout(io.StringIO()):
                model.main(['--slim', str(source), str(out)])
            slim = read_json(out)
        self.assertEqual(self.d, original)
        self.assertEqual(slim['headline'], self.d['headline'])
        for before, after in zip(self.d['tokens'], slim['tokens']):
            for key in before.keys() - {'price_usd', 'reserve_usd', 'volume_24h_usd'}:
                self.assertEqual(after[key], before[key])
        for before, after in zip(self.d['rwas'], slim['rwas']):
            ref, compact = before['reference'], after['reference']
            self.assertEqual(compact['kept'], {'kept': len(ref['kept'])})
            self.assertEqual(sum(compact['dropped'].values()), len(ref['dropped']))
            for key in ('price', 'first_median', 'venue_count', 'venue_spread', 'venue_iqr', 'quality'):
                self.assertEqual(ref[key], compact[key])
            for hedge in (after['hedge'], compact['hedge']):
                self.assertNotIn('funding', hedge)
                self.assertEqual(hedge['total_open_interest_usd'], before['hedge']['total_open_interest_usd'])
                self.assertEqual(hedge['median_basis'], before['hedge']['median_basis'])
                self.assertEqual(hedge['funding_venue_count'], len(before['hedge']['funding']))
        self.assertEqual(model.slim(slim), slim)

    def test_slim_synthetic_fixture_renders_counts_instead_of_venue_table(self):
        d = read_json(FIXTURES / 'derived-slim.json')
        with tempfile.TemporaryDirectory() as tmp:
            render.render(d, tmp)
            html = (Path(tmp) / 'asset/acme.html').read_text()
            self.assertIn('Slim sample · per-venue rows omitted', html)
            self.assertIn('Venue / contract count', html)
            self.assertNotIn('Venue / contract</th>', html)
            self.assertNotIn('Venue A', html)
            self.assertIn('Open interest: $4,000,000', html)
            self.assertIn('id="wallet-script"', (Path(tmp) / 'index.html').read_text())

    def test_readme_keyless_render_command_and_no_obsolete_wallet_claim(self):
        readme = (Path(__file__).parents[1] / 'README.md').read_text()
        self.assertIn('## Run it yourself', readme)
        self.assertIn('cd web && npm ci && npm run build', readme)  # keyless: the site builds from committed data
        self.assertNotIn('No wallet access, swaps or deployment', readme)
