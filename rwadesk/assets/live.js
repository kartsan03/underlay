/* Live reference from this site; sell quotes go directly to Jupiter. */
(() => {
  'use strict';
  const QUOTE = 'https://lite-api.jup.ag/swap/v1/quote';
  const USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
  const positive = value => Number.isFinite(Number(value)) && Number(value) > 0;
  const noRoute = text => ({text: 'no route', title: text ?
    (typeof text === 'string' ? text : JSON.stringify(text)) : 'No route at this size', problem: true});

  function amountRaw(size, reference, multiplier, decimals) {
    if (![size, reference, multiplier].every(positive) || !Number.isInteger(decimals) || decimals < 0 || decimals > 30)
      throw Error('Units unavailable');
    const shares = size / reference;
    return BigInt(Math.max(1, Math.floor(shares / multiplier * 10 ** decimals))).toString();
  }

  function quoteCost(quote, token, reference) {
    const shares = Number(quote.inAmount) / 10 ** token.decimals * token.share_multiplier;
    return 1 - (Number(quote.outAmount) / 1e6) / (shares * reference);
  }

  function costView(cost) {
    return {text: Math.abs(cost) > 1 ? (cost > 0 ? 'over +100%' : 'over −100%') :
      (cost >= 0 ? '+' : '') + (cost * 100).toFixed(2) + '%', title: '', problem: cost > .01 + 1e-12};
  }

  async function sell(token, size, reference, fetcher) {
    const amount = amountRaw(size, reference, token.share_multiplier, token.decimals);
    const params = new URLSearchParams({inputMint: token.mint, outputMint: USDC, amount, slippageBps: '5000'});
    const response = await fetcher(QUOTE + '?' + params, {credentials: 'omit', referrerPolicy: 'no-referrer',
      signal: AbortSignal.timeout(20000)});
    const quote = await response.json();
    if (response.status === 400) return noRoute(quote.error || quote.message);
    if (response.status !== 200) throw Error('Quote unavailable');
    if (quote.error || !positive(quote.inAmount) || !positive(quote.outAmount))
      return noRoute(quote.error || quote.message);
    if (quote.inputMint !== token.mint || quote.outputMint !== USDC || quote.inAmount !== amount ||
        quote.swapMode !== 'ExactIn' || quote.slippageBps !== 5000) throw Error('Quote mismatch');
    return costView(quoteCost(quote, token, reference));
  }

  function metaLine(data) {
    const price = Number(data.price).toLocaleString('en-US', {
      style: 'currency', currency: 'USD', maximumFractionDigits: data.price < 1000 ? 2 : 0});
    const time = new Date(data.index_time).toISOString().slice(11, 19);
    return 'Now · perp index ' + price + ' · ' + data.venue_count + ' venues · ' + data.quality +
      ' · index ' + Math.round(data.age_minutes) + ' min old · ' + time + ' UTC' + (data.stale ? ' · cached' : '');
  }

  function mount(doc, win, fetcher) {
    const block = doc.getElementById('live-now');
    if (!block || !['http:', 'https:'].includes(win.location.protocol)) return;
    const rows = [...block.querySelectorAll('[data-mint]')];
    if (!rows.length) return;
    const button = doc.getElementById('live-refresh'), meta = doc.getElementById('live-meta');
    let busy = false, cooling = false;
    async function refresh() {
      if (busy || cooling) return;
      busy = cooling = button.disabled = true;
      win.setTimeout(() => { cooling = false; button.disabled = busy; }, 60000);
      try {
        const response = await fetcher(block.getAttribute('data-prefix') + 'api/live?rwa=' +
          encodeURIComponent(block.getAttribute('data-rwa')), {signal: AbortSignal.timeout(10000)});
        if (response.status !== 200) throw Error('Reference unavailable');
        const data = await response.json();
        if (data.rwa_id !== block.getAttribute('data-rwa') || !positive(data.price) ||
            !Number.isFinite(data.age_minutes) || !data.index_time) throw Error('Reference unavailable');
        const line = metaLine(data);
        const results = await Promise.all(rows.map(async row => {
          const token = {mint: row.getAttribute('data-mint'), decimals: Number(row.getAttribute('data-decimals')),
            share_multiplier: Number(row.getAttribute('data-share-multiplier'))};
          return Promise.all([...row.querySelectorAll('[data-size]')].map(async cell =>
            [cell, await sell(token, Number(cell.getAttribute('data-size')), data.price, fetcher)]));
        }));
        for (const [cell, view] of results.flat()) {
          cell.textContent = view.text;
          cell.className = view.problem ? 'bad' : '';
          cell.title = view.title;
        }
        meta.textContent = line;
        block.hidden = false;
      } catch (_) {
        block.hidden = true;
      } finally {
        busy = false;
        button.disabled = cooling;
      }
    }
    button.addEventListener('click', refresh);
    return refresh();
  }

  if (typeof module !== 'undefined') module.exports = {amountRaw, quoteCost, costView, sell, metaLine, mount, USDC};
  if (typeof document !== 'undefined') mount(document, window, fetch);
})();
