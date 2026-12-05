import contextlib
import copy
from datetime import timedelta
from html import unescape
import io
from pathlib import Path
import re
import tempfile
from unittest.mock import patch

from rwadesk import history, model, recheck, reference, render, run
from rwadesk.common import timestamp, utc_now, write_json
from tests.support import OfflineTest


def reference_rows(snapshot):
    base = snapshot['perps']['acme'][0]
    now = timestamp(snapshot['fetched_at']).timestamp()
    return [dict(base, market=market, index=index, last_traded_at=now - age, **extra)
            for market, index, age, extra in [
                ('A', 100, 60, {}), ('B', 100, 180, {}), ('C', 100, 600, {}),
                ('A', 100, 3000, {}),  # older duplicate
                ('outlier', 140, 0, {}),
                ('too old', 100, 7201, {}), ('future', 100, -1, {}),
                ('token perp', 100, 0, {'symbol': 'ACMxUSDT'}),
                ('expired', 100, 0, {'expired_at': 1}),
            ]]


def age_panel(snapshot):
    # Two Acme issuers, one gold issuer; pre-IPO and other Acme tokens stay out.
    now = timestamp(snapshot['fetched_at']).timestamp()
    for asset, minutes in [('acme', 2), ('gold', 14), ('venture-pre-ipo', 0)]:
        for row in snapshot['perps'][asset]:
            row['last_traded_at'] = now - minutes * 60
    snapshot['tokens']['MintGram']['price_usd'] = '100'


class ReferenceAgeTests(OfflineTest):
    def test_age_uses_only_kept_unique_venues_after_all_filters(self):
        result = reference.build_reference(self.universe['rwas'][0], reference_rows(self.snapshot),
                                           self.snapshot['fetched_at'])
        self.assertEqual(result['venue_count'], 3)
        self.assertEqual(result['age_minutes'], 3)

    def test_even_median_precision_zero_and_no_kept_venues(self):
        rows = self.snapshot['perps']['acme']
        now = timestamp(self.snapshot['fetched_at']).timestamp()
        for row, seconds in zip(rows, [61, 182]):
            row['last_traded_at'] = now - seconds
        def age(selected):
            return reference.build_reference(self.universe['rwas'][0], selected,
                                             self.snapshot['fetched_at'])['age_minutes']
        self.assertEqual(age(rows), 2.025)
        rows[0]['last_traded_at'] = now
        self.assertEqual(age(rows[:1]), 0)
        self.assertIsNone(age([]))


class HeadlineAgeTests(OfflineTest):
    def setUp(self):
        super().setUp()
        age_panel(self.snapshot)

    def test_headline_median_counts_distinct_in_scope_assets(self):
        d = model.build(self.snapshot, self.universe)
        self.assertEqual(d['headline']['scope_n'], 3)
        self.assertEqual(d['headline']['median_reference_age_min'], 8)
        self.assertEqual([r['reference']['age_minutes'] for r in d['rwas']], [2, 0, 14])

    def test_no_scope_and_missing_ages_have_no_headline_age(self):
        d = model.build(self.snapshot, self.universe)
        h = model.headlines([], d['rwas'], d['fetched_at'])
        self.assertIsNone(h['median_reference_age_min'])
        for rwa in d['rwas']:
            rwa['reference']['age_minutes'] = None
        h = model.headlines(d['tokens'], d['rwas'], d['fetched_at'])
        self.assertIsNone(h['median_reference_age_min'])

    def test_slim_retains_asset_and_headline_ages_without_venue_rows(self):
        d = model.slim(model.build(self.snapshot, self.universe))
        self.assertEqual(d['headline']['median_reference_age_min'], 8)
        self.assertEqual(d['rwas'][0]['reference']['age_minutes'], 2)
        self.assertIsInstance(d['rwas'][0]['reference']['kept'], dict)
        self.assertIn('2 venues · 2 min old', render.asset_page(d, d['rwas'][0]))


