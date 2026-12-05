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
  function view(asset, side, size) {
    const rows=asset.tokens.map(t=>({token:t,...quote(t,side,size)})).sort((a,b)=>(a.cost===null)-(b.cost===null)||(a.cost??0)-(b.cost??0)||a.token.symbol.localeCompare(b.token.symbol));
    const first=rows[0], t=first.token, [gap,last]=t.gaps[side];
    let market='Market '+t.state;
    if (known(gap) && (t.state==='closed' || Math.abs(gap)>.01+1e-12)) market+=' · '+t.asset+' '+(last?'last trade':'token')+' '+(gap>=0?'+':'')+percent(gap)+' vs the onchain oracle';
    else if (t.state==='closed' && !known(gap)) market+=t.stale?' · onchain oracle stale':' · no onchain oracle for this stock';
    return {rows,primary:known(first.cost)?percent(first.cost):first.label,winner:'· '+t.symbol+' · '+t.issuer,
      problem:first.label==='no route'||known(first.cost)&&first.cost>.01+1e-12,label:first.label,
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
      el('winner').textContent=v.winner; el('quote-label').textContent=v.label==='between quoted sizes'?v.label:'';
      el('market').textContent=v.market;el('market').className=v.marketProblem?'bad':'';
      el('rows').replaceChildren();
      for(const row of v.rows) {
        const t=row.token,[gap,last]=t.gaps[side],r=doc.createElement('div');r.className='decision-row';
        r.append(node(t.symbol+' · '+t.issuer),node(known(row.cost)?percent(row.cost):row.label,row.label==='no route'||known(row.cost)&&row.cost>.01+1e-12),
          node(money(known(row.cost)?row.cost*size:null)+' lost'),node('Sale within 1% '+t.capacity),node(t.controls),node(t.multiplier),
          node((known(gap)?(gap>=0?'+':'')+percent(gap):'—')+' vs oracle'+(last&&known(gap)?' · last trade':''),known(gap)&&Math.abs(gap)>.01+1e-12));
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
