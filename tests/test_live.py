"""Offline route, deployment packaging and reference parity checks."""

from concurrent.futures import ThreadPoolExecutor
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch

from rwadesk.common import PERP_FIELDS, timestamp
from rwadesk.http import CG_BASE
from rwadesk.live import LIVE_CALLS_PER_MIN, respond
from rwadesk.model import build, slim
from rwadesk.reference import build_reference
from rwadesk.render import render
from tests.support import OfflineTest, Response, SECRET


class LiveTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.now = timestamp(self.snapshot['fetched_at']).timestamp()
        self.assets = {'acme': self.universe['rwas'][0]}
        self.rows = self.snapshot['perps']['acme']
        self.fetch = Mock(return_value=(200, self.rows))
        self.state = {}

    def request(self, now=None, query='rwa=acme'):
        return respond(query, self.now if now is None else now, self.fetch, self.state, self.assets)

    def test_strict_query_validation_never_fetches(self):
        for query in ('', 'rwa', 'rwa=', 'rwa=unknown', 'asset=acme', 'rwa=acme&rwa=acme',
                      'rwa=acme&x=1', 'rwa=acme&', '&rwa=acme', 'rwa=acme;extra=1', 'rwa=acme%00'):
            with self.subTest(query=query):
                status, headers, body = self.request(query=query)
                self.assertEqual((status, body), (400, {'error': 'unknown asset'}))
                self.assertEqual(headers, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'})
        self.fetch.assert_not_called()
        self.assertEqual(self.state, {})

    def test_fresh_cache_and_exact_sixty_second_boundary(self):
        first = self.request()
        self.assertEqual(self.request(self.now + 59.999), first)
        self.fetch.assert_called_once_with('/derivatives', rwa_ids='acme', per_page=250, page=1)
        second = self.request(self.now + 60)
        self.assertEqual(self.fetch.call_count, 2)
        self.assertNotEqual(first[2]['fetched_at'], second[2]['fetched_at'])
        self.assertFalse(second[2]['stale'])

    def test_success_is_exactly_derived_fields_and_index_time(self):
        status, headers, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {'rwa_id', 'price', 'venue_count', 'quality', 'age_minutes',
                                     'index_time', 'fetched_at', 'stale'})
        self.assertEqual(timestamp(body['index_time']).timestamp(), self.now - body['age_minutes'] * 60)
        self.assertEqual(timestamp(body['fetched_at']).timestamp(), self.now)
        self.assertEqual(headers, {'Content-Type': 'application/json', 'Cache-Control':
                                  'public, max-age=0, s-maxage=60, stale-while-revalidate=120'})

    def test_empty_rows_are_a_derived_weak_reference(self):
        self.fetch.return_value = (200, [])
        status, _, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual((body['price'], body['venue_count'], body['quality'], body['age_minutes'],
                          body['index_time']), (None, 0, 'weak', None, None))

    def test_same_trimmed_fields_and_reference_parity(self):
        base = self.rows[0]
        self.rows = [dict(base, market='A', index=100, last_traded_at=self.now - 600),
                     dict(base, market='B', index=100.4, last_traded_at=self.now - 300),
                     dict(base, market='A', index=99.9, last_traded_at=self.now - 900),
                     dict(base, market='Outlier', index=150),
                     dict(base, market='Token perp', symbol='ACMXUSDT', index=99.5),
                     dict(base, market='Old', index=100, last_traded_at=self.now - 7201)]
        self.fetch.return_value = (200, [dict(r, private_text=SECRET, rwa_id='acme') for r in self.rows])
        with patch('rwadesk.live.build_reference', wraps=build_reference) as ref:
            body = self.request()[2]
        expected = build_reference(self.assets['acme'], self.rows, self.snapshot['fetched_at'])
        for key in ('price', 'venue_count', 'quality', 'age_minutes'):
            self.assertEqual(body[key], expected[key])
        self.assertEqual(body['venue_count'], 2)
        for row in ref.call_args.args[1]:
            self.assertEqual(set(row), set(PERP_FIELDS))
        self.assertNotIn(SECRET, json.dumps(body))

    def test_thirty_first_attempt_refused_then_window_moves(self):
        self.assertEqual(LIVE_CALLS_PER_MIN, 30)
        self.assets.update({str(i): self.assets['acme'] for i in range(31)})
        for i in range(30):
            self.assertEqual(self.request(query='rwa=' + str(i))[0], 200)
        self.assertEqual(self.request(query='rwa=30')[::2], (503, {'error': 'busy'}))
        self.assertEqual(self.fetch.call_count, 30)
        self.assertEqual(self.request(self.now + 59.99, query='rwa=30')[0], 503)
        self.assertEqual(self.request(self.now + 60, query='rwa=30')[0], 200)
        self.assertEqual(self.fetch.call_count, 31)
        self.assertEqual(len(self.state['calls']), 1)

    def test_budget_fallback_is_stale_but_cache_is_unchanged(self):
        original = self.request(self.now - 61)[2]
        self.state['calls'] = [self.now] * 30
        status, _, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(body, dict(original, stale=True))
        self.assertFalse(self.state['cache']['acme']['stale'])
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(self.request(self.now + 539)[0], 200)  # Window has moved: refetch.

    def test_fresh_cache_survives_full_budget(self):
        original = self.request()
        self.state['calls'] = [self.now] * 30
        self.assertEqual(self.request(self.now + 30), original)
        self.assertEqual(self.fetch.call_count, 1)

    def test_budget_rejects_cache_at_ten_minutes(self):
        self.request(self.now - 600)
        self.state['calls'] = [self.now] * 30
        self.assertEqual(self.request()[::2], (503, {'error': 'busy'}))
        self.assertEqual(self.fetch.call_count, 1)

    def test_upstream_errors_are_stale_or_generic_and_attempts_count(self):
        for result in ((429, {'error': SECRET}), (500, SECRET), (200, 'bad json'),
                       (200, {'error': SECRET}), (200, [None]), RuntimeError(SECRET)):
            with self.subTest(result=type(result).__name__):
                self.state = {}
                self.fetch.side_effect = None
                self.fetch.return_value = (200, self.rows)
                original = self.request()[2]
                if isinstance(result, Exception):
                    self.fetch.side_effect = result
                else:
                    self.fetch.return_value = result
                status, _, body = self.request(self.now + 599.999)
                self.assertEqual((status, body), (200, dict(original, stale=True)))
                self.assertEqual(len(self.state['calls']), 1)
                self.assertEqual(self.request(self.now + 600)[::2], (502, {'error': 'upstream'}))
                self.state = {}
                status, headers, body = self.request()
                self.assertEqual((status, body), (502, {'error': 'upstream'}))
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertEqual(len(self.state['calls']), 1)

    def test_failed_attempts_exhaust_budget(self):
        self.fetch.side_effect = OSError(SECRET)
        for _ in range(30):
            self.assertEqual(self.request()[0], 502)
        self.assertEqual(self.request()[0], 503)
        self.assertEqual(self.fetch.call_count, 30)

    def test_environment_secret_never_enters_headers_or_bodies(self):
        with patch.dict(os.environ, {'COINGECKO_API_KEY': SECRET}):
            replies = [self.request(), self.request(query='rwa=unknown')]
            self.fetch.side_effect = RuntimeError(SECRET + ' upstream url and response')
            replies += [self.request(self.now + 61), self.request(self.now + 600)]
            self.state['calls'] = [self.now + 600] * 30
            replies.append(self.request(self.now + 600))
        for reply in replies:
            self.assertNotIn(SECRET, json.dumps(reply))

    def test_threaded_budget_reservations_cannot_overspend(self):
        self.assets = {str(i): self.assets['acme'] for i in range(40)}
        with ThreadPoolExecutor(max_workers=12) as executor:
            replies = list(executor.map(lambda i: self.request(query='rwa=' + str(i)), range(40)))
        self.assertEqual(sum(r[0] == 200 for r in replies), 30)
        self.assertEqual(sum(r[0] == 503 for r in replies), 10)
        self.assertEqual(self.fetch.call_count, 30)


class LiveRenderTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.d = build(self.snapshot, self.universe)
        render(self.d, self.out)

    def load_handler(self):
        spec = importlib.util.spec_from_file_location('rendered_live', self.out / 'api/live.py')
        module = importlib.util.module_from_spec(spec)
        previous_path = sys.path[:]
        old_modules = {k: v for k, v in sys.modules.items() if k == '_rwadesk' or k.startswith('_rwadesk.')}
        for k in old_modules:
            del sys.modules[k]
        def cleanup():
            sys.path[:] = previous_path
            for k in list(sys.modules):
                if k == '_rwadesk' or k.startswith('_rwadesk.'):
                    del sys.modules[k]
            sys.modules.update(old_modules)
        self.addCleanup(cleanup)
        spec.loader.exec_module(module)
        return module

    def get(self, module, path):
        h = module.handler.__new__(module.handler)
        h.path, h.wfile = path, io.BytesIO()
        headers = {}
        h.send_response = lambda status: headers.update(status=status)
        h.send_header = lambda k, v: headers.update({k: v})
        h.end_headers = lambda: None
        h.do_GET()
        return headers, json.loads(h.wfile.getvalue())

    def test_exact_package_and_allowlisted_minimal_records(self):
        package = self.out / 'api/_rwadesk'
        self.assertEqual({p.name for p in package.iterdir()}, {'__init__.py', 'common.py', 'reference.py', 'live.py', 'mint.py', 'feed.py'})
        self.assertTrue((self.out / 'api/live.py').is_file())
        self.assertTrue((self.out / 'api/swaps.py').is_file())
        assets = json.loads((self.out / 'api/_live_assets.json').read_text())
        self.assertEqual(set(assets), {t['rwa_id'] for t in self.d['tokens'] if t.get('in_scope')})
        for rwa_id, record in assets.items():
            self.assertEqual(set(record), {'symbol', 'solana_tokens'})
            universe = next(r for r in self.universe['rwas'] if r['id'] == rwa_id)
            self.assertEqual(record['solana_tokens'], [{'symbol': t['symbol']} for t in universe['solana_tokens']])
            self.assertEqual(build_reference(record, self.snapshot['perps'][rwa_id], self.d['fetched_at']),
                             build_reference(universe, self.snapshot['perps'][rwa_id], self.d['fetched_at']))
        self.assertEqual(json.loads((self.out / 'vercel.json').read_text()),
                         {'functions': {'api/live.py': {'maxDuration': 10}, 'api/swaps.py': {'maxDuration': 15}}})

    def test_slim_render_preserves_all_token_symbols(self):
        render(slim(self.d), self.out)
        assets = json.loads((self.out / 'api/_live_assets.json').read_text())
        expected = [{'symbol': t['symbol']} for t in self.d['tokens'] if t['rwa_id'] == 'acme']
        self.assertEqual(assets['acme']['solana_tokens'], expected)
        self.assertTrue(any(not t.get('in_scope') for t in self.d['tokens'] if t['rwa_id'] == 'acme'))

    def test_asset_only_script_attributes_and_sources(self):
        asset = (self.out / 'asset/acme.html').read_text()
        self.assertIn('<script src="../assets/live.js" defer></script>', asset)
        self.assertIn('id="live-now" data-rwa="acme" data-prefix="../" hidden', asset)
        self.assertLess(asset.index('closed-session perp index'), asset.index('id="live-now"'))
        self.assertLess(asset.index('id="live-now"'), asset.index('Issuer comparison'))
        for t in self.d['tokens']:
            if t['rwa_id'] == 'acme':
                self.assertEqual(f'data-mint="{t["mint"]}"' in asset, bool(t.get('in_scope')))
                if t.get('in_scope'):
                    self.assertIn(f'data-decimals="{t["decimals"]}"', asset)
                    self.assertIn(f'data-share-multiplier="{t["share_multiplier"]}"', asset)
        for text in ('Perp index now', 'Sell now', '/derivatives?rwa_ids=', '60 s cache', 'from your browser'):
            self.assertIn(text, asset)
        self.assertEqual((self.out / 'assets/live.js').read_bytes(),
                         Path('rwadesk/assets/live.js').read_bytes())
        for name in ('index.html', 'method.html'):
            self.assertNotIn('assets/live.js', (self.out / name).read_text())

    def test_standalone_import_and_400_without_workspace_package(self):
        script = '''
import importlib.util, io, json, os, sys
from pathlib import Path
root = Path(sys.argv[1])
assert not any((Path(p) / 'rwadesk').is_dir() for p in sys.path)
spec = importlib.util.spec_from_file_location('standalone', root / 'api/live.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
assert Path(sys.modules['_rwadesk.live'].__file__).parent == root / 'api/_rwadesk'
os.environ['COINGECKO_API_KEY'] = 'synthetic-only'
m.fetch = lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected fetch'))
h = m.handler.__new__(m.handler)
h.path, h.wfile = '/api/live?rwa=unknown', io.BytesIO()
statuses = []
h.send_response = statuses.append
h.send_header = lambda *a: None
h.end_headers = lambda: None
h.do_GET()
assert statuses == [400]
assert json.loads(h.wfile.getvalue()) == {'error': 'unknown asset'}
'''
        result = subprocess.run([sys.executable, '-I', '-c', script, str(self.out)], cwd=self.out,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_not_configured_never_fetches_even_with_valid_query(self):
        module = self.load_handler()
        with patch.dict(os.environ, {}, clear=True), patch.object(module, 'fetch') as fetch:
            for path in ('/api/live', '/api/live?rwa=acme', '/api/live?rwa=unknown'):
                headers, body = self.get(module, path)
                self.assertEqual((headers['status'], body), (503, {'error': 'not configured'}))
                self.assertEqual(headers['Cache-Control'], 'no-store')
            fetch.assert_not_called()

    def test_handler_fetch_url_key_header_timeout_and_no_secret_in_output(self):
        module = self.load_handler()
        rows = self.snapshot['perps']['acme']
        with patch.dict(os.environ, {'COINGECKO_API_KEY': SECRET}), \
                patch.object(module, 'time') as clock, patch.object(module, 'urlopen', return_value=Response(rows)) as opener:
            clock.time.return_value = timestamp(self.d['fetched_at']).timestamp()
            headers, body = self.get(module, '/api/live?rwa=acme')
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, CG_BASE + '/derivatives?rwa_ids=acme&per_page=250&page=1')
        self.assertEqual(request.get_header('X-cg-pro-api-key'), SECRET)
        self.assertEqual(opener.call_args.kwargs, {'timeout': 8})
        self.assertEqual(headers['status'], 200)
        self.assertEqual(int(headers['Content-Length']), len(json.dumps(body).encode()))
        self.assertNotIn(SECRET, json.dumps([headers, body]))
        with patch('sys.stderr', new_callable=io.StringIO) as stderr:
            module.handler.__new__(module.handler).log_message('%s', SECRET)
        self.assertEqual(stderr.getvalue(), '')

    def test_handler_bad_json_and_exceptions_are_generic(self):
        module = self.load_handler()
        with patch.dict(os.environ, {'COINGECKO_API_KEY': SECRET}):
            for exception in (ValueError(SECRET), OSError(SECRET)):
                module.state.clear()
                with patch.object(module, 'urlopen', side_effect=exception):
                    headers, body = self.get(module, '/api/live?rwa=acme')
                self.assertEqual((headers['status'], body), (502, {'error': 'upstream'}))
                self.assertNotIn(SECRET, json.dumps([headers, body]))
            module.state.clear()
            malformed = Response(None)
            malformed.read = lambda: (SECRET + ' invalid json').encode()
            with patch.object(module, 'urlopen', return_value=malformed):
                headers, body = self.get(module, '/api/live?rwa=acme')
            self.assertEqual((headers['status'], body), (502, {'error': 'upstream'}))
            self.assertNotIn(SECRET, json.dumps([headers, body]))

    def test_render_updates_scope_allowlist(self):
        for t in self.d['tokens']:
            t['in_scope'] = False
        render(self.d, self.out)
        self.assertEqual(json.loads((self.out / 'api/_live_assets.json').read_text()), {})
