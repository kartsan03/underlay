"""Exercise live.js in Node with mocked route and Jupiter replies."""

import json
from pathlib import Path
import subprocess

from rwadesk.model import build, quote_cost
from tests.support import OfflineTest


class LiveClientTests(OfflineTest):
    def node(self, assertions, **extra):
        d = build(self.snapshot, self.universe)
        payload = {'script': Path('rwadesk/assets/live.js').read_text(),
                   'tokens': [t for t in d['tokens'] if t.get('in_scope') and t['rwa_id'] == 'acme'],
                   'assertions': assertions, **extra}
        result = subprocess.run(['node', str(Path(__file__).with_name('live_harness.js'))],
                                input=json.dumps(payload), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sizing_multiplier_floor_and_actual_shares_match_pipeline_cost(self):
        quote = {'side': 'sell', 'status': 200, 'in_amount': '33', 'out_amount': '980000000'}
        expected = quote_cost(quote, 1, 3, 100)['cost_pct']
        self.node('''
        assert.equal(app.amountRaw(1000,100,2,2),'500');
        assert.equal(app.amountRaw(10000,100,2,2),'5000');
        assert.equal(app.amountRaw(1000,100,3,1),'33');
        assert.equal(app.amountRaw(1000,10000,2,0),'1');
        const cost=app.quoteCost({inAmount:'33',outAmount:'980000000'}, {decimals:1,share_multiplier:3},100);
        assert.equal(cost,input.expected);
        assert.ok(Math.abs(cost-(1-980/990))<1e-12);
        assert.throws(()=>app.amountRaw(1000,0,2,2));
        assert.throws(()=>app.amountRaw(1000,100,0,2));
        assert.throws(()=>app.amountRaw(1000,100,2,null));
        ''', expected=expected)

    def test_accent_only_above_one_percent_or_no_route(self):
        self.node('''
        for(const cost of [-.03,0,.005,.01]) assert.equal(app.costView(cost).problem,false);
        assert.equal(app.costView(.01001).problem,true);
        assert.equal(app.costView(.01001).text,'+1.00%');
        assert.equal(app.costView(-.02).text,'-2.00%');
        assert.equal(app.costView(2).text,'over +100%');
        const b=await createBrowser({quote:async()=>({status:400,json:async()=>({error:'Full no route at this size text'})})});
        assert.equal(b.block.hidden,false);
        for(const row of b.rows) for(const cell of row.children.slice(1)) {
          assert.equal(cell.textContent,'no route'); assert.equal(cell.className,'bad');
          assert.equal(cell.title,'Full no route at this size text');
        }
        ''')

    def test_onload_quotes_endpoint_parameters_and_meta(self):
        self.node('''
        const b=await createBrowser();
        assert.equal(b.block.hidden,false); assert.equal(b.calls.length,1+input.tokens.length*2);
        assert.equal(b.calls[0].url,'../api/live?rwa=acme');
        for(const call of b.calls.slice(1)) {
          const url=new URL(call.url);
          assert.equal(url.origin+url.pathname,'https://lite-api.jup.ag/swap/v1/quote');
          assert.equal(url.searchParams.get('slippageBps'),'5000');
          assert.equal(url.searchParams.get('outputMint'),app.USDC);
          assert.equal(url.searchParams.size,4);
          const token=input.tokens.find(t=>t.mint===url.searchParams.get('inputMint'));
          assert.ok([1000,10000].some(size=>app.amountRaw(size,100,token.share_multiplier,token.decimals)===url.searchParams.get('amount')));
          assert.equal(call.opts.credentials,'omit'); assert.equal(call.opts.referrerPolicy,'no-referrer');
        }
        assert.equal(b.elements['live-meta'].textContent,'Now · perp index $100.00 · 2 venues · ok · index 5 min old · 12:15:00 UTC');
        for(const row of b.rows) for(const cell of row.children.slice(1)) {
          assert.equal(cell.textContent,'+0.50%'); assert.equal(cell.className,'');
        }
        assert.equal(b.snapshot.textContent,'Last-run numbers');
        ''')

    def test_refresh_cooldown_and_cached_label(self):
        self.node('''
        const b=await createBrowser({reference:{stale:true}}), button=b.elements['live-refresh'];
        assert.match(b.elements['live-meta'].textContent,/UTC · cached$/);
        assert.equal(button.disabled,true); assert.equal(b.timers[0].delay,60000);
        const count=b.calls.length; await button.click(); assert.equal(b.calls.length,count);
        b.timers[0].fn(); assert.equal(button.disabled,false);
        await button.click(); assert.equal(b.calls.length,count*2);
        assert.equal(button.disabled,true); assert.equal(b.timers.length,2);
        b.timers[1].fn(); assert.equal(button.disabled,false);
        ''')

    def test_route_errors_network_bad_json_and_file_leave_snapshot_unchanged(self):
        self.node('''
        for(const status of [400,429,502,503]) {
          const b=await createBrowser({routeStatus:status});
          assert.equal(b.block.hidden,true); assert.equal(b.calls.length,1);
          assert.equal(b.elements['live-meta'].textContent,'');
          assert.equal(b.snapshot.textContent,'Last-run numbers');
          for(const row of b.rows) for(const cell of row.children.slice(1)) assert.equal(cell.textContent,'—');
        }
        for(const fetcher of [async()=>{throw Error('offline');},
          async()=>({status:200,json:async()=>{throw Error('bad json');}})]) {
          const b=await createBrowser({fetch:fetcher}); assert.equal(b.block.hidden,true);
          assert.equal(b.calls.length,1); assert.equal(b.snapshot.textContent,'Last-run numbers');
        }
        for(const protocol of ['file:','ftp:']) {
          const b=await createBrowser({protocol}); assert.equal(b.block.hidden,true); assert.equal(b.calls.length,0);
          assert.equal(b.elements['live-refresh'].handlers.click,undefined);
        }
        ''')

    def test_jupiter_network_or_server_failure_keeps_block_hidden(self):
        self.node('''
        for(const quote of [async()=>{throw Error('offline');},async()=>({status:503,json:async()=>({error:'unavailable'})})]) {
          const b=await createBrowser({quote}); assert.equal(b.block.hidden,true);
          assert.equal(b.elements['live-meta'].textContent,''); assert.equal(b.snapshot.textContent,'Last-run numbers');
          for(const row of b.rows) for(const cell of row.children.slice(1)) assert.equal(cell.textContent,'—');
        }
        ''')

    def test_failed_refresh_hides_now_and_preserves_static_numbers(self):
        self.node('''
        const b=await createBrowser(); assert.equal(b.block.hidden,false);
        b.timers[0].fn(); b.block.setAttribute('data-rwa','unknown');
        await b.elements['live-refresh'].click(); assert.equal(b.block.hidden,true);
        assert.equal(b.snapshot.textContent,'Last-run numbers');
        ''')

    def test_http_protocol_and_empty_scope(self):
        self.node('''
        const b=await createBrowser({protocol:'http:'}); assert.equal(b.block.hidden,false);
        const empty=await createBrowser({tokens:[]}); assert.equal(empty.calls.length,0); assert.equal(empty.block.hidden,true);
        ''')

    def test_unavailable_reference_or_mismatched_quote_keeps_block_hidden(self):
        self.node('''
        for(const reference of [{price:null},{price:0},{age_minutes:null},{index_time:null}]) {
          const b=await createBrowser({reference}); assert.equal(b.block.hidden,true); assert.equal(b.calls.length,1);
        }
        const b=await createBrowser({quote:async()=>({status:200,json:async()=>({inputMint:'wrong',outputMint:app.USDC,
          inAmount:'500',outAmount:'999000000',swapMode:'ExactIn',slippageBps:5000})})});
        assert.equal(b.block.hidden,true);
        ''')
