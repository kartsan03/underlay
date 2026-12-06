"""Round 10 offline checks. All constructed account and fill values are synthetic.
The optional private account capture is read in place and never copied into the repo.
"""
import base64
import copy
import csv
from datetime import timedelta
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rwadesk import fills, model, oracles, render
from rwadesk.calendar import market_session
from rwadesk.common import read_json, timestamp
from rwadesk.fetch import fetch_oracles, fetch_snapshot
from rwadesk.recheck import recheck
from tests.support import FakeClient, FakeClock, OfflineTest
from tests.test_fills import A, AT, OWNER, PLAIN, REF, TOKENS, bal, tx
from tests import test_wallet

PRIVATE_ACCOUNTS = Path(__file__).resolve().parent.parent / 'data' / 'onchain_oracles_1205.json'


def encoded(data, owner):
    return {'owner': owner, 'data': [base64.b64encode(data).decode(), 'base64']}


def scope_account():
    data = bytearray(40 + 512 * 56)
    struct.pack_into('<4Q', data, 40 + 7 * 56, 12500, 2, 123, AT)
    struct.pack_into('<4Q', data, 40 + 8 * 56, 200, 2, 124, AT + 1)
    return encoded(data, oracles.SCOPE_OWNER)


def pyth_account(tag=1):
    start = 41 if tag == 1 else 42
    data = bytearray(start + 92)
    data[40] = tag
    data[start:start + 32] = bytes.fromhex(oracles.GOLD_FEED)
    struct.pack_into('<qQiqqqQQ', data, start + 32, 12345, 50, -2, AT, AT-1, 12300, 10, 123)
    return encoded(data, oracles.PYTH_OWNER)


def add_oracle(snapshot, raw_price=200, age=10):
    at = timestamp(snapshot['fetched_at']).timestamp()
    snapshot['oracles'] = {'tokens': {'MintA': {'raw_price': raw_price, 'unix_timestamp': at - age*60,
                         'account': 'SyntheticScope', 'symbol': 'ACMx'}}, 'gold': None}


