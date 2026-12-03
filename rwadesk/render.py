"""Static Rails UI. Receives derived values only, never raw API responses."""

import argparse
from html import escape
from pathlib import Path
import re
import shutil

from . import PRODUCT_NAME
from .common import number, read_json, timestamp

ASSETS = Path(__file__).parent / "assets"
GOOGLE_FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500&family=Space+Mono:wght@400&display=swap" rel="stylesheet">'
)

# Token, typography, theme, scroll-table, and attribution approach copied from LTVProof.
# Owner's supplied Rails rules take precedence: primary stays 64px on phones too.
CSS = """:root{--bg:#000000;--surface:#0b0b0b;--line:rgba(255,255,255,.2);--ink:#ffffff;--ink-2:#b2b2b2;--accent:#f2ff66;--accent-ink:#191314;--t-meta:12px;--t-base:14px;--t-secondary:20px;--t-primary:64px}
html[data-theme=light]{--bg:#ffffff;--surface:#f4f4f4;--line:rgba(0,0,0,.18);--ink:#000000;--ink-2:#4a4a4a}
*{box-sizing:border-box;border-radius:0}
html,body{margin:0;padding:0;background:var(--bg);color:var(--ink);font:400 var(--t-base)/1.5 'Space Grotesk',system-ui,sans-serif;font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
a{color:inherit;text-underline-offset:3px}a:hover{text-decoration:underline}
h1,h2,h3,strong,b,th{font-weight:500}h1,h2,h3{font-size:var(--t-secondary);margin:0 0 16px}
p{margin:8px 0}.meta,.sources{font-size:var(--t-meta);color:var(--ink-2)}.muted{color:var(--ink-2)}
.wrap{max-width:1440px;margin:auto;padding:0 24px}.topbar{border-bottom:1px solid var(--line)}
.header-line{min-height:48px;display:flex;align-items:center;justify-content:space-between;gap:12px 24px;flex-wrap:wrap;padding-top:10px;padding-bottom:10px}
nav{display:flex;align-items:center;gap:20px}button{font:inherit;color:var(--ink-2);background:var(--bg);border:0;padding:4px;cursor:pointer}
.kpi{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;margin:32px 0 24px}.primary{font-size:var(--t-primary);font-weight:500;line-height:1;letter-spacing:-.02em;white-space:nowrap;margin-bottom:12px}
.scope{max-width:66ch;color:var(--ink-2)}.secondaries{display:flex;flex-wrap:wrap;gap:16px 28px}.metric{display:flex;flex-direction:column;text-decoration:none}.sec{font-size:var(--t-secondary);font-weight:500}
section{margin:28px 0 36px}.scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}table{width:100%;border-collapse:collapse;font-size:var(--t-base)}
th{text-align:left;color:var(--ink-2);background:var(--surface);white-space:nowrap}th,td{border-bottom:1px solid var(--line);padding:10px 12px;vertical-align:top}
th:first-child,td:first-child{padding-left:0}td{min-width:108px}td:first-child{min-width:152px}.numeric{white-space:nowrap}td small{display:block;font-size:var(--t-meta);color:var(--ink-2)}
.sources{margin:10px 0 0}.bad{background:var(--accent);color:var(--accent-ink);padding:1px 4px}.code{font:400 var(--t-meta)/1.5 'Space Mono',monospace;overflow-wrap:anywhere}
.strip{display:block;width:100%;height:auto;color:var(--ink);overflow:visible}.axis,.tick,.history-line{stroke:var(--line);stroke-width:1}.point{fill:var(--ink)}.problem{fill:var(--accent)}.closed{fill:var(--surface)}.strip text{fill:var(--ink-2);font:400 var(--t-meta) 'Space Grotesk',sans-serif}.history-line{fill:none;stroke:var(--ink)}
.method{max-width:88ch}.method section{border-top:1px solid var(--line);padding-top:20px}.method h2{font-size:var(--t-secondary)}
footer{border-top:1px solid var(--line);padding:24px 0;margin-top:48px}.attribution{display:flex;align-items:center;gap:24px;flex-wrap:wrap}.attr-item{display:inline-flex;align-items:center;gap:10px;color:var(--ink-2);text-decoration:none}.attr-item img{height:22px;width:auto;filter:grayscale(1)}.logo-dark{display:block}.logo-light{display:none}html[data-theme=light] .logo-dark{display:none}html[data-theme=light] .logo-light{display:block}
:focus-visible{outline:1px solid var(--ink);outline-offset:3px}
@media(max-width:700px){.wrap{padding:0 16px}.header-line{padding-top:12px;padding-bottom:12px;align-items:flex-start}.kpi{flex-direction:column;align-items:flex-start;gap:20px}.secondaries{gap:16px 24px}.primary{font-size:var(--t-primary)}.strip{min-width:1000px}.strip-wrap{overflow-x:auto}.attribution{align-items:flex-start;flex-direction:column}td{padding:10px}}
"""

