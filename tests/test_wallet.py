"""Run the actual rendered inline JS in Node, with no npm or network."""
import json
from pathlib import Path
import re
import subprocess

from rwadesk.model import build
from rwadesk.render import index_page
from tests.support import OfflineTest


class WalletTests(OfflineTest):
    def node(self, assertions):
        html = index_page(build(self.snapshot, self.universe))
        script = re.search(r'<script id="wallet-script">(.*?)</script>', html, re.S)
        data = re.search(r'<script type="application/json" id="tokens-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(script, 'Missing wallet implementation')
        self.assertIsNotNone(data, 'Missing derived token data')
        payload = {'script': script[1], 'tokens': json.loads(data[1]), 'assertions': assertions}
        result = subprocess.run(['node', str(Path(__file__).with_name('wallet_harness.js'))],
                                input=json.dumps(payload), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_holdings_sum_ui_amount_without_second_multiplier_and_frozen(self):
        self.node("""
        const parsed = app.parseHoldings({amount:'999999999',tokens:{
          MintA:[{amount:'250',uiAmount:5,isFrozen:false},{amount:'125',uiAmount:2.5,isFrozen:true}],
          MintB:[{amount:'2000',uiAmount:20}],Other:[{uiAmount:1},{uiAmount:2}],Empty:[{uiAmount:0}],
          MintLow:[{uiAmount:null,uiAmountString:'0.25'}]}}, input.tokens);
        assert.equal(parsed.rows.length,3); assert.equal(parsed.other,1);
        assert.equal(parsed.rows[0].token.mint,'MintB'); assert.equal(parsed.rows[0].value,2000);
        const a = parsed.rows.find(row=>row.token.mint==='MintA');
        assert.equal(a.shares,7.5); assert.equal(a.value,750); assert.equal(a.frozen,true);
        assert.equal(parsed.rows[2].shares,.25);
        """)

    def test_nontradeable_holding_identity_no_exit_unknown_controls_and_no_swap(self):
        self.snapshot['tokens']['MintLow']['total_reserve_in_usd'] = 4999
        self.node("""
        const token=input.tokens.find(t=>t.mint==='MintLow');
        assert.equal(token.tradeable,false); assert.equal(token.controls,undefined);
        const b=createBrowser({holdings:{tokens:{MintLow:[{uiAmount:2,isFrozen:true}]}}});
        b.elements['holdings-address'].value=address; await b.elements['holdings-lookup'].click();
        const row=b.elements['holdings-body'].children[0];
        assert.match(row.children[0].textContent,/ACML/); assert.match(row.children[0].textContent,/Frozen/);
        assert.equal(row.children[1].textContent,'2'); assert.equal(row.children[2].textContent,'—');
        assert.equal(row.children[4].textContent,'No DEX exit at size (reserve under $5k): exit through the issuer');
        assert.equal(row.children[6].textContent,'unknown'); assert.equal(row.children[8].children.length,0);
        assert.equal(b.elements['holdings-other'].textContent,'0 other tokens not covered');
        assert.equal(b.calls.length,1);
        """)

    def test_nearest_rung_including_failed_route_and_tie(self):
        self.node("""
        const ladder=[{side:'buy',size_usd:500,cost_pct:.5},{side:'sell',size_usd:1000,cost_pct:.01},
          {side:'sell',size_usd:10000,cost_pct:.03},{side:'sell',size_usd:50000,cost_pct:null,status:'no route'}];
        assert.equal(app.nearestRung(ladder,8000).cost_pct,.03);
        assert.equal(app.nearestRung(ladder,5500).size_usd,1000);
        assert.equal(app.nearestRung(ladder,45000).status,'no route');
        assert.equal(app.nearestRung([],10),null); assert.equal(app.nearestRung(ladder,null),null);
        """)

    def test_address_validation_before_holdings_request(self):
        self.node("""
        let calls=0; const fetcher=async()=>{calls++; throw Error('should not fetch');};
        for(const value of ['', '2'.repeat(31),'2'.repeat(45),'0'.repeat(32),'O'.repeat(32),'I'.repeat(32),'l'.repeat(32),'<script>']) {
          assert.equal(app.validAddress(value),false);
          await assert.rejects(app.lookup(value,input.tokens,fetcher),/valid Solana address/);
        }
        for(const value of ['1'.repeat(32),address,'z'.repeat(44)]) assert.equal(app.validAddress(value),true);
        assert.equal(calls,0);
        """)

    def test_wallet_standard_discovery_both_directions_and_unregister(self):
        self.node("""
        const first=fakeWallet('Phantom'), second=fakeWallet('Backpack'), win=eventWindow([first]);
        let changes=0; const wallets=app.discoverWallets(win,()=>changes++);
        assert.equal(wallets[0],first); assert.equal(first.connects,0);
        assert.equal(win.events[0].type,'wallet-standard:app-ready');
        let remove;
        win.dispatchEvent({type:'wallet-standard:register-wallet',detail:api=>{remove=api.register(second,first);}});
        assert.equal(wallets.length,2); assert.equal(wallets[1].name,'Backpack');
        assert.equal((await second.features['standard:connect'].connect()).accounts[0].address,address);
        remove(); assert.equal(wallets.length,1); assert.ok(changes>=3);
        const wrong={...fakeWallet(),chains:['solana:devnet']};
        win.dispatchEvent({type:'wallet-standard:register-wallet',detail:api=>api.register(wrong)});
        assert.equal(wallets.length,1);
        """)

    def test_raw_amount_multiplier_floor_and_large_integer_precision(self):
        self.node("""
        assert.equal(app.rawAmount('0.5',2,8),'25000000');
        assert.equal(app.rawAmount('0.5',2.01169,8),'24854724');
        assert.equal(app.rawAmount('0.29',1,2),'29');
        assert.equal(app.rawAmount('0.299',1,2),'29');
        assert.equal(app.rawAmount('9007199254740993',1,8),'900719925474099300000000');
        assert.equal(app.rawAmount('1e-8',1,8),'1');
        assert.throws(()=>app.rawAmount('0',2,8)); assert.throws(()=>app.rawAmount('1',0,8));
        """)

    def test_quote_swap_sign_exact_payload_bytes_and_signature(self):
        self.node("""
        const w=fakeWallet(), token=input.tokens.find(t=>t.mint==='MintA');
        const calls=[];
        const quote={inputMint:token.mint,outputMint:app.USDC.mint,inAmount:'25',outAmount:'49500000',
          swapMode:'ExactIn',slippageBps:50,priceImpactPct:'0.003',routePlan:[{swapInfo:{label:'Whirlpool'}},{swapInfo:{label:'Raydium CLMM'}}]};
        const fetcher=async(url,opts)=>{calls.push({url,opts}); return {status:200,json:async()=>
          url.includes('/quote?')?quote:{swapTransaction:'AAEC/f7/',simulationError:null,lastValidBlockHeight:123}};};
        const p=await app.preview({input:token,output:app.USDC,shares:'.5',maxShares:2,owner:address},fetcher,()=>1000);
        assert.equal(calls.length,1); assert.equal(w.signed.length,0);
        const params=new URL(calls[0].url).searchParams;
        assert.equal(params.get('slippageBps'),'50'); assert.equal(params.get('amount'),'25');
        assert.equal(calls[0].opts.credentials,'omit'); assert.equal(calls[0].opts.referrerPolicy,'no-referrer');
        const view=app.quoteView(p); assert.equal(view.sent,.5); assert.equal(view.received,49.5);
        assert.ok(Math.abs(view.cost-.01)<1e-12); assert.equal(view.route,'Whirlpool + Raydium CLMM');
        const sig=await app.signSwap(p,{wallet:w,account:w.accounts[0],solBalance:.1,balances:new Map([[token.mint,2]])},fetcher,()=>2000);
        assert.equal(calls[1].opts.method,'POST'); assert.equal(calls[1].url,'https://lite-api.jup.ag/swap/v1/swap');
        assert.equal(calls[1].opts.headers['Content-Type'],'application/json');
        assert.deepEqual(JSON.parse(calls[1].opts.body),{quoteResponse:quote,userPublicKey:address,dynamicComputeUnitLimit:true,prioritizationFeeLamports:'auto'});
        assert.equal(w.signed.length,1); assert.equal(w.signed[0].chain,CHAIN); assert.equal(w.signed[0].account,w.accounts[0]);
        assert.deepEqual(Array.from(w.signed[0].transaction),[0,1,2,253,254,255]);
        assert.equal(sig,'1GMkH3brNXiNNs1tiFZHu4yZSRrzJwxi5wB9bHFtMinfCXNnR1adh8Vo8NTheK4evneedH4qmvjeqcBBNAefgS');
        await assert.rejects(app.signSwap(p,{wallet:w,account:w.accounts[0],solBalance:.1,balances:new Map([[token.mint,2]])},fetcher,()=>2000),/Preview/);
        """)

    def test_signing_refuses_stale_quote_simulation_error_and_overholding(self):
        self.node("""
        const w=fakeWallet(), token=input.tokens[0], session={wallet:w,account:w.accounts[0],solBalance:.1,balances:new Map([[token.mint,1]])};
        let calls=0;
        const fetcher=async()=>{calls++;return {status:200,json:async()=>({swapTransaction:'AAEC',simulationError:{code:'frozen'}})};};
        const p={request:{input:token,output:app.USDC,shares:.5,maxShares:1,owner:address},createdAt:1000};
        await assert.rejects(app.signSwap(p,session,fetcher,()=>31000),/stale/); assert.equal(calls,0);
        p.createdAt=2000; await assert.rejects(app.signSwap(p,session,fetcher,()=>1000),/stale/); assert.equal(calls,0);
        p.createdAt=1000; await assert.rejects(app.signSwap(p,session,fetcher,()=>2000),/Simulation error/);
        assert.equal(calls,1); assert.equal(w.signed.length,0);
        p.request.shares=2;
        await assert.rejects(app.preview(p.request,fetcher),/exceeds your holding/);
        await assert.rejects(app.signSwap(p,session,fetcher,()=>2000),/exceeds your holding/);
        assert.equal(calls,1);
        """)

    def test_signing_rechecks_age_after_build_and_wallet_permission(self):
        self.node("""
        const w=fakeWallet(), token=input.tokens[0], session={wallet:w,account:w.accounts[0],solBalance:.1,balances:new Map([[token.mint,1]])};
        const p={request:{input:token,output:app.USDC,shares:.5,maxShares:1,owner:address},createdAt:1000};
        let now=2000;
        const fetcher=async()=>{now=31000;return {status:200,json:async()=>({swapTransaction:'AAEC',simulationError:null})};};
        await assert.rejects(app.signSwap(p,session,fetcher,()=>now),/stale/); assert.equal(w.signed.length,0);
        p.request.owner=null;
        await assert.rejects(app.signSwap(p,session,fetcher,()=>2000),/Connect/);
        p.request.owner=address; w.accounts[0].features=[];
        await assert.rejects(app.signSwap(p,session,fetcher,()=>2000),/Connect/);
        """)

    def test_quote_receive_multiplier_for_buy_and_issuer_swap(self):
        self.node("""
        const token=input.tokens[0], other=input.tokens[1];
        const buy=app.quoteView({request:{input:app.USDC,output:token},quote:{inAmount:'50000000',outAmount:'25',priceImpactPct:'.01'}});
        assert.equal(buy.sent,50); assert.equal(buy.received,.5); assert.equal(buy.cost,0);
        const cross=app.quoteView({request:{input:token,output:other},quote:{inAmount:'25',outAmount:'49'}});
        assert.ok(Math.abs(cross.cost-.02)<1e-12);
        """)

    def test_dom_lookup_idle_empty_invalid_and_http_failure(self):
        self.node("""
        const b=createBrowser(); assert.equal(b.calls.length,0);
        assert.equal(b.elements['wallet-connect'].hidden,false);
        assert.equal(b.elements['your-holdings'].hidden,true);
        await b.elements['wallet-connect'].click();
        assert.equal(b.elements['your-holdings'].hidden,false);
        assert.equal(b.elements['wallet-status'].textContent,'No Solana wallet found in this browser');
        const b2=createBrowser(); assert.equal(b2.elements['your-holdings'].hidden,true);
        b2.elements['holdings-address'].value='invalid'; await b2.elements['holdings-lookup'].click();
        assert.equal(b2.elements['your-holdings'].hidden,false);
        assert.equal(b2.calls.length,0); assert.match(b2.elements['wallet-status'].textContent,/valid Solana/);
        b2.elements['holdings-address'].value=address; await b2.elements['holdings-lookup'].click();
        assert.match(b2.elements['wallet-status'].textContent,/Nothing tokenized/); assert.equal(b2.elements['holdings-other'].textContent,'0 other tokens not covered');
        const broken=createBrowser({status:503}); broken.elements['holdings-address'].value=address;
        await broken.elements['holdings-lookup'].click(); assert.match(broken.elements['wallet-status'].textContent,/HTTP 503/);
        assert.equal(broken.elements['holdings-lookup'].disabled,false);
        """)

    def test_dom_holdings_display_and_looked_up_preview_cannot_sign(self):
        self.node("""
        const b=createBrowser({holdings:{tokens:{MintA:[{uiAmount:2,isFrozen:true}],Other:[{uiAmount:5}]}}});
        b.elements['holdings-address'].value=address; await b.elements['holdings-lookup'].click();
        const row=b.elements['holdings-body'].children[0];
        assert.match(row.textContent,/Frozen/); assert.match(row.textContent,/Selling it now costs/);
        assert.match(row.textContent,/\$1,000 rung/); assert.match(row.textContent,/snapshot 2026-12-03/);
        assert.match(row.textContent,/Issuer B/); assert.match(row.textContent,/freeze/);
        assert.equal(b.elements['holdings-other'].textContent,'1 other tokens not covered');
        await row.children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0], controls=panel.children[0];
        assert.equal(controls.children[0].children[0].value,'0.5');
        assert.equal(controls.children[1].children.length,2); // USDC and cheaper issuer
        await controls.children[2].click(); assert.equal(controls.children[3].hidden,true);
        assert.equal(b.calls.length,2); assert.match(panel.textContent,/You send/); assert.match(panel.textContent,/Whirlpool/);
        assert.match(panel.textContent,/Reference 2026-12-03/); assert.match(panel.textContent,/Quote age 0 s/);
        """)

    def test_dom_wallet_selection_connect_two_click_sign_and_solscan(self):
        self.node("""
        const first=fakeWallet('Phantom'), second=fakeWallet('Solflare');
        const b=createBrowser({wallets:[first,second],holdings:{tokens:{MintA:[{uiAmount:.25}]}}});
        assert.equal(b.elements['wallet-connect'].hidden,false); assert.equal(b.elements['wallet-select'].hidden,false);
        assert.equal(first.connects,0); assert.equal(b.calls.length,0);
        b.elements['wallet-select'].value='1'; await b.elements['wallet-select'].fire('change'); await b.elements['wallet-connect'].click();
        assert.equal(second.connects,1); assert.equal(first.connects,0);
        const row=b.elements['holdings-body'].children[0]; await row.children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0], controls=panel.children[0], amount=controls.children[0].children[0];
        assert.equal(amount.value,'0.25'); assert.equal(amount.max,'0.25'); assert.equal(controls.children[3].hidden,true);
        await controls.children[2].click(); assert.equal(second.signed.length,0); assert.equal(controls.children[3].hidden,false);
        await controls.children[3].click(); assert.equal(second.signed.length,1);
        const link=panel.children[1].children[0]; assert.ok(link.href.startsWith('https://solscan.io/tx/'));
        assert.equal(link.textContent,app.base58(Uint8Array.from({length:64},(_,i)=>i)));
        assert.deepEqual(Array.from(second.signed[0].transaction),[0,1,2,253,254,255]);
        """)

    def test_dom_amount_edit_invalidates_quote_and_wallet_errors_visible(self):
        self.node("""
        const w=fakeWallet(); w.error='User rejected signing';
        const b=createBrowser({wallets:[w],holdings:{tokens:{MintA:[{uiAmount:2}]}}}); await b.elements['wallet-connect'].click();
        await b.elements['holdings-body'].children[0].children[8].children[0].click();
        const panel=b.elements['holdings-body'].children[1].children[0].children[0], controls=panel.children[0], amount=controls.children[0].children[0];
        await controls.children[2].click(); amount.value='0.25'; await amount.fire('input'); assert.equal(controls.children[3].hidden,true);
        await controls.children[2].click(); await controls.children[3].click(); assert.match(panel.textContent,/User rejected signing/);
        await controls.children[2].click(); w.events.change({accounts:[]}); assert.equal(controls.children[3].hidden,true);
        assert.match(b.elements['wallet-status'].textContent,/Wallet changed/);
        """)

    def test_asset_default_buy_sell_preview_and_connected_sell_limit(self):
        self.node("""
        const w=fakeWallet(), b=createBrowser({asset:true,wallets:[w],holdings:{tokens:{MintA:[{uiAmount:.2}],[app.USDC.mint]:[{uiAmount:100}]}}});
        const panel=b.hosts[0].children[0], controls=panel.children[0], amount=controls.children[0].children[0], target=controls.children[1];
        assert.equal(amount.value,'50'); await controls.children[2].click(); assert.equal(controls.children[3].hidden,true);
        assert.match(panel.textContent,/USDC/); target.value='1'; await target.fire('change'); assert.equal(amount.value,'0.5');
        await b.elements['wallet-connect'].click(); assert.equal(amount.value,'0.2'); assert.equal(amount.max,'0.2');
        amount.value='0.3'; await amount.fire('input'); const before=b.calls.length; await controls.children[2].click();
        assert.equal(b.calls.length,before); assert.match(panel.textContent,/exceeds your holding/);
        """)

    def test_base58_known_signature_and_leading_zeroes(self):
        self.node("""
        assert.equal(app.base58(new Uint8Array(64)),'1'.repeat(64));
        assert.equal(app.base58(Uint8Array.from({length:64},(_,i)=>i)),
          '1GMkH3brNXiNNs1tiFZHu4yZSRrzJwxi5wB9bHFtMinfCXNnR1adh8Vo8NTheK4evneedH4qmvjeqcBBNAefgS');
        """)

    def test_dom_cost_cap_failed_routes_and_noncomparable_holdings(self):
        self.node("""
        const token=input.tokens[0]; token.ladder=[{side:'sell',size_usd:1000,cost_pct:290.79,status:'ok'}];
        const b=createBrowser({holdings:{tokens:{MintA:[{uiAmount:10}]}}});
        b.elements['holdings-address'].value=address; await b.elements['holdings-lookup'].click();
        assert.match(b.elements['holdings-body'].textContent,/over \+100%/);
        token.ladder[0]={side:'sell',size_usd:1000,cost_pct:null,status:'no route at this size'};
        const noRoute=createBrowser({holdings:{tokens:{MintA:[{uiAmount:10}]}}});
        noRoute.elements['holdings-address'].value=address; await noRoute.elements['holdings-lookup'].click();
        assert.match(noRoute.elements['holdings-body'].textContent,/No route at nearest size/);
        assert.equal(noRoute.elements['holdings-body'].children[0].children[4].className,'bad');
        token.comparable=false; token.ladder[0].status='not comparable';
        const mismatch=createBrowser({holdings:{tokens:{MintA:[{uiAmount:10}]}}});
        mismatch.elements['holdings-address'].value=address; await mismatch.elements['holdings-lookup'].click();
        assert.match(mismatch.elements['holdings-body'].textContent,/Sell cost not comparable/);
        assert.equal(mismatch.elements['holdings-body'].children[0].children[8].children.length,0);
        """)

    def test_quote_rejects_mismatched_response_and_large_overholding(self):
        self.node("""
        const token=input.tokens[0], req={input:token,output:app.USDC,shares:'9007199254740993',maxShares:'9007199254740992'};
        const fetcher=async()=>{throw Error('must refuse before fetch');};
        await assert.rejects(app.preview(req,fetcher),/exceeds your holding/);
        req.shares='.5'; req.maxShares=1;
        const reply={inputMint:token.mint,outputMint:app.USDC.mint,inAmount:'25',outAmount:'49500000',slippageBps:100,swapMode:'ExactIn'};
        const quote=async()=>({status:200,json:async()=>reply});
        await assert.rejects(app.preview(req,quote),/No matching/);
        reply.slippageBps=50; reply.outputMint='Unexpected';
        await assert.rejects(app.preview(req,quote),/No matching/);
        """)

    def test_dom_simulation_and_stale_errors_hide_sign_until_refresh(self):
        self.node("""
        for (const stale of [false,true]) {
          let now=1000; class Clock extends Date {static now(){return now;}}
          const w=fakeWallet(), b=createBrowser({Date:Clock,wallets:[w],simulationError:stale?null:{code:'frozen'},holdings:{tokens:{MintA:[{uiAmount:2}]}}});
          await b.elements['wallet-connect'].click(); await b.elements['holdings-body'].children[0].children[8].children[0].click();
          const panel=b.elements['holdings-body'].children[1].children[0].children[0], controls=panel.children[0];
          await controls.children[2].click();
          assert.equal(controls.children[3].hidden,!stale);
          if(stale) now=31000;
          b.win.timers[0](); assert.match(panel.textContent,stale?/Quote age 30 s/:/Simulation error/);
          assert.equal(controls.children[3].disabled,true);
          await controls.children[3].click(); assert.equal(w.signed.length,0);
          assert.match(panel.textContent,stale?/Quote is stale; refresh Preview/:/Simulation error/);
          assert.equal(b.calls.length,3);
        }
        """)

    def test_wallet_change_during_holdings_fetch_cannot_enable_signing(self):
        self.node("""
        let release, started;
        const pending=new Promise(resolve=>{release=resolve;}), fetching=new Promise(resolve=>{started=resolve;});
        const w=fakeWallet(), b=createBrowser({wallets:[w],fetch:async()=>{started(); return pending;}});
        const connecting=b.elements['wallet-connect'].click(); await fetching;
        w.events.change({accounts:[]}); release({status:200,json:async()=>({tokens:{MintA:[{uiAmount:2}]}})});
        await connecting; assert.equal(b.elements['holdings-body'].children.length,0);
        assert.match(b.elements['wallet-status'].textContent,/Wallet changed/); assert.equal(w.signed.length,0);
        """)

    def test_buy_input_respects_connected_usdc_balance(self):
        self.node("""
        const w=fakeWallet(), b=createBrowser({asset:true,wallets:[w],holdings:{tokens:{[app.USDC.mint]:[{uiAmount:5}]}}});
        await b.elements['wallet-connect'].click();
        const controls=b.hosts[0].children[0].children[0], amount=controls.children[0].children[0];
        assert.equal(amount.value,'5'); assert.equal(amount.max,'5');
        amount.value='6'; await amount.fire('input'); await controls.children[2].click();
        assert.equal(b.calls.length,1); assert.equal(w.signed.length,0);
        assert.match(b.hosts[0].textContent,/exceeds your holding/);
        """)