class OracleDecoderTests(unittest.TestCase):
    def test_scope_entry_and_chain_product_oldest_time(self):
        account = scope_account()
        entry = oracles.decode_scope_entry(account, 7)
        self.assertEqual((entry['price'], entry['last_updated_slot']), (125, 123))
        self.assertEqual(entry['generic_data'], [0]*24)
        chain = oracles.decode_scope_chain(account, [7, 8, 65535, 65535])
        self.assertEqual(chain['raw_price'], 250)
        self.assertEqual(chain['unix_timestamp'], AT)

    def test_scope_failures_are_reason_strings(self):
        account = scope_account()
        for chain in ([65535]*4, [512], [-1], [1], [7, 65535, 8], [], None):
            with self.subTest(chain=chain):
                self.assertIsInstance(oracles.decode_scope_chain(account, chain), str)
        self.assertEqual(oracles.decode_scope_entry(dict(account, owner='wrong'), 7), 'wrong owner')
        self.assertEqual(oracles.decode_scope_entry(encoded(b'123', oracles.SCOPE_OWNER), 7), 'short data')
        self.assertIsInstance(oracles.decode_scope_entry({'owner': oracles.SCOPE_OWNER, 'data_b64': '!'}, 7), str)

    def test_pyth_layout_and_failures(self):
        result = oracles.decode_pyth(pyth_account())
        self.assertEqual((result['raw_price'], result['confidence'], result['unix_timestamp']), (123.45, .5, AT))
        self.assertEqual(result['write_authority'], '1'*32)
        partial = oracles.decode_pyth(pyth_account(0))
        self.assertEqual((partial['verification'], partial['raw_price'], partial['num_signatures']), ('Partial', 123.45, 0))
        self.assertEqual(oracles.decode_pyth(pyth_account(), '00'*32), 'wrong feed id')
        self.assertEqual(oracles.decode_pyth(encoded(b'x'*41, oracles.PYTH_OWNER)), 'invalid verification level')
        self.assertEqual(oracles.decode_pyth(encoded(b'x'*40, oracles.PYTH_OWNER)), 'short data')
        self.assertEqual(oracles.decode_pyth(dict(pyth_account(), owner='wrong')), 'wrong owner')
        data = bytearray(base64.b64decode(pyth_account()['data'][0]))
        struct.pack_into('<q', data, 73, 0)
        self.assertIsInstance(oracles.decode_pyth(encoded(data, oracles.PYTH_OWNER)), str)

    def test_reserve_fields_and_mint_guard(self):
        data = bytearray(5160)
        data[128:160] = bytes([1])*32
        data[5112:5144] = bytes([2])*32
        data[5032:5036] = b'SYNx'
        data[248:264] = (125 * 2**60).to_bytes(16, 'little')
        struct.pack_into('<Q', data, 264, AT)
        struct.pack_into('<Q', data, 272, 8)
        struct.pack_into('<3Q', data, 5064, 1, 2, 3)
        struct.pack_into('<3Q', data, 5088, 100, 60, 120)
        struct.pack_into('<4H', data, 5144, 7, 8, 65535, 65535)
        struct.pack_into('<4H', data, 5152, 9, 65535, 65535, 65535)
        account = encoded(data, oracles.KLEND_OWNER)
        r = oracles.decode_reserve(account, oracles.pubkey(bytes([1])*32))
        self.assertEqual((r['market_price'], r['market_price_timestamp'], r['decimals']), (125, AT, 8))
        self.assertEqual(r['heuristic'], [1,2,3])
        self.assertEqual(r['max_age_price_seconds'], 60)
        self.assertEqual(r['price_chain'], [7,8,65535,65535])
        self.assertEqual(oracles.decode_reserve(account, 'wrong'), 'mint mismatch')
        self.assertIsInstance(oracles.decode_reserve(None), str)
        self.assertEqual(oracles.decode_reserve(encoded(data[:100], oracles.KLEND_OWNER)), 'short data')
        data[248:264] = bytes(16)
        self.assertEqual(oracles.decode_reserve(encoded(data, oracles.KLEND_OWNER)), 'zero market price')

    @unittest.skipUnless(PRIVATE_ACCOUNTS.exists(), 'private oracle capture unavailable')
    def test_real_capture_all_reserves_and_task_values(self):
        accounts = read_json(PRIVATE_ACCOUNTS)['accounts']
        config = read_json(Path(oracles.__file__).with_name('oracle_sources.json'))
        configured = {r['mint']: r for r in config['reserves']}
        count, symbols = 0, {}
        for address, account in accounts.items():
            if account['owner'] != oracles.KLEND_OWNER:
                continue
            count += 1
            r = oracles.decode_reserve(account)
            self.assertIsInstance(r, dict)
            self.assertIsInstance(oracles.decode_reserve(account, configured[r['mint']]['mint']), dict)
            price = oracles.decode_scope_chain(accounts[r['price_feed']], r['price_chain'])
            self.assertGreater(price['raw_price'], 0)
            # Independently unpack the selected bytes for every reserve, without copying private values.
            data = base64.b64decode(accounts[r['price_feed']]['data_b64'])
            value, exp, slot, at = struct.unpack_from('<4Q', data, 40 + r['price_chain'][0]*56)
            self.assertEqual(price['raw_price'], value / 10**exp)
            self.assertEqual(price['unix_timestamp'], at)
            symbols[r['symbol']] = price['raw_price']
        self.assertEqual(count, 13)
        self.assertEqual(len(configured), len(symbols))
        self.assertEqual(len(configured), 10)
        for symbol, expected in [('NVDAx', 139.126), ('SPYx', 733.663), ('CRCLx', 44.66)]:
            self.assertAlmostEqual(symbols[symbol], expected, places=2)
        for row in config['reserves']:
            r = oracles.decode_reserve(accounts[row['account']], row['mint'])
            if r['symbol'] in ('NVDAx', 'SPYx', 'QQQx'):
                self.assertEqual(r['market'], '5wJeMrUYECGq41fxRESKALVcHnNX26TAWy4W98yULsua')
        gold = oracles.decode_pyth(accounts[config['gold']['account']])
        self.assertEqual(gold['raw_price'], 3795.08)
        self.assertEqual(gold['confidence'], 5.26)
        self.assertEqual(oracles.published_at(gold['unix_timestamp']), '2026-12-04T21:59:16Z')

    @unittest.skipUnless(PRIVATE_ACCOUNTS.exists(), 'private oracle capture unavailable')
    def test_fetch_batches_two_calls_no_base64_and_bad_mint_reason(self):
        accounts = read_json(PRIVATE_ACCOUNTS)['accounts']
        calls = []
        class Client:
            def rpc_call(self, method, params):
                calls.append((method, params))
                return 200, {'result': {'value': [accounts.get(k) for k in params[0]]}}
        result = fetch_oracles(Client())
        self.assertEqual(len(calls), 2)
        self.assertEqual([len(c[1][0]) for c in calls], [11, 1])
        self.assertEqual(result['errors'], [])
        self.assertEqual(len(result['tokens']), 10)
        self.assertNotIn('data_b64', json.dumps(result))
        self.assertNotIn('base64', json.dumps(result))
        config = read_json(Path(oracles.__file__).with_name('oracle_sources.json'))
        config['reserves'][0]['mint'] = 'wrong'
        bad = fetch_oracles(Client(), config)
        self.assertTrue(any(e['reason'] == 'mint mismatch' for e in bad['errors']))

    def test_failed_oracle_rpc_stays_nonfatal(self):
        class Client:
            def rpc_call(self, *args):
                return 503, None
        result = fetch_oracles(Client())
        self.assertEqual(result['tokens'], {})
        self.assertIsNone(result['gold'])
        self.assertTrue(result['errors'])


