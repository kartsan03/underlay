"""Round-three regressions: synthetic quotes, offline DOM and independent replay."""

import copy
import json
from pathlib import Path
import re
import subprocess
import tempfile

from rwadesk import fetch, history, model, recheck, render
from rwadesk.http import USDC
from tests.support import FakeClient, OfflineTest


NEW_HEADLINE = (
    'sell_10k_over_1pct_n', 'sell_10k_no_route_n', 'median_sell_10k_pct',
    'median_buy_10k_pct', 'median_round_trip_10k_pct', 'median_depth_down_usd',
    'last_trade_holds_1k_n',
)
NEW_TOKEN = ('exec_sell_1k_pct', 'exec_buy_1k_pct', 'exec_mid_gap_pct', 'round_trip_10k_pct')


def buy_1k(out='495'):
    return dict(side='buy', size_usd=1000, status=200, in_amount='1000000000', out_amount=out)


class FetchRoundThreeTests(OfflineTest):
    def test_buy_1k_next_to_sell_for_every_quoted_mint_and_reserve_boundary(self):
        template = self.universe['rwas'][0]['solana_tokens'][1]
        for reserve in (999, 1000, 4999):
            mint = 'Boundary' + str(reserve)
            self.universe['rwas'][0]['solana_tokens'].append(dict(template, mint=mint))
            self.snapshot['tokens'][mint] = dict(self.snapshot['tokens']['MintB'], total_reserve_in_usd=reserve)
        client = FakeClient(self.snapshot, self.universe)
        s = fetch.fetch_snapshot(self.universe, client, fetched_at=self.snapshot['fetched_at'])
        self.assertNotIn('Boundary999', s['jupiter'])
        self.assertIn('Boundary1000', s['jupiter'])
        for mint, entry in s['jupiter'].items():
            with self.subTest(mint=mint):
                self.assertEqual([(q['side'], q['size_usd']) for q in entry['quotes'][:2]],
                                 [('sell', 1000), ('buy', 1000)])
                self.assertIn((USDC, mint, 1000000000), client.quotes)
        self.assertEqual(len(s['jupiter']['Boundary1000']['quotes']), 2)
        self.assertEqual(len(s['jupiter']['Boundary4999']['quotes']), 2)


