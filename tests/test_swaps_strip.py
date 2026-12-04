import contextlib
from html import unescape
import io
from pathlib import Path
import re
import tempfile
from unittest.mock import patch

from rwadesk import model, render, run
from rwadesk.common import utc_now, write_json
from tests.support import OfflineTest

SIG_A = "5xAbCdEf1234567890abcdefghijklmnopqrstuvwxyz1234567890ABCDEFGHIJKLMNOPQRSTUVWxYz9876"
SIG_B = "3mNpQrSt9876543210zyxwvutsrqponmlkjihgfedcba9876543210ZYXWVUTSRQPONMLKJIHGFEDCbA1234"
SIG_C = "7kLmNoPq4567890123abcdefghij0123456789klmnopqrstuv0123456789ABCDEFGHIJKLMNOPQwEr5678"


def make_fill(**overrides):
    base = {
        "signature": SIG_A,
        "block_time": "2026-12-04T15:30:05Z",
        "status": "graded",
        "side": "buy",
        "rwa_id": "nvidia",
        "symbol": "nvdax",
        "issuer": "xStocks",
        "mint": "MintNVDAx",
        "shares": 0.5,
        "usdc": 50.25,
        "price_per_share": 100.5,
        "reference_price": 100.0,
        "reference_venue_count": 9,
        "index_minutes_from_fill": -9.0,
        "cost_vs_index_pct": 0.005,
        "pool": "PoolNVDAxUsdc",
        "pool_before_price": 100.0,
        "pool_before_seconds": 5,
        "pool_after_price": 100.4,
        "pool_after_seconds": 3,
        "cost_vs_pool_before_pct": 0.005,
    }
    base.update(overrides)
    return base


def make_switch(**overrides):
    base = {
        "signature": SIG_C,
        "block_time": "2026-12-04T15:45:00Z",
        "status": "graded",
        "side": "switch",
        "rwa_id": "nvidia",
        "symbol": "nvdax",
        "issuer": "xStocks",
        "mint": "MintNVDAx",
        "shares": 1.0,
        "usdc": None,
        "reference_price": 100.0,
        "reference_venue_count": 9,
        "index_minutes_from_fill": -4.0,
        "to_symbol": "nvda",
        "to_issuer": "Backpack Securities",
        "to_mint": "MintNVDAb",
        "to_shares": 0.995,
        "cost_vs_index_pct": 0.005,
    }
    base.update(overrides)
    return base


class SwapsStripRenderTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.d = model.build(self.snapshot, self.universe)
        # Add an NVIDIA RWA entry for lead-sentence and filtering tests.
        self.nvidia_rwa = dict(self.d["rwas"][0], id="nvidia", name="NVIDIA", symbol="NVDA")
        self.d["rwas"] = [self.nvidia_rwa] + self.d["rwas"]
        self.nvidia_token = dict(self.d["tokens"][0], rwa_id="nvidia", asset="NVIDIA", symbol="nvdax", issuer="xStocks")
        self.d["tokens"] = [self.nvidia_token] + self.d["tokens"]

    def test_nvidia_sentence_and_one_two_three_issuer_forms(self):
        buy_x = make_fill(signature=SIG_A, issuer="xStocks")
        buy_b = make_fill(signature=SIG_B, symbol="nvda", issuer="Backpack Securities")
        buy_o = make_fill(signature=SIG_C, symbol="nvdao", issuer="Ondo")

        html_two = render.index_page(self.d, fills=[buy_x, buy_b])
        self.assertIn(
            "Real swaps through this page: NVIDIA from xStocks and from Backpack Securities, graded against CoinGecko's perp index.",
            html_two,
        )

        # Duplicate issuer stays deduplicated; one issuer uses "from X".
        html_one = render.index_page(self.d, fills=[buy_x, make_fill(signature=SIG_B, side="sell", issuer="xStocks")])
        self.assertIn(
            "Real swaps through this page: NVIDIA from xStocks, graded against CoinGecko's perp index.",
            html_one,
        )

        # Three issuers use "from X, from Y and from Z".
        html_three = render.index_page(self.d, fills=[buy_x, buy_b, buy_o])
        self.assertIn(
            "Real swaps through this page: NVIDIA from xStocks, from Backpack Securities and from Ondo, graded against CoinGecko's perp index.",
            html_three,
        )

        # Several assets joined with "; " and ending with one period.
        buy_acme = make_fill(signature=SIG_C, rwa_id="acme", symbol="acmx", issuer="Issuer A")
        html_multi = render.index_page(self.d, fills=[buy_x, buy_b, buy_acme])
        self.assertIn(
            "Real swaps through this page: NVIDIA from xStocks and from Backpack Securities; Acme from Issuer A, graded against CoinGecko's perp index.",
            html_multi,
        )

    def test_no_section_when_fills_none_empty_or_only_ungraded(self):
        ungraded = [
            {"signature": SIG_A, "status": "transaction failed", "rwa_id": "nvidia", "issuer": "xStocks"},
            {"signature": SIG_B, "status": "not graded", "rwa_id": "nvidia", "issuer": "xStocks"},
        ]
        for candidate in (None, [], ungraded):
            self.assertEqual(render.swaps_section(candidate), "")
            self.assertEqual(render.swaps_section(candidate, "nvidia"), "")
            self.assertNotIn('id="real-swaps"', render.index_page(self.d, fills=candidate))
            self.assertNotIn('id="real-swaps"', render.asset_page(self.d, self.nvidia_rwa, fills=candidate))
            self.assertNotIn("<h2>Real swaps</h2>", render.method_page(self.d, fills=candidate))

    def test_cost_accent_threshold_solscan_link_and_columns(self):
        high = make_fill(signature=SIG_A, cost_vs_index_pct=0.0101, pool_before_price=100.0, pool_before_seconds=5)
        low = make_fill(signature=SIG_B, cost_vs_index_pct=0.0099, pool_before_price=None, pool_before_seconds=None)
        beneficial = make_fill(signature=SIG_C, side="sell", cost_vs_index_pct=-0.02)

        section = render.swaps_section([high, low, beneficial], rwas=self.d["rwas"])
        self.assertIn('<section id="real-swaps"><h2>Real swaps through this page</h2>', section)
        self.assertIn('<span class="bad">+1.01%</span>', section)
        self.assertIn("<td>+0.99%</td>", section)
        self.assertNotIn('<span class="bad">+0.99%</span>', section)
        self.assertIn("<td>-2.00%</td>", section)
        self.assertNotIn('<span class="bad">-2.00%</span>', section)

        expected_short = f"{SIG_A[:8]}…{SIG_A[-8:]}"
        self.assertIn(
            f'<a class="code" href="https://solscan.io/tx/{SIG_A}" target="_blank" rel="noopener noreferrer">{expected_short}</a>',
            section,
        )
        self.assertIn("2026-12-04 15:30:05", section)
        self.assertIn("NVDAX · xStocks", section)
        self.assertIn("$50.25", section)
        self.assertIn("$100.50", section)
        self.assertIn("$100.00<small>9 venues · index time 9 min from the fill</small>", section)
        self.assertIn("$100.00<small>5 s before</small>", section)
        self.assertNotIn('<p class="sources">', section)
        page_html = render.index_page(self.d, fills=[high, low, beneficial])
        drawer = re.search(r'<dialog id="method-drawer".*?</dialog>', page_html, re.S)[0]
        for expected_src in (
            'Solana RPC getTransaction (fill)',
            'CoinGecko /derivatives perp index fetched right after each swap',
            'CoinGecko 1-second pool OHLCV in USDC (/onchain/networks/solana/pools/{pool}/ohlcv/second)',
        ):
            self.assertIn(expected_src, drawer)
        self.assertNotRegex(section, r"\b(?:NaN|None|null|undefined)\b")

    def test_switch_row_renders_arrow_and_dashes_for_missing_fields(self):
        sw = make_switch()
        section = render.swaps_section([sw], rwas=self.d["rwas"])
        self.assertIn("<td>switch</td>", section)
        self.assertIn("NVDAX · xStocks → NVDA · Backpack Securities", section)
        self.assertIn("<td>—</td><td>—</td>", section)  # USDC and Paid per share
        self.assertIn(
            "Real swaps through this page: NVIDIA from xStocks and from Backpack Securities, graded against CoinGecko's perp index.",
            section,
        )
        self.assertNotRegex(section, r"\b(?:NaN|None|null|undefined)\b")

    def test_escaped_symbol_and_fields_never_appear_raw(self):
        d = model.build(self.snapshot, self.universe)
        d["rwas"][0]["name"] = "<script>alert(1)</script>"
        bad_fill = make_fill(
            rwa_id=d["rwas"][0]["id"],
            symbol="<b>",
            issuer="<i>x</i>",
            side="switch",
            to_symbol="<u>",
            to_issuer="<em>y</em>",
            usdc=None,
            price_per_share=None,
            pool_before_price=None,
            pool_before_seconds=None,
        )
        html = render.index_page(d, fills=[bad_fill])
        visible = re.sub(r"<script\b.*?</script>", "", html, flags=re.S)
        for raw_tag in ("<b>", "<B>", "<i>", "<u>", "<U>", "<em>", "<script>alert(1)</script>"):
            self.assertNotIn(raw_tag, visible)
        self.assertIn("&lt;B&gt;", visible)
        self.assertIn("&lt;U&gt;", visible)
        self.assertIn("&lt;i&gt;x&lt;/i&gt;", visible)

    def test_placement_on_index_asset_and_method_and_cli_fills(self):
        fill_nvda = make_fill(rwa_id="nvidia")
        index_html = render.index_page(self.d, fills=[fill_nvda])
        kpi_pos = index_html.index('<div class="kpi">')
        swaps_pos = index_html.index('<section id="real-swaps">')
        tokens_pos = index_html.index('<section id="tokens">')
        self.assertLess(kpi_pos, swaps_pos)
        self.assertLess(swaps_pos, tokens_pos)

        nvda_html = render.asset_page(self.d, self.nvidia_rwa, fills=[fill_nvda])
        self.assertIn('<section id="real-swaps">', nvda_html)
        self.assertLess(nvda_html.index('<section id="real-swaps">'), nvda_html.index('<section id="swap-preview">'))

        acme_rwa = next(r for r in self.d["rwas"] if r["id"] == "acme")
        acme_html = render.asset_page(self.d, acme_rwa, fills=[fill_nvda])
        self.assertNotIn('id="real-swaps"', acme_html)

        method_html = render.method_page(self.d, fills=[fill_nvda])
        match = re.search(r"<section><h2>Real swaps</h2><p>(.*?)</p></section>", method_html)
        self.assertIsNotNone(match)
        self.assertEqual(
            unescape(match[1]),
            "Each swap made through the page is read from Solana by its signature. "
            "Shares use the mint multiplier in force at the block time. "
            "The fill is compared with the perp-index reference fetched right after the swap (its index time is shown) "
            "and with the token/USDC pool's last 1-second candle before the fill, priced in USDC.",
        )

        # CLI --fills flag reads {"fills": [...]} and renders all pages.
        with tempfile.TemporaryDirectory() as tmp:
            derived_path = Path(tmp) / "derived.json"
            fills_path = Path(tmp) / "fills.json"
            site_dir = Path(tmp) / "site"
            write_json(derived_path, self.d)
            write_json(fills_path, {"fills": [fill_nvda]})
            with contextlib.redirect_stdout(io.StringIO()):
                render.main(["--derived", str(derived_path), "--fills", str(fills_path), "--out", str(site_dir)])
            self.assertIn('id="real-swaps"', (site_dir / "index.html").read_text(encoding="utf-8"))
            self.assertIn('id="real-swaps"', (site_dir / "asset" / "nvidia.html").read_text(encoding="utf-8"))
            self.assertNotIn('id="real-swaps"', (site_dir / "asset" / "acme.html").read_text(encoding="utf-8"))
            self.assertIn("<h2>Real swaps</h2>", (site_dir / "method.html").read_text(encoding="utf-8"))

            site_plain = Path(tmp) / "site_plain"
            with contextlib.redirect_stdout(io.StringIO()):
                render.main(["--derived", str(derived_path), "--out", str(site_plain)])
            self.assertNotIn('id="real-swaps"', (site_plain / "index.html").read_text(encoding="utf-8"))
            self.assertNotIn("<h2>Real swaps</h2>", (site_plain / "method.html").read_text(encoding="utf-8"))


