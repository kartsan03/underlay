/* Minimal DOM and Wallet Standard implementation; fetch never reaches the network. */
const vm = require('node:vm');
const assert = require('node:assert/strict');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase(); this.childNodes = []; this.parent = null;
    this.hidden = false; this.disabled = false; this.value = ''; this.className = '';
    this.attrs = {}; this.handlers = {};
  }
  get children() { return this.childNodes.filter(child => child instanceof Element); }
  get firstChild() { return this.childNodes[0]; }
  get textContent() { return this.childNodes.map(child => child.textContent).join(''); }
  set textContent(value) { this.replaceChildren(); if (String(value)) this.append({textContent: String(value)}); }
  get isConnected() { return this.root || !!this.parent?.isConnected; }
  append(...children) { for (const child of children) { this.childNodes.push(child); child.parent = this; } }
  replaceChildren(...children) { for (const child of this.childNodes) child.parent = null; this.childNodes = []; this.append(...children); }
  setAttribute(key, value) { this.attrs[key] = value; }
  getAttribute(key) { return this.attrs[key]; }
  removeAttribute(key) { delete this.attrs[key]; delete this[key]; }
  addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); }
  async fire(name, extra = {}) { for (const fn of this.handlers[name] || []) await fn({target: this, ...extra}); }
  async click() { if (!this.disabled) await this.fire('click'); }
}

const SIGN = 'solana:signAndSendTransaction', CHAIN = 'solana:mainnet';
const address = '2'.repeat(44);
function fakeWallet(name = 'Test wallet') {
  const signed = [], events = {}, account = {address, publicKey: new Uint8Array(32), chains: [CHAIN], features: [SIGN]};
  const w = {name, chains: [CHAIN], accounts: [account], signed, events, connects: 0,
    features: {
      'standard:connect': {connect: async () => { w.connects++; return {accounts: w.accounts}; }},
      'standard:events': {on: (name, fn) => { events[name] = fn; return () => { delete events[name]; }; }},
      [SIGN]: {signAndSendTransaction: async request => {
        signed.push(request); if (w.error) throw Error(w.error);
        return [{signature: Uint8Array.from({length: 64}, (_, i) => i)}];
      }}
    }};
  return w;
}

function eventWindow(wallets = []) {
  const handlers = {}, events = [], timers = [];
  return {handlers, events, timers,
    addEventListener: (name, fn) => { (handlers[name] ||= []).push(fn); },
    dispatchEvent: event => {
      events.push(event);
      if (event.type === 'wallet-standard:app-ready') event.detail.register(...wallets);
      for (const fn of handlers[event.type] || []) fn(event);
    },
    setInterval: fn => { timers.push(fn); return timers.length; }};
}

function createBrowser(options = {}) {
  const elements = {}, root = new Element(); root.root = true;
  for (const id of ['wallet-connect', 'wallet-select', 'wallet-status', 'holdings-other', 'tokens-data']) {
    elements[id] = new Element(); root.append(elements[id]);
  }
  if (!options.asset) {
    for (const id of ['holdings-address', 'holdings-lookup', 'holdings-body', 'your-holdings']) { elements[id] = new Element(); root.append(elements[id]); }
    elements['your-holdings'].hidden = true;
  }
  elements['wallet-connect'].hidden = false; elements['wallet-select'].hidden = true;
  elements['tokens-data'].textContent = JSON.stringify(input.tokens);
  const hosts = [];
  if (options.asset) for (const token of input.tokens.filter(token => token.comparable)) {
    const host = new Element(); host.setAttribute('data-swap-mint', token.mint); root.append(host); hosts.push(host);
  }
  const calls = [], wallets = options.wallets || [], win = eventWindow(wallets);
  const fetcher = async (url, opts) => {
    calls.push({url, opts});
    if (options.fetch) return options.fetch(url, opts);
    let data;
    if (url.includes('/holdings/')) data = {uiAmount: 0.1, ...(options.holdings || {tokens: {}})};
    else if (url.includes('/quote?')) {
      const p = new URL(url).searchParams;
      data = {inputMint: p.get('inputMint'), outputMint: p.get('outputMint'), inAmount: p.get('amount'),
        outAmount: options.outAmount || '49000000', slippageBps: 50, swapMode: 'ExactIn', priceImpactPct: '0.002',
        routePlan: [{swapInfo: {label: 'Whirlpool'}}, {swapInfo: {label: 'Raydium CLMM'}}]};
    } else data = {swapTransaction: 'AAEC/f7/', simulationError: options.simulationError ?? null};
    return {status: options.status || 200, json: async () => data};
  };
  const context = {module: {exports: {}}, document: {getElementById: id => elements[id],
    createElement: tag => new Element(tag), querySelectorAll: () => hosts}, window: win, fetch: fetcher,
    CustomEvent: class {constructor(type, init) { this.type = type; this.detail = init.detail; }},
    URLSearchParams, Uint8Array, atob, AbortSignal, Date: options.Date || Date};
  vm.runInNewContext(input.script, context);
  return {app: context.module.exports, elements, calls, wallets, win, hosts, root};
}

const pureContext = {module: {exports: {}}, URLSearchParams, Uint8Array, atob, AbortSignal,
  CustomEvent: class {constructor(type, init) { this.type = type; this.detail = init.detail; }}};
vm.runInNewContext(input.script, pureContext);
const app = pureContext.module.exports;
const run = new Function('app', 'createBrowser', 'fakeWallet', 'eventWindow', 'assert', 'input', 'address', 'SIGN', 'CHAIN',
  'return (async () => {' + input.assertions + '\n})()');
run(app, createBrowser, fakeWallet, eventWindow, assert, input, address, SIGN, CHAIN).catch(error => { console.error(error); process.exitCode = 1; });
