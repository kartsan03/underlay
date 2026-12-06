/* Derived ladder values only. No requests, wallet or storage. */
(() => {
  'use strict';
  const known = x => typeof x === 'number' && Number.isFinite(x);
  const percent = x => known(x) ? (x * 100).toFixed(2) + '%' : '—';
  const money = x => known(x) ? '$' + x.toLocaleString('en-US', {maximumFractionDigits: Math.abs(x) < 1000 ? 2 : 0, minimumFractionDigits: Math.abs(x) < 1000 ? 2 : 0}) : '—';
  function quote(token, side, size) {
    const rows = token.ladder.filter(q => q.side === side && q.size_usd > 0).sort((a,b) => a.size_usd - b.size_usd);
    if (!known(size) || size < 1000 || !rows.length || size > rows.at(-1).size_usd) return {cost:null,label:'not quoted'};
    const exact = rows.find(q => q.size_usd === size);
    if (exact) return {cost:exact.cost_pct,label:known(exact.cost_pct) ? '' : 'no route'};
    for (let i=1;i<rows.length;i++) {
      const a=rows[i-1], b=rows[i];
      if (a.size_usd < size && size < b.size_usd) {
        if (!known(a.cost_pct) || !known(b.cost_pct)) return {cost:null,label:'no route'};
        return {cost:a.cost_pct+(b.cost_pct-a.cost_pct)*(size-a.size_usd)/(b.size_usd-a.size_usd),label:'between quoted sizes'};
      }
    }
    return {cost:null,label:'not quoted'};
  }
  const hhmm = iso => typeof iso === 'string' && iso.length >= 16 ? iso.slice(11,16)+' UTC' : '—';
  const direction = (gap, against) => !known(gap) ? '—' : gap === 0 ? 'equal to '+against : percent(Math.abs(gap))+(gap>0?' above ':' below ')+against;
  function quoteLabel(token, side, size, q) {
    const what = side.charAt(0).toUpperCase()+side.slice(1)+' $'+size.toLocaleString('en-US',{maximumFractionDigits:0})+': cost vs the perp index';
    if (q.label === 'between quoted sizes') return what+' · estimate between quoted sizes, not a quote';
    const rung = token.ladder.find(r => r.side === side && r.size_usd === size && !r.refine);
    return what+' · quoted '+hhmm(rung && rung.at)+' · index '+hhmm(token.index_time);
  }
  function view(asset, side, size) {
    const rows=asset.tokens.map(t=>({token:t,...quote(t,side,size)})).sort((a,b)=>(a.cost===null)-(b.cost===null)||(a.cost??0)-(b.cost??0)||a.token.symbol.localeCompare(b.token.symbol));
    const first=rows[0], t=first.token, [gap,last]=t.gaps[side];
    let market='Market '+t.state;
    if (known(gap) && (t.state==='closed' || Math.abs(gap)>.01+1e-12)) market+=' · '+t.asset+' '+(last?'last trade':'token')+' '+direction(gap,t.oracle_name)+(t.state==='closed'&&t.oracle==='Kamino'?' (held at the last close)':'');
    else if (t.state==='closed' && !known(gap)) market+=t.stale?' · onchain price over 26 h old':' · no onchain stock price for this asset';
    return {rows,primary:known(first.cost)?percent(first.cost):first.label,winner:'· '+t.symbol+' · '+t.issuer,
      problem:first.label==='no route'||known(first.cost)&&first.cost>.01+1e-12,label:quoteLabel(t,side,size,first),
      market,marketProblem:known(gap)&&Math.abs(gap)>.01+1e-12};
  }
  function mount(doc, data) {
    let asset=data.assets.find(a=>a.id===data.default),side='sell',size=10000;
    if (!asset) return;
    const el=id=>doc.getElementById('decision-'+id);
    const node=(text,bad=false)=>{const span=doc.createElement('span');span.textContent=text;span.className=bad?'bad':'';return span;};
    function draw() {
      const v=view(asset,side,size);
      el('primary').textContent=v.primary; el('primary').className='primary'+(v.problem?' bad':'');
      el('winner').textContent=v.winner; el('quote-label').textContent=v.label;
      el('market').textContent=v.market;el('market').className=v.marketProblem?'bad':'';
      el('rows').replaceChildren();
      for(const row of v.rows) {
        const t=row.token,[gap,last]=t.gaps[side],r=doc.createElement('div');r.className='decision-row';
        r.append(node(t.symbol+' · '+t.issuer),node(known(row.cost)?percent(row.cost)+(row.label==='between quoted sizes'?' estimate':''):row.label,row.label==='no route'||known(row.cost)&&row.cost>.01+1e-12),
          node(money(known(row.cost)?row.cost*size:null)+' lost'),node('Sale within 1% '+t.capacity),node(t.controls),node(t.multiplier),
          node(direction(gap,t.oracle)+(last&&known(gap)?' · last trade':''),known(gap)&&Math.abs(gap)>.01+1e-12));
        el('rows').append(r);
      }
      for(const button of doc.querySelectorAll('[data-side]')) button.setAttribute('aria-pressed',String(button.getAttribute('data-side')===side));
      for(const button of doc.querySelectorAll('[data-size]')) button.setAttribute('aria-pressed',String(Number(button.getAttribute('data-size'))===size));
    }
    el('asset').addEventListener('input',()=>{
      const query=el('asset').value.trim().toLowerCase();
      const exact=data.assets.find(a=>a.id.toLowerCase()===query||a.name.toLowerCase()===query);
      const matches=data.assets.filter(a=>(a.name+' '+a.id).toLowerCase().includes(query));
      const next=exact||(query&&matches.length===1?matches[0]:null);
      if(next){asset=next;draw();}
    });
    for(const button of doc.querySelectorAll('[data-side]')) button.addEventListener('click',()=>{side=button.getAttribute('data-side');draw();});
    for(const button of doc.querySelectorAll('[data-size]')) button.addEventListener('click',()=>{size=Number(button.getAttribute('data-size'));el('size').value='';draw();});
    el('size').addEventListener('input',()=>{size=Number(el('size').value);draw();});
    draw();
  }
  if(typeof module!=='undefined') module.exports={quote,view,mount};
  if(typeof document!=='undefined') {const data=document.getElementById('decision-data');if(data)mount(document,JSON.parse(data.textContent));}
})();