class RunFillsTests(OfflineTest):
    def run_with_fills_path(self, workdir, fills_path):
        write_json(workdir / "universe.json", dict(self.universe, built_at=utc_now()))
        buf = io.StringIO()
        with patch("rwadesk.run.fetch_snapshot", return_value=self.snapshot), \
                patch("rwadesk.run.FILLS_PATH", fills_path), \
                contextlib.redirect_stdout(buf):
            code = run.run(workdir, client=object())
        return code, buf.getvalue()

    def test_run_missing_fills_file_renders_without_section_or_warning(self):
        self.assertEqual(run.FILLS_PATH, Path(__file__).resolve().parents[1] / "docs" / "fills" / "fills.json")
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            code, out = self.run_with_fills_path(workdir, workdir / "does-not-exist.json")
            self.assertEqual(code, 0)
            self.assertNotIn("warning", out.lower())
            self.assertNotIn('id="real-swaps"', (workdir / "site" / "index.html").read_text(encoding="utf-8"))

    def test_run_valid_fills_file_passes_fills_to_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            fills_path = workdir / "fills.json"
            write_json(fills_path, {"fills": [make_fill(rwa_id="acme", symbol="acmx", issuer="Issuer A")]})
            code, out = self.run_with_fills_path(workdir, fills_path)
            self.assertEqual(code, 0)
            self.assertNotIn("warning", out.lower())
            self.assertIn('id="real-swaps"', (workdir / "site" / "index.html").read_text(encoding="utf-8"))
            self.assertIn('id="real-swaps"', (workdir / "site" / "asset" / "acme.html").read_text(encoding="utf-8"))

    def test_run_malformed_fills_file_warns_once_and_renders_without_fills(self):
        for payload in ("{not valid json", '{"wrong_key": []}', '{"fills": "not-a-list"}'):
            with self.subTest(payload=payload):
                with tempfile.TemporaryDirectory() as tmp:
                    workdir = Path(tmp)
                    fills_path = workdir / "fills.json"
                    fills_path.write_text(payload, encoding="utf-8")
                    code, out = self.run_with_fills_path(workdir, fills_path)
                    self.assertEqual(code, 0)
                    warnings = [line for line in out.splitlines() if "warning" in line.lower()]
                    self.assertEqual(len(warnings), 1, out)
                    self.assertNotIn('id="real-swaps"', (workdir / "site" / "index.html").read_text(encoding="utf-8"))