class OracleModelTests(OfflineTest):
    def test_raw_unit_rule_scheduled_multiplier_and_independent_recheck(self):
        add_oracle(self.snapshot, 206)
        d = model.build(self.snapshot, self.universe)
        alt = d['rwas'][0]['alt_reference']
        self.assertEqual((alt['raw_price'], alt['multiplier'], alt['price_per_share']), (206, 2, 103))
        self.assertEqual(alt['unit'], 'per_raw_unit_assumed')
        self.assertAlmostEqual(alt['gap_pct'], .03)
        self.assertIsNone(d['rwas'][1]['alt_reference'])
        self.assertEqual(recheck(self.snapshot, self.universe, d)[0], [])
        d['rwas'][0]['alt_reference']['price_per_share'] += 1
        self.assertTrue(any('alt_reference.price_per_share' in error for error in recheck(self.snapshot, self.universe, d)[0]))
        scale = self.snapshot['mint_controls']['MintA']['scaled_ui_amount']
        scale.update(new_multiplier='4', new_multiplier_effective_timestamp=0)
        self.assertEqual(model.build(self.snapshot, self.universe)['rwas'][0]['alt_reference']['price_per_share'], 51.5)

    def test_gap_tampering_is_rechecked(self):
        add_oracle(self.snapshot)
        d = model.build(self.snapshot, self.universe)
        d['tokens'][0]['alt_reference'] = dict(d['tokens'][0]['alt_reference'], gap_pct=.123)
        self.assertTrue(any('alt_reference.gap_pct' in e for e in recheck(self.snapshot, self.universe, d)[0]))

    def test_stale_boundary_and_unknown_multiplier(self):
        for age, stale in [(1560, False), (1560.01, True), (-1, False), (-5, False), (-5.01, True)]:
            add_oracle(self.snapshot, age=age)
            d = model.build(self.snapshot, self.universe)
            alt = d['rwas'][0]['alt_reference']
            self.assertEqual(alt['stale'], stale)
            self.assertEqual(alt['gap_pct'] is None, stale)
            self.assertEqual(recheck(self.snapshot, self.universe, d)[0], [])
        self.snapshot['mint_controls']['MintA']['status'] = 'unknown'
        self.assertIsNone(model.build(self.snapshot, self.universe)['rwas'][0]['alt_reference'])

    def test_gold_ounce_reference_only(self):
        self.snapshot['oracles'] = {'gold': {'raw_price':100, 'unix_timestamp': timestamp(self.snapshot['fetched_at']).timestamp(), 'symbol':'XAU/USD', 'account':'SyntheticGold'}}
        d = model.build(self.snapshot, self.universe)
        self.assertEqual(d['rwas'][2]['alt_reference']['unit'], 'per_troy_ounce')
        self.assertEqual(recheck(self.snapshot, self.universe, d)[0], [])
        for row in self.snapshot['perps']['gold']:
            row['index'] = 100 / 31.1035
        d = model.build(self.snapshot, self.universe)
        self.assertIsNone(d['rwas'][2]['alt_reference'])
        self.assertEqual(recheck(self.snapshot, self.universe, d)[0], [])

    def test_fetch_step_respects_no_rpc(self):
        client = FakeClient()
        self.assertNotIn('oracles', fetch_snapshot(self.universe, client, no_rpc=True, no_jupiter=True))
        self.assertEqual(client.calls['rpc'], 0)
        self.assertIn('oracles', fetch_snapshot(self.universe, FakeClient(), no_jupiter=True))


class DecisionTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def test_default_primary_equals_cheapest_table_value_and_one_primary(self):
        html = render.index_page(self.d)
        best = min(t['sell_10k_cost_pct'] for t in self.d['tokens'] if t['in_scope'])
        self.assertIn('id="decision-primary">'+render.pct(best, False), html)
        self.assertEqual(len(re.findall(r'class="primary(?: bad)?"', html)), 1)
        self.assertIn('<span class="sec" id="primary">1 of 2</span>', html)
        self.assertIn("real asset&#x27;s perp index on CoinGecko", html)
        self.assertLess(html.index('id="decision"'), html.index('id="tokens"'))
        self.assertIn('src="assets/decide.js" defer', html)
        self.assertNotIn('decide.js', render.asset_page(self.d, self.d['rwas'][0]))
        self.assertNotIn('decide.js', render.method_page(self.d))

    def test_default_fills_newest_in_scope_and_multiissuer_priority(self):
        # A clearly synthetic second in-scope asset with a much larger reserve.
        t = copy.deepcopy(self.d['tokens'][1])
        t.update(mint='SyntheticOther', rwa_id='other', asset='Other', reserve_usd=1e9)
        self.d['tokens'].append(t)
        self.assertEqual(render.default_decision_asset(self.d), 'acme')
        records = [{'status':'graded','rwa_id':rid,'block_time':at} for rid,at in [('acme','2026-12-01T00:00:00Z'), ('other','2026-12-02T00:00:00Z')]]
        self.assertEqual(render.default_decision_asset(self.d, records), 'other')
        self.assertEqual(render.default_decision_asset(self.d, list(reversed(records))), 'other')
        self.assertIn('value="Other"', render.decision_panel(self.d, records))

    def test_default_prefers_multiissuer_asset_with_fresh_onchain_check(self):
        for issuer, mint in (('Issuer A', 'SyntheticBigA'), ('Issuer B', 'SyntheticBigB')):
            t = copy.deepcopy(self.d['tokens'][1])
            t.update(mint=mint, rwa_id='big', asset='Big', issuer=issuer, reserve_usd=1e9, alt_reference=None)
            self.d['tokens'].append(t)
        acme = [t for t in self.d['tokens'] if t['rwa_id'] == 'acme']
        self.assertGreaterEqual(len({t['issuer'] for t in acme}), 2)
        for t in acme:
            t['alt_reference'] = {'stale': False, 'gap_pct': .01, 'price_per_share': 1.0}
        self.assertEqual(render.default_decision_asset(self.d), 'acme')
        for t in acme:
            t['alt_reference'] = {'stale': True, 'gap_pct': None, 'price_per_share': 1.0}
        self.assertEqual(render.default_decision_asset(self.d), 'big')

    def test_interpolation_not_quoted_and_no_route(self):
        t = self.d['tokens'][0]
        a, b = [q for q in t['ladder'] if q['side']=='sell'][:2]
        value = render.decision_cost(t, 'sell', 5500)
        self.assertAlmostEqual(value['cost'], (a['cost_pct']+b['cost_pct'])/2)
        self.assertEqual(value['label'], 'between quoted sizes')
        for size in (999, 10000000):
            self.assertEqual(render.decision_cost(t, 'sell', size)['label'], 'not quoted')
        a['cost_pct'] = None
        self.assertEqual(render.decision_cost(t, 'sell', 5500)['label'], 'no route')
        self.assertEqual(render.decision_cost(t, 'sell', 1000)['label'], 'no route')

    def test_market_lines_open_closed_thresholds_no_oracle_last_trade(self):
        add_oracle(self.snapshot)
        self.d = model.build(self.snapshot, self.universe)
        best = self.d['tokens'][1]
        self.assertEqual(render.decision_market(best,'sell',self.d['fetched_at']), ("Market closed · Acme token 0.10% below Kamino's onchain stock price (held at the last close)", False))
        best['alt_reference'] = dict(best['alt_reference'], price_per_share=103)
        self.assertTrue(render.decision_market(best,'sell',self.d['fetched_at'])[1])
        opened = '2026-12-03T15:00:00Z'
        self.assertIn("below Kamino's onchain stock price",render.decision_market(best,'sell',opened)[0])
        self.assertNotIn('held at the last close',render.decision_market(best,'sell',opened)[0])
        best['alt_reference']['price_per_share'] = 100
        self.assertEqual(render.decision_market(best,'sell',opened), ('Market open', False))
        best['ladder'][0]['cost_pct'] = None
        self.assertIn('last trade',render.decision_market(best,'sell',self.d['fetched_at'])[0])
        best['alt_reference'] = None
        self.assertEqual(render.decision_market(best,'sell',self.d['fetched_at']), ('Market closed · no onchain stock price for this asset',False))

    def test_gold_market_hours_new_york(self):
        for at, expected in [('2026-12-04T21:59:59Z','open'),('2026-12-04T22:00:00Z','closed'),
                             ('2026-12-05T12:00:00Z','closed'),('2026-12-06T22:59:59Z','closed'),
                             ('2026-12-06T23:00:00Z','open'),('2026-12-07T22:00:00Z','closed'),
                             ('2026-12-07T23:00:00Z','open'),('2026-07-06T21:00:00Z','closed')]:
            self.assertEqual(market_session(at, 'gold')['state'], expected, at)

    def test_alt_scope_default_off_on_open_only_and_tables_unchanged(self):
        add_oracle(self.snapshot, 210)
        self.d = model.build(self.snapshot, self.universe)
        self.assertIs(render.headline_scope(self.d), self.d)
        self.assertEqual(render.headline_scope(self.d,True)['headline']['scope_n'],2)
        self.d['fetched_at']='2026-12-03T15:00:00Z'
        self.d['rwas'][0]['session']['state']='open'
        on = render.headline_scope(self.d,True)
        self.assertEqual(on['headline']['scope_n'],0)
        self.assertEqual(self.d['headline']['scope_n'],2)
        self.assertIn('Onchain scope filter on', render.index_page(on))
        self.assertEqual(render.desk_table([t for t in self.d['tokens'] if t.get('in_scope')]),render.desk_table([t for t in on['tokens'] if t.get('in_scope')]))

    def test_render_loads_fills_default_and_cli_scope_flag(self):
        from rwadesk import run
        from rwadesk.common import write_json
        records = [{'status':'graded','rwa_id':'acme','signature':'SyntheticDefaultFill','block_time':'2026-12-03T12:00:00Z'}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'synthetic-fills.json'
            write_json(path, {'fills':records})
            with patch('rwadesk.run.FILLS_PATH', path):
                render.render(self.d, Path(tmp)/'site')
            self.assertTrue((Path(tmp)/'site/fills/SyntheticDefaultFill.html').exists())
            add_oracle(self.snapshot,210)
            self.d=model.build(self.snapshot,self.universe)
            self.d['fetched_at']='2026-12-03T15:00:00Z'
            path=Path(tmp)/'derived.json'
            write_json(path,self.d)
            with patch('sys.stdout',new=io.StringIO()):
                render.main(['--derived',str(path),'--out',str(Path(tmp)/'on'),'--alt-scope'])
                render.main(['--derived',str(path),'--out',str(Path(tmp)/'off')])
            self.assertIn('id="primary">0 of 0', (Path(tmp)/'on/index.html').read_text())
            self.assertIn('id="primary">1 of 2', (Path(tmp)/'off/index.html').read_text())
            self.assertEqual(read_json(Path(tmp)/'on/audit.json')[0]['scope_decision'],'excluded')
        with patch('rwadesk.run.run',return_value=0) as pipeline:
            self.assertEqual(run.main(['--out','/tmp/synthetic-unused','--alt-scope']),0)
        self.assertTrue(pipeline.call_args.kwargs['alt_scope'])

    def test_node_switches_asset_side_size_and_custom_rows(self):
        html = render.decision_panel(self.d)
        data = json.loads(re.search(r'id="decision-data">(.*?)</script>',html,re.S)[1])
        # Synthetic independent asset for the UI switch.
        other = copy.deepcopy(data['assets'][0]); other.update(id='other',name='Other')
        for t in other['tokens']:
            t.update(asset='Other',symbol='SYN')
            for q in t['ladder']: q['cost_pct']=.05
        data['assets'].append(other)
        script = r'''
        const assert=require('node:assert/strict'),app=require(process.argv[1]);
        const data=JSON.parse(process.argv[2]);
        class E { constructor(){this.textContent='';this.value='';this.attrs={};this.handlers={};this.children=[];}
          append(...xs){this.children.push(...xs);} replaceChildren(){this.children=[];}
          setAttribute(k,v){this.attrs[k]=v;} getAttribute(k){return this.attrs[k];}
          addEventListener(k,f){this.handlers[k]=f;} fire(k){this.handlers[k]();} }
        const ids={};for(const id of ['primary','winner','quote-label','market','rows','asset','size'])ids['decision-'+id]=new E();
        const sides=['sell','buy'].map(x=>{const e=new E();e.attrs['data-side']=x;return e;});
        const sizes=[1000,10000,50000,100000].map(x=>{const e=new E();e.attrs['data-size']=String(x);return e;});
        app.mount({getElementById:id=>ids[id],createElement:()=>new E(),querySelectorAll:s=>s==='[data-side]'?sides:sizes},data);
        assert.equal(ids['decision-primary'].textContent,'-0.10%');
        sides[1].fire('click');assert.equal(ids['decision-primary'].textContent,'-1.96%');
        sizes[0].fire('click');assert.equal(ids['decision-primary'].textContent,'not quoted');
        sides[0].fire('click');assert.equal(ids['decision-primary'].textContent,'0.10%');
        ids['decision-size'].value='5500';ids['decision-size'].fire('input');
        assert.equal(ids['decision-quote-label'].textContent,'Sell $5,500: cost vs the perp index · estimate between quoted sizes, not a quote');
        ids['decision-asset'].value='Other';ids['decision-asset'].fire('input');
        assert.equal(ids['decision-primary'].textContent,'5.00%');
        assert.equal(ids['decision-rows'].children.length,2);
        assert.match(ids['decision-rows'].children[0].children[0].textContent,/SYN/);
        ids['decision-size'].value='999';ids['decision-size'].fire('input');assert.equal(ids['decision-primary'].textContent,'not quoted');
        '''
        result=subprocess.run(['node','-e',script,str(render.ASSETS/'decide.js'),json.dumps(data)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


class AuditAndAssetTests(OfflineTest):
    def setUp(self):
        super().setUp()
        add_oracle(self.snapshot, 206)
        self.d=model.build(self.snapshot,self.universe)

    def test_audit_columns_values_no_raw_rows_and_drawer_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            render.render(self.d,tmp, fills=[])
            out=Path(tmp)
            rows=read_json(out/'audit.json')
            csv_rows=list(csv.DictReader(io.StringIO((out/'audit.csv').read_text())))
            self.assertEqual(len(rows),2)
            self.assertEqual(set(rows[0]),set(render.AUDIT_COLUMNS))
            self.assertEqual(len(csv_rows),2)
            self.assertEqual(rows[0]['last_trade_raw_price'],204)
            self.assertEqual(rows[0]['multiplier_used'],2)
            self.assertEqual(rows[0]['alt_per_share'],103)
            self.assertAlmostEqual(rows[0]['gap_to_alt'],102/103-1)
            for raw in ('kept','dropped','tickers','in_amount','out_amount','data_b64','preTokenBalances'):
                self.assertNotIn(raw,json.dumps(rows))
            for path in out.rglob('*.html'):
                self.assertIn('audit.html',path.read_text())
            self.assertIn('data-column=',(out/'audit.html').read_text())
            self.assertTrue((out/'assets/audit.js').exists())

    def test_asset_independent_line_thresholds_and_staleness(self):
        rwa=self.d['rwas'][0]
        for state,gap,bad in [('open',.01,False),('open',.0101,True),('closed',.03,False),('closed',.0301,True),('closed',-.031,True)]:
            rwa['session']['state']=state
            rwa['alt_reference']['gap_pct']=gap
            line=render.independent_line(rwa)
            self.assertEqual('class="bad"' in line,bad)
            self.assertIn('Kamino&#x27;s onchain stock price $103.00 per share',line)
            self.assertIn('held at the last close while the market is shut' if state=='closed' else 'Kamino&#x27;s price is',line)
            self.assertIn('below the perp index' if gap < 0 else 'above the perp index',line)
            self.assertNotIn('ndependent',line)
        rwa['session']['state']='closed'
        self.assertIn('closed-session perp index',render.asset_page(self.d,rwa))
        rwa['alt_reference'].update(stale=True,gap_pct=None)
        self.assertIn('over 26 h old',render.independent_line(rwa))
        self.assertNotIn('class="bad"',render.independent_line(rwa))

    def test_method_unit_rule_and_equity_exclusion(self):
        html=render.method_page(self.d)
        for text in ('Kamino&#x27;s onchain stock price','Chainlink','multiplier in force','August–September 2026','26 hours','last close'):
            self.assertIn(text,html)
        self.assertIn('data-session="closed"',render.asset_page(self.d,self.d['rwas'][0]))
        self.assertIn('data-oracle-gap=',render.asset_page(self.d,self.d['rwas'][0]))


class GateTests(OfflineTest):
    node = test_wallet.WalletTests.node

    def test_low_native_sol_and_missing_balance_refuse_before_sign(self):
        self.node('''
        const token=input.tokens[0],w=fakeWallet();
        const result={createdAt:1000,request:{input:token,shares:'.1',owner:address}};
        let calls=0;const fetcher=async()=>{calls++;throw Error('must not fetch');};
        for(const solBalance of [0,.009999,null]) {
          await assert.rejects(app.signSwap(result,{wallet:w,account:w.accounts[0],balances:new Map([[token.mint,1]]),solBalance},fetcher,()=>2000),/SOL/);
        }
        assert.equal(calls,0);assert.equal(w.signed.length,0);
        const parsed=app.parseHoldings({amount:'5000000',tokens:{}},input.tokens);assert.equal(parsed.solBalance,.005);
        assert.equal(app.parseHoldings({uiAmount:0,amount:'1000000000'},[]).solBalance,0);
        assert.equal(app.parseHoldings({tokens:{}},[]).solBalance,null);
        const b=createBrowser({wallets:[w],holdings:{uiAmount:.005,tokens:{MintA:[{uiAmount:2}]}}});
        await b.elements['wallet-connect'].click();await b.elements['holdings-body'].children[0].children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0];await panel.children[0].children[2].click();
        assert.equal(panel.children[0].children[3].disabled,true);assert.match(panel.textContent,/reserve 0.01 SOL/);
        assert.equal(b.calls.length,2);
        ''')

    def test_closed_session_gate_label_before_enabled_button(self):
        self.node('''
        const token=input.tokens[0];token.session={state:'closed'};token.alt_reference={gap_pct:-.025,stale:false};
        assert.match(app.sessionLabel(token),/US market closed: reference is a closed-session index \(gap to last oracle price −2.50%\)/);
        const w=fakeWallet(),b=createBrowser({wallets:[w],holdings:{tokens:{MintA:[{uiAmount:2}]}}});
        await b.elements['wallet-connect'].click();await b.elements['holdings-body'].children[0].children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0];await panel.children[0].children[2].click();
        assert.match(panel.textContent,/Cost vs snapshot reference/);assert.match(panel.textContent,/closed-session index/);
        assert.equal(panel.children[0].children[3].disabled,false);assert.equal(w.signed.length,0);
        ''')


class FillProofTests(unittest.TestCase):
    def record(self):
        transaction=tx([bal(OWNER,A,100_000_000,8),bal(OWNER,fills.USDC,1_000_000,6)],
                       [bal(OWNER,A,0,8),bal(OWNER,fills.USDC,100_000_000,6)])
        quote={'quoted_at':fills.iso(AT-10),'signed_at':fills.iso(AT-2),
               'quote':{'outAmount':'98500000','rawSecret':'never publish'},
               'simulation':{'status':'ok','at':fills.iso(AT-3),'rawTransaction':'never publish'}}
        return fills.grade('SyntheticSignature',transaction,OWNER,TOKENS,{A:PLAIN},REF,{},quote,
                           {'acme':{'price_per_share':101,'stale':False}})

    def test_balances_quote_age_actual_vs_quote_and_alt(self):
        r=self.record()
        self.assertEqual(r['balances'][A]['before_raw'],'100000000')
        self.assertEqual(r['balances'][A]['after_raw'],'0')
        self.assertEqual(r['balances'][fills.USDC]['before_shares'],1)
        self.assertEqual(r['balances'][fills.USDC]['after_shares'],100)
        self.assertEqual(r['quote_age_at_signing_seconds'],8)
        self.assertEqual((r['quoted_proceeds'],r['actual_proceeds'],r['actual_minus_quoted_proceeds']),(98.5,99,.5))
        self.assertAlmostEqual(r['cost_vs_alt_pct'],1-99/101)
        self.assertNotIn('never publish',json.dumps(r))
        self.assertEqual([s['stage'] for s in r['replay']],['Quote','Simulation','Signature'])

    def test_missing_quote_does_not_invent_age(self):
        t=tx([bal(OWNER,A,100_000_000,8)],[bal(OWNER,fills.USDC,99_000_000,6)])
        r=fills.grade('SyntheticNoQuote',t,OWNER,TOKENS,{A:PLAIN},REF,{})
        self.assertIsNone(r['quote_age_at_signing_seconds'])
        self.assertIsNone(r['quoted_proceeds'])
        self.assertEqual(r['balances'][A]['after_raw'],'0')

    def test_watch_schedules_three_reference_calls_with_fake_clock(self):
        clock=FakeClock();clock.value=AT
        record=self.record();universe={'rwas':[{'id':'acme','symbol':'ACME','solana_tokens':[]}]}
        calls=[]
        class Client:
            def cg(self,path,**params):
                calls.append((clock.now(),path,params))
                return 200,[{'rwa_id':'acme','market':'SyntheticVenue','symbol':'ACME','index':100,'contract_type':'perpetual','last_traded_at':clock.now()-1,'open_interest':2e6}]
        emitted=[]
        with patch('rwadesk.fills.new_signatures',return_value=[]),patch('rwadesk.fills.fetch_alt_references',return_value={'acme':{'price_per_share':101,'stale':False}}):
            fills.watch(Client(),OWNER,universe,AT+1801,lambda rows:emitted.extend(copy.deepcopy(rows)),records=[record],clock=clock.now,sleep=clock.sleep)
        self.assertEqual([c[0]-AT for c in calls],[60,300,1800])
        self.assertTrue(all(c[1]=='/derivatives' and c[2]['rwa_ids']=='acme' for c in calls))
        self.assertEqual([m['minutes'] for m in record['markouts']],[1,5,30])
        self.assertTrue(all(m['delay_seconds']==0 for m in record['markouts']))
        self.assertTrue(all(m['alt_price_per_share']==101 for m in record['markouts']))

    def test_watch_keeps_polling_new_fills_while_markouts_are_pending(self):
        clock=FakeClock();clock.value=AT
        record=self.record()
        universe={'rwas':[{'id':'acme','symbol':'ACME','solana_tokens':[]}]}
        emitted=[]
        def signatures(client,owner,seen):
            return ['SyntheticSignature'] if clock.now() >= AT+15 and 'SyntheticSignature' not in seen else []
        with patch('rwadesk.fills.new_signatures',side_effect=signatures),patch('rwadesk.fills.run',return_value=[record]) as grade_run,patch('rwadesk.fills.sample_markouts',return_value=[]):
            fills.watch(object(),OWNER,universe,AT+61,lambda rows:emitted.extend(rows),settle=0,clock=clock.now,sleep=clock.sleep)
        grade_run.assert_called_once()
        self.assertEqual(len(emitted),1)
        self.assertLessEqual(max(clock.sleeps),15)

    def test_balances_aggregate_owner_accounts_and_browser_timestamp_age(self):
        transaction=tx([bal(OWNER,A,20,2),bal(OWNER,A,30,2),bal('Other',A,999,2)], [bal(OWNER,A,25,2)])
        balances=fills.owner_balances(transaction,OWNER,{A:PLAIN})
        self.assertEqual(balances[A]['before_raw'],'50')
        self.assertEqual(balances[A]['after_shares'],.25)
        r=self.record()
        fills.recorded_proof(r,{'createdAt':AT*1000,'signedAt':AT*1000+12000})
        self.assertEqual(r['quote_age_at_signing_seconds'],12)
        fills.recorded_proof(r,{'quoted_at':fills.iso(AT),'signed_at':fills.iso(AT-1)})
        self.assertIsNone(r['quote_age_at_signing_seconds'])

    def test_replay_page_and_strip_links_no_wallet_or_raw_rows(self):
        s,u=__import__('tests.support',fromlist=['fixture']).fixture()
        d=model.build(s,u);r=self.record()
        with tempfile.TemporaryDirectory() as tmp:
            render.render(d,tmp,fills=[r])
            path=Path(tmp)/'fills/SyntheticSignature.html'
            html=path.read_text()
            for label in ('Balances before / after','Quoted vs actual','Cost vs oracle','Markouts','Replay','Quote','Simulation','Signature','solscan.io/tx/SyntheticSignature'):
                self.assertIn(label,html)
            self.assertNotIn('wallet-script',html)
            self.assertNotIn('never publish',html)
            self.assertIn('fills/SyntheticSignature.html#replay',(Path(tmp)/'index.html').read_text())
            self.assertIn('../fills/SyntheticSignature.html#replay',(Path(tmp)/'asset/acme.html').read_text())