THEME_JS = """(() => {
  const root = document.documentElement;
  const toggle = () => { root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light'; };
  document.getElementById('theme-toggle').addEventListener('click', toggle);
  document.addEventListener('keydown', event => {
    if (event.key.toLowerCase() === 't' && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName) && !event.target.isContentEditable) toggle();
  });
})();
"""

SOURCES = {
    "identity": "Token, issuer, asset: CoinGecko /rwas/{id}?tokens=true",
    "reference": "Reference: CoinGecko /derivatives index, median of venues",
    "price": "Price, reserve, volume: CoinGecko /onchain/networks/solana/tokens/multi",
    "depth": "Depth: CoinGecko /coins/{id}/tickers?depth=true, ±2% per pool summed",
    "fills": "Fills and sale capacity: Jupiter quote API, cost vs reference",
    "controls": "Controls and multiplier: Solana RPC getMultipleAccounts mint account",
    "gap": "Gap: onchain tokens/multi price ÷ mint multiplier ÷ /derivatives reference − 1",
    "hedge": "Index, price, basis, raw funding, open interest, trade age: CoinGecko /derivatives",
}


def esc(value):
    return escape("—" if value is None else str(value), quote=True)


def money(value):
    value = number(value)
    return "—" if value is None else f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"


def pct(value, signed=True):
    value = number(value)
    return "—" if value is None else format(value * 100, "+.2f" if signed else ".2f") + "%"


def raw(value):
    value = number(value)
    return "—" if value is None else f"{value:,.6g}"


def badge(value, absolute=True):
    label = pct(value)
    problem = value is not None and (abs(value) if absolute else value) > .01 + 1e-12
    return f'<span class="bad">{label}</span>' if problem else label


def slug(value):
    # RWA ids are not trusted filesystem paths.
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)


def table(headers, rows, sources, empty="No observations in this snapshot"):
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headers)}">{esc(empty)}</td></tr>'
    return ('<div class="scroll" tabindex="0" role="region" aria-label="Scrollable data table"><table><thead><tr>'
            + "".join(f"<th scope=\"col\">{esc(h)}</th>" for h in headers)
            + "</tr></thead><tbody>" + body + '</tbody></table></div><p class="sources">Sources: '
            + esc(" · ".join(SOURCES[s] for s in sources)) + "</p>")


def footer(prefix, fetched_at):
    # Attribution lines and light/dark lockups copied from LTVProof.
    items = []
    for brand, url, line in (("coingecko", "https://www.coingecko.com/en/api", "Data provided by CoinGecko"),
                             ("geckoterminal", "https://www.geckoterminal.com", "On-chain data provided by GeckoTerminal")):
        name = "CoinGecko" if brand == "coingecko" else "GeckoTerminal"
        items.append(f'<a class="attr-item" href="{url}" target="_blank" rel="noopener noreferrer">'
                     f'<img class="logo-dark" src="{prefix}assets/{brand}-lockup-dark-bg.svg" alt="{name}" height="22">'
                     f'<img class="logo-light" src="{prefix}assets/{brand}-lockup-light-bg.svg" alt="{name}" height="22">'
                     f'<span>{line}</span></a>')
    return '<footer><div class="wrap meta"><div class="attribution">' + "".join(items) + "</div>" \
        + f'<p>Snapshot {esc(fetched_at)} · Derived data only · <a href="{prefix}method.html">Method</a></p></div></footer>'


