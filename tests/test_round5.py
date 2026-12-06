import contextlib
import copy
import io
from pathlib import Path
import re
import tempfile
from unittest.mock import patch

from rwadesk import fetch, model, recheck, render
from rwadesk.common import read_json, write_json
from tests import test_wallet
from tests.support import FakeClient, OfflineTest


def flagged(snapshot):
    snapshot['tokens']['MintA']['price_usd'] = '100'
    snapshot['mint_controls']['MintA']['scaled_ui_amount']['multiplier'] = '8'
    snapshot['jupiter']['MintA']['quotes'] = [
        {'side': 'sell', 'size_usd': 1000, 'status': 200, 'in_amount': '125', 'out_amount': '995000000'},
        {'side': 'buy', 'size_usd': 1000, 'status': 200, 'in_amount': '1000000000', 'out_amount': '125'},
        {'side': 'sell', 'size_usd': 10000, 'status': 200, 'in_amount': '1250', 'out_amount': '9800000000'},
        {'side': 'buy', 'size_usd': 10000, 'status': 200, 'in_amount': '10000000000', 'out_amount': '1250'},
    ]


class FlaggedModelTests(OfflineTest):
    def test_flag_retains_in_force_mint_multiplier_and_per_share_price(self):
        ctrl = {'status': 'ok', 'scaled_ui_amount': {
            'multiplier': '2', 'new_multiplier': '8', 'new_multiplier_effective_timestamp': 1000}}
        converted = model.share_conversion(100, 100, ctrl, at_epoch=1000)
        self.assertEqual(converted['per_share_price'], 100)
        self.assertEqual(converted['multiplier'], 8)
        self.assertEqual(converted['share_multiplier'], 8)
        self.assertEqual(converted['multiplier_flag'], 'price source already applies the multiplier')
        ordinary = model.share_conversion(800, 100, ctrl, at_epoch=1000)
        self.assertEqual(ordinary['per_share_price'], 100)
        self.assertEqual(ordinary['share_multiplier'], 8)
        self.assertIsNone(ordinary['multiplier_flag'])

    def test_flagged_buy_and_sell_raw_fills_stay_near_reference(self):
        flagged(self.snapshot)
        token = model.build(self.snapshot, self.universe)['tokens'][0]
        self.assertEqual(token['gap_pct'], 0)
        self.assertEqual(token['ladder'][0]['shares'], 10)
        self.assertAlmostEqual(token['exec_sell_1k_pct'], -.005)
        self.assertAlmostEqual(token['exec_buy_1k_pct'], 0)
        self.assertAlmostEqual(token['sell_10k_cost_pct'], .02)
        self.assertAlmostEqual(token['buy_10k_cost_pct'], 0)


class FlaggedRecheckTests(OfflineTest):
    def test_independent_replay_uses_mint_multiplier_when_price_is_per_share(self):
        flagged(self.snapshot)
        rwa = self.universe['rwas'][0]
        ref = recheck.replay_reference(rwa, self.snapshot['perps']['acme'], self.snapshot['fetched_at'])
        token = recheck.replay_token(rwa, rwa['solana_tokens'][0], self.snapshot, ref)
        self.assertEqual(token['share_multiplier'], 8)
        self.assertEqual(token['per_share_price'], 100)
        self.assertAlmostEqual(token['exec_sell_1k_pct'], -.005)

    def test_recheck_rejects_old_flagged_fill_multiplier_one(self):
        flagged(self.snapshot)
        d = model.build(self.snapshot, self.universe)
        self.assertEqual(recheck.recheck(self.snapshot, self.universe, d)[0], [])
        d['tokens'][0]['share_multiplier'] = 1.
        errors, _ = recheck.recheck(self.snapshot, self.universe, d)
        self.assertTrue(any('token.MintA.share_multiplier' in e for e in errors))


