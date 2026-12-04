import copy
from unittest.mock import patch

from rwadesk import fetch, model, recheck, render
from rwadesk.common import timestamp
from tests.support import FakeClient, OfflineTest


def stamp(snapshot, minutes_after_fetch):
    """Give every recorded quote an answer time relative to fetched_at."""
    base = timestamp(snapshot['fetched_at']).timestamp()
    from datetime import datetime, timezone
    for source in snapshot['jupiter'].values():
        for i, q in enumerate(source['quotes']):
            t = base + 60 * minutes_after_fetch(i)
            q['at'] = datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class QuoteTimeTests(OfflineTest):
    def test_quote_records_its_answer_time(self):
        with patch('rwadesk.fetch.utc_now', return_value='2026-12-04T15:10:07Z'):
            row = fetch.quote(FakeClient(), 'MintA', 100., 6, 'sell', 1000)
        self.assertEqual(row['at'], '2026-12-04T15:10:07Z')

    def test_ladder_rows_keep_the_time_for_the_asset_page(self):
        stamp(self.snapshot, lambda i: -3)
        d = model.build(self.snapshot, self.universe)
        rows = [q for t in d['tokens'] for q in t['ladder']]
        self.assertTrue(rows and all(q['at'] for q in rows))


class SkewTests(OfflineTest):
    def token(self, d, mint):
        return next(t for t in d['tokens'] if t['mint'] == mint)

    def test_skew_is_median_minutes_from_the_index_time_over_answered_quotes(self):
        stamp(self.snapshot, lambda i: [-12, -2, 4, 30][i % 4])
        d = model.build(self.snapshot, self.universe)
        for t in d['tokens']:
            rwa = next(r for r in d['rwas'] if r['id'] == t['rwa_id'])
            age = rwa['reference']['age_minutes']
            source = self.snapshot['jupiter'].get(t['mint'], {})
            answered = [i for i, q in enumerate(source.get('quotes', []))
                        if q.get('status') in (200, 'ok') and float(q.get('in_amount') or 0) > 0
                        and float(q.get('out_amount') or 0) > 0]
            if age is None or not answered:
                self.assertIsNone(t['quote_index_skew_min'])
                continue
            expected = sorted(abs([-12, -2, 4, 30][i % 4] + age) for i in answered)
            mid = len(expected) // 2
            median = expected[mid] if len(expected) % 2 else (expected[mid - 1] + expected[mid]) / 2
            self.assertAlmostEqual(t['quote_index_skew_min'], median, places=6)

    def test_failed_quotes_old_snapshots_and_missing_age_give_no_skew(self):
        d = model.build(self.snapshot, self.universe)  # fixture quotes carry no time
        self.assertTrue(all(t['quote_index_skew_min'] is None for t in d['tokens']))
        self.assertIsNone(d['headline']['median_quote_index_skew_min'])
        stamp(self.snapshot, lambda i: 1)
        for source in self.snapshot['jupiter'].values():
            for q in source['quotes']:
                q['status'] = 400
        d = model.build(self.snapshot, self.universe)
        self.assertTrue(all(t['quote_index_skew_min'] is None for t in d['tokens']))

    def test_headline_median_and_p90_over_in_scope_tokens(self):
        stamp(self.snapshot, lambda i: i)
        d = model.build(self.snapshot, self.universe)
        values = sorted(t['quote_index_skew_min'] for t in d['tokens']
                        if t['in_scope'] and t['quote_index_skew_min'] is not None)
        self.assertTrue(values)
        h = d['headline']
        self.assertAlmostEqual(h['median_quote_index_skew_min'], model.med(values))
        self.assertAlmostEqual(h['p90_quote_index_skew_min'], model.percentile(values, .9))

    def test_recheck_replays_token_and_headline_skew(self):
        stamp(self.snapshot, lambda i: [-5, 6][i % 2])
        d = model.build(self.snapshot, self.universe)
        errors, _ = recheck.recheck(self.snapshot, self.universe, d)
        self.assertEqual(errors, [])
        mint = next(t['mint'] for t in d['tokens'] if t['quote_index_skew_min'] is not None)
        changed = copy.deepcopy(d)
        self.token(changed, mint)['quote_index_skew_min'] += 1
        errors, _ = recheck.recheck(self.snapshot, self.universe, changed)
        self.assertTrue(any(f'token.{mint}.quote_index_skew_min' in e for e in errors))
        changed = copy.deepcopy(d)
        changed['headline']['p90_quote_index_skew_min'] += 1
        errors, _ = recheck.recheck(self.snapshot, self.universe, changed)
        self.assertEqual(len(errors), 1)
        self.assertIn('headline.p90_quote_index_skew_min', errors[0])


class SkewRenderTests(OfflineTest):
    def test_index_meta_row_and_asset_ladder_show_quote_timing(self):
        stamp(self.snapshot, lambda i: 2)
        d = model.build(self.snapshot, self.universe)
        d['headline'].update(median_quote_index_skew_min=4.4, p90_quote_index_skew_min=9.6)
        html = render.index_page(d)
        self.assertIn('quotes a median 4 min from the index time (90th percentile 10 min)', html)
        self.assertRegex(html, r'venues · \w[\w ]* · quotes \d+ min from index time</small>')
        rwa = next(r for r in d['rwas'] if any(t['rwa_id'] == r['id'] and t['tradeable'] for t in d['tokens']))
        page = render.asset_page(d, rwa)
        self.assertIn('Quoted at (UTC)', page)

    def test_old_derived_files_render_without_timing(self):
        d = model.build(self.snapshot, self.universe)
        for key in ('median_quote_index_skew_min', 'p90_quote_index_skew_min'):
            d['headline'].pop(key)
        for t in d['tokens']:
            t.pop('quote_index_skew_min')
        html = render.index_page(d)
        self.assertNotIn('from the index time', html)
        self.assertNotIn('from index time', html)
