"""Round-eight regressions: first-screen desk layout, drawer, grouped table, issuer chart, multiplier callout."""

import copy
from datetime import timedelta
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import tempfile

from rwadesk import model, render
from rwadesk.common import timestamp
from tests.support import OfflineTest
from tests.test_swaps_strip import make_fill


def _drawer_html(html):
    match = re.search(r'<dialog id="method-drawer".*?</dialog>', html, re.S)
    assert match is not None, "Missing #method-drawer"
    return match[0]


def _make_token(base, *, mint, rwa_id, asset, symbol, issuer, reserve_usd,
                sell_10k=0.005, buy_10k=0.006, sell_1k=0.002, gap=0.001,
                depth_down=15000, cap_usd=20000, multiplier=1.0,
                raw_ratio=1.001, ratio=1.001, tradeable=True, comparable=True, in_scope=True):
    t = copy.deepcopy(base)
    t.update(
        mint=mint, rwa_id=rwa_id, asset=asset, symbol=symbol, issuer=issuer,
        reserve_usd=reserve_usd, sell_10k_cost_pct=sell_10k, buy_10k_cost_pct=buy_10k,
        round_trip_10k_pct=(sell_10k + buy_10k) if sell_10k is not None and buy_10k is not None else None,
        gap_pct=gap, multiplier=multiplier, share_multiplier=multiplier,
        raw_ratio=raw_ratio, ratio=ratio, tradeable=tradeable, comparable=comparable, in_scope=in_scope,
        depth={"down_usd": depth_down, "up_usd": depth_down, "pools": [], "complete": True},
        sale_capacity={"largest_sale_within_1pct_usd": cap_usd, "method": "quoted bisection",
                       "status": "under $1k" if cap_usd is None else "bracket",
                       "lower_usd": cap_usd, "upper_usd": cap_usd + 1000 if cap_usd else 1000},
        largest_sale_within_1pct_usd=cap_usd,
        ladder=[
            {"side": "sell", "size_usd": 1000, "status": "ok" if sell_1k is not None else "no route at this size",
             "cost_pct": sell_1k, "shares": 10, "cash_usd": 998, "at": "2026-12-03T12:20:00Z"},
            {"side": "sell", "size_usd": 10000, "status": "ok" if sell_10k is not None else "no route at this size",
             "cost_pct": sell_10k, "shares": 100, "cash_usd": 9950, "at": "2026-12-03T12:20:00Z"},
            {"side": "buy", "size_usd": 10000, "status": "ok" if buy_10k is not None else "no route at this size",
             "cost_pct": buy_10k, "shares": 100, "cash_usd": 10060, "at": "2026-12-03T12:20:00Z"},
        ],
    )
    return t


class RoundEightLayoutTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)

    def _history(self):
        h = self.d["headline"]
        t0 = (timestamp(h["fetched_at"]) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return [
            dict(h, fetched_at=t0, sell_10k_over_1pct_n=0, scope_n=2),
            dict(h, sell_10k_over_1pct_n=1, scope_n=2),
        ]

    def test_no_inline_sources_paragraph_on_any_page_and_drawer_preserves_every_entry(self):
        fill = make_fill(rwa_id="acme", symbol="acmx", issuer="Issuer A")
        history = self._history()
        with tempfile.TemporaryDirectory() as tmp:
            render.render(self.d, tmp, history=history, fills=[fill])
            pages = {
                "index": (Path(tmp) / "index.html").read_text(encoding="utf-8"),
                "asset": (Path(tmp) / "asset" / "acme.html").read_text(encoding="utf-8"),
                "method": (Path(tmp) / "method.html").read_text(encoding="utf-8"),
            }
        expected_keys = {
            "index": ("identity", "price", "reference", "gap", "fills", "depth", "controls",
                      "real_fill", "real_index", "real_pool"),
            "asset": ("identity", "reference", "price", "gap", "fills", "controls", "depth", "hedge",
                      "real_fill", "real_index", "real_pool"),
            "method": ("identity", "reference", "price", "gap", "fills", "depth", "controls", "hedge",
                       "real_fill", "real_index", "real_pool"),
        }
        for name, html in pages.items():
            with self.subTest(page=name):
                self.assertNotIn('<p class="sources">', html)
                self.assertNotIn(">Sources:", html)
                self.assertNotIn("This site has no server.", html)
                drawer = unescape(_drawer_html(html))
                self.assertIn("Your address goes from your browser to Jupiter's API only; nothing is stored.", drawer)
                self.assertIn("method.html", drawer)
                self.assertIn("Median buy $10k cost", drawer)
                self.assertIn("Median round trip $10k", drawer)
                for key in expected_keys[name]:
                    text = render.SOURCES[key]
                    if ": " in text and key not in render.SOURCE_LABELS:
                        col, src = text.split(": ", 1)
                        self.assertIn(col, drawer)
                        self.assertIn(src, drawer)
                    else:
                        self.assertIn(text, drawer)
        self.assertIn("midpoint boundaries", unescape(_drawer_html(pages["method"])))

    def test_header_logos_and_drawer_button_on_every_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            render.render(self.d, tmp)
            for path in Path(tmp).rglob("*.html"):
                html = path.read_text(encoding="utf-8")
                header = re.search(r'<header class="topbar">(.*?)</header>', html, re.S)[1]
                with self.subTest(page=path.name):
                    self.assertNotIn("Data: CoinGecko · GeckoTerminal", header)
                    self.assertIn('id="drawer-open"', header)
                    self.assertIn('coingecko-lockup-dark-bg.svg', header)
                    self.assertIn('coingecko-lockup-light-bg.svg', header)
                    self.assertIn('geckoterminal-lockup-dark-bg.svg', header)
                    self.assertIn('geckoterminal-lockup-light-bg.svg', header)
                    self.assertIn('height="16"', header)
                    footer = re.search(r'<footer>(.*?)</footer>', html, re.S)[1]
                    self.assertIn("Data provided by CoinGecko", footer)
                    self.assertIn("On-chain data provided by GeckoTerminal", footer)

    def test_compact_hero_has_three_secondaries_and_last_24h_while_history_moves_to_method(self):
        history = self._history()
        with tempfile.TemporaryDirectory() as tmp:
            render.render(self.d, tmp, history=history)
            idx = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            meth = (Path(tmp) / "method.html").read_text(encoding="utf-8")
        kpi = re.search(r'<div class="kpi">(.*?)</div></div>', idx, re.S)[0]
        self.assertIn("Last 24 h: 0–1 of 2 (2 runs)", kpi)
        sec_block = re.search(r'<div class="secondaries">(.*?)</div></div>', kpi, re.S)[1]
        self.assertEqual(sec_block.count('class="metric"'), 3)
        self.assertIn("tokenized stocks, ETFs and gold on Solana cost more than 1% to sell $10k", sec_block)
        self.assertNotIn("Median buy $10k cost", sec_block)
        self.assertNotIn("Median round trip $10k", sec_block)
        self.assertNotIn("Headline count by snapshot", idx)
        self.assertNotIn('id="history-chart"', idx)
        self.assertIn('<h2>Headline count by snapshot</h2>', meth)
        self.assertIn('class="history-line"', meth)

    def test_holdings_hidden_by_default_and_connect_button_visible(self):
        idx = render.index_page(self.d)
        self.assertIn('<section id="your-holdings" hidden>', idx)
        self.assertIn('<button id="wallet-connect" type="button">Connect wallet</button>', idx)
        self.assertNotIn('id="wallet-connect" type="button" hidden', idx)
        asset = render.asset_page(self.d, self.d["rwas"][0])
        self.assertIn('<button id="wallet-connect" type="button">Connect wallet</button>', asset)
        self.assertEqual(asset.count('id="wallet-connect"'), 1)

    def test_desk_table_grouping_order_ascending_cost_no_route_last_and_closed_details(self):
        base = self.d["tokens"][0]
        rwa_base = self.d["rwas"][0]
        d = copy.deepcopy(self.d)
        d["rwas"] = [
            dict(rwa_base, id="alpha", name="Alpha Corp", symbol="ALPH"),
            dict(rwa_base, id="beta", name="Beta Corp", symbol="BETA"),
            dict(rwa_base, id="gamma", name="Gamma Corp", symbol="GAMM"),
        ]
        # Beta has largest combined reserve (600k), Alpha second (300k), Gamma smallest (100k).
        d["tokens"] = [
            _make_token(base, mint="M1", rwa_id="alpha", asset="Alpha Corp", symbol="alphx",
                        issuer="Issuer X", reserve_usd=300000, sell_10k=0.008, multiplier=1.00282),
            _make_token(base, mint="M2", rwa_id="beta", asset="Beta Corp", symbol="betan",
                        issuer="Issuer N", reserve_usd=200000, sell_10k=None, multiplier=1.0),
            _make_token(base, mint="M3", rwa_id="beta", asset="Beta Corp", symbol="betab",
                        issuer="Issuer B", reserve_usd=250000, sell_10k=0.025, multiplier=1.0),
            _make_token(base, mint="M4", rwa_id="beta", asset="Beta Corp", symbol="betaa",
                        issuer="Issuer A", reserve_usd=150000, sell_10k=0.003, multiplier=1.0),
            _make_token(base, mint="M5", rwa_id="gamma", asset="Gamma Corp", symbol="gammx",
                        issuer="Issuer G", reserve_usd=100000, sell_10k=0.001, multiplier=1.0),
            _make_token(base, mint="M6", rwa_id="gamma", asset="Gamma Corp", symbol="gammlow",
                        issuer="Issuer Low", reserve_usd=10000, in_scope=False),
            _make_token(base, mint="M7", rwa_id="gamma", asset="Gamma Corp", symbol="gammnc",
                        issuer="Issuer NC", reserve_usd=50000, comparable=False, in_scope=False),
        ]
        html = render.index_page(d)
        tokens_sec = re.search(r'<section id="tokens">(.*?)</section>', html, re.S)[1]
        self.assertIn("Grouped by asset · largest DEX reserve first", tokens_sec)
        groups = re.findall(r'<tbody class="asset-group"[^>]*>(.*?)</tbody>', tokens_sec, re.S)
        self.assertEqual(len(groups), 3)
        group_names = [re.search(r'<strong>(.*?)</strong>', g)[1] for g in groups]
        self.assertEqual(group_names, ["Beta Corp", "Alpha Corp", "Gamma Corp"])
        # Each in-scope token appears once, under its own asset.
        all_row_syms = []
        for g, expected_syms, expected_iss in zip(
            groups,
            (["BETAA", "BETAB", "BETAN"], ["ALPHX"], ["GAMMX"]),
            ("3 issuers", "1 issuer", "1 issuer"),
        ):
            self.assertIn(expected_iss, g)
            syms = re.findall(r'<tr><td><a href="asset/[^"]+\.html">([^<]+)<small>', g)
            self.assertEqual(syms, expected_syms)
            all_row_syms.extend(syms)
        self.assertEqual(len(all_row_syms), 5)
        self.assertEqual(len(set(all_row_syms)), 5)
        # No route cell does not wrap and keeps full title.
        self.assertIn('<span class="bad" title="no $10k route">no route</span>', groups[0])
        self.assertIn('td span.bad{white-space:nowrap}', render.CSS)
        # Multiplier shown when not 1, em-dash when 1.
        self.assertIn("<td>×1.0028</td>", groups[1])
        self.assertNotIn("×1<", groups[0])
        # Outside scope and not comparable are in closed <details> with row counts.
        outside = re.search(r'<section id="outside-scope">(.*?)</section>', html, re.S)[1]
        self.assertIn("<details><summary>Outside headline scope (1)</summary>", outside)
        not_comp = re.search(r'<section id="not-comparable">(.*?)</section>', html, re.S)[1]
        self.assertIn("<details><summary>Not comparable · tradeable (1)</summary>", not_comp)

    def test_issuer_comparison_caps_at_12_orders_by_reserve_labels_and_avoids_overlap(self):
        base = self.d["tokens"][0]
        rwa_base = self.d["rwas"][0]
        tokens, rwas = [], []
        # Create 14 multi-issuer assets + 1 single-issuer asset (must be excluded).
        rwas.append(dict(rwa_base, id="solo", name="Solo Inc", symbol="SOLO"))
        tokens.append(_make_token(base, mint="Solo1", rwa_id="solo", asset="Solo Inc",
                                  symbol="solox", issuer="Issuer 1", reserve_usd=9_999_999, sell_10k=0.005))
        for i in range(14):
            rid = f"asset-{i:02d}"
            name = f"Asset {i:02d}"
            rwas.append(dict(rwa_base, id=rid, name=name, symbol=f"A{i:02d}"))
            res = (i + 1) * 100_000
            # Asset 13 has 4 tightly clustered issuers plus one >5% clipped and one no-route.
            if i == 13:
                for j, (sym, cost) in enumerate([("A13A", 0.001), ("A13B", 0.0011), ("A13C", 0.06), ("A13D", None)]):
                    tokens.append(_make_token(base, mint=f"M{i}_{j}", rwa_id=rid, asset=name,
                                              symbol=sym, issuer=f"Iss {j}", reserve_usd=res, sell_10k=cost))
            else:
                tokens.append(_make_token(base, mint=f"M{i}_0", rwa_id=rid, asset=name,
                                          symbol=f"S{i:02d}A", issuer="Iss A", reserve_usd=res, sell_10k=0.004))
                tokens.append(_make_token(base, mint=f"M{i}_1", rwa_id=rid, asset=name,
                                          symbol=f"S{i:02d}B", issuer="Iss B", reserve_usd=res, sell_10k=0.02))
        section = render.issuer_comparison(tokens, rwas)
        self.assertIn("<h2>Sell $10k cost by issuer</h2>", section)
        self.assertNotIn("Solo Inc", section)
        # Desktop view has 12 rows (Asset 13 down to Asset 02), excluding Asset 01 and Asset 00.
        desktop = re.search(r'<svg class="strip desktop-strip".*?</svg>', section, re.S)[0]
        row_labels = re.findall(r'<text class="row-label"[^>]*>(.*?)</text>', desktop)
        self.assertEqual(len(row_labels), 12)
        self.assertEqual(row_labels[0], "Asset 13")
        self.assertEqual(row_labels[-1], "Asset 02")
        self.assertNotIn("Asset 01", desktop)
        self.assertNotIn("Asset 00", desktop)
        # Axis ticks 0%, 1%, 3%, 5% present.
        for tick in ("0%", "1%", "3%", "5%"):
            self.assertIn(f">{tick}</text>", desktop)
        # Phone view shortens row labels to RWA symbols and keeps dot labels non-overlapping.
        phone = re.search(r'<svg class="strip phone-strip".*?</svg>', section, re.S)[0]
        phone_rows = re.findall(r'<text class="row-label"[^>]*>(.*?)</text>', phone)
        self.assertEqual(phone_rows[0], "A13")
        for svg, width, char_w in ((desktop, 1200, 7.4), (phone, 343, 7.2)):
            by_y = {}
            for x, y, txt in re.findall(r'<text class="dot-label" x="([\d.]+)" y="([\d.]+)">(.*?)</text>', svg):
                by_y.setdefault(float(y), []).append((float(x), float(x) + len(txt) * char_w, txt))
            for y, items in by_y.items():
                items.sort()
                for a, b in zip(items, items[1:]):
                    self.assertLessEqual(a[1], b[0], (y, a, b))
                for x0, x1, txt in items:
                    self.assertLessEqual(x1, width, (y, x0, x1, txt))
        # Empty when no asset has 2+ in-scope issuers.
        self.assertEqual(render.issuer_comparison(tokens[:1], rwas), "")

    def test_multiplier_callout_count_boundaries_and_omitted_when_zero(self):
        base = self.d["tokens"][0]
        crafted = [
            # Included: >10% raw off 1, <=5% per-share off 1 (in-scope)
            _make_token(base, mint="Hit1", rwa_id="acme", asset="Acme", symbol="tqqqx", issuer="Issuer A",
                        reserve_usd=50000, multiplier=2.0117, raw_ratio=2.033, ratio=1.010, in_scope=True),
            # Included: >10% below 1 raw, <=5% per-share, tradeable outside headline scope
            _make_token(base, mint="Hit2", rwa_id="acme", asset="Acme", symbol="nflxx", issuer="Issuer B",
                        reserve_usd=10000, multiplier=0.5, raw_ratio=0.501, ratio=1.002, in_scope=False),
            # Excluded: raw within 10%
            _make_token(base, mint="Miss1", rwa_id="acme", asset="Acme", symbol="nearx", issuer="Issuer C",
                        reserve_usd=50000, multiplier=1.08, raw_ratio=1.09, ratio=1.009),
            # Excluded: per-share > 5% off 1
            _make_token(base, mint="Miss2", rwa_id="acme", asset="Acme", symbol="farx", issuer="Issuer D",
                        reserve_usd=50000, multiplier=5.0, raw_ratio=4.1, ratio=0.82),
            # Excluded: not tradeable
            _make_token(base, mint="Miss3", rwa_id="acme", asset="Acme", symbol="deadx", issuer="Issuer E",
                        reserve_usd=1000, multiplier=10.0, raw_ratio=10.01, ratio=1.001, tradeable=False, in_scope=False),
        ]
        html = render.multiplier_callout(crafted)
        self.assertIn("<h2>Raw token price vs per-share price</h2>", html)
        self.assertIn("2 tokens read more than 10% off their reference until their price is divided by the token&#x27;s multiplier.", html)
        self.assertIn("TQQQX", html)
        self.assertIn("NFLXX", html)
        self.assertIn("×2.0117", html)
        self.assertIn("+103.30%", html)
        self.assertIn("-49.90%", html)
        for excluded in ("NEARX", "FARX", "DEADX"):
            self.assertNotIn(excluded, html)
        # Singular for N = 1.
        single = render.multiplier_callout(crafted[:1])
        self.assertIn("1 token reads more than 10% off its reference until its price is divided by the token&#x27;s multiplier.", single)
        # Omitted completely when N = 0.
        self.assertEqual(render.multiplier_callout(crafted[2:]), "")
        d_zero = copy.deepcopy(self.d)
        for t in d_zero["tokens"]:
            t["raw_ratio"] = 1.01
            t["ratio"] = 1.01
        self.assertNotIn('id="multiplier-callout"', render.index_page(d_zero))

    def test_desk_js_drawer_filter_and_sort_in_node(self):
        script = """
        const assert = require('node:assert/strict');
        const desk = require(process.argv[1]);
        class El {
          constructor(tag='div') {
            this.tagName = tag.toUpperCase(); this.children = []; this.parentElement = null;
            this.attrs = {}; this.handlers = {}; this.hidden = false; this.open = false;
            this.value = ''; this.textContent = '';
          }
          setAttribute(k, v) { this.attrs[k] = String(v); }
          getAttribute(k) { return this.attrs[k] ?? null; }
          removeAttribute(k) { delete this.attrs[k]; }
          append(...nodes) {
            for (const n of nodes) {
              const i = this.children.indexOf(n);
              if (i >= 0) this.children.splice(i, 1);
              this.children.push(n); n.parentElement = this;
            }
          }
          addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); }
          fire(name, ev = {}) { for (const fn of this.handlers[name] || []) fn({target: this, ...ev}); }
          showModal() { this.open = true; }
          close() { this.open = false; }
          querySelectorAll(sel) {
            if (sel === 'tbody.asset-group') return this.groups;
            if (sel === 'thead button[data-sort]') return this.buttons;
            return [];
          }
        }
        const openBtn = new El('button'), closeBtn = new El('button'), drawer = new El('dialog');
        const filter = new El('input'), orderLabel = new El('p'), empty = new El('tbody'); empty.hidden = true;
        const table = new El('table');
        const g1 = new El('tbody'), g2 = new El('tbody'), g3 = new El('tbody');
        g1.setAttribute('data-order', '0'); g1.setAttribute('data-asset', 'nvidia'); g1.setAttribute('data-search', 'nvidia nvdax xstocks');
        g1.setAttribute('data-sell_10k', '0.005'); g1.setAttribute('data-capacity', '50000');
        g2.setAttribute('data-order', '1'); g2.setAttribute('data-asset', 'intel'); g2.setAttribute('data-search', 'intel intc backpack');
        g2.setAttribute('data-sell_10k', 'inf'); g2.setAttribute('data-capacity', '-1');
        g3.setAttribute('data-order', '2'); g3.setAttribute('data-asset', 'apple'); g3.setAttribute('data-search', 'apple aaplx xstocks');
        g3.setAttribute('data-sell_10k', '0.02'); g3.setAttribute('data-capacity', '10000');
        table.groups = [g1, g2, g3];
        table.append(g1, g2, g3, empty);
        const thSell = new El('th'), btnSell = new El('button'); btnSell.textContent = 'Sell $10k'; btnSell.setAttribute('data-sort', 'sell_10k'); thSell.append(btnSell);
        const thCap = new El('th'), btnCap = new El('button'); btnCap.textContent = 'Sale within 1%'; btnCap.setAttribute('data-sort', 'capacity'); thCap.append(btnCap);
        const thAsset = new El('th'), btnAsset = new El('button'); btnAsset.textContent = 'Token / issuer'; btnAsset.setAttribute('data-sort', 'asset'); thAsset.append(btnAsset);
        table.buttons = [btnAsset, btnSell, btnCap];
        const byId = {'drawer-open': openBtn, 'drawer-close': closeBtn, 'method-drawer': drawer,
                      'desk-table': table, 'desk-filter': filter, 'desk-empty': empty, 'tokens-order': orderLabel};
        const docHandlers = {};
        const doc = {
          getElementById: id => byId[id] || null,
          addEventListener: (k, fn) => { (docHandlers[k] ||= []).push(fn); },
        };
        desk.mount(doc);
        // Drawer opens via button, closes on Escape and close button.
        assert.equal(drawer.open, false);
        openBtn.fire('click'); assert.equal(drawer.open, true);
        for (const fn of docHandlers.keydown || []) fn({key: 'Escape'});
        assert.equal(drawer.open, false);
        openBtn.fire('click'); assert.equal(drawer.open, true);
        closeBtn.fire('click'); assert.equal(drawer.open, false);
        // Filter hides non-matching groups by symbol, issuer, asset.
        filter.value = 'xstocks'; filter.fire('input');
        assert.deepEqual([g1.hidden, g2.hidden, g3.hidden, empty.hidden], [false, true, false, true]);
        filter.value = 'intc'; filter.fire('input');
        assert.deepEqual([g1.hidden, g2.hidden, g3.hidden, empty.hidden], [true, false, true, true]);
        filter.value = 'nomatch'; filter.fire('input');
        assert.deepEqual([g1.hidden, g2.hidden, g3.hidden, empty.hidden], [true, true, true, false]);
        filter.value = ''; filter.fire('input');
        assert.deepEqual([g1.hidden, g2.hidden, g3.hidden, empty.hidden], [false, false, false, true]);
        // Sort by Sell $10k worst-first puts no-route (inf) first, then 0.02, then 0.005; second click reverses.
        btnSell.fire('click');
        assert.deepEqual(table.children.slice(0, 3).map(g => g.getAttribute('data-asset')), ['intel', 'apple', 'nvidia']);
        assert.equal(thSell.getAttribute('aria-sort'), 'descending');
        btnSell.fire('click');
        assert.deepEqual(table.children.slice(0, 3).map(g => g.getAttribute('data-asset')), ['nvidia', 'apple', 'intel']);
        assert.equal(thSell.getAttribute('aria-sort'), 'ascending');
        // Sort by capacity worst-first puts smallest (-1) first, then 10000, then 50000.
        btnCap.fire('click');
        assert.deepEqual(table.children.slice(0, 3).map(g => g.getAttribute('data-asset')), ['intel', 'apple', 'nvidia']);
        // Sort by asset A-Z.
        btnAsset.fire('click');
        assert.deepEqual(table.children.slice(0, 3).map(g => g.getAttribute('data-asset')), ['apple', 'intel', 'nvidia']);
        """
        desk_path = str(Path(__file__).parents[1] / "rwadesk" / "assets" / "desk.js")
        result = subprocess.run(["node", "-e", script, desk_path], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
