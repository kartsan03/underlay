from datetime import timedelta
import re
from unittest.mock import patch

from rwadesk import fetch, model, render
from rwadesk.common import timestamp
from tests.support import FakeClient, FakeClock, OfflineTest


class TimedClient(FakeClient):
    def __init__(self, snapshot, universe, *, cap=1500, paginate_perps=False):
        super().__init__(snapshot, universe, cap=cap)
        self.clock = FakeClock()
        self.base = timestamp(snapshot['fetched_at'])
        self.events = []
        self.token_calls = 0
        self.paginate_perps = paginate_perps

    def stamp(self):
        return (self.base + timedelta(seconds=self.clock.now())).strftime('%Y-%m-%dT%H:%M:%SZ')

    def cg(self, path, **params):
        self.clock.sleep(30)
        status, data = super().cg(path, **params)
        if '/tokens/multi/' in path:
            self.token_calls += 1
            if self.token_calls == 2:
                # The refresh omits a token and changes a price and reserve.
                data['data'] = [r for r in data['data'] if r['attributes']['address'] != 'MintLow']
                for row in data['data']:
                    if row['attributes']['address'] == 'MintA':
                        row['attributes'].update(price_usd='206', total_reserve_in_usd='30000')
                    if row['attributes']['address'] == 'MintB':
                        row['attributes'].update(total_reserve_in_usd='600000', decimals=2)
        if path == '/derivatives':
            if self.paginate_perps and params['page'] == 1:
                data = [dict(data[i % len(data)]) for i in range(250)]
            for row in data:
                row['last_traded_at'] = timestamp(self.stamp()).timestamp() - 9 * 60
        self.events.append((path, self.stamp()))
        return status, data

    def rpc(self, mints):
        self.clock.sleep(5)
        result = super().rpc(mints)
        self.events.append(('rpc', self.stamp()))
        return result

    def jup_quote(self, incoming, outgoing, amount):
        self.clock.sleep(10)
        result = super().jup_quote(incoming, outgoing, amount)
        self.events.append(('quote', self.stamp()))
        return result


class FetchTimingTests(OfflineTest):
    def capture(self, *, cap=1500, paginate_perps=False, **flags):
        client = TimedClient(self.snapshot, self.universe, cap=cap, paginate_perps=paginate_perps)
        with patch('rwadesk.fetch.utc_now', side_effect=client.stamp), \
                patch('rwadesk.fetch.time.monotonic', side_effect=client.clock.now):
            result = fetch.fetch_snapshot(self.universe, client, **flags)
        return result, client

    def test_refresh_and_every_derivatives_page_follow_ladder_and_precede_bisection(self):
        result, client = self.capture(paginate_perps=True)
        quotes = [i for i, (path, _) in enumerate(client.events) if path == 'quote']
        tokens = [i for i, (path, _) in enumerate(client.events) if '/tokens/multi/' in path]
        perps = [i for i, (path, _) in enumerate(client.events) if path == '/derivatives']
        rpc = [i for i, (path, _) in enumerate(client.events) if path == 'rpc']
        depth = [i for i, (path, _) in enumerate(client.events) if path.startswith('/coins/')]
        ladder_n = sum(len(entry['quotes']) for entry in result['jupiter'].values())
        self.assertGreater(len(quotes), ladder_n)  # Actual bisection quotes were made.
        self.assertEqual(len(tokens), 2)
        self.assertEqual(len(perps), 2)
        self.assertEqual(client.events[0][0], '/rwas/markets')
        self.assertLess(tokens[0], min(depth))
        self.assertLess(max(depth), min(rpc))
        self.assertLess(max(rpc), quotes[0])
        for index in tokens[1:] + perps:
            self.assertLess(quotes[ladder_n - 1], index)
            self.assertLess(index, quotes[ladder_n])
        self.assertLess(tokens[1], min(perps))

    def test_market_timestamp_is_unchanged_after_bisection_and_window_contains_it(self):
        result, client = self.capture()
        quotes = [at for path, at in client.events if path == 'quote']
        ladder_n = sum(len(entry['quotes']) for entry in result['jupiter'].values())
        market_time = [at for path, at in client.events if path == '/derivatives'][-1]
        self.assertEqual(result['fetched_at'], market_time)
        self.assertEqual(result['quotes_started_at'], [at for path, at in client.events if path == 'rpc'][-1])
        self.assertEqual(result['quotes_finished_at'], quotes[ladder_n - 1])
        self.assertEqual(result['finished_at'], quotes[-1])
        self.assertLessEqual(result['quotes_started_at'], result['quotes_finished_at'])
        self.assertLessEqual(result['quotes_finished_at'], result['fetched_at'])
        self.assertLess(result['fetched_at'], result['finished_at'])
        d = model.build(result, self.universe)
        self.assertEqual(d['headline']['median_reference_age_min'], 9)
        self.assertEqual(d['quote_window'], {'start': result['quotes_started_at'], 'end': result['finished_at']})

    def test_refresh_replaces_tokens_but_ladder_keeps_initial_price_and_sizes(self):
        result, client = self.capture()
        self.assertEqual(result['tokens']['MintA']['price_usd'], '206')
        self.assertEqual(result['tokens']['MintA']['total_reserve_in_usd'], '30000')
        self.assertNotIn('MintLow', result['tokens'])
        source = result['jupiter']['MintA']
        self.assertEqual(source['price_used'], 204)
        self.assertEqual([q['size_usd'] for q in source['quotes'] if q['side'] == 'sell'],
                         [1000, 10000, 50000, 100000, 250000, 1000000])
        self.assertEqual(client.quotes[0][0], 'MintA')
        self.assertEqual(client.quotes[0][2], int(1000 / 204 * 100))
        for row in result['exit_bisect']['MintA']['quotes']:
            self.assertEqual(int(row['in_amount']), int(row['size_usd'] / 204 * 100))

    def test_no_jupiter_fetches_each_market_source_once_and_stamps_after_derivatives(self):
        result, client = self.capture(no_jupiter=True)
        self.assertEqual(client.token_calls, 1)
        perps = [at for path, at in client.events if path == '/derivatives']
        self.assertEqual(len(perps), 1)
        self.assertEqual(result['fetched_at'], perps[0])
        self.assertEqual(client.calls['jup'], 0)
        self.assertEqual(result['finished_at'], client.stamp())
        self.assertNotIn('quotes_started_at', result)
        self.assertNotIn('quotes_finished_at', result)
        self.assertIsNone(model.build(result, self.universe)['quote_window'])

    def test_token_with_no_initial_ladder_is_not_bisected_after_refresh(self):
        self.snapshot['tokens']['MintB']['decimals'] = None
        result, _ = self.capture()
        self.assertEqual(result['tokens']['MintB']['decimals'], 2)
        self.assertNotIn('MintB', result['jupiter'])
        self.assertNotIn('MintB', result['exit_bisect'])
        token = next(t for t in model.build(result, self.universe)['tokens'] if t['mint'] == 'MintB')
        self.assertTrue(token['in_scope'])
        self.assertIsNone(token['sell_10k_cost_pct'])

    def test_call_cap_preserves_last_market_data_time_before_or_during_refresh(self):
        # Stop before tokens, in depth, before refresh, before perps, or between perp pages.
        for cap in (0, 1, 2, 8, 9, 10):
            with self.subTest(cap=cap):
                result, client = self.capture(cap=cap, paginate_perps=True)
                market_times = [at for path, at in client.events
                                if path == '/rwas/markets' or '/tokens/multi/' in path or path == '/derivatives']
                expected = market_times[-1] if market_times else self.snapshot['fetched_at']
                self.assertEqual(result['stopped_reason'], 'coingecko_call_cap_reached')
                self.assertEqual(result['fetched_at'], expected)
                self.assertEqual(result['finished_at'], client.stamp())
                self.assertLess(result['fetched_at'], result['finished_at'])
                self.assertEqual(result['exit_bisect'], {})