class FlaggedFetchTests(OfflineTest):

    def setUp(self):
        super().setUp()
        # Quotes are stamped with the fixture's own time, as in a real run where fetched_at is "now".
        clock = patch('rwadesk.fetch.utc_now', return_value=self.snapshot['fetched_at'])
        clock.start()
        self.addCleanup(clock.stop)
    def capture(self):
        flagged(self.snapshot)
        self.snapshot['tokens']['MintPre']['price_usd'] = '100'
        self.snapshot['mint_controls']['MintPre']['scaled_ui_amount']['multiplier'] = '2'
        events = []
        class Client(FakeClient):
            def cg(self, path, **params):
                events.append(('cg', path))
                return super().cg(path, **params)

            def jup_quote(self, incoming, outgoing, amount):
                mint = outgoing if incoming == fetch.USDC else incoming
                events.append(('quote', mint, incoming, amount))
                return super().jup_quote(incoming, outgoing, amount)
        client = Client(self.snapshot, self.universe)
        original = fetch.bisect_exit_ladder
        def bisect(client, token, source):
            events.append(('bisect', token['mint'], copy.deepcopy(token)))
            return original(client, token, source)
        with patch('rwadesk.fetch.bisect_exit_ladder', side_effect=bisect):
            result = fetch.fetch_snapshot(self.universe, client, fetched_at=self.snapshot['fetched_at'])
        return result, events

    def test_reladder_all_flagged_tokens_including_out_of_scope_and_leave_others_alone(self):
        result, events = self.capture()
        for mint, price in [('MintA', 800), ('MintPre', 200)]:
            source = result['jupiter'][mint]
            self.assertTrue(source['resized_for_multiplier'])
            self.assertEqual(source['price_used'], price)
            self.assertEqual([(q['side'], q['size_usd']) for q in source['quotes']], [
                ('sell', 1000), ('buy', 1000), ('sell', 10000), ('sell', 50000),
                ('sell', 100000), ('sell', 250000), ('sell', 1000000), ('buy', 10000)])
        self.assertNotIn('MintPre', result['exit_bisect'])
        self.assertNotIn('resized_for_multiplier', result['jupiter']['MintB'])
        self.assertEqual(result['jupiter']['MintB']['price_used'], 99)
        first_bisect = next(i for i, e in enumerate(events) if e[0] == 'bisect')
        for mint, repeats in [('MintA', 2), ('MintPre', 2), ('MintB', 1)]:
            calls = [e for e in events[:first_bisect] if e[:2] == ('quote', mint)]
            self.assertEqual(len(calls), repeats * len(result['jupiter'][mint]['quotes']))

    def test_resized_raw_amounts_and_rebuilt_costs_are_used_before_bisection(self):
        result, events = self.capture()
        source = result['jupiter']['MintA']
        self.assertEqual(source['quotes'][0]['in_amount'], '125')
        self.assertEqual(source['quotes'][2]['in_amount'], '1250')
        last_market = max(i for i, e in enumerate(events) if e[0] == 'cg')
        first_bisect = next(i for i, e in enumerate(events) if e[0] == 'bisect')
        resized = [e for e in events[last_market + 1:first_bisect] if e[:2] == ('quote', 'MintA')]
        self.assertEqual(len(resized), len(source['quotes']))
        self.assertEqual(resized[0][-1], 125)
        token = next(e[2] for e in events if e[:2] == ('bisect', 'MintA'))
        self.assertAlmostEqual(token['ladder'][0]['cost_pct'], .002)
        self.assertEqual(token['share_multiplier'], 8)
        self.assertTrue(result['exit_bisect']['MintA']['quotes'])
        for row in result['exit_bisect']['MintA']['quotes']:
            self.assertEqual(int(row['in_amount']), int(row['size_usd'] / 800 * 100))


