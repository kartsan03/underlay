import ast
import contextlib
from html.parser import HTMLParser
import io
from pathlib import Path
import re
import subprocess
import tempfile

from rwadesk.common import read_json, write_json
from rwadesk.history import build_history, summarize
from rwadesk.model import build, main as model_main
from rwadesk.recheck import main as recheck_main, recheck
from rwadesk.render import CSS, THEME_JS, asset_page, badge, index_page, render
from tests.support import FIXTURES, OfflineTest, SECRET


class RecheckTests(OfflineTest):
    def test_pass_fixture(self):
        mismatches, checks = recheck(self.snapshot, self.universe, build(self.snapshot, self.universe))
        self.assertEqual(mismatches, [])
        self.assertGreater(checks, 100)

    def test_fail_changed_gap_and_headline_count(self):
        d = build(self.snapshot, self.universe)
        d["tokens"][0]["gap_pct"] += .0001
        d["headline"]["scope_n"] += 1
        mismatches, _ = recheck(self.snapshot, self.universe, d)
        self.assertEqual(len(mismatches), 2)
        self.assertIn("gap_pct", mismatches[0])
        self.assertIn("scope_n", mismatches[1])

    def test_fail_changed_reference_or_multiplier(self):
        d = build(self.snapshot, self.universe)
        d["rwas"][0]["reference"]["price"] = 101
        d["tokens"][0]["multiplier"] = 8
        mismatches, _ = recheck(self.snapshot, self.universe, d)
        self.assertEqual(len(mismatches), 2)

    def test_relative_tolerance_and_exact_counts(self):
        d = build(self.snapshot, self.universe)
        d["tokens"][0]["gap_pct"] *= 1 + .5e-9
        self.assertEqual(recheck(self.snapshot, self.universe, d)[0], [])
        d["headline"]["scope_n"] = float(d["headline"]["scope_n"])
        self.assertTrue(recheck(self.snapshot, self.universe, d)[0])

    def test_no_production_math_imports(self):
        source = (Path(__file__).parents[1]/"rwadesk/recheck.py").read_text()
        tree = ast.parse(source)
        imports = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertFalse(any(m and ("model" in m or "reference" in m) for m in imports))

    def test_model_and_recheck_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp)/"derived.json")
            with contextlib.redirect_stdout(io.StringIO()):
                model_main(["--snapshot", str(FIXTURES/"snapshot.json"), "--universe", str(FIXTURES/"universe.json"), "--out", path])
            args = ["--snapshot", str(FIXTURES/"snapshot.json"), "--universe", str(FIXTURES/"universe.json"), "--derived", path]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(recheck_main(args), 0)
            self.assertRegex(output.getvalue(), r"PASS recheck: \d+ checks, 0 mismatches")
            d = read_json(path)
            d["headline"]["over_1pct_n"] += 1
            write_json(path, d)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(recheck_main(args), 1)

    def test_recheck_exceptions_units_and_recorded_capacity(self):
        self.snapshot["mint_controls"]["MintA"]["scaled_ui_amount"]["multiplier"] = "8"
        self.snapshot["tokens"]["MintA"]["price_usd"] = "100"
        self.snapshot["exit_bisect"] = {"MintB": {"largest_sale_within_1pct_usd": 2000, "status": "bracket"}}
        self.assertEqual(recheck(self.snapshot, self.universe, build(self.snapshot, self.universe))[0], [])


class HistoryTests(OfflineTest):
    def test_summary_small_derived_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = summarize(build(self.snapshot, self.universe), tmp)
            self.assertEqual(set(row), {"fetched_at", "session", "scope_n", "over_1pct_n", "median_abs_gap", "p90_abs_gap",
                                        "sell_10k_over_1pct_n", "median_sell_10k_pct", "median_reference_age_min",
                                        "depth_known_n", "depth_10k_n", "depth_10k_confirmed_n"})
            self.assertEqual(len(list(Path(tmp).glob("*.json"))), 1)
            self.assertEqual(row["scope_n"], 2)

    def test_build_sorted_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = build(self.snapshot, self.universe)
            late = summarize(d, tmp)
            write_json(Path(tmp)/"duplicate.json", late)
            d["headline"]["fetched_at"] = "2026-12-03T11:25:01Z"
            summarize(d, tmp)
            history = build_history(tmp)
            self.assertEqual(len(history), 2)
            self.assertLess(history[0]["fetched_at"], history[1]["fetched_at"])
            self.assertEqual(history[1]["fetched_at"], late["fetched_at"])

    def test_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build_history(tmp), [])


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.table_depth, self.outside = [], 0, []
        self.script_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.script_depth += 1
        if tag == "table":
            self.table_depth += 1
        for key, value in attrs:
            if key in ("href", "src"):
                self.links.append(value)

    def handle_endtag(self, tag):
        if tag == "script":
            self.script_depth -= 1
        if tag == "table":
            self.table_depth -= 1

    def handle_data(self, text):
        if self.table_depth == 0 and not self.script_depth:
            self.outside.append(text)


class RenderTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = build(self.snapshot, self.universe)

    def test_every_page_attribution_sources_no_missing_literals_or_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            render(self.d, tmp)
            files = list(Path(tmp).rglob("*.html"))
            self.assertEqual(len(files), 6)
            for path in files:
                html = path.read_text()
                with self.subTest(page=path.name):
                    self.assertIn("Data provided by CoinGecko", html)
                    self.assertIn("On-chain data provided by GeckoTerminal", html)
                    self.assertIn("coingecko-lockup-dark-bg.svg", html)
                    self.assertIn("geckoterminal-lockup-light-bg.svg", html)
                    self.assertNotRegex(re.sub(r'<script\b.*?</script>', '', html, flags=re.S), r"\b(?:NaN|None|null|undefined)\b")
                    self.assertNotIn(SECRET, html)
                    self.assertNotIn('<p class="sources">', html)
                    self.assertIn('id="method-drawer"', html)
                    self.assertIn('class="hdr-logo"', html)
                    self.assertNotIn("Data: CoinGecko · GeckoTerminal", html)
                    self.assertNotRegex(html, r'<script[^>]+src="https?://')
                    parser = Links()
                    parser.feed(html)
                    if path.name == "index.html":
                        decision = re.search(r'<section id="decision">(.*?)</section>', html, re.S)[1]
                        self.assertIn("Issuer A", decision)
                    elif path.name != "audit.html":
                        self.assertNotIn("Issuer A", " ".join(parser.outside))

    def test_primary_equals_derived_and_per_share_value(self):
        html = index_page(self.d)
        self.assertIn('<span class="sec" id="primary">1 of 2</span>', html)
        self.assertIn("+2.00%", html)
        self.assertIn("$102.00", asset_page(self.d, self.d["rwas"][0]))
        self.assertIn("perp index median, not the exchange quote", html)
        self.assertIn("reserve ≥ $25k", html)
        self.assertIn("ladder estimate", html)
        self.assertIn("not comparable", html.lower())

    def test_asset_controls_expose_mint_and_program(self):
        html = asset_page(self.d, self.d["rwas"][0])
        self.assertIn('<small class="code">MintA</small>', html)
        self.assertIn('program: spl-token-2022', html)
        self.assertIn('On-chain multiplier', html)

    def test_all_local_links_and_assets_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            render(self.d, tmp)
            for path in Path(tmp).rglob("*.html"):
                parser = Links()
                parser.feed(path.read_text())
                for link in parser.links:
                    if not link.startswith(("http", "#")):
                        self.assertTrue((path.parent/link).exists(), (path, link))

    def test_rules_and_mobile_scrolling(self):
        self.assertEqual(set(re.findall(r"--t-\w+:(\d+)px", CSS)), {"12", "14", "20", "64"})
        self.assertNotRegex(CSS, r"(?:gradient|box-shadow|border-radius:[1-9])")
        self.assertIn("--accent:#f2ff66", CSS)
        self.assertIn("overflow-x:auto", CSS)
        self.assertIn("max-width:700px", CSS)
        self.assertIn("font-size:var(--t-primary)", CSS)
        self.assertIn("Space+Grotesk:wght@400;500", index_page(self.d))

    def test_empty_missing_controls_and_escape(self):
        self.d["tokens"][0]["symbol"] = '<script>alert("x")</script>'
        html = index_page(self.d)
        self.assertIn("&lt;SCRIPT&gt;", html)
        self.assertNotIn('<script>alert', html)
        empty = build({"fetched_at": self.snapshot["fetched_at"]}, self.universe)
        html = index_page(empty)
        self.assertIn("0 of 0", html)
        self.assertNotRegex(re.sub(r'<script\b.*?</script>', '', html, flags=re.S), r"\b(?:NaN|None|null|undefined)\b")

    def test_history_strip_and_closed_bands(self):
        h = self.d["headline"]
        history = [{k: h[k] for k in ("fetched_at", "session", "scope_n", "sell_10k_over_1pct_n", "median_sell_10k_pct")}]
        from rwadesk.render import method_page
        idx_html = index_page(self.d, history)
        self.assertNotIn("Headline count by snapshot", idx_html)
        self.assertNotIn('id="history-chart"', idx_html)
        html = method_page(self.d, history=history)
        self.assertIn("Headline count by snapshot", html)
        self.assertIn('class="closed"', html)
        self.assertIn("midpoint boundaries", html)
        self.assertNotRegex(re.sub(r'<script\b.*?</script>', '', html, flags=re.S), r"\b(?:NaN|None|null|undefined)\b")

    def test_theme_toggle_behaviour(self):
        setup = """
        const handlers = {}, root = {dataset: {theme: 'dark'}};
        global.document = {documentElement: root,
          getElementById: () => ({addEventListener: (key, fn) => {handlers[key] = fn;}}),
          addEventListener: (key, fn) => {handlers[key] = fn;}};
        """
        assertions = """
        handlers.keydown({key:'t',target:{tagName:'DIV'}});
        if(root.dataset.theme !== 'light') throw Error('t did not toggle');
        handlers.keydown({key:'t',ctrlKey:true,target:{tagName:'DIV'}});
        if(root.dataset.theme !== 'light') throw Error('shortcut intercepted');
        handlers.click();
        if(root.dataset.theme !== 'dark') throw Error('button did not toggle');
        """
        result = subprocess.run(["node", "-e", setup + THEME_JS + assertions], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_beneficial_quote_cost_is_not_accented(self):
        self.assertNotIn('class="bad"', badge(-.02, absolute=False))
        self.assertIn('class="bad"', badge(.02, absolute=False))
        self.assertIn('class="bad"', badge(-.02))  # gap strip flags either direction

    def test_rerender_removes_stale_asset_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            render(self.d, tmp)
            self.assertTrue((Path(tmp)/"asset/gold.html").exists())
            for token in self.d["tokens"]:
                if token["rwa_id"] == "gold":
                    token["tradeable"] = False
            render(self.d, tmp)
            self.assertFalse((Path(tmp)/"asset/gold.html").exists())