class ModelQuoteWindowTests(OfflineTest):
    def test_window_uses_start_and_full_finish_and_survives_slim(self):
        self.snapshot.update(quotes_started_at='2026-12-03T12:00:00Z',
                             quotes_finished_at='2026-12-03T12:17:00Z',
                             finished_at='2026-12-03T12:32:00Z')
        d = model.build(self.snapshot, self.universe)
        expected = {'start': '2026-12-03T12:00:00Z', 'end': '2026-12-03T12:32:00Z'}
        self.assertEqual(d['quote_window'], expected)
        self.assertEqual(model.slim(d)['quote_window'], expected)

    def test_legacy_and_incomplete_window_fields_model_as_none(self):
        for fields in ({}, {'quotes_started_at': '2026-12-03T12:00:00Z'},
                       {'finished_at': '2026-12-03T12:32:00Z'},
                       {'quotes_started_at': None, 'finished_at': '2026-12-03T12:32:00Z'}):
            with self.subTest(fields=fields):
                snapshot = {**self.snapshot, **fields}
                self.assertIsNone(model.build(snapshot, self.universe)['quote_window'])


class RenderQuoteWindowTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def test_meta_quote_window_follows_reference_and_formats_utc_across_midnight(self):
        self.d['headline']['median_reference_age_min'] = 9.4
        self.d['quote_window'] = {'start': '2026-12-04T00:55:03+01:00', 'end': '2026-12-04T00:25:59Z'}
        self.assertIn('<p class="meta">Reference: perp index median, not the exchange quote, median 9 min old'
                      ' · Jupiter quotes 23:55–00:25 UTC · Fresh venues only', render.index_page(self.d))

    def test_old_snapshot_or_derived_without_window_omits_quote_clause(self):
        self.d['quote_window'] = {'start': '2026-12-03T12:00:00Z', 'end': '2026-12-03T12:32:00Z'}
        self.assertIn('Jupiter quotes 12:00–12:32 UTC', render.index_page(self.d))
        old = model.build(self.snapshot, self.universe)
        self.assertNotIn('Jupiter quotes', render.index_page(old))
        old.pop('quote_window', None)
        self.assertNotIn('Jupiter quotes', render.index_page(old))

    def test_reference_age_method_explains_market_refresh_and_quote_window(self):
        html = render.method_page(self.d)
        paragraph = re.search(r'<h2>Reference age</h2><p>(.*?)</p>', html)[1]
        sentence = ('The perp index and token prices are fetched right after the main Jupiter quote ladder, '
                    'so the reference falls inside the quote window shown on the index page.')
        self.assertEqual(paragraph.count(sentence), 1)