class PublicSlimTests(OfflineTest):
    def test_slim_keeps_tradeable_assets_and_all_token_identities(self):
        self.snapshot['tokens']['MintPre']['price_usd'] = 0
        d = model.build(self.snapshot, self.universe)
        slim = model.slim(d)
        self.assertEqual({r['id'] for r in slim['rwas']}, {'acme', 'gold'})
        self.assertEqual({t['mint'] for t in slim['tokens']}, {t['mint'] for t in d['tokens']})
        self.assertEqual(slim['headline'], d['headline'])
        self.assertEqual(model.slim(slim), slim)

    def test_slim_cli_writes_compact_json_and_still_supports_gzip(self):
        d = model.build(self.snapshot, self.universe)
        with tempfile.TemporaryDirectory() as tmp:
            source, out, zipped = (Path(tmp) / name for name in ('full.json', 'slim.json', 'slim.json.gz'))
            write_json(source, d)
            with contextlib.redirect_stdout(io.StringIO()):
                model.main(['--slim', str(source), str(out)])
                model.main(['--slim', str(source), str(zipped)])
            self.assertEqual(len(out.read_text().splitlines()), 1)
            self.assertEqual(read_json(out), model.slim(d))
            self.assertEqual(read_json(zipped), read_json(out))

    def test_slim_removes_raw_keys_preserves_derived_values_and_is_idempotent(self):
        d = model.build(self.snapshot, self.universe)
        before = copy.deepcopy(d)
        slim = model.slim(d)
        for full, token in zip(d['tokens'], slim['tokens']):
            self.assertTrue({'price_usd', 'reserve_usd', 'volume_24h_usd'}.isdisjoint(token))
            for key in ('per_share_price', 'ratio', 'gap_pct', 'ladder', 'depth', 'controls'):
                self.assertEqual(token[key], full[key])
        self.assertEqual(d, before)
        self.assertEqual(model.slim(slim), slim)

    def test_nontradeable_tokens_keep_exact_identity_fields_only(self):
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 4999
        self.snapshot['tokens']['MintPre']['price_usd'] = 0
        slim = model.slim(model.build(self.snapshot, self.universe))
        identity = {'mint', 'symbol', 'issuer', 'asset', 'rwa_id', 'asset_type', 'tradeable'}
        for token in slim['tokens']:
            if token['mint'] in ('MintLow', 'MintPre'):
                self.assertEqual(set(token), identity)
                self.assertIs(token['tradeable'], False)

    def test_reserve_bands_and_trading_flags_match_full_scope_reasons(self):
        self.snapshot['tokens']['MintA']['total_reserve_in_usd'] = 25000
        self.snapshot['tokens']['MintB'].update(total_reserve_in_usd=5000, volume_usd_h24=0)
        d = model.build(self.snapshot, self.universe)
        slim = model.slim(d)
        self.assertEqual(slim['tokens'][0]['reserve_band'], '$25k+')
        self.assertEqual(slim['tokens'][1]['reserve_band'], '$5k-$25k')
        self.assertIs(slim['tokens'][0]['traded_24h'], True)
        self.assertIs(slim['tokens'][1]['traded_24h'], False)
        for full, token in zip(d['tokens'], slim['tokens']):
            if full['tradeable']:
                self.assertEqual(render.outside_reason(token), render.outside_reason(full))

    def test_slim_renders_with_pruned_tokens_and_same_index_and_reasons(self):
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 4999
        self.snapshot['tokens']['MintB'].update(total_reserve_in_usd=20000, volume_usd_h24=0)
        d = model.build(self.snapshot, self.universe)
        slim = model.slim(d)
        self.assertNotIn('in_scope', slim['tokens'][2])
        with tempfile.TemporaryDirectory() as tmp:
            full_path, slim_path = Path(tmp) / 'full', Path(tmp) / 'slim'
            render.render(d, full_path)
            render.render(slim, slim_path)
            self.assertEqual((full_path / 'index.html').read_text(), (slim_path / 'index.html').read_text())
            self.assertEqual(sorted(p.name for p in (full_path / 'asset').glob('*.html')),
                             sorted(p.name for p in (slim_path / 'asset').glob('*.html')))
            self.assertIn('reserve under $25k · no trades in 24 h', (slim_path / 'index.html').read_text())