def page(title, body, derived, prefix=""):
    h = derived["headline"]
    stamp = esc(derived["fetched_at"].replace("T", " ").replace("Z", " UTC"))
    return (f'<!doctype html><html lang="en" data-theme="dark"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} · {PRODUCT_NAME}</title>'
            f'{GOOGLE_FONTS_LINK}<link rel="stylesheet" href="{prefix}assets/style.css"></head><body>'
            '<header class="topbar"><div class="wrap header-line meta"><nav>'
            f'<a href="{prefix}index.html">{PRODUCT_NAME}</a><a href="{prefix}method.html">Method</a></nav>'
            f'<span>{stamp} · {esc(h["session"]["label"])}</span>'
            '<span>Data: CoinGecko · GeckoTerminal</span><button id="theme-toggle" type="button">Theme (t)</button>'
            f'</div></header><main class="wrap">{body}</main>{footer(prefix, derived["fetched_at"])}'
            f'<script src="{prefix}assets/theme.js" defer></script></body></html>')


def gap_strip(tokens):
    dots = []
    for i, t in enumerate(sorted(tokens, key=lambda x: x["gap_pct"])):
        gap = t["gap_pct"]
        x = 40 + (min(.03, max(-.03, gap)) + .03) / .06 * 920
        y = 30 + (i % 5) * 9
        cls = "problem" if abs(gap) > .01 + 1e-12 else "point"
        title = f'<title>{esc(t["symbol"])} · {pct(gap)}' + (" · clipped at axis limit" if abs(gap) > .03 else "") + "</title>"
        shape = (f'<path class="{cls}" d="M{x-4},{y+4} L{x+4},{y+4} L{x},{y-4} Z">{title}</path>'
                 if abs(gap) > .03 else f'<circle class="{cls}" cx="{x:.3f}" cy="{y}" r="3">{title}</circle>')
        dots.append(f'<a href="asset/{slug(t["rwa_id"])}.html">{shape}</a>')
    ticks = "".join(f'<line class="tick" x1="{x}" x2="{x}" y1="74" y2="80"/><text x="{x}" y="99" text-anchor="middle">{label}</text>'
                    for x, label in ((40, "−3%"), (346.67, "−1%"), (500, "0%"), (653.33, "+1%"), (960, "+3%")))
    return ('<section aria-label="Gap distribution"><div class="strip-wrap"><svg class="strip" viewBox="0 0 1000 108" role="img" aria-label="One dot per in-scope token, gap from minus 3 to plus 3 percent">'
            '<line class="axis" x1="40" x2="960" y1="74" y2="74"/>' + ticks + "".join(dots)
            + '</svg></div><p class="sources">Sources: ' + esc(SOURCES["gap"])
            + ' · One dot per in-scope token · Triangles mark clipped values · Accent: |gap| &gt; 1%</p></section>')


def history_strip(history):
    if not history:
        return ""
    history = sorted(history, key=lambda r: r["fetched_at"])
    times = [timestamp(r["fetched_at"]).timestamp() for r in history]
    span = times[-1] - times[0]
    xs = [40 + (t - times[0]) / span * 920 if span else 500 for t in times]
    maximum = max(1, max(r["over_1pct_n"] for r in history))
    ys = [76 - 50 * r["over_1pct_n"] / maximum for r in history]
    bands, dots = [], []
    for i, row in enumerate(history):
        left = (xs[i - 1] + xs[i]) / 2 if i else 40
        right = (xs[i] + xs[i + 1]) / 2 if i + 1 < len(xs) else 960
        if row["session"]["state"] == "closed":
            bands.append(f'<rect class="closed" x="{left:.3f}" y="15" width="{right-left:.3f}" height="63"/>')
        cls = "problem" if row["over_1pct_n"] > 0 else "point"
        dots.append(f'<circle class="{cls}" cx="{xs[i]:.3f}" cy="{ys[i]:.3f}" r="3"><title>'
                    f'{esc(row["fetched_at"])} · {row["over_1pct_n"]} of {row["scope_n"]}</title></circle>')
    points = " ".join(f"{x:.3f},{y:.3f}" for x, y in zip(xs, ys))
    return ('<section><h2>Over 1% by snapshot</h2><div class="strip-wrap"><svg class="strip" viewBox="0 0 1000 108" role="img" aria-label="Historical over-one-percent token count; shaded bands mark closed US sessions">'
            + "".join(bands) + f'<polyline class="history-line" points="{points}"/>' + "".join(dots)
            + f'<text x="40" y="99">{esc(history[0]["fetched_at"])}</text><text x="960" y="99" text-anchor="end">{esc(history[-1]["fetched_at"])}</text>'
            '</svg></div><p class="sources">Sources: historical derived snapshots · ' + esc(SOURCES["gap"])
            + ' · Shaded bands: observed closed sessions, midpoint boundaries · Snapshot scopes may differ</p></section>')


