/* Minimal DOM and transport for the actual live.js, with no network or npm. */
const vm = require('node:vm');
const assert = require('node:assert/strict');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

class Element {
  constructor(text = '') {
    this.textContent = text; this.hidden = false; this.disabled = false;
    this.className = ''; this.title = ''; this.attrs = {}; this.children = []; this.handlers = {};
  }
  getAttribute(key) { return this.attrs[key]; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  querySelectorAll(selector) {
    const key = selector.slice(1, -1), found = [];
    for (const child of this.children) {
      if (key in child.attrs) found.push(child);
      found.push(...child.querySelectorAll(selector));
    }
    return found;
  }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  async click() { if (!this.disabled) await this.handlers.click?.(); }
}

const reference = {rwa_id: 'acme', price: 100, venue_count: 2, quality: 'ok', age_minutes: 5,
  index_time: '2026-12-03T12:15:00Z', fetched_at: '2026-12-03T12:20:00Z', stale: false};

async function createBrowser(options = {}) {
  const elements = {'live-now': new Element(), 'live-meta': new Element(), 'live-refresh': new Element('Refresh')};
  const block = elements['live-now']; block.hidden = true;
  block.setAttribute('data-rwa', 'acme'); block.setAttribute('data-prefix', '../');
  const tokens = options.tokens || input.tokens;
  const rows = tokens.map(token => {
    const row = new Element();
    row.setAttribute('data-mint', token.mint); row.setAttribute('data-decimals', token.decimals);
    row.setAttribute('data-share-multiplier', token.share_multiplier);
    row.children.push(new Element(token.symbol + ' · ' + token.issuer));
    for (const size of [1000, 10000]) { const cell = new Element('—'); cell.setAttribute('data-size', size); row.children.push(cell); }
    block.children.push(row); return row;
  });
  const snapshot = new Element('Last-run numbers');
  const calls = [], timers = [], win = {location: {protocol: options.protocol || 'https:'},
    setTimeout: (fn, delay) => { timers.push({fn, delay}); }};
  const fetcher = async (url, opts) => {
    calls.push({url, opts});
    if (options.fetch) return options.fetch(url, opts);
    if (url.startsWith('../api/live?')) return {status: options.routeStatus || 200,
      json: async () => ({...reference, ...options.reference})};
    const params = new URL(url).searchParams;
    if (options.quote) return options.quote(params);
    const token = tokens.find(t => t.mint === params.get('inputMint'));
    const cash = Number(params.get('amount')) / 10 ** token.decimals * token.share_multiplier * 100 * .995;
    return {status: 200, json: async () => ({inputMint: token.mint, outputMint: params.get('outputMint'),
      inAmount: params.get('amount'), outAmount: String(Math.floor(cash * 1e6)), swapMode: 'ExactIn', slippageBps: 5000})};
  };
  const context = {module: {exports: {}}, document: {getElementById: id => elements[id]}, window: win,
    fetch: fetcher, URLSearchParams, AbortSignal};
  vm.runInNewContext(input.script, context);
  await new Promise(setImmediate);
  return {app: context.module.exports, elements, block, rows, calls, timers, snapshot};
}

const context = {module: {exports: {}}, URLSearchParams, AbortSignal};
vm.runInNewContext(input.script, context);
const run = new Function('app', 'createBrowser', 'assert', 'input',
  'return (async () => {' + input.assertions + '\n})()');
run(context.module.exports, createBrowser, assert, input).catch(error => { console.error(error); process.exitCode = 1; });