class ModelRoundThreeTests(OfflineTest):
    def test_effective_1k_prices_and_mid_use_both_share_adjusted_quotes(self):
        self.snapshot['jupiter']['MintA']['quotes'].append(buy_1k())
        t = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertAlmostEqual(t['exec_sell_1k_pct'], -.005)
        self.assertAlmostEqual(t['exec_buy_1k_pct'], (1000 / 9.9) / 100 - 1)
        self.assertAlmostEqual(t['exec_mid_gap_pct'], ((99.5 + 1000 / 9.9) / 2) / 100 - 1)
        self.assertEqual(t['gap_pct'], .020000000000000018)

    def test_old_snapshot_missing_buy_rung_and_failed_sell_leave_mid_null(self):
        t = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertAlmostEqual(t['exec_sell_1k_pct'], -.005)
        self.assertIsNone(t['exec_buy_1k_pct'])
        self.assertIsNone(t['exec_mid_gap_pct'])
        self.snapshot['jupiter']['MintA']['quotes'].append(buy_1k())
        self.snapshot['jupiter']['MintA']['quotes'][0]['status'] = 400
        t = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertIsNone(t['exec_sell_1k_pct'])
        self.assertIsNone(t['exec_mid_gap_pct'])
        self.assertIsNotNone(t['exec_buy_1k_pct'])
        self.snapshot['jupiter']['MintA']['quotes'][0]['status'] = 200
        self.snapshot['jupiter']['MintA']['quotes'][-1]['status'] = 400
        t = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertIsNone(t['exec_buy_1k_pct'])
        self.assertIsNone(t['exec_mid_gap_pct'])

    def test_round_trip_adds_costs_and_requires_both_routes(self):
        t = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertAlmostEqual(t['round_trip_10k_pct'], .02 + 10000 / (98 * 100) - 1)
        for side in ('buy', 'sell'):
            s = copy.deepcopy(self.snapshot)
            next(q for q in s['jupiter']['MintA']['quotes'] if q['side'] == side and q['size_usd'] == 10000)['status'] = 400
            self.assertIsNone(model.build(s, self.universe)['tokens'][0]['round_trip_10k_pct'])

    def test_cost_headline_missing_routes_count_and_medians_exclude_them(self):
        # B's missing sell route is a headline problem; A supplies the only sell median.
        self.snapshot['jupiter']['MintB']['quotes'][1]['status'] = 400
        h = model.build(self.snapshot, self.universe)['headline']
        self.assertEqual((h['sell_10k_over_1pct_n'], h['scope_n'], h['sell_10k_no_route_n']), (2, 2, 1))
        self.assertAlmostEqual(h['median_sell_10k_pct'], .02)
        self.assertAlmostEqual(h['median_buy_10k_pct'], ((10000 / 9800 - 1) + (10000 / 10200 - 1)) / 2)
        self.assertAlmostEqual(h['median_round_trip_10k_pct'], .02 + 10000 / 9800 - 1)
        self.assertEqual(h['median_depth_down_usd'], 100)
        self.assertEqual(h['over_1pct_n'], 1)  # Legacy last-trade statistic stays distinct.

    def test_last_trade_confirmation_requires_correct_side_and_direction(self):
        self.snapshot['tokens']['MintB']['price_usd'] = '98'
        self.snapshot['jupiter']['MintA']['quotes'][0]['out_amount'] = '1015000000'
        self.snapshot['jupiter']['MintB']['quotes'].append(buy_1k('1025'))
        h = model.build(self.snapshot, self.universe)['headline']
        self.assertEqual((h['last_trade_holds_1k_n'], h['over_1pct_n']), (2, 2))
        self.snapshot['jupiter']['MintA']['quotes'][0]['out_amount'] = '990000000'
        self.snapshot['jupiter']['MintB']['quotes'][-1]['out_amount'] = '1000'
        h = model.build(self.snapshot, self.universe)['headline']
        self.assertEqual((h['last_trade_holds_1k_n'], h['over_1pct_n']), (0, 2))
        self.snapshot['jupiter']['MintB']['quotes'].pop()
        self.assertEqual(model.build(self.snapshot, self.universe)['headline']['last_trade_holds_1k_n'], 0)

    def test_exact_one_percent_is_not_over_and_outside_tokens_do_not_count(self):
        self.snapshot['jupiter']['MintA']['quotes'][1]['out_amount'] = '9900000000'
        h = model.build(self.snapshot, self.universe)['headline']
        self.assertEqual(h['sell_10k_over_1pct_n'], 0)
        self.snapshot['jupiter']['MintA']['quotes'][1]['out_amount'] = '9899999000'
        self.assertEqual(model.build(self.snapshot, self.universe)['headline']['sell_10k_over_1pct_n'], 1)
        self.snapshot['tokens']['MintA']['total_reserve_in_usd'] = 24999
        self.assertEqual(model.build(self.snapshot, self.universe)['headline']['sell_10k_over_1pct_n'], 0)

    def test_empty_scope_new_fields_counts_zero_medians_null(self):
        h = model.build({'fetched_at': self.snapshot['fetched_at']}, self.universe)['headline']
        for key in NEW_HEADLINE:
            self.assertEqual(h[key], None if key.startswith('median_') else 0)


class RecheckRoundThreeTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.snapshot['jupiter']['MintA']['quotes'].append(buy_1k())
        self.d = model.build(self.snapshot, self.universe)

    def test_replays_every_new_headline_field_and_exact_integer_counts(self):
        for key in NEW_HEADLINE:
            with self.subTest(field=key):
                d = copy.deepcopy(self.d)
                d['headline'][key] += 1
                errors, _ = recheck.recheck(self.snapshot, self.universe, d)
                self.assertTrue(any('headline.' + key in error for error in errors))
        for key in ('sell_10k_over_1pct_n', 'sell_10k_no_route_n', 'last_trade_holds_1k_n'):
            d = copy.deepcopy(self.d)
            d['headline'][key] = float(d['headline'][key])
            self.assertTrue(recheck.recheck(self.snapshot, self.universe, d)[0])

    def test_replays_new_token_fields_and_one_e_minus_nine_tolerance(self):
        for key in NEW_TOKEN:
            with self.subTest(field=key):
                d = copy.deepcopy(self.d)
                d['tokens'][0][key] += .001
                self.assertTrue(any(key in error for error in recheck.recheck(self.snapshot, self.universe, d)[0]))
        d = copy.deepcopy(self.d)
        d['headline']['median_sell_10k_pct'] *= 1 + .5e-9
        self.assertEqual(recheck.recheck(self.snapshot, self.universe, d)[0], [])
        d['headline']['median_sell_10k_pct'] *= 1 + 2e-9
        self.assertTrue(recheck.recheck(self.snapshot, self.universe, d)[0])

    def test_replays_depth_filters_and_nulls_without_model_import(self):
        # Only the matching, unflagged, nonnegative rows count, even with no base.
        self.snapshot['depth']['minta']['tickers'] += [
            {'cost_to_move_down_usd': 20},
            {'base': None, 'cost_to_move_down_usd': 30},
            {'base': 'MintA', 'cost_to_move_down_usd': -100},
            {'base': 'Other', 'cost_to_move_down_usd': 100000},
            {'base': 'MintA', 'cost_to_move_down_usd': 100000, 'is_stale': True},
            {'base': 'MintA', 'cost_to_move_down_usd': 100000, 'is_anomaly': True},
        ]
        d = model.build(self.snapshot, self.universe)
        self.assertEqual(d['headline']['median_depth_down_usd'], 150)
        self.assertEqual(recheck.recheck(self.snapshot, self.universe, d)[0], [])
        d['headline']['median_depth_down_usd'] = 100
        self.assertTrue(recheck.recheck(self.snapshot, self.universe, d)[0])


class RenderRoundThreeTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def test_executable_headline_scope_missing_route_disclosure_and_secondaries(self):
        self.snapshot['jupiter']['MintB']['quotes'][1]['status'] = 400
        d = model.build(self.snapshot, self.universe)
        html = render.index_page(d)
        self.assertIn('id="primary">2 of 2', html)
        for label in ("cost more than 1% to sell $10k against the real asset&#x27;s perp index on CoinGecko",
                      'incl. 1 with no $10k route', 'Median sell $10k cost', 'Median buy $10k cost',
                      'Median round trip $10k', 'CoinGecko depth ≥ $10k within 2% · Jupiter confirms',
                      'Median CoinGecko depth −2% ' + render.money(d['headline']['median_depth_down_usd']),
                      'Last-trade gaps over 1% that hold at $1k executable prices'):
            self.assertIn(label, html)
        sec_block = re.search(r'<div class="secondaries">(.*?)</div></div>', html, re.S)[1]
        self.assertEqual(sec_block.count('class="metric"'), 3)
        for key, formatter in [('median_sell_10k_pct', lambda v: render.pct(v, False)),
                               ('median_buy_10k_pct', lambda v: render.pct(v, False)),
                               ('median_round_trip_10k_pct', lambda v: render.pct(v, False))]:
            self.assertIn('<span class="sec">' + formatter(d['headline'][key]) + '</span>', html)

    def test_table_cost_order_missing_first_columns_and_endpoint_caption(self):
        self.d['tokens'][1]['sell_10k_cost_pct'] = None
        self.d['tokens'][1]['gap_pct'] = 0
        html = render.index_page(self.d)
        main = re.search(r'<section id="tokens">(.*?)</section>', html, re.S)[1]
        # Inside a group, tokens sort ascending by sell $10k cost with no route last.
        self.assertLess(main.index('ACMX'), main.index('ACMB'))
        self.assertIn('title="no $10k route">no route</span>', main)
        self.assertEqual(re.findall(r'<th scope="col"><button[^>]*>(.*?)</button></th>', main), [
            'Token / issuer', 'Sell $1k', 'Sell $10k', 'Buy $10k', 'Round trip $10k',
            'Sale within 1%', 'Depth −2% · CoinGecko', 'Last trade vs reference',
            'Controls', 'Multiplier'])
        drawer = re.search(r'<dialog id="method-drawer".*?</dialog>', html, re.S)[0]
        self.assertIn('Jupiter quote API, cost measured against the CoinGecko /derivatives index', drawer)
        self.d['tokens'][1]['sell_10k_cost_pct'] = .04
        main = re.search(r'<section id="tokens">(.*?)</section>', render.index_page(self.d), re.S)[1]
        self.assertLess(main.index('ACMX'), main.index('ACMB'))

    def test_hero_cost_axis_positions_triangle_clipping_and_problem_accent(self):
        # Axis left=220, right=1170 -> width 950 across 0..5%.
        anchor = dict(self.d['tokens'][1], sell_10k_cost_pct=0)
        for cost, shape, cls, position in [(0, 'circle', 'point', 'cx="220.00"'),
                                           (.01, 'circle', 'point', 'cx="410.00"'),
                                           (.02, 'circle', 'problem', 'cx="600.00"'),
                                           (.05, 'circle', 'problem', 'cx="1170.00"'),
                                           (.06, 'path', 'problem', 'L1170.00'),
                                           (None, 'path', 'problem', 'L1170.00')]:
            with self.subTest(cost=cost):
                t = dict(self.d['tokens'][0], sell_10k_cost_pct=cost)
                svg = render.issuer_comparison([t, anchor], self.d['rwas']).split('</svg>')[0]
                self.assertIn(f'<{shape} class="{cls}"', svg)
                self.assertIn(position, svg)
                self.assertIn('0 to 5 percent', svg)
        self.assertIn('no $10k route', render.issuer_comparison([dict(t, sell_10k_cost_pct=None), anchor], self.d['rwas']))

    def test_history_new_count_only_legacy_rows_skipped_not_zero(self):
        old = dict(self.d['headline'], fetched_at='2026-12-03T11:00:00Z', over_1pct_n=999)
        for key in NEW_HEADLINE:
            old.pop(key)
        new = dict(self.d['headline'], sell_10k_over_1pct_n=7, over_1pct_n=999)
        self.assertEqual(render.history_strip([old]), '')
        html = render.history_strip([old, new])
        self.assertIn('7 of 2', html)
        self.assertNotIn('999', html)
        self.assertNotIn('11:00:00', html)
        self.assertIn('viewBox="0 0 360 180"', html)

    def test_phone_specific_viewbox_keeps_six_pixel_dots_and_word_wrapping(self):
        html = render.index_page(self.d)
        self.assertIn('viewBox="0 0 343 ', html)
        phone = re.search(r'<svg class="strip phone-strip"(.*?)</svg>', html, re.S)[1]
        self.assertIn('r="3.5"', phone)
        # At 375px minus 32px gutters (343px), r=3.5 dots are 7.0px across.
        self.assertGreater(7 * (375 - 32) / 343, 6)
        self.assertIn('.strip.phone-strip{display:none}', render.CSS)
        self.assertIn('@media(max-width:599px){.strip.desktop-strip{display:none}.strip.phone-strip{display:block}}', render.CSS)
        self.assertRegex(render.CSS, r'td\{[^}]*overflow-wrap:break-word')
        anywhere_selectors = re.findall(r'([^{}]+)\{[^{}]*overflow-wrap:anywhere', render.CSS)
        self.assertEqual(anywhere_selectors, ['.source-cell', '.code'])

    def test_holdings_immediately_after_hero_before_history_and_snapshot_tables(self):
        html = render.index_page(self.d, [self.d['headline']])
        self.assertIn('<section id="your-holdings" hidden>', html)
        self.assertLess(html.index('<div class="kpi">'), html.index('id="tokens"'))
        self.assertLess(html.index('id="tokens"'), html.index('id="issuer-comparison"'))
        self.assertNotIn('Headline count by snapshot', html)
        method_html = render.method_page(self.d, history=[self.d['headline']])
        self.assertIn('<h2>Headline count by snapshot</h2>', method_html)

    def test_compact_records_tradeable_boundary_and_safe_encoding(self):
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 4999
        self.snapshot['tokens']['MintPre']['price_usd'] = 0
        d = model.build(self.snapshot, self.universe)
        d['tokens'][2]['symbol'] = '</script>&'
        data = json.loads(re.search(r'>(.*?)</script>', render.tokens_data(d), re.S)[1])
        fields = {'mint', 'symbol', 'issuer', 'asset', 'rwa_id', 'tradeable'}
        for t in (data[2], data[4]):
            self.assertEqual(set(t), fields)
            self.assertIs(t['tradeable'], False)
        self.assertNotIn('<', render.token_json(d))
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 5000
        data = render.token_records(model.build(self.snapshot, self.universe))
        self.assertIn('controls', data[2])
        self.assertIn('ladder', data[2])
        self.assertEqual(data[0]['share_multiplier'], 2)

    def test_rendered_index_size_bound_and_local_payload_works_without_fetch(self):
        # Stress the small synthetic fixture to the live universe's mint count.
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 4999
        d = model.build(self.snapshot, self.universe)
        for i in range(1098 - len(d['tokens'])):
            d['tokens'].append(dict(d['tokens'][2], mint=f'{i:044d}', symbol='Fixture'))
        d['tokens'][2]['symbol'] = '</script><img src=x>'
        with tempfile.TemporaryDirectory() as tmp:
            render.render(d, tmp)
            html = (Path(tmp) / 'index.html').read_text()
            self.assertLess(len(html.encode()), 250000)
            self.assertIn('<script src="assets/tokens.js"></script>', html)
            payload = (Path(tmp) / 'assets/tokens.js').read_text()
            result = subprocess.run(['node', '-e',
                'const vm=require("node:vm"),fs=require("node:fs"),el={};'
                'vm.runInNewContext(fs.readFileSync(0,"utf8"),{document:{getElementById:()=>el}});'
                'process.stdout.write(el.textContent);'], input=payload, text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            records = json.loads(result.stdout)
            self.assertEqual(records, render.token_records(d))
            self.assertLess(html.index('src="assets/tokens.js"'), html.index('id="wallet-script"'))
            self.assertNotIn('fetch(', payload)

    def test_method_plain_last_trade_explanation_and_no_price_judgment(self):
        html = render.method_page(self.d)
        self.assertIn('A last trade can be a buy or a sell; the cost to sell or buy now comes from executable quotes.', html)
        self.assertIn('both quotes are required', html)
        self.assertIn('including tokens with no $10k route', html)
        for forbidden in ('price is wrong', 'misleading', 'stale prices'):
            self.assertNotIn(forbidden, html.lower())
        asset = render.asset_page(self.d, self.d['rwas'][0])
        self.assertIn('Last trade vs reference', asset)
        self.assertNotIn('>Gap<', asset)


class HistoryRoundThreeTests(OfflineTest):
    def test_summary_adds_new_fields_and_old_rows_remain_omitted(self):
        d = model.build(self.snapshot, self.universe)
        with tempfile.TemporaryDirectory() as tmp:
            row = history.summarize(d, tmp)
            self.assertEqual(row['sell_10k_over_1pct_n'], 1)
            self.assertAlmostEqual(row['median_sell_10k_pct'], .0095)
            self.assertEqual(history.build_history(tmp), [row])
            for key in NEW_HEADLINE:
                d['headline'].pop(key)
            d['headline']['fetched_at'] = '2026-12-03T11:00:00Z'
            old = history.summarize(d, tmp)
            self.assertNotIn('sell_10k_over_1pct_n', old)
            self.assertEqual(render.history_strip([old]), '')