def short_controls(t):
    c = t["controls"]
    if c.get("status") != "ok":
        return "unknown"
    labels = [label for key, label in (("freeze_authority", "freeze"), ("permanent_delegate", "delegate"),
              ("pausable", "pause"), ("transfer_hook", "hook"), ("transfer_fee", "fee"), ("mint_authority", "mint")) if c.get(key)]
    if c.get("default_account_state") == "frozen":
        labels.append("starts frozen")
    return " · ".join(labels) if labels else "no controls reported"


def capacity_label(t):
    c = t["sale_capacity"]
    value = c["largest_sale_within_1pct_usd"]
    if c["status"] in ("under $1k", "below first rung"):
        return esc(c["status"])
    if value is None:
        return "—"
    label = ("≥ " if c["status"] == "at least" else "") + money(value)
    bound = f' · &lt; {money(c["upper_usd"])} bound' if c.get("upper_usd") is not None else ""
    return label + f'<small>{esc(c["method"])}{bound}</small>'


def fill_label(t, side):
    value = t[f"{side}_10k_cost_pct"]
    if value is not None:
        return badge(value, absolute=False)
    quote = next((q for q in t["ladder"] if q["side"] == side and q["size_usd"] == 10000), None)
    return esc(quote["status"]) if quote else "—"


def index_page(d, history=None):
    h = d["headline"]
    metric = f'{h["over_1pct_n"]} of {h["scope_n"]}'
    time_label = d["fetched_at"].replace("T", " ").replace("Z", " UTC")
    scope = (f'tokenized stocks, ETFs and gold on Solana more than 1% from the reference · reserve ≥ $25k · '
             f'{time_label} · US market {h["session"]["state"]}')
    metrics = [
        (pct(h["median_gap"]), "Median gap", "tokens"),
        (money(h["median_largest_sale_within_1pct_usd"]), "Median sale within 1%", "tokens"),
        (str(h["issuer_pairs_apart_n"]), "Assets with issuer gaps >0.5%", "tokens"),
        (str(h["not_comparable_n"]), "Not comparable · tradeable", "not-comparable"),
    ]
    secondaries = "".join(f'<a class="metric" href="#{anchor}"><span class="sec">{esc(value)}</span><span class="meta">{esc(label)}</span></a>'
                          for value, label, anchor in metrics)
    body = f'<div class="kpi"><div><div class="primary" id="primary">{metric}</div><div class="scope">{esc(scope)}</div></div><div class="secondaries">{secondaries}</div></div>'
    body += ('<p class="meta">Reference: perp index median, not the exchange quote · Fresh venues only · '
             'Volume &gt; 0 · Reference quality: ok or single venue</p>'
             f'<p class="sources">Sources: {esc(SOURCES["gap"])} · Scope: {esc(SOURCES["price"])} · US session: supplied calendar</p>'
             f'<p class="meta">Gap p10 / p90: {pct(h["p10_gap"])} / {pct(h["p90_gap"])} · '
             f'Sale median: {h["sale_capacity_n"]} numeric capacities, including estimates and lower bounds · '
             f'{h["sale_under_1k_n"]} under $1k excluded · Jupiter quote API</p>')
    if d.get("notes", {}).get("partial_snapshot"):
        body += '<p><span class="bad">Partial snapshot · fetch stopped at the call cap</span></p>'
    body += gap_strip([t for t in d["tokens"] if t["in_scope"]])
    body += history_strip(history)
    rows = []
    for t in sorted([t for t in d["tokens"] if t["tradeable"] and t["comparable"]], key=lambda t: -abs(t["gap_pct"])):
        link = f'asset/{slug(t["rwa_id"])}.html'
        token = f'<a href="{link}">{esc(t["symbol"])}<small>{esc(t["issuer"])}</small></a>'
        token += '<small>in headline scope</small>' if t["in_scope"] else '<small>outside headline scope</small>'
        share_price = money(t["per_share_price"]) + ('<small>source applies multiplier</small>' if t["multiplier_flag"] else "")
        rows.append([token, esc(t["asset"]), share_price,
                     money(t["reference_price"]) + f'<small>{t["reference_venue_count"]} venues · {esc(t["reference_quality"])}</small>',
                     badge(t["gap_pct"]), money(t["depth"]["down_usd"]) + ('<small>partial pool coverage</small>'
                     if t["depth"]["down_usd"] is not None and not t["depth"].get("complete") else ""), fill_label(t, "sell"), capacity_label(t),
                     fill_label(t, "buy"), esc(short_controls(t))])
    body += '<section id="tokens"><h2>Tradeable · comparable</h2>' + table(
        ["Token / issuer", "Asset", "Per-share price", "Reference", "Gap", "Depth −2% · CG", "Sell $10k cost", "Sale within 1%", "Buy $10k cost", "Controls"],
        rows, ["identity", "price", "reference", "gap", "depth", "fills", "controls"]) + '</section>'
    rows = [[f'<a href="asset/{slug(t["rwa_id"])}.html">{esc(t["symbol"])}</a>', esc(t["issuer"]),
             raw(t["raw_ratio"]), raw(t["ratio"]), esc(t["not_comparable_reason"])]
            for t in d["tokens"] if t["tradeable"] and not t["comparable"]]
    body += '<section id="not-comparable"><h2>Not comparable · tradeable</h2>' + table(
        ["Token", "Issuer", "Raw price / reference", "After conversion", "Reason"], rows,
        ["identity", "price", "reference", "controls"]) + '</section>'
    return page("Snapshot", body, d)