class DisplayTests(OfflineTest):
    def test_history_labels_minimum_maximum_latest_and_matches_plot_extent(self):
        d = model.build(self.snapshot, self.universe)
        rows = [dict(d['headline'], fetched_at=f'2026-12-03T12:{minute}:00Z', sell_10k_over_1pct_n=count)
                for minute, count in [('00', 40), ('10', 50), ('20', 45)]]
        html = render.history_strip(list(reversed(rows)))
        for svg in re.findall(r'<svg.*?</svg>', html):
            self.assertIn('aria-label="Minimum count">40</text>', svg)
            self.assertIn('aria-label="Maximum count">50</text>', svg)
            self.assertIn('aria-label="Latest count">45</text>', svg)
            points = re.findall(r'<circle[^>]*cx="([\d.]+)" cy="([\d.]+)"', svg)
            self.assertGreater(float(points[0][1]), float(points[2][1]))
            self.assertGreater(float(points[2][1]), float(points[1][1]))
            label = re.search(r'<text x="([\d.]+)" y="([\d.]+)" aria-label="Latest count">', svg)
            self.assertGreater(float(label[1]), float(points[-1][0]))
            self.assertEqual(float(label[2]), float(points[-1][1]))
        self.assertIn('.strip text{fill:var(--ink-2);font:400 var(--t-meta)', render.CSS)

    def test_flat_zero_and_single_history_runs_have_readable_labels(self):
        d = model.build(self.snapshot, self.universe)
        rows = [dict(d['headline'], sell_10k_over_1pct_n=0)]
        for series in (rows, rows * 2):
            html = render.history_strip(series)
            self.assertEqual(html.count('aria-label="Minimum and maximum count">0</text>'), 2)
            self.assertEqual(html.count('aria-label="Latest count">0</text>'), 2)
            self.assertNotRegex(html, r'NaN|undefined')
        self.assertEqual(render.history_strip([]), '')

    def test_static_symbols_uppercase_in_tables_asset_headings_and_marker_titles_but_not_data(self):
        self.universe['rwas'][0]['solana_tokens'][0]['symbol'] = 'aCmX'
        d = model.build(self.snapshot, self.universe)
        for html in (render.index_page(d), render.asset_page(d, d['rwas'][0])):
            visible = re.sub(r'<script\b.*?</script>', '', html, flags=re.S)
            self.assertIn('ACMX', visible)
            self.assertNotIn('aCmX', visible)
        self.assertIn('<h3>ACMX</h3>', render.asset_page(d, d['rwas'][0]))
        self.assertIn('<title>ACMX · Sell $10k cost', render.issuer_comparison([d['tokens'][0], d['tokens'][1]], d['rwas']))
        self.assertEqual(d['tokens'][0]['symbol'], 'aCmX')
        self.assertEqual(render.token_records(d)[0]['symbol'], 'aCmX')

    def test_method_explains_price_exception_without_changing_fill_multiplier(self):
        html = render.method_page(model.build(self.snapshot, self.universe))
        self.assertIn('retain the original price (the price source is already per share) and flag it; '
                      'fills still convert raw amounts with the mint multiplier, and the quote ladder for '
                      'such a token is re-sized with the per-raw-unit price', html)
        self.assertNotIn('use an effective fill multiplier of one', html)


class WalletRoundFiveTests(OfflineTest):
    def node(self, assertions):
        test_wallet.WalletTests.node(self, assertions)

    def test_flagged_token_uses_mint_multiplier_for_wallet_raw_amounts_and_quote_values(self):
        flagged(self.snapshot)
        self.node("""
        const token=input.tokens.find(t=>t.mint==='MintA');
        assert.equal(token.share_multiplier,8);
        assert.equal(app.rawAmount('10',token.share_multiplier,token.decimals),'125');
        const parsed=app.parseHoldings({tokens:{MintA:[{uiAmount:10}]}},input.tokens);
        assert.equal(parsed.rows[0].shares,10); assert.equal(parsed.rows[0].value,1000);
        const fetcher=async url=>({status:200,json:async()=>({inputMint:token.mint,outputMint:app.USDC.mint,
          inAmount:new URL(url).searchParams.get('amount'),outAmount:'995000000',swapMode:'ExactIn',slippageBps:50})});
        const quote=await app.preview({input:token,output:app.USDC,shares:'10'},fetcher);
        assert.equal(quote.amountRaw,'125'); assert.equal(app.quoteView(quote).sent,10);
        assert.ok(Math.abs(app.quoteView(quote).cost-.005)<1e-12);
        """)

    def test_holdings_alternatives_and_swap_symbols_uppercase_without_mutating_tokens(self):
        self.node("""
        const token=input.tokens.find(t=>t.mint==='MintA'), other=input.tokens.find(t=>t.mint==='MintB');
        token.symbol='mIxA'; other.symbol='mIxB'; token.cheaper_issuer.symbol='mIxB';
        const b=createBrowser({holdings:{tokens:{MintA:[{uiAmount:10}]}}});
        b.elements['holdings-address'].value=address; await b.elements['holdings-lookup'].click();
        const row=b.elements['holdings-body'].children[0];
        assert.match(row.children[0].textContent,/MIXA/); assert.match(row.children[7].textContent,/MIXB/);
        await row.children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0];
        assert.match(panel.children[0].children[1].children[1].textContent,/To MIXB/);
        await panel.children[0].children[2].click(); assert.match(panel.textContent,/MIXA/);
        const buy=createBrowser({asset:true,outAmount:'25'});
        await buy.hosts[0].children[0].children[0].children[2].click();
        assert.match(buy.hosts[0].textContent,/MIXA/);
        assert.equal(token.symbol,'mIxA'); assert.equal(other.symbol,'mIxB');
        """)