class RecheckAgeTests(OfflineTest):
    def setUp(self):
        super().setUp()
        age_panel(self.snapshot)
        self.d = model.build(self.snapshot, self.universe)

    def test_independent_reference_replay_filters_and_median(self):
        result = recheck.replay_reference(self.universe['rwas'][0], reference_rows(self.snapshot),
                                          self.snapshot['fetched_at'])
        self.assertEqual(result['age_minutes'], 3)
        self.assertIsNone(recheck.replay_reference(self.universe['rwas'][0], [],
                                                  self.snapshot['fetched_at'])['age_minutes'])

    def test_rejects_changed_asset_and_headline_ages_independently(self):
        # Both derived ages are changed consistently; neither may verify the other.
        self.d['rwas'][0]['reference']['age_minutes'] = 4.
        self.d['headline']['median_reference_age_min'] = 9.
        errors, _ = recheck.recheck(self.snapshot, self.universe, self.d)
        self.assertEqual(len(errors), 2)
        self.assertTrue(any('rwa.acme.reference.age_minutes' in e for e in errors))
        self.assertTrue(any('headline.median_reference_age_min' in e for e in errors))

    def test_relative_one_e_minus_nine_tolerance_for_both_age_fields(self):
        for record, key in [(self.d['rwas'][0]['reference'], 'age_minutes'),
                            (self.d['headline'], 'median_reference_age_min')]:
            with self.subTest(field=key):
                value = record[key]
                record[key] = value * (1 + .5e-9)
                self.assertEqual(recheck.recheck(self.snapshot, self.universe, self.d)[0], [])
                record[key] = value * (1 + 2e-9)
                self.assertTrue(any(key in e for e in recheck.recheck(self.snapshot, self.universe, self.d)[0]))
                record[key] = value

    def test_missing_age_fields_are_rejected(self):
        del self.d['rwas'][0]['reference']['age_minutes']
        del self.d['headline']['median_reference_age_min']
        errors, _ = recheck.recheck(self.snapshot, self.universe, self.d)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all('missing' in e for e in errors))

    def test_replays_null_asset_age_and_empty_scope_without_inventing_zero(self):
        snapshot = {'fetched_at': self.snapshot['fetched_at']}
        d = model.build(snapshot, self.universe)
        self.assertEqual(recheck.recheck(snapshot, self.universe, d)[0], [])
        d['rwas'][0]['reference']['age_minutes'] = 0.
        d['headline']['median_reference_age_min'] = 0.
        errors, _ = recheck.recheck(snapshot, self.universe, d)
        self.assertEqual(len(errors), 2)


class HistoryAgeTests(OfflineTest):
    def test_summary_retains_age_including_null_and_round_trips(self):
        d = model.build(self.snapshot, self.universe)
        with tempfile.TemporaryDirectory() as tmp:
            for age in (8.125, None):
                d['headline']['median_reference_age_min'] = age
                row = history.summarize(d, tmp)
                self.assertEqual(row['median_reference_age_min'], age)
                self.assertEqual(history.build_history(tmp), [row])
            del d['headline']['median_reference_age_min']
            self.assertNotIn('median_reference_age_min', history.summarize(d, tmp))


class RenderAgeAndRangeTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def row(self, seconds=0, count=5, scope=7):
        stamp = timestamp(self.d['fetched_at']) + timedelta(seconds=seconds)
        return dict(self.d['headline'], fetched_at=stamp.isoformat(),
                    sell_10k_over_1pct_n=count, scope_n=scope)

    def test_index_age_rounding_zero_null_and_legacy_omission(self):
        for age, label in [(9.4, '9'), (9.6, '10'), (0, '0')]:
            self.d['headline']['median_reference_age_min'] = age
            self.assertIn('Reference: perp index median, not the exchange quote, median '
                          + label + ' min old', render.index_page(self.d))
        self.d['headline']['median_reference_age_min'] = None
        self.assertIn('not the exchange quote · Fresh venues only', render.index_page(self.d))
        del self.d['headline']['median_reference_age_min']
        self.assertIn('not the exchange quote · Fresh venues only', render.index_page(self.d))

    def test_asset_age_next_to_venues_and_omitted_when_unknown(self):
        rwa = self.d['rwas'][0]
        for age, label in [(9.4, '9'), (9.6, '10'), (0, '0')]:
            rwa['reference']['age_minutes'] = age
            self.assertIn('2 venues · ' + label + ' min old · ok', render.asset_page(self.d, rwa))
        rwa['reference']['age_minutes'] = None
        self.assertIn('2 venues · ok', render.asset_page(self.d, rwa))
        del rwa['reference']['age_minutes']
        self.assertIn('2 venues · ok', render.asset_page(self.d, rwa))

    def test_range_inclusive_24_hours_no_future_old_or_missing_counts(self):
        rows = [self.row(-86401, 99, 99), self.row(1, 999, 999),
                self.row(-86400, 3, 10), self.row(-1, 8, 4), self.row(0, 6, 7),
                self.row(-60, None, 1000)]
        legacy = self.row(-30, 1001, 1001)
        del legacy['sell_10k_over_1pct_n']
        rows.append(legacy)
        # Same instant with a non-UTC offset: selection is by time, not text.
        rows[4]['fetched_at'] = (timestamp(rows[4]['fetched_at']) + timedelta(hours=1)).isoformat().replace('+00:00', '+01:00')
        before = copy.deepcopy(rows)
        html = render.index_page(self.d, list(reversed(rows)))
        self.assertRegex(html, r'<span class="meta">[^<]*</span><p class="meta">Last 24 h: 3–8 of 4–10 \(3 runs\)</p>')
        self.assertEqual(rows, before)

    def test_range_collapses_equal_bounds_independently_and_includes_zero(self):
        for counts, scopes, line in [((0, 0), (7, 9), '0 of 7–9'),
                                    ((3, 8), (7, 7), '3–8 of 7'),
                                    ((5, 5), (7, 7), '5 of 7')]:
            with self.subTest(line=line):
                rows = [self.row(-60, counts[0], scopes[0]), self.row(0, counts[1], scopes[1])]
                self.assertIn('<p class="meta">Last 24 h: ' + line + ' (2 runs)</p>',
                              render.index_page(self.d, rows))

    def test_range_requires_two_qualifying_history_rows(self):
        rows = [self.row(-60), self.row(0)]
        self.assertIn('Last 24 h:', render.index_page(self.d, rows))
        for rows in (None, [], rows[:1], [self.row(0), self.row(1)],
                     [self.row(0), self.row(-86401)], [self.row(0), self.row(-1, None)]):
            self.assertNotIn('Last 24 h:', render.index_page(self.d, rows))


class AtomicRunTests(OfflineTest):
    def run_fixture(self, directory):
        write_json(directory / 'universe.json', dict(self.universe, built_at=utc_now()))
        with patch('rwadesk.run.fetch_snapshot', return_value=self.snapshot), \
                contextlib.redirect_stdout(io.StringIO()):
            return run.run(directory, client=object())

    def seed_site(self, directory):
        site = directory / 'site'
        (site / 'asset').mkdir(parents=True)
        (site / 'index.html').write_bytes(b'previous index\x00')
        (site / 'stale.txt').write_text('left the universe')
        (site / 'asset' / 'departed.html').write_text('previous asset')
        return site

    def contents(self, site):
        return {p.relative_to(site): p.read_bytes() for p in site.rglob('*') if p.is_file()}

    def test_run_replaces_whole_site_and_cleans_stale_staging_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            site = self.seed_site(directory)
            for name in ('site.new', 'site.old'):
                (directory / name).mkdir()
                (directory / name / 'ghost.txt').write_text('abandoned run')
            self.assertEqual(self.run_fixture(directory), 0)
            self.assertIn('id="primary">1 of 2', (site / 'index.html').read_text())
            for path in ('stale.txt', 'asset/departed.html', 'ghost.txt'):
                self.assertFalse((site / path).exists(), path)
            self.assertFalse((directory / 'site.new').exists())
            self.assertFalse((directory / 'site.old').exists())

    def test_render_exception_after_partial_writes_leaves_old_site_unchanged(self):
        def broken_render(derived, out, rows, fills=None, **kwargs):
            out = Path(out)
            out.mkdir(parents=True, exist_ok=True)
            (out / 'index.html').write_text('partial new index')
            (out / 'partial.txt').write_text('partial new file')
            raise RuntimeError('fixture render failure')
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            site = self.seed_site(directory)
            before = self.contents(site)
            with patch('rwadesk.run.render', side_effect=broken_render):
                with self.assertRaisesRegex(RuntimeError, 'fixture render failure'):
                    self.run_fixture(directory)
            self.assertEqual(self.contents(site), before)
            self.assertFalse((directory / 'site.new').exists())
            self.assertFalse((directory / 'site.old').exists())

    def test_failed_promotion_restores_previous_site(self):
        rename = Path.rename
        def fail_new(path, target):
            if path.name == 'site.new':
                raise OSError('fixture rename failure')
            return rename(path, target)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            site = self.seed_site(directory)
            before = self.contents(site)
            with patch.object(Path, 'rename', fail_new):
                with self.assertRaisesRegex(OSError, 'fixture rename failure'):
                    self.run_fixture(directory)
            self.assertEqual(self.contents(site), before)
            self.assertFalse((directory / 'site.new').exists())
            self.assertFalse((directory / 'site.old').exists())


class MethodNotesTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def section(self, title):
        html = render.method_page(self.d)
        match = re.search('<section><h2>' + re.escape(title) + r'</h2><p>(.*?)</p></section>', html)
        self.assertIsNotNone(match, title)
        return unescape(match[1])

    def test_reference_age_note_uses_current_rounded_age_and_handles_unknown(self):
        for age, label in [(9.4, '9'), (9.6, '10'), (0, '0')]:
            self.d['headline']['median_reference_age_min'] = age
            self.assertEqual(self.section('Reference age'),
                "The perp index comes from CoinGecko's derivatives data, which is about " + label
                + ' minutes old when this site fetches it (median across the venues used; the exact value is on each page). '
                'Token prices and Jupiter quotes are near-live, so in a fast market every cost measured against the reference moves together. '
                'The index page shows the range of the headline over the last 24 hours for that reason. '
                'The round trip hardly depends on the reference. '
                'The perp index and token prices are fetched right after the main Jupiter quote ladder, '
                'so the reference falls inside the quote window shown on the index page. '
                "Each quote records when it was answered; the index page shows how many minutes each token's quotes "
                "are from the index's own time (the median trade time of its venues), and the asset pages list every quote time.")
        self.d['headline']['median_reference_age_min'] = None
        self.assertIn('Its age is unavailable for this snapshot.', self.section('Reference age'))
        self.assertNotRegex(self.section('Reference age'), r'\b(?:None|\d+ minutes)\b')
        del self.d['headline']['median_reference_age_min']
        self.assertIn('Its age is unavailable for this snapshot.', self.section('Reference age'))

    def test_closed_market_measurement_and_remaining_session_text(self):
        self.assertEqual(self.section('While the US market is closed'),
            'Measured over 18 hourly snapshots on 3-4 December 2026 (12 with the US market closed): '
            'the perp index kept moving while the exchange was closed (median move 2.45% between 22:25 and 05:25 UTC), '
            'and no venue moved toward the Solana token prices when the market closed; '
            "each venue's median distance to the token price was 0.30-0.40% both open and closed. "
            'Gaps were no smaller while closed (median 0.31% closed, 0.34% open). '
            'We found no sign that the index follows the tokens it is compared with.')
        self.assertEqual(self.section('Session'),
            'Stocks and ETFs use America/New_York, 09:30–16:00 weekdays, with the supplied holidays and 13:00 early closes. '
            'The calendar covers November 2026 through January 2027 only. Outside that window the session is unknown. '
            'Gold trading hours exclude Friday 17:00 through Sunday 18:00 and the daily 17:00–18:00 break in New York; its US-equity session field is n/a. A snapshot measures a gap at one time; it does not establish that gaps widen during closed sessions. '
            'History bands mark observed closed-session samples using midpoint boundaries, not exact session transitions.')