def control_details(c):
    if c.get("status") != "ok":
        return "unknown · mint account unavailable or unparsed"
    pieces = list(c.get("controls") or [])
    for key in ("program", "default_account_state"):
        if c.get(key):
            pieces.append(key.replace("_", " ") + ": " + str(c[key]))
    if c.get("confidential_transfer"):
        pieces.append("confidential transfer extension present")
    for key in ("mint_authority", "freeze_authority", "permanent_delegate", "mint_close_authority"):
        if c.get(key):
            pieces.append(key.replace("_", " ") + ": " + str(c[key]))
    for key in ("pausable", "transfer_fee", "transfer_hook", "scaled_ui_amount"):
        value = c.get(key)
        if isinstance(value, dict):
            pieces.append(key.replace("_", " ") + ": " + ", ".join(f"{k.replace('_', ' ')}={v}" for k, v in value.items() if v is not None))
    return " · ".join(pieces) or "no controls reported"


def asset_page(d, rwa):
    tokens = [t for t in d["tokens"] if t["rwa_id"] == rwa["id"] and t["tradeable"]]
    ref, comp, hedge = rwa["reference"], rwa["comparison"], rwa["hedge"]
    body = f'<section><h1>{esc(rwa["name"])}</h1><p class="meta">{esc(rwa["session"]["label"])} · {esc(SOURCES["identity"])}</p>'
    body += f'<div class="primary">{money(ref["price"])}</div><p class="scope">Perp index median · {ref["venue_count"]} venues · {esc(ref["quality"])} · interquartile spread {pct(ref.get("venue_iqr"), False)} · full range {pct(ref["venue_spread"], False)}</p>'
    body += f'<p class="sources">Sources: {esc(SOURCES["reference"])}</p></section>'
    rows = [[esc(t["symbol"]), esc(t["issuer"]), money(t["per_share_price"]), badge(t["gap_pct"]),
             fill_label(t, "buy"), fill_label(t, "sell"), esc(t["not_comparable_reason"]) if not t["comparable"] else "comparable"] for t in tokens]
    body += '<section><h2>Issuer comparison</h2>' + table(["Token", "Issuer", "Per-share price", "Gap", "Buy $10k cost", "Sell $10k cost", "Units"], rows,
                                                       ["identity", "price", "reference", "fills", "controls"])
    # Issuer names stay exclusively in table data cells.
    best_buy, best_sell = comp["cheapest_buy_10k"], comp["best_sell_10k"]
    rows = [["Gap spread between issuers", pct(comp["gap_spread"], False), "—"],
            ["Cheapest buy · $10k", pct(best_buy["buy_10k_cost_pct"]) if best_buy else "—", esc(best_buy["issuer"]) if best_buy else "—"],
            ["Best sell · $10k", pct(best_sell["sell_10k_cost_pct"]) if best_sell else "—", esc(best_sell["issuer"]) if best_sell else "—"]]
    body += table(["Measure", "Value", "Issuer"], rows, ["gap", "fills", "identity"]) + '</section>'
    body += ('<section><h2>Reference venues and hedge</h2>'
             f'<p>Open interest: {money(hedge["total_open_interest_usd"])} · Median basis: {raw(hedge["median_basis"])}</p>'
             f'<p class="sources">Sources: {esc(SOURCES["hedge"])} · Kept venues only · '
             + ("Open interest complete" if hedge["open_interest_complete"] else "Open interest partially reported") + '</p>')
    rows = [[esc(v["market"]) + f'<small>{esc(v["symbol"])}</small>', money(v["index"]), money(v["price"]),
             raw(v["basis"]), esc(v["funding_rate"]), money(v["open_interest"]),
             f'{v["age_seconds"] / 3600:.2f} h' if v["age_seconds"] is not None else "—", esc(v["reason"])]
            for v in ref["kept"] + ref["dropped"]]
    body += table(["Venue / contract", "Index", "Price", "Basis · raw", "Funding · as reported", "Open interest", "Age", "Disposition"],
                  rows, ["hedge"]) + '</section>'
    rows = []
    for t in tokens:
        for q in t["ladder"]:
            rows.append([esc(t["symbol"]), esc(q["side"]), money(q["size_usd"]) + ('<small>bisection</small>' if q.get("refine") else ""), raw(q["shares"]), money(q["cash_usd"]),
                         badge(q["cost_pct"], absolute=False), esc(q["status"])])
    body += '<section><h2>Jupiter ladder</h2>' + table(["Token", "Side", "Nominal size", "Shares", "USDC", "Cost vs reference", "Route"],
                                                     rows, ["fills", "reference", "controls"]) + '</section>'
    rows = [[esc(t["symbol"]) + f'<small class="code">{esc(t["mint"])}</small>', capacity_label(t), esc(t["multiplier"]), esc(t["share_multiplier"]),
             esc(t["multiplier_flag"]) if t["multiplier_flag"] else "raw price ÷ multiplier",
             esc(short_controls(t)), f'<span class="code">{esc(control_details(t["controls"]))}</span>'] for t in tokens]
    body += '<section><h2>Controls and share conversion</h2>' + table(
        ["Token / mint", "Sale within 1%", "On-chain multiplier", "Fill multiplier", "Price rule", "Flags", "Mint controls"], rows,
        ["controls", "fills"]) + '</section>'
    rows = [[esc(t["symbol"]), esc(p["market"]), esc(p["target"]), money(p["down_usd"]), money(p["up_usd"])]
            for t in tokens for p in t["depth"]["pools"]]
    body += '<section><h2>CoinGecko pool depth</h2>' + table(["Token", "Pool venue", "Paired token", "Down 2%", "Up 2%"], rows, ["depth"]) + '</section>'
    return page(rwa["name"], body, d, "../")


