/* Browser-only Jupiter + Wallet Standard. No RPC, keys, storage or dependencies. */
(() => {
  'use strict';
  const API = 'https://lite-api.jup.ag';
  const CHAIN = 'solana:mainnet';
  const FEE_RESERVE_SOL = 0.01;
  const SIGN = 'solana:signAndSendTransaction';
  const USDC = {mint: 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',
    symbol: 'USDC', decimals: 6, share_multiplier: 1, reference_price: 1};
  const validAddress = value => /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(value);
  const finite = value => value !== null && value !== undefined && Number.isFinite(Number(value));
  const positive = value => finite(value) && Number(value) > 0;
  const fmt = value => finite(value) ? Number(value).toLocaleString('en-US', {maximumSignificantDigits: 6}) : '—';
  const dollars = value => finite(value) ? '$' + fmt(value) : '—';
  const symbol = token => String(token.symbol ?? '—').toUpperCase();
  const errorText = error => error?.message || String(error);
  const percent = value => !finite(value) ? '—' : Math.abs(value) > 1 ?
    (value > 0 ? 'over +100%' : 'over −100%') : (value >= 0 ? '+' : '−') + (Math.abs(value) * 100).toFixed(2) + '%';

  function parseHoldings(data, tokens) {
    const known = new Map(tokens.map(token => [token.mint, token]));
    const rows = [], balances = new Map();
    let other = 0;
    for (const [mint, accounts] of Object.entries(data.tokens || {})) {
      if (!Array.isArray(accounts)) continue;
      // uiAmount is already multiplied, including Token-2022 scaled amounts.
      const shares = accounts.reduce((sum, account) => {
        const amount = account.uiAmount ?? account.uiAmountString;
        return sum + (positive(amount) ? Number(amount) : 0);
      }, 0);
      if (!shares) continue;
      balances.set(mint, shares);
      const token = known.get(mint);
      if (!token) { other++; continue; }
      rows.push({token, shares, value: positive(token.reference_price) ? shares * token.reference_price : null,
        frozen: accounts.some(account => account.isFrozen === true)});
    }
    rows.sort((a, b) => (b.value || 0) - (a.value || 0));
    const native = data.uiAmount ?? data.uiAmountString;
    const solBalance = finite(native) ? Number(native) : /^\d+$/.test(String(data.amount)) ? Number(data.amount) / 1e9 : null;
    return {rows, other, balances, solBalance};
  }

  function nearestRung(ladder, value) {
    if (!finite(value)) return null;
    return (ladder || []).filter(rung => rung.side === 'sell' && positive(rung.size_usd))
      .sort((a, b) => Math.abs(a.size_usd - value) - Math.abs(b.size_usd - value) || a.size_usd - b.size_usd)[0] || null;
  }

  // Decimal ratios keep flooring exact even beyond Number.MAX_SAFE_INTEGER.
  function ratio(value) {
    const match = /^(\d+)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(String(value).replace(/^\./, '0.'));
    if (!match || Math.abs(Number(match[3] || 0)) > 100) throw Error('Enter a positive amount');
    const scale = (match[2] || '').length - Number(match[3] || 0);
    return [BigInt(match[1] + (match[2] || '')) * 10n ** BigInt(Math.max(0, -scale)),
      10n ** BigInt(Math.max(0, scale))];
  }

  function rawAmount(shares, multiplier, decimals) {
    if (!positive(shares) || !positive(multiplier) || !Number.isInteger(decimals) || decimals < 0 || decimals > 30)
      throw Error('Amount or share conversion unavailable');
    const [s, sd] = ratio(shares), [m, md] = ratio(multiplier);
    return (s * md * 10n ** BigInt(decimals) / (sd * m)).toString();
  }

  function checkAmount(request, maximum = request.maxShares) {
    if (!positive(request.shares)) throw Error('Enter a positive amount');
    if (maximum !== undefined && maximum !== null) {
      if (!finite(maximum) || Number(maximum) < 0) throw Error('Holding unavailable');
      const [amount, scale] = ratio(request.shares), [limit, limitScale] = ratio(maximum);
      if (amount * limitScale > limit * scale) throw Error('Amount exceeds your holding');
    }
    const raw = rawAmount(request.shares, request.input.share_multiplier, request.input.decimals);
    if (raw === '0') throw Error('Amount is below one raw unit');
    return raw;
  }

  async function jsonRequest(path, options = {}, fetcher = fetch) {
    const response = await fetcher(API + path, {credentials: 'omit', referrerPolicy: 'no-referrer',
      signal: AbortSignal.timeout(20000), ...options});
    let data;
    try { data = await response.json(); } catch (_) { data = {}; }
    if (response.status < 200 || response.status >= 300)
      throw Error('Jupiter HTTP ' + response.status + ': ' + (data.error || data.message || 'Request failed'));
    return data;
  }

  async function lookup(address, tokens, fetcher = fetch) {
    if (!validAddress(address)) throw Error('Enter a valid Solana address (32–44 base58 characters)');
    return parseHoldings(await jsonRequest('/ultra/v1/holdings/' + address, {}, fetcher), tokens);
  }

  async function preview(request, fetcher = fetch, now = Date.now) {
    const amountRaw = checkAmount(request), createdAt = now();
    const params = new URLSearchParams({inputMint: request.input.mint, outputMint: request.output.mint,
      amount: amountRaw, slippageBps: '50'});
    const quote = await jsonRequest('/swap/v1/quote?' + params, {}, fetcher);
    if (quote.inputMint !== request.input.mint || quote.outputMint !== request.output.mint ||
        quote.inAmount !== amountRaw || !/^\d+$/.test(quote.outAmount) || BigInt(quote.outAmount) <= 0n ||
        quote.slippageBps !== 50 || quote.swapMode !== 'ExactIn') throw Error('No matching exact-input route');
    return {quote, amountRaw, createdAt, request: {...request}};
  }

  function quoteView(result) {
    const {input, output} = result.request, quote = result.quote;
    const sent = Number(quote.inAmount) / 10 ** input.decimals * input.share_multiplier;
    const received = Number(quote.outAmount) / 10 ** output.decimals * output.share_multiplier;
    const inputValue = sent * input.reference_price, outputValue = received * output.reference_price;
    return {sent, received, cost: input.mint === USDC.mint ? inputValue / outputValue - 1 : 1 - outputValue / inputValue,
      impact: finite(quote.priceImpactPct) ? Number(quote.priceImpactPct) : null,
      route: [...new Set((quote.routePlan || []).map(route => route.swapInfo?.label).filter(Boolean))].join(' + ')};
  }

  function base58(bytes) {
    const alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
    let value = 0n, zeros = 0, out = '';
    for (const byte of bytes) value = value * 256n + BigInt(byte);
    for (const byte of bytes) { if (byte !== 0) break; zeros++; }
    while (value > 0n) { out = alphabet[Number(value % 58n)] + out; value /= 58n; }
    return '1'.repeat(zeros) + out;
  }

  function sessionLabel(token) {
    const state = token.session?.state || 'unknown';
    const gap = token.alt_reference?.stale ? null : token.alt_reference?.gap_pct;
    if (state === 'closed') return 'US market closed: reference is a closed-session index (gap to last oracle price ' +
      (finite(gap) ? percent(gap) : 'unavailable') + ')';
    return 'US market ' + state;
  }

  function feeProblem(session) {
    if (!finite(session?.solBalance)) return 'SOL balance unavailable; refresh holdings before signing';
    return Number(session.solBalance) < FEE_RESERVE_SOL ? 'Too little SOL for fees: reserve 0.01 SOL' : '';
  }

  async function prepareSwap(result, owner, fetcher = fetch) {
    const swap = await jsonRequest('/swap/v1/swap', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({quoteResponse: result.quote, userPublicKey: owner,
        dynamicComputeUnitLimit: true, prioritizationFeeLamports: 'auto'})}, fetcher);
    if (swap.simulationError !== null && swap.simulationError !== undefined)
      throw Error('Simulation error: ' + JSON.stringify(swap.simulationError));
    if (typeof swap.swapTransaction !== 'string' || !swap.swapTransaction.length) throw Error('Missing swap transaction');
    result.swap = swap;
    return swap;
  }

  async function signSwap(result, session, fetcher = fetch, now = Date.now) {
    function guard() {
      session.assertCurrent?.();
      if (!session.wallet?.features[SIGN] || !session.account?.chains.includes(CHAIN) ||
          !session.account.features?.includes(SIGN) || result.request.owner !== session.account.address)
        throw Error('Connect this wallet to sign');
      const age = now() - result.createdAt;
      if (age < 0 || age >= 30000) throw Error('Quote is stale; refresh Preview');
      const available = session.balances.get(result.request.input.mint) || 0;
      checkAmount(result.request, available);
      if (result.used) throw Error('Refresh Preview before signing again');
      const fees = feeProblem(session); if (fees) throw Error(fees);
    }
    if (result.signing) throw Error('Signing already in progress');
    guard();
    result.signing = true;
    try {
      const swap = result.swap || await prepareSwap(result, session.account.address, fetcher);
      if (swap.simulationError !== null && swap.simulationError !== undefined)
        throw Error('Simulation error: ' + JSON.stringify(swap.simulationError));
      guard();
      const transaction = Uint8Array.from(atob(swap.swapTransaction), char => char.charCodeAt(0));
      result.used = true;
      const signed = await session.wallet.features[SIGN].signAndSendTransaction({account: session.account,
        transaction, chain: CHAIN});
      if (!(signed?.[0]?.signature instanceof Uint8Array) || signed[0].signature.length !== 64)
        throw Error('Wallet returned an invalid signature');
      return base58(signed[0].signature);
    } finally { result.signing = false; }
  }

  function discoverWallets(win, changed) {
    const wallets = [];
    function register(...candidates) {
      const added = candidates.filter(wallet => wallet.chains?.includes(CHAIN) && wallet.features?.['standard:connect'] &&
        !wallets.includes(wallet));
      wallets.push(...added);
      changed(wallets);
      return () => { for (const wallet of added) { const i = wallets.indexOf(wallet); if (i >= 0) wallets.splice(i, 1); } changed(wallets); };
    }
    win.addEventListener('wallet-standard:register-wallet', event => {
      if (typeof event.detail === 'function') event.detail({register});
    });
    win.dispatchEvent(new CustomEvent('wallet-standard:app-ready', {detail: {register}}));
    return wallets;
  }

  function mount(doc, win, tokens) {
    const byMint = new Map(tokens.map(token => [token.mint, token]));
    const connect = doc.getElementById('wallet-connect'), select = doc.getElementById('wallet-select');
    const status = doc.getElementById('wallet-status'), address = doc.getElementById('holdings-address');
    const tbody = doc.getElementById('holdings-body'), other = doc.getElementById('holdings-other');
    const holdingsSection = doc.getElementById('your-holdings');
    let session = null, version = 0, lookupVersion = 0, unsubscribe;
    const panels = [];
    const node = (tag, text, cls) => { const el = doc.createElement(tag); if (text !== undefined) el.textContent = text;
      if (cls) el.className = cls; return el; };
    function message(el, text, problem = false) { if (!el) return; el.textContent = text; el.className = problem ? 'bad' : ''; }
    function revealHoldings() {
      if (holdingsSection) {
        holdingsSection.hidden = false;
        holdingsSection.scrollIntoView?.({behavior: 'smooth', block: 'start'});
      } else if (status) {
        status.scrollIntoView?.({behavior: 'smooth', block: 'nearest'});
      }
    }
    function reset() { version++; session = null; unsubscribe?.(); unsubscribe = null; panels.forEach(panel => panel.invalidate()); }
    function capacity(cap) {
      if (!cap) return '—';
      if (cap.status === 'under $1k' || cap.status === 'below first rung') return cap.status;
      return finite(cap.largest_sale_within_1pct_usd) ?
        (cap.status === 'at least' ? '≥ ' : '') + dollars(cap.largest_sale_within_1pct_usd) + ' · ' + cap.method +
        (finite(cap.upper_usd) ? ' · < ' + dollars(cap.upper_usd) + ' bound' : '') : '—';
    }
    function swapPanel(host, token, holding) {
      const panel = node('div', undefined, 'swap-panel');
      const inputs = node('div', undefined, 'swap-inputs');
      const amount = node('input'); amount.type = 'number'; amount.min = '0'; amount.step = 'any';
      const label = node('label', holding ? 'Shares' : 'USDC'); label.append(amount);
      const target = node('select'); target.setAttribute('aria-label', holding ? 'Swap target' : 'Buy or sell');
      const choices = holding ? [{label: 'To USDC', input: token, output: USDC}] :
        [{label: 'Buy with USDC', input: USDC, output: token}, {label: 'Sell to USDC', input: token, output: USDC}];
      const cheaper = byMint.get(token.cheaper_issuer?.mint);
      if (holding && cheaper) choices.push({label: 'To ' + symbol(cheaper) + ' · ' + cheaper.issuer, input: token, output: cheaper});
      choices.forEach((choice, i) => { const option = node('option', choice.label); option.value = String(i); target.append(option); });
      target.value = '0';
      const previewButton = node('button', 'Preview'), signButton = node('button', 'Sign in wallet');
      previewButton.type = signButton.type = 'button'; signButton.hidden = true;
      const feedback = node('p'), age = node('span', undefined, 'meta');
      let result = null;
      const choice = () => choices[Number(target.value)];
      const canSign = () => session && session.wallet.features[SIGN] && session.account.features?.includes(SIGN) &&
        (!holding || holding.owner === session.account.address);
      const maximum = () => holding ? holding.shares : session ? session.balances.get(choice().input.mint) || 0 : undefined;
      function invalidate() { result = null; signButton.hidden = true; age.textContent = ''; feedback.textContent = ''; }
      function defaults() {
        invalidate();
        const input = choice().input, max = maximum();
        amount.value = String(Math.min(50 / input.reference_price, max ?? Infinity));
        if (max !== undefined) amount.max = String(max); else amount.removeAttribute('max');
        label.firstChild.textContent = input.mint === USDC.mint ? 'USDC' : 'Shares';
      }
      function showAge() {
        const elapsed = result ? Date.now() - result.createdAt : 0;
        age.textContent = result ? 'Quote age ' + Math.max(0, Math.floor(elapsed / 1000)) + ' s · valid under 30 s' : '';
        signButton.disabled = !result || elapsed < 0 || elapsed >= 30000 || !!feeProblem(session) || !result.swap || !!result.used;
        if (result && (elapsed < 0 || elapsed >= 30000)) message(feedback, 'Quote is stale; refresh Preview', true);
      }
      amount.addEventListener('input', invalidate); target.addEventListener('change', defaults);
      previewButton.addEventListener('click', async () => {
        invalidate(); const revision = version, text = amount.value, selected = target.value;
        previewButton.disabled = true;
        try {
          const current = choice();
          const quoted = await preview({...current, shares: text, maxShares: maximum(), owner: canSign() ? session.account.address : null});
          if (revision !== version || text !== amount.value || selected !== target.value || !host.isConnected) return;
          result = quoted;
          const view = quoteView(result);
          message(feedback, 'You send ' + fmt(view.sent) + ' ' + symbol(current.input) + ' · You receive ' + fmt(view.received) + ' ' + symbol(current.output) + ' · ');
          feedback.append(node('span', 'Cost vs snapshot reference ' + percent(view.cost), view.cost > .01 ? 'bad' : ''),
            node('span', ' · Reference ' + token.fetched_at + ' · Price impact ' + fmt(view.impact) + '% (Jupiter) · Route ' + (view.route || 'Unknown')));
          const state = {state: host.getAttribute('data-session') || token.session?.state || 'unknown'};
          const oracleGap = host.getAttribute('data-oracle-gap');
          const alt = finite(oracleGap) && oracleGap !== '' ? {...token.alt_reference, gap_pct: Number(oracleGap)} : token.alt_reference;
          feedback.append(node('span', ' · ' + sessionLabel({...token, session: state, alt_reference: alt})));
          signButton.hidden = !canSign(); signButton.disabled = true;
          if (canSign()) {
            const fees = feeProblem(session);
            if (fees) feedback.append(node('span', ' · ' + fees, 'bad'));
            else {
              await prepareSwap(quoted, session.account.address);
              if (revision !== version || result !== quoted || !canSign()) return;
            }
          }
          showAge();
        } catch (error) { signButton.hidden = true; message(feedback, errorText(error), true); }
        finally { previewButton.disabled = false; }
      });
      signButton.addEventListener('click', async () => {
        if (!result || !canSign()) { message(feedback, 'Connect wallet and refresh Preview'); return; }
        signButton.disabled = true;
        const revision = version, quoted = result, current = session;
        try {
          const signature = await signSwap(quoted, {...current, assertCurrent: () => {
            if (revision !== version || result !== quoted || session !== current) throw Error('Wallet or amount changed; refresh Preview');
          }});
          message(feedback, 'Submitted · ');
          const link = node('a', signature, 'code'); link.href = 'https://solscan.io/tx/' + signature;
          link.target = '_blank'; link.rel = 'noopener noreferrer'; feedback.append(link);
          signButton.hidden = true;
        } catch (error) { signButton.hidden = true; message(feedback, errorText(error), true); }
        finally { signButton.disabled = false; showAge(); }
      });
      inputs.append(label, target, previewButton, signButton);
      panel.append(inputs, feedback, age); host.append(panel);
      const controller = {invalidate: defaults, tick: showAge}; panels.push(controller); defaults();
    }
    function draw(parsed, owner) {
      if (!tbody) return;
      tbody.replaceChildren(); panels.length = 0;
      for (const holding of parsed.rows) {
        const {token, shares, value, frozen} = holding, row = node('tr');
        const name = node('td', symbol(token) + ' · ' + token.issuer);
        if (frozen) name.append(node('span', 'Frozen', 'bad'));
        if (token.tradeable === false) {
          row.append(name, node('td', fmt(shares)), node('td', '—'), node('td', '—'),
            node('td', 'No DEX exit at size (reserve under $5k): exit through the issuer', 'bad'),
            node('td', '—'), node('td', 'unknown'), node('td', '—'), node('td', ''));
          tbody.append(row);
          continue;
        }
        const gap = node('td', percent(token.gap_pct), Math.abs(token.gap_pct) > .01 ? 'bad' : '');
        const rung = nearestRung(token.ladder, value);
        const cost = node('td', rung ? 'Selling it now costs ' + percent(rung.cost_pct) + ' vs the reference' : 'Sell cost unavailable');
        if (rung) {
          if (!finite(rung.cost_pct)) {
            cost.textContent = rung.status === 'no route at this size' ? 'No route at nearest size' : 'Sell cost ' + rung.status;
            if (rung.status === 'no route at this size') cost.className = 'bad';
          }
          else if (rung.cost_pct > .01) cost.className = 'bad';
          cost.append(node('small', dollars(rung.size_usd) + ' rung · snapshot ' + token.fetched_at));
        }
        const cap = node('td', capacity(token.sale_capacity), token.sale_capacity?.status === 'under $1k' ? 'bad' : '');
        const controls = node('td', token.controls.flags.join(' · ') || 'No controls reported');
        const alternative = token.cheaper_issuer;
        const cheaper = node('td', alternative ? alternative.issuer + ' · ' + symbol(alternative) + ' · Last trade vs reference ' + percent(alternative.gap_pct) +
          ' · buy $10k cost ' + percent(alternative.buy_10k_cost_pct) : '—');
        const swap = node('td'), host = node('td', undefined, 'swap-host'), inline = node('tr');
        host.colSpan = 9; inline.append(host); inline.hidden = true;
        if (token.comparable && Number.isInteger(token.decimals)) {
          const open = node('button', 'Swap'); open.type = 'button';
          open.addEventListener('click', () => { inline.hidden = !inline.hidden; if (!host.children.length) swapPanel(host, token, {...holding, owner}); });
          swap.append(open);
        }
        row.append(name, node('td', fmt(shares)), node('td', dollars(value)), gap, cost, cap, controls, cheaper, swap);
        tbody.append(row, inline);
      }
      other.textContent = parsed.other + ' other tokens not covered';
      message(status, parsed.rows.length ? parsed.rows.length + ' tokenized holdings found' : 'Nothing tokenized found');
    }
    const wallets = discoverWallets(win, registered => {
      if (connect) connect.hidden = false;
      select.hidden = registered.length < 2;
      const previous = select.value; select.replaceChildren();
      registered.forEach((wallet, i) => { const option = node('option', wallet.name); option.value = String(i); select.append(option); });
      select.value = String(Math.min(Number(previous) || 0, Math.max(0, registered.length - 1)));
      if (session && !registered.includes(session.wallet)) reset();
    });
    select.addEventListener('change', () => { lookupVersion++; reset(); message(status, 'Connect the selected wallet'); });
    connect.addEventListener('click', async () => {
      reset(); revealHoldings();
      const revision = version, request = ++lookupVersion, wallet = wallets[Number(select.value) || 0];
      if (!wallet) { message(status, 'No Solana wallet found in this browser'); return; }
      connect.disabled = true;
      try {
        const response = await wallet.features['standard:connect'].connect();
        const account = response.accounts.find(item => item.chains.includes(CHAIN) && validAddress(item.address));
        if (!account) throw Error('No Solana mainnet account available');
        unsubscribe = wallet.features['standard:events']?.on('change', () => {
          lookupVersion++; reset(); message(status, 'Wallet changed; connect again');
        });
        const parsed = await lookup(account.address, tokens);
        if (revision !== version || request !== lookupVersion || !wallets.includes(wallet)) return;
        session = {wallet, account, balances: parsed.balances, solBalance: parsed.solBalance};
        if (address) address.value = account.address;
        panels.forEach(panel => panel.invalidate()); draw(parsed, account.address);
        message(status, wallet.name + ' · ' + account.address);
      } catch (error) { if (revision === version) { reset(); message(status, errorText(error)); } }
      finally { connect.disabled = false; }
    });
    if (address) {
      const lookupButton = doc.getElementById('holdings-lookup');
      const runLookup = async () => {
        const value = address.value.trim();
        if (!tbody) {
          if (validAddress(value) && win.location) {
            win.location.href = '../index.html#address=' + encodeURIComponent(value);  // fragment: never sent to a server
          } else {
            revealHoldings();
            message(status, 'Enter a valid Solana address (32–44 base58 characters)');
          }
          return;
        }
        reset(); revealHoldings(); const request = ++lookupVersion;
        try {
          message(status, 'Looking up…');
          const parsed = await lookup(value, tokens);
          if (request === lookupVersion) draw(parsed, null);
        } catch (error) { if (request === lookupVersion) message(status, errorText(error)); }
      };
      address.addEventListener('input', () => { lookupVersion++; reset(); });
      address.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault?.(); runLookup(); } });
      if (lookupButton) lookupButton.addEventListener('click', runLookup);
      const queryAddr = typeof URLSearchParams !== 'undefined' && win.location?.hash
        ? new URLSearchParams(win.location.hash.slice(1)).get('address') : null;
      if (queryAddr && tbody) { address.value = queryAddr; runLookup(); }
    }
    for (const host of doc.querySelectorAll('[data-swap-mint]')) {
      const token = byMint.get(host.getAttribute('data-swap-mint'));
      if (token) swapPanel(host, token);
    }
    win.setInterval(() => panels.forEach(panel => panel.tick()), 1000);
  }

  // Exposed for the offline Node harness; production starts only with embedded data.
  const app = {validAddress, parseHoldings, nearestRung, rawAmount, lookup, preview, quoteView, signSwap, base58, discoverWallets, mount, USDC, sessionLabel, feeProblem, prepareSwap};
  if (typeof module !== 'undefined') module.exports = app;
  if (typeof document !== 'undefined') {
    const data = document.getElementById('tokens-data');
    if (data) mount(document, window, JSON.parse(data.textContent));
  }
})();