def method_page(d):
    sections = [
        ("Reference", "The reference is the median of perpetual-contract indexes from CoinGecko /derivatives, rather than the exchange quote. An index is distinct from a perp's traded price. It provides a cross-venue reference when no exchange price is supplied by the RWA endpoints; it does not prove that the index follows the listed share while its market is closed."),
        ("Filters and quality", "Keep perpetuals with no expiry, a positive index and a trade in the preceding two hours. Exclude symbols containing a token symbol of the asset (upper case, letters and digits only, trailing token-symbol digits stripped, at least four characters, different from the asset symbol). Use one contract per named venue: freshest trade, then highest open interest. Drop indexes more than 5% from the first median, then recompute. Quality is ok with at least two venues whose middle half (interquartile range) spans at most 1% of the reference; a single venue needs at least $1 million open interest. Other references are weak. Hedge totals include kept venues only."),
        ("Shares and comparability", "Solana RPC getMultipleAccounts reads the mint's ScaledUiAmount multiplier. Divide the raw-token price from CoinGecko onchain tokens/multi by that multiplier. Raw token amounts in fills become shares using the same effective multiplier. If dividing leaves a gap beyond 10% while the original price is within 10%, retain the original price, use an effective fill multiplier of one, and flag that the price source already applies the multiplier. An unavailable or malformed multiplier is unknown. Pre-IPO tokens have no exchange price. Gold ratios near 1 / 31.1035 indicate grams rather than troy ounces. Remaining gaps beyond ±10% are not comparable; near-integer ratios are labelled as possible splits or ratios, without claiming the cause."),
        ("Scope", "A tradeable token has a positive price and at least $5,000 reserve. The headline includes stocks, ETFs and gold with at least $25,000 reserve, positive 24-hour volume, comparable units, and reference quality ok or single venue. Exclusion counts cover tradeable tokens. The main table also includes comparable tradeable tokens outside the headline scope. Gaps are per-share price / reference − 1. Quantiles interpolate linearly at (n − 1) × percentile. Issuer gap spread uses headline-scope tokens of different issuers (thin pools carry stale prices); its headline counts assets whose spread exceeds 0.5%."),
        ("Depth and fills", "CoinGecko /coins/{id}/tickers?depth=true reports the cost to move each pool ±2%. Sum only mint-matched Solana DEX rows without stale or anomaly flags. Missing depth stays unknown. This sum approximates what a router finds; cross-token pools can overlap and do not guarantee additive executable depth. Jupiter quote API fills verify size-specific costs: sell cost = 1 − USDC proceeds / (shares sold × reference); buy cost = USDC paid / (shares bought × reference) − 1. Quotes are point-in-time routes, not executed trades. USDC is treated as one US dollar; fees outside a quote and transaction costs are excluded."),
        ("Sale capacity", "The largest sale within 1% uses the first crossing of a sell cost above 1%, treating a missing route as a limit. Recorded bisection returns the largest passing quoted size and an upper bound, using at most five extra quotes. Without it, interpolate successful ladder costs linearly in dollar size and label the result ladder estimate. A failed route supplies a bound only. A passing highest rung is a lower bound, displayed with ≥. If the $1,000 rung fails, show under $1k. The median uses available numeric capacities, including estimates and lower bounds, with the sample count shown; under-$1k and missing capacities are excluded."),
        ("Session", "Stocks and ETFs use America/New_York, 09:30–16:00 weekdays, with the supplied holidays and 13:00 early closes. The calendar covers November 2026 through January 2027 only. Outside that window the session is unknown. Gold is n/a. While the US market is closed the perp index may move on its own. A snapshot measures a gap at one time; it does not establish that gaps widen during closed sessions. History bands mark observed closed-session samples using midpoint boundaries, not exact session transitions."),
        ("Funding and controls", "Funding rates and basis are shown exactly in the reporting venue's units from CoinGecko /derivatives. Funding intervals differ and are unknown here; funding is never annualised. Mint controls report issuer powers found by Solana RPC, without judging the asset. Unknown controls are never treated as absent."),
        ("Data boundary", "Pages and history contain derived results and current-snapshot display values only. Raw API responses and credentials stay outside the published site. No page uses a live API key. The independent recheck replays reference, conversion, gap, scope and headline arithmetic from the private snapshot without importing the production model or reference module."),
    ]
    body = '<section><h1>Method</h1></section><div class="method">' + "".join(
        f'<section><h2>{esc(title)}</h2><p>{esc(text)}</p></section>' for title, text in sections) + '</div>'
    return page("Method", body, d)


def render(derived, out, history=None):
    out = Path(out)
    (out / "asset").mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    # Only tradeable assets have public drill-downs. Both index tables link here.
    ids = {t["rwa_id"] for t in derived["tokens"] if t["tradeable"]}
    wanted = {slug(r["id"]) + ".html" for r in derived["rwas"] if r["id"] in ids}
    for old in (out / "asset").glob("*.html"):
        if old.name not in wanted:
            old.unlink()
    (out / "index.html").write_text(index_page(derived, history), encoding="utf-8")
    (out / "method.html").write_text(method_page(derived), encoding="utf-8")
    for rwa in derived["rwas"]:
        if rwa["id"] in ids:
            (out / "asset" / (slug(rwa["id"]) + ".html")).write_text(asset_page(derived, rwa), encoding="utf-8")
    (out / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out / "assets" / "theme.js").write_text(THEME_JS, encoding="utf-8")
    for path in ASSETS.glob("*.svg"):
        shutil.copyfile(path, out / "assets" / path.name)
    return out.resolve()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--derived", required=True)
    parser.add_argument("--history")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    result = render(read_json(args.derived), args.out, read_json(args.history) if args.history else None)
    print(f"Render: {result}")


if __name__ == "__main__":
    main()
