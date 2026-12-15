"""Static Rails UI. Receives derived values only, never raw API responses."""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
from html import escape, unescape
import json
from pathlib import Path
import re
import shutil

from . import PRODUCT_NAME
from .calendar import market_session
from .common import number, read_json, timestamp, write_json

ASSETS = Path(__file__).parent / "assets"
_LOAD_FILLS = object()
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
h1,h2,h3,strong,b,th{font-weight:500}h1,h2,h3{font-size:var(--t-secondary);margin:0 0 12px}
p{margin:8px 0}.meta{font-size:var(--t-meta);color:var(--ink-2)}.muted{color:var(--ink-2)}
.wrap{max-width:1440px;margin:auto;padding:0 24px;overflow-wrap:break-word}.topbar{border-bottom:1px solid var(--line)}
.header-line{min-height:44px;display:flex;align-items:center;justify-content:space-between;gap:8px 14px;flex-wrap:wrap;padding-top:8px;padding-bottom:8px}
nav{display:flex;align-items:center;gap:16px;flex-wrap:wrap}button,input,select{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);padding:4px 8px;max-width:100%}button{cursor:pointer}button:disabled{color:var(--ink-2);cursor:default}[hidden]{display:none!important}
.wrap,.header-line>*,.kpi>*,.secondaries,.metric{min-width:0}
.hdr-wallet{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}.hdr-wallet input{width:13em;min-width:0;padding:3px 6px}.hdr-wallet button,.hdr-wallet select,.header-line button{padding:3px 8px;white-space:nowrap}
.hdr-logos{display:inline-flex;align-items:center;gap:10px}.hdr-logo{display:inline-flex;align-items:center}.hdr-logo img{height:16px;width:auto;filter:grayscale(1)}
.wallet-controls,.swap-inputs{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.wallet-controls input{width:26em;min-width:0}.swap-panel{border-top:1px solid var(--line);padding:12px 0;margin-top:12px}.swap-panel label{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.swap-panel input{width:12em}.swap-panel p{white-space:normal}.swap-host{min-width:0}
.kpi{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;margin:18px 0 14px}.primary{font-size:var(--t-primary);font-weight:500;line-height:1;letter-spacing:-.02em;white-space:nowrap;margin-bottom:8px}
.scope{max-width:78ch;color:var(--ink-2);line-height:1.4}.kpi .meta{margin:4px 0 0}.secondaries{display:flex;flex-wrap:wrap;gap:16px 24px;flex-shrink:0}.metric{display:flex;flex-direction:column;text-decoration:none;max-width:26ch}.sec{font-size:var(--t-secondary);font-weight:500;line-height:1.2}
section{margin:20px 0 28px}#tokens{margin-top:14px}.table-bar{display:flex;align-items:flex-end;justify-content:space-between;gap:10px 24px;flex-wrap:wrap;margin-bottom:10px}.table-bar h2{margin:0}.table-bar .meta{margin:2px 0 0}.table-bar input{width:24em;max-width:100%}
.scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}table{width:100%;border-collapse:collapse;font-size:var(--t-base)}
th{text-align:left;color:var(--ink-2);background:var(--surface);white-space:nowrap}th,td{border-bottom:1px solid var(--line);padding:7px 10px;vertical-align:top}
th:first-child,td:first-child{padding-left:0}td{min-width:76px;overflow-wrap:break-word}td:first-child{min-width:148px}.numeric{white-space:nowrap}td small{display:block;font-size:var(--t-meta);color:var(--ink-2)}td span.bad{white-space:nowrap}
th .sort-btn{border:0;background:transparent;padding:0;color:inherit;font:inherit;text-align:left;white-space:nowrap}th[aria-sort=ascending] .sort-btn::after{content:" ↑"}th[aria-sort=descending] .sort-btn::after{content:" ↓"}
tr.group-head td{background:var(--surface);padding:7px 10px;border-top:1px solid var(--line)}tr.group-head td:first-child{padding-left:0}.group-meta{display:flex;align-items:baseline;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}.group-asset{display:inline-flex;align-items:baseline;gap:12px;flex-wrap:wrap}.group-ref small{display:inline;margin-left:6px}
details{border-top:1px solid var(--line);padding-top:12px}summary{cursor:pointer;font-size:var(--t-secondary);font-weight:500;padding:2px 0}details[open]>summary{margin-bottom:12px}
.bad{background:var(--accent);color:var(--accent-ink);padding:1px 4px}.source-cell{overflow-wrap:anywhere}.code{font:400 var(--t-meta)/1.5 'Space Mono',monospace;overflow-wrap:anywhere}
.strip.phone-strip{display:none}.strip{display:block;width:100%;height:auto;color:var(--ink);overflow:visible}.axis,.tick,.history-line{stroke:var(--line);stroke-width:1}.point{fill:var(--ink)}.problem{fill:var(--accent)}html[data-theme=light] .problem{stroke:var(--ink);stroke-width:1}.closed{fill:var(--surface)}.strip text{fill:var(--ink-2);font:400 var(--t-meta) 'Space Grotesk',sans-serif}.strip .row-label{fill:var(--ink);font:500 var(--t-meta) 'Space Grotesk',sans-serif}.strip .dot-label{fill:var(--ink);font:400 var(--t-meta) 'Space Grotesk',sans-serif}.history-line{fill:none;stroke:var(--ink)}
.drawer{position:fixed;inset:0 0 0 auto;margin:0;width:min(600px,100vw);height:100vh;max-height:100vh;max-width:100vw;background:var(--bg);color:var(--ink);border:0;border-left:1px solid var(--line);padding:20px 24px;overflow-y:auto}.drawer::backdrop{background:rgba(0,0,0,.65)}.drawer-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding-bottom:12px;border-bottom:1px solid var(--line);margin-bottom:16px}.drawer-head h2{margin:0}.drawer-medians{display:flex;flex-wrap:wrap;gap:12px 28px;margin:12px 0 16px;padding:12px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}.drawer table td:first-child{min-width:140px}
.method{max-width:88ch}.method section{border-top:1px solid var(--line);padding-top:20px}.method h2{font-size:var(--t-secondary)}
footer{border-top:1px solid var(--line);padding:24px 0;margin-top:48px}.attribution{display:flex;align-items:center;gap:24px;flex-wrap:wrap}.attr-item{display:inline-flex;align-items:center;gap:10px;color:var(--ink-2);text-decoration:none}.attr-item img{height:22px;width:auto;filter:grayscale(1)}.logo-dark{display:block}.logo-light{display:none}html[data-theme=light] .logo-dark{display:none}html[data-theme=light] .logo-light{display:block}
:focus-visible{outline:1px solid var(--ink);outline-offset:3px}
@media(max-width:700px){.wrap{padding:0 16px}.header-line{padding-top:8px;padding-bottom:8px;gap:6px 10px;align-items:center}.header-line>*{max-width:100%}.header-line nav{order:1}.header-line #drawer-open{order:2}.header-line #theme-toggle{order:3}.hdr-wallet{order:4;width:100%}.hdr-wallet input{flex:1 1 90px;width:auto}.hdr-stamp{order:5}.hdr-logos{order:6}.kpi{flex-direction:column;align-items:stretch;gap:12px;margin:14px 0}.secondaries{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px}.secondaries .metric{max-width:none}.secondaries .metric:last-child{grid-column:1/-1}.primary{font-size:var(--t-primary);white-space:normal;overflow-wrap:break-word;margin-bottom:6px}.table-bar{flex-direction:column;align-items:stretch}.table-bar input{width:100%}.strip-wrap{min-width:0}.attribution{align-items:flex-start;flex-direction:column}td{padding:8px}}
@media(max-width:599px){.strip.desktop-strip{display:none}.strip.phone-strip{display:block}}
@media(max-width:599px){#desk-table th:nth-child(2),#desk-table td:nth-child(2),#desk-table th:nth-child(5),#desk-table td:nth-child(5),#desk-table th:nth-child(7),#desk-table td:nth-child(7),#desk-table th:nth-child(8),#desk-table td:nth-child(8),#desk-table th:nth-child(9),#desk-table td:nth-child(9),#desk-table th:nth-child(10),#desk-table td:nth-child(10){display:none}#desk-table th,#desk-table td{padding:7px 6px}#desk-table .sort-btn{white-space:normal}#desk-table .group-asset,#desk-table .group-ref{display:block}#desk-table .group-ref small{display:block;white-space:normal}#desk-table{table-layout:fixed;width:100%}#desk-table th:nth-child(1){width:34%}#desk-table th:nth-child(3),#desk-table th:nth-child(4){width:19%}#desk-table th:nth-child(6){width:28%}}
"""

CSS += """
#decision{margin:14px 0 12px}.decision-controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:8px 0 12px}.decision-controls label{white-space:nowrap}.decision-controls input[type=number]{width:9em}.decision-controls [aria-pressed=true]{border-bottom-color:var(--ink)}.decision-result{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}.decision-result .primary{margin:0}.decision-row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 16px;padding:8px 0;border-top:1px solid var(--line)}.decision-row>span{min-width:0}.decision-row small{font-size:var(--t-meta);color:var(--ink-2)}.kpi .secondaries{flex:1;display:grid;grid-template-columns:2fr 1fr 1fr}.kpi .metric{max-width:none}#decision-market{margin:8px 0 12px;display:table}#audit-table th,#audit-table td{white-space:nowrap}
@media(max-width:700px){.decision-controls{align-items:stretch}.decision-controls>input{width:100%}.decision-controls>label{white-space:normal}.decision-row{display:grid;grid-template-columns:1fr 1fr}.decision-row>span:first-child{grid-column:1/-1}.kpi .secondaries{grid-template-columns:1fr}.kpi .metric:last-child{grid-column:auto}}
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

# Kept as readable source; wallet.js embedded inline so file:// works without modules or a server.
WALLET_JS = (ASSETS / "wallet.js").read_text(encoding="utf-8")
DESK_JS = (ASSETS / "desk.js").read_text(encoding="utf-8")

SOURCES = {
    "identity": "Token, issuer, asset: CoinGecko /rwas/{id}?tokens=true",
    "reference": "Reference: CoinGecko /derivatives index, median of venues",
    "price": "Price, reserve, volume: CoinGecko /onchain/networks/solana/tokens/multi",
    "depth": "Depth: CoinGecko /coins/{id}/tickers?depth=true, ±2% per pool summed",
    "fills": "Sell $1k, sell $10k, buy $10k, round trip $10k and sale capacity: Jupiter quote API, cost measured against the CoinGecko /derivatives index",
    "controls": "Controls and multiplier: Solana RPC getMultipleAccounts mint account",
    "gap": "Last trade vs reference: CoinGecko /onchain/networks/solana/tokens/multi price ÷ mint multiplier ÷ /derivatives reference − 1",
    "hedge": "Index, price, basis, raw funding, open interest, trade age: CoinGecko /derivatives",
    "real_fill": "Solana RPC getTransaction (fill)",
    "real_index": "CoinGecko /derivatives perp index fetched right after each swap",
    "real_pool": "CoinGecko 1-second pool OHLCV in USDC (/onchain/networks/solana/pools/{pool}/ohlcv/second)",
}

SOURCE_LABELS = {
    "real_fill": "Real swap fill",
    "real_index": "Real swap CoinGecko index",
    "real_pool": "Real swap pool trade",
}


def esc(value):
    return escape("—" if value is None else str(value), quote=True)


def symbol(value):
    return esc(str(value).upper() if value is not None else None)


def money(value):
    value = number(value)
    return "—" if value is None else f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"


def pct(value, signed=True):
    value = number(value)
    return "—" if value is None else format(value * 100, "+.2f" if signed else ".2f") + "%"


def raw(value):
    value = number(value)
    if value is None:
        return "—"
    digits = 3 if 0 < abs(value) < .0001 else 6
    return format(Decimal(format(value, f".{digits}g")), "f")


def cost_pct(value):
    value = number(value)
    return ("over +100%" if value > 0 else "over −100%") if value is not None and abs(value) > 1 else pct(value)


def badge(value, absolute=True):
    label = pct(value) if absolute else cost_pct(value)
    problem = value is not None and (abs(value) if absolute else value) > .01 + 1e-12
    return f'<span class="bad">{label}</span>' if problem else label


def slug(value):
    # RWA ids are not trusted filesystem paths.
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)


def table(headers, rows, empty="No observations in this snapshot"):
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headers)}">{esc(empty)}</td></tr>'
    return ('<div class="scroll" tabindex="0" role="region" aria-label="Scrollable data table"><table><thead><tr>'
            + "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
            + "</tr></thead><tbody>" + body + "</tbody></table></div>")


def header_logos(prefix):
    items = []
    for brand, url, name in (("coingecko", "https://www.coingecko.com/en/api", "CoinGecko"),
                             ("geckoterminal", "https://www.geckoterminal.com", "GeckoTerminal")):
        items.append(f'<a class="hdr-logo" href="{url}" target="_blank" rel="noopener noreferrer">'
                     f'<img class="logo-dark" src="{prefix}assets/{brand}-lockup-dark-bg.svg" alt="{name}" height="16">'
                     f'<img class="logo-light" src="{prefix}assets/{brand}-lockup-light-bg.svg" alt="{name}" height="16"></a>')
    return '<span class="hdr-logos">' + "".join(items) + '</span>'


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


def reference_meta_line(d):
    h = d["headline"]
    age = h.get("median_reference_age_min")
    age_label = f", median {age:.0f} min old" if age is not None else ""
    window = d.get("quote_window")
    quotes_label = (f' · Jupiter quotes {timestamp(window["start"]):%H:%M}–{timestamp(window["end"]):%H:%M} UTC'
                    if window else "")
    skew = h.get("median_quote_index_skew_min")
    skew_label = (f' · quotes a median {skew:.0f} min from the index time (90th percentile {h["p90_quote_index_skew_min"]:.0f} min)'
                  if skew is not None and h.get("p90_quote_index_skew_min") is not None else "")
    return (f'<p class="meta">Reference: perp index median, not the exchange quote{age_label}{quotes_label}{skew_label} · Fresh venues only · '
            'reserve ≥ $25k · Volume &gt; 0 · Reference quality: ok or single venue · Medians exclude missing values'
            + (f' · Median CoinGecko depth −2% {esc(money(h["median_depth_down_usd"]))}' if "depth_10k_n" in h else "") + '</p>')


def source_rows(keys, extra=None):
    rows = []
    for key in dict.fromkeys(keys):
        text = SOURCES[key]
        if ": " in text and key not in SOURCE_LABELS:
            col, src = text.split(": ", 1)
            rows.append([esc(col), f'<span class="source-cell">{esc(src)}</span>'])
        else:
            rows.append([esc(SOURCE_LABELS.get(key, key)), f'<span class="source-cell">{esc(text)}</span>'])
    for col, src in (extra or ()):
        rows.append([esc(col), f'<span class="source-cell">{esc(src)}</span>'])
    return rows


def method_drawer(d, sources, prefix="", extra_sources=None):
    h = d["headline"]
    medians = (
        '<div class="drawer-medians">'
        f'<div class="metric"><span class="sec">{esc(pct(h["median_sell_10k_pct"], False))}</span><span class="meta">Median sell $10k cost</span></div>'
        f'<div class="metric"><span class="sec">{esc(pct(h["median_buy_10k_pct"], False))}</span><span class="meta">Median buy $10k cost</span></div>'
        f'<div class="metric"><span class="sec">{esc(pct(h["median_round_trip_10k_pct"], False))}</span><span class="meta">Median round trip $10k</span></div>'
        '</div>'
    )
    return ('<dialog id="method-drawer" class="drawer" aria-label="Method and sources">'
            '<div class="drawer-head"><h2>Method &amp; sources</h2>'
            '<button id="drawer-close" type="button">Close</button></div>'
            + reference_meta_line(d)
            + medians
            + '<p class="meta">Your address goes from your browser to Jupiter\'s API only; nothing is stored.</p>'
            + table(["Column", "Source"], source_rows(sources, extra_sources))
            + f'<p><a href="{prefix}method.html">Full method</a> · <a href="{prefix}audit.html">Run audit</a></p></dialog>')


def header_wallet_controls():
    return ('<div class="hdr-wallet">'
            '<select id="wallet-select" aria-label="Wallet" hidden></select>'
            '<button id="wallet-connect" type="button">Connect wallet</button>'
            '<input id="holdings-address" type="text" placeholder="Solana address" aria-label="Solana address" spellcheck="false" autocomplete="off">'
            '<button id="holdings-lookup" type="button">Look up</button></div>')


def _page_title(title):
    return PRODUCT_NAME if title in ("", "Snapshot", PRODUCT_NAME) else f"{title} · {PRODUCT_NAME}"


def page(title, body, derived, prefix="", wallet=False, sources=(), extra_sources=None, live=False):
    h = derived["headline"]
    stamp = esc(derived["fetched_at"].replace("T", " ").replace("Z", " UTC"))
    drawer = method_drawer(derived, sources, prefix, extra_sources)
    noscript = ('<noscript><style>#method-drawer{display:block;position:static;width:100%;height:auto;'
                'max-height:none;border-left:0;border-top:1px solid var(--line);margin-top:24px}</style></noscript>')
    return (f'<!doctype html><html lang="en" data-theme="dark"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(_page_title(title))}</title>'
            f'<link rel="icon" type="image/svg+xml" href="{prefix}assets/favicon.svg">'
            f'{GOOGLE_FONTS_LINK}<link rel="stylesheet" href="{prefix}assets/style.css">{noscript}</head><body>'
            '<header class="topbar"><div class="wrap header-line meta"><nav>'
            f'<a href="{prefix}index.html">{PRODUCT_NAME}</a><a href="{prefix}method.html">Method</a></nav>'
            f'<span class="hdr-stamp">{stamp} · {esc(h["session"]["label"])}</span>'
            '<button id="drawer-open" type="button">Method &amp; sources</button>'
            + (header_wallet_controls() if wallet else '')
            + header_logos(prefix)
            + '<button id="theme-toggle" type="button">Theme (t)</button>'
            f'</div></header><main class="wrap">{body}</main>{drawer}{footer(prefix, derived["fetched_at"])}'
            f'<script src="{prefix}assets/theme.js" defer></script>'
            f'<script src="{prefix}assets/desk.js" defer></script>'
            + (f'<script src="{prefix}assets/live.js" defer></script>' if live else '')
            + ('<script id="wallet-script">' + WALLET_JS + '</script>' if wallet else '') + '</body></html>')


def group_reserve(tokens):
    return sum((number(t.get("reserve_usd")) or 0) for t in tokens)


def group_depth(tokens):
    return sum((number((t.get("depth") or {}).get("down_usd")) or 0) for t in tokens)


def group_assets(tokens):
    by_rwa = {}
    for t in tokens:
        by_rwa.setdefault(t["rwa_id"], []).append(t)
    groups = []
    for rid, ts in by_rwa.items():
        ordered = sorted(ts, key=lambda t: (t["sell_10k_cost_pct"] is None,
                                            t["sell_10k_cost_pct"] if t["sell_10k_cost_pct"] is not None else 0,
                                            str(t["symbol"]).upper(), t["issuer"]))
        groups.append((rid, ordered))
    groups.sort(key=lambda item: (-group_reserve(item[1]), -group_depth(item[1]),
                                  item[1][0]["asset"].lower(), item[0]))
    return groups


def _place_labels(items, left_bound, right_bound, char_w, gap=6):
    placed = []
    for x, text in items:
        w = len(text) * char_w
        lx = min(max(left_bound, x - w / 2), max(left_bound, right_bound - w))
        placed.append([lx, w, text, x])
    for j in range(1, len(placed)):
        min_lx = placed[j - 1][0] + placed[j - 1][1] + gap
        if placed[j][0] < min_lx:
            placed[j][0] = min_lx
    if placed and placed[-1][0] + placed[-1][1] > right_bound:
        placed[-1][0] = max(left_bound, right_bound - placed[-1][1])
        for j in range(len(placed) - 2, -1, -1):
            max_lx = placed[j + 1][0] - gap - placed[j][1]
            if placed[j][0] > max_lx:
                placed[j][0] = max(left_bound, max_lx)
    return placed


def issuer_comparison(tokens, rwas=None):
    scoped = [t for t in tokens if t.get("in_scope")]
    groups = [(rid, ts) for rid, ts in group_assets(scoped) if len(ts) >= 2][:12]
    if not groups:
        return ""
    rwa_symbols = {r["id"]: r.get("symbol") for r in (rwas or [])}
    views = []
    for width, left, right, row_h, char_w, phone, cls in (
        (1200, 220, 1170, 52, 7.4, False, "desktop-strip"),
        (343, 56, 329, 52, 7.2, True, "phone-strip"),
    ):
        top, bottom = 20, 26
        height = top + len(groups) * row_h + bottom
        grid_top, grid_bottom = top - 6, top + len(groups) * row_h - 4
        ticks = []
        for value in (0, 1, 3, 5):
            tx = left + value / 5 * (right - left)
            ticks.append(f'<line class="tick" x1="{tx:.2f}" x2="{tx:.2f}" y1="{grid_top}" y2="{grid_bottom}"/>')
            ticks.append(f'<text x="{tx:.2f}" y="{height - 6}" text-anchor="middle">{value}%</text>')
        rows_svg = []
        for idx, (rid, ts) in enumerate(groups):
            y_mid = top + idx * row_h + row_h / 2
            asset = ts[0]["asset"]
            short = rwa_symbols.get(rid)
            if phone:
                label = (str(short) if short else asset[:6]).upper()
            else:
                label = asset if len(asset) <= 27 else asset[:26] + "…"
            href = f'asset/{slug(rid)}.html'
            rows_svg.append(f'<a href="{href}"><text class="row-label" x="0" y="{y_mid + 4:.1f}">{esc(label)}</text></a>')
            rows_svg.append(f'<line class="axis" x1="{left}" x2="{right}" y1="{y_mid:.1f}" y2="{y_mid:.1f}"/>')
            xs = []
            for t in ts:
                cost = t["sell_10k_cost_pct"]
                xs.append(left + min(.05, max(0, cost if cost is not None else .05)) / .05 * (right - left))
            side_items = {0: [], 1: []}
            for i, (t, x) in enumerate(zip(ts, xs)):
                cost = t["sell_10k_cost_pct"]
                clipped = cost is None or cost > .05
                close = (i > 0 and abs(x - xs[i - 1]) < 7) or (i + 1 < len(xs) and abs(xs[i + 1] - x) < 7)
                y_dot = y_mid - 3 if close and i % 2 == 0 else y_mid + 3 if close else y_mid
                problem = cost is None or cost > .01 + 1e-12
                dot_cls = "problem" if problem else "point"
                sym_text = str(t["symbol"]).upper()
                title = (f'<title>{esc(sym_text)} · Sell $10k cost '
                         + (cost_pct(cost) if cost is not None else "no $10k route")
                         + (" · clipped at axis limit" if clipped or cost is not None and cost < 0 else "") + '</title>')
                shape = (f'<path class="{dot_cls}" d="M{x - 4:.2f},{y_dot + 4:.1f} L{x + 4:.2f},{y_dot + 4:.1f} L{x:.2f},{y_dot - 4:.1f} Z">{title}</path>'
                         if clipped else f'<circle class="{dot_cls}" cx="{x:.2f}" cy="{y_dot:.1f}" r="3.5">{title}</circle>')
                rows_svg.append(f'<a href="{href}">{shape}</a>')
                side_items[i % 2].append((x, sym_text))
            for side, y_text in ((0, y_mid - 11), (1, y_mid + 20)):
                for lx, _w, sym_text, _x in _place_labels(side_items[side], left, width - 2, char_w):
                    rows_svg.append(f'<a href="{href}"><text class="dot-label" x="{lx:.2f}" y="{y_text:.1f}">{esc(sym_text)}</text></a>')
        views.append(
            f'<svg class="strip {cls}" viewBox="0 0 {width} {height}" role="img" '
            'aria-label="Sell $10k cost by issuer, 0 to 5 percent; one marker per issuer token">'
            + "".join(ticks) + "".join(rows_svg) + '</svg>'
        )
    return ('<section id="issuer-comparison"><h2>Sell $10k cost by issuer</h2>'
            '<p class="meta">Assets with 2+ issuers · largest DEX reserve first · triangle &gt; 5% or no route</p>'
            '<div class="strip-wrap">' + "".join(views) + '</div></section>')


def history_strip(history):
    history = sorted([r for r in history or [] if r.get("sell_10k_over_1pct_n") is not None], key=lambda r: r["fetched_at"])
    if not history:
        return ""
    times = [timestamp(r["fetched_at"]).timestamp() for r in history]
    span = times[-1] - times[0]
    minimum = min(r["sell_10k_over_1pct_n"] for r in history)
    maximum = max(r["sell_10k_over_1pct_n"] for r in history)
    views = []
    for width, height, cls in ((1000, 108, "desktop-strip"), (360, 180, "phone-strip")):
        left, right = 40, width - 48
        xs = [left + (t - times[0]) / span * (right - left) if span else width / 2 for t in times]
        ys = [height - 34 - (height - 60) * (r["sell_10k_over_1pct_n"] - minimum) / (maximum - minimum)
              if maximum > minimum else (height - 8) / 2 for r in history]
        bands, dots = [], []
        for i, row in enumerate(history):
            start = (xs[i - 1] + xs[i]) / 2 if i else left
            end = (xs[i] + xs[i + 1]) / 2 if i + 1 < len(xs) else right
            if row["session"]["state"] == "closed":
                bands.append(f'<rect class="closed" x="{start:.2f}" y="15" width="{end - start:.2f}" height="{height - 47}"/>')
            dot_cls = "problem" if row["sell_10k_over_1pct_n"] > 0 else "point"
            dots.append(f'<circle class="{dot_cls}" cx="{xs[i]:.2f}" cy="{ys[i]:.2f}" r="3"><title>'
                        f'{esc(row["fetched_at"])} · {row["sell_10k_over_1pct_n"]} of {row["scope_n"]}</title></circle>')
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in zip(xs, ys))
        labels = (f'<text x="{left - 8}" y="{height - 34}" text-anchor="end" aria-label="Minimum count">{minimum}</text>'
                  f'<text x="{left - 8}" y="26" text-anchor="end" aria-label="Maximum count">{maximum}</text>'
                  if maximum > minimum else
                  f'<text x="{left - 8}" y="{ys[0]:.2f}" text-anchor="end" aria-label="Minimum and maximum count">{minimum}</text>')
        labels += (f'<text x="{xs[-1] + 8:.2f}" y="{ys[-1]:.2f}" aria-label="Latest count">'
                   f'{history[-1]["sell_10k_over_1pct_n"]}</text>')
        # Dates only on the axis; exact timestamps are in the marker tooltips.
        views.append(f'<svg class="strip {cls}" viewBox="0 0 {width} {height}" role="img" aria-label="Historical sell $10k over-one-percent count; shaded bands mark closed US sessions">'
                     + "".join(bands) + f'<polyline class="history-line" points="{points}"/>' + "".join(dots) + labels
                     + f'<text x="{left}" y="{height - 9}">{esc(history[0]["fetched_at"][:10])}</text>'
                     + f'<text x="{right}" y="{height - 9}" text-anchor="end">{esc(history[-1]["fetched_at"][:10])}</text></svg>')
    return ('<section id="history-chart"><h2>Headline count by snapshot</h2><div class="strip-wrap">' + "".join(views)
            + '</div></section>')


def short_controls(t):
    c = t["controls"]
    if c.get("status") != "ok":
        return "unknown"
    labels = [label for key, label in (("freeze_authority", "freeze"), ("permanent_delegate", "delegate"),
              ("pausable", "pause"), ("transfer_hook", "hook"), ("transfer_fee", "fee"), ("mint_authority", "mint")) if c.get(key)]
    if c.get("default_account_state") == "frozen":
        labels.append("starts frozen")
    return " · ".join(labels) if labels else "no controls reported"


def short_multiplier(t):
    m = number(t.get("multiplier"))
    if m is None or abs(m - 1) <= 1e-9:
        return "—"
    formatted = f"{m:.4f}".rstrip("0").rstrip(".")
    return "×" + (raw(m) if formatted == "1" else formatted)


def capacity_label(t):
    c = t["sale_capacity"]
    value = c["largest_sale_within_1pct_usd"]
    if c["status"] in ("under $1k", "below first rung"):
        return '<span class="bad">under $1k</span>' if c["status"] == "under $1k" else esc(c["status"])
    if value is None:
        return "—"
    label = ("≥ " if c["status"] == "at least" else "") + money(value)
    bound = f' · &lt; {money(c["upper_usd"])} bound' if c.get("upper_usd") is not None else ""
    return label + f'<small>{esc(c["method"])}{bound}</small>'


def fill_label(t, side, size=10000):
    quote = next((q for q in t["ladder"] if q["side"] == side and q["size_usd"] == size), None)
    value = t[f"{side}_10k_cost_pct"] if size == 10000 else quote["cost_pct"] if quote else None
    if value is not None:
        return badge(value, absolute=False)
    if side == "sell" and size == 10000 and t["in_scope"]:
        return '<span class="bad" title="no $10k route">no route</span>'
    if quote and quote["status"] == "no route at this size":
        return '<span class="bad" title="no route at this size">no route</span>'
    return esc(quote["status"]) if quote else "—"


def token_records(d):
    """Explicit public allowlist: derived token facts, never venue rows or credentials."""
    fields = ("mint", "symbol", "issuer", "asset", "rwa_id", "decimals", "share_multiplier",
              "per_share_price", "reference_price", "gap_pct", "comparable", "in_scope", "session", "alt_reference")
    result, by_asset = [], {}
    for t in d["tokens"]:
        by_asset.setdefault(t["rwa_id"], []).append(t)
    for t in d["tokens"]:
        if not t["tradeable"]:
            result.append({**{k: t[k] for k in ("mint", "symbol", "issuer", "asset", "rwa_id")}, "tradeable": False})
            continue
        others = [o for o in by_asset[t["rwa_id"]] if o["issuer"] != t["issuer"]
                  and o["tradeable"] and o["comparable"] and t["comparable"] and (
                      o["gap_pct"] < t["gap_pct"] or
                      o["buy_10k_cost_pct"] is not None and t["buy_10k_cost_pct"] is not None
                      and o["buy_10k_cost_pct"] < t["buy_10k_cost_pct"])]
        cheaper = min(others, key=lambda o: (o["buy_10k_cost_pct"] if o["buy_10k_cost_pct"] is not None
                                           else float("inf"), o["gap_pct"]), default=None)
        result.append({**{k: t.get(k) for k in fields}, "fetched_at": d["fetched_at"],
                       "ladder": [{k: q[k] for k in ("side", "size_usd", "status", "cost_pct")}
                                  for q in t["ladder"] if q["side"] == "sell"],
                       "sale_capacity": t["sale_capacity"],
                       "controls": {"status": t["controls"].get("status"),
                                    "flags": list(dict.fromkeys(short_controls(t).split(" · ")
                                        + list(t["controls"].get("controls") or [])))},
                       "cheaper_issuer": {k: cheaper[k] for k in
                           ("mint", "symbol", "issuer", "gap_pct", "buy_10k_cost_pct")} if cheaper else None})
    return result


def token_json(d):
    # A token label can contain </script>. HTML escaping would break JSON parsing.
    return json.dumps(token_records(d), ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def tokens_data(d, src=None):
    return ('<script type="application/json" id="tokens-data">' + ("" if src else token_json(d)) + '</script>'
            + (f'<script src="{esc(src)}"></script>' if src else ""))


def holdings_panel():
    # Dynamic rows use the same table wrapper and typography as snapshot rows.
    html = table(["Token / issuer", "Shares", "Value at reference", "Last trade vs reference", "Sell now", "Sale within 1%",
                  "Controls", "Cheaper issuer", "Swap"], [],
                 empty="Look up an address or connect a wallet")
    return ('<section id="your-holdings" hidden><h2>Your holdings</h2>'
            '<p id="wallet-status" role="status" aria-live="polite"></p>'
            + html.replace('<tbody>', '<tbody id="holdings-body">')
            + '<p id="holdings-other"></p></section>')


def outside_reason(t):
    return " · ".join(label for condition, label in (
        (t["reserve_usd"] < 25000 if "reserve_usd" in t else t.get("reserve_band") == "$5k-$25k", "reserve under $25k"),
        (t["volume_24h_usd"] <= 0 if "volume_24h_usd" in t else t.get("traded_24h") is False, "no trades in 24 h"),
        (t["reference_quality"] not in ("ok", "single venue"), "reference weak"),
        ((t.get("quote_index_skew_min") or 0) > 30, "quotes over 30 min from the index time"),
        ((t.get("reference_age_min") or 0) > 60, "index over 60 min old")) if condition)


def headline_range(history, fetched_at):
    now = timestamp(fetched_at).timestamp()
    rows = [r for r in history or [] if r.get("sell_10k_over_1pct_n") is not None
            and 0 <= now - timestamp(r["fetched_at"]).timestamp() <= 86400]
    if len(rows) < 2:
        return ""
    def span(key):
        lo, hi = min(r[key] for r in rows), max(r[key] for r in rows)
        return str(lo) if lo == hi else f"{lo}–{hi}"
    return f'<p class="meta">Last 24 h: {span("sell_10k_over_1pct_n")} of {span("scope_n")} ({len(rows)} runs)</p>'


def _graded_fills(fills, rwa_id=None):
    return [f for f in (fills or []) if isinstance(f, dict) and f.get("status") == "graded"
            and (rwa_id is None or f.get("rwa_id") == rwa_id)]


def swaps_section(fills, rwa_id=None, rwas=None):
    prefix = "../" if rwa_id else ""
    graded = _graded_fills(fills, rwa_id)
    if not graded:
        return ""
    names = rwas if isinstance(rwas, dict) else {r["id"]: r.get("name") or r["id"] for r in (rwas or [])}
    by_asset = {}
    for f in graded:
        rid = f.get("rwa_id")
        issuers = by_asset.setdefault(rid, [])
        for iss in (f.get("issuer"), f.get("to_issuer") if f.get("side") == "switch" else None):
            if iss and iss not in issuers:
                issuers.append(iss)
    clauses = []
    for rid, issuers in by_asset.items():
        name = esc(names.get(rid, rid))
        parts = [f"from {esc(i)}" for i in issuers]
        if not parts:
            clauses.append(name)
        elif len(parts) == 1:
            clauses.append(f"{name} {parts[0]}")
        else:
            clauses.append(f'{name} {", ".join(parts[:-1])} and {parts[-1]}')
    lead = f"<p>Real swaps through this page: {'; '.join(clauses)}, graded against CoinGecko's perp index.</p>"
    rows = []
    for f in graded:
        bt = f.get("block_time")
        if bt is None:
            time_cell = "—"
        else:
            try:
                time_cell = esc(timestamp(bt).strftime("%Y-%m-%d %H:%M:%S"))
            except (ValueError, TypeError, OSError):
                time_cell = esc(bt)
        side = f.get("side")
        if side == "switch":
            token_cell = (f'{symbol(f.get("symbol"))} · {esc(f.get("issuer"))} → '
                          f'{symbol(f.get("to_symbol"))} · {esc(f.get("to_issuer"))}')
        else:
            token_cell = f'{symbol(f.get("symbol"))} · {esc(f.get("issuer"))}'
        venues = number(f.get("reference_venue_count"))
        mins = number(f.get("index_minutes_from_fill"))
        index_meta = []
        if venues is not None:
            index_meta.append(f"{venues:.0f} venues")
        if mins is not None:
            index_meta.append(f"index time {abs(mins):.0f} min from the fill")
        index_cell = money(f.get("reference_price")) + (
            f'<small>{" · ".join(index_meta)}</small>' if index_meta else "")
        pool_price = number(f.get("pool_before_price"))
        pool_secs = number(f.get("pool_before_seconds"))
        pool_cell = (money(pool_price) + (f"<small>{pool_secs:.0f} s before</small>" if pool_secs is not None else "")
                     if pool_price is not None else "—")
        sig = f.get("signature")
        if sig:
            sig_str = str(sig)
            short_sig = f"{sig_str[:8]}…{sig_str[-8:]}" if len(sig_str) > 16 else sig_str
            tx_cell = (f'<a class="code" href="https://solscan.io/tx/{esc(sig_str)}" '
                       f'target="_blank" rel="noopener noreferrer">{esc(short_sig)}</a> · <a href="{prefix}fills/{slug(sig_str)}.html#replay">Replay</a>')
        else:
            tx_cell = "—"
        rows.append([
            time_cell,
            esc(side),
            token_cell,
            money(f.get("usdc")),
            money(f.get("price_per_share")),
            index_cell,
            badge(number(f.get("cost_vs_index_pct")), absolute=False),
            pool_cell,
            tx_cell,
        ])
    headers = ["Time (UTC)", "Side", "Token · issuer", "USDC", "Paid per share",
               "CoinGecko index", "Cost vs index", "Pool's last trade before", "Transaction"]
    return ('<section id="real-swaps"><h2>Real swaps through this page</h2>'
            + lead + table(headers, rows) + "</section>")


def _sell_1k_cost(t):
    quote = next((q for q in t["ladder"] if q["side"] == "sell" and q["size_usd"] == 1000), None)
    return number(quote["cost_pct"]) if quote else None


def _controls_severity(t):
    text = short_controls(t)
    if text == "unknown":
        return 99
    if text == "no controls reported":
        return 0
    return len(text.split(" · "))


def _worst_max(values):
    if any(v is None for v in values):
        return "inf"
    return f"{max(values):.8g}"


def _worst_min(values):
    clean = [v if v is not None else -1 for v in values]
    return f"{min(clean):.8g}"


def desk_table(scoped_tokens):
    columns = [
        ("asset", "Token / issuer"),
        ("sell_1k", "Sell $1k"),
        ("sell_10k", "Sell $10k"),
        ("buy_10k", "Buy $10k"),
        ("round_trip", "Round trip $10k"),
        ("capacity", "Sale within 1%"),
        ("depth", "Depth −2% · CoinGecko"),
        ("gap", "Last trade vs reference"),
        ("controls", "Controls"),
        ("multiplier", "Multiplier"),
    ]
    head = "".join(f'<th scope="col"><button type="button" class="sort-btn" data-sort="{key}">{esc(label)}</button></th>'
                   for key, label in columns)
    groups = group_assets(scoped_tokens)
    bodies = []
    for idx, (rid, ts) in enumerate(groups):
        first = ts[0]
        asset_name = first["asset"]
        link = f'asset/{slug(rid)}.html'
        skews = [number(t.get("quote_index_skew_min")) for t in ts if number(t.get("quote_index_skew_min")) is not None]
        if skews:
            lo, hi = f"{min(skews):.0f}", f"{max(skews):.0f}"
            skew_note = f" · quotes {lo} min from index time" if lo == hi else f" · quotes {lo}–{hi} min from index time"
        else:
            skew_note = ""
        n_issuers = len({t["issuer"] for t in ts})
        issuers_label = "1 issuer" if n_issuers == 1 else f"{n_issuers} issuers"
        search_text = " ".join([asset_name] + [str(t["symbol"]) for t in ts] + [str(t["issuer"]) for t in ts]).lower()
        attrs = {
            "data-order": str(idx),
            "data-asset": asset_name.lower(),
            "data-search": search_text,
            "data-sell_1k": _worst_max([_sell_1k_cost(t) for t in ts]),
            "data-sell_10k": _worst_max([number(t.get("sell_10k_cost_pct")) for t in ts]),
            "data-buy_10k": _worst_max([number(t.get("buy_10k_cost_pct")) for t in ts]),
            "data-round_trip": _worst_max([number(t.get("round_trip_10k_pct")) for t in ts]),
            "data-capacity": _worst_min([number(t["sale_capacity"].get("largest_sale_within_1pct_usd")) for t in ts]),
            "data-depth": _worst_min([number(t["depth"].get("down_usd")) for t in ts]),
            "data-gap": _worst_max([abs(number(t["gap_pct"])) if number(t.get("gap_pct")) is not None else None for t in ts]),
            "data-controls": str(max(_controls_severity(t) for t in ts)),
            "data-multiplier": _worst_max([abs(number(t["multiplier"]) - 1) if number(t.get("multiplier")) is not None else None for t in ts]),
        }
        attr_str = "".join(f' {k}="{esc(v)}"' for k, v in attrs.items())
        group_head = (
            f'<tr class="group-head"><td colspan="{len(columns)}"><div class="group-meta">'
            f'<div class="group-asset"><a href="{link}"><strong>{esc(asset_name)}</strong></a>'
            f'<span class="group-ref">{money(first["reference_price"])}'
            f'<small>{first["reference_venue_count"]} venues · {esc(first["reference_quality"])}{skew_note}</small></span></div>'
            f'<span class="meta">{issuers_label}</span></div></td></tr>'
        )
        rows_html = []
        for t in ts:
            token_cell = f'<a href="{link}">{symbol(t["symbol"])}<small>{esc(t["issuer"])}</small></a>'
            depth_cell = (money(t["depth"]["down_usd"])
                          + ('<small>partial pool coverage</small>'
                             if t["depth"]["down_usd"] is not None and not t["depth"].get("complete") else ""))
            row = [
                token_cell,
                fill_label(t, "sell", 1000),
                fill_label(t, "sell"),
                fill_label(t, "buy"),
                badge(t["round_trip_10k_pct"], absolute=False),
                capacity_label(t),
                depth_cell,
                badge(t["gap_pct"]),
                esc(short_controls(t)),
                esc(short_multiplier(t)),
            ]
            rows_html.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>")
        bodies.append(f'<tbody class="asset-group"{attr_str}>{group_head}{"".join(rows_html)}</tbody>')
    if not bodies:
        bodies.append(f'<tbody><tr><td colspan="{len(columns)}">No observations in this snapshot</td></tr></tbody>')
    empty_filter = f'<tbody id="desk-empty" hidden><tr><td colspan="{len(columns)}">No matching tokens</td></tr></tbody>'
    return ('<section id="tokens"><div class="table-bar"><div><h2>Headline scope</h2>'
            '<p class="meta" id="tokens-order">Grouped by asset · largest DEX reserve first</p></div>'
            '<input id="desk-filter" type="search" placeholder="Filter symbol, issuer or asset" '
            'aria-label="Filter symbol, issuer or asset" autocomplete="off"></div>'
            '<div class="scroll" tabindex="0" role="region" aria-label="Scrollable data table">'
            f'<table id="desk-table"><thead><tr>{head}</tr></thead>'
            + "".join(bodies) + empty_filter + '</table></div></section>')


def multiplier_callout(tokens):
    hits = [t for t in tokens if t.get("tradeable")
            and number(t.get("raw_ratio")) is not None and number(t.get("ratio")) is not None
            and abs(number(t["raw_ratio"]) - 1) > .10 + 1e-12
            and abs(number(t["ratio"]) - 1) <= .05 + 1e-12]
    if not hits:
        return ""
    hits.sort(key=lambda t: (-abs(number(t["raw_ratio"]) - 1), str(t["symbol"]).upper(), t["issuer"]))
    n = len(hits)
    line = (f"{n} token reads more than 10% off its reference until its price is divided by the token's multiplier."
            if n == 1 else
            f"{n} tokens read more than 10% off their reference until their price is divided by the token's multiplier.")
    rows = [[f'<a href="asset/{slug(t["rwa_id"])}.html">{symbol(t["symbol"])}<small>{esc(t["issuer"])}</small></a>',
             esc(short_multiplier(t)),
             badge(number(t["raw_ratio"]) - 1),
             badge(number(t["ratio"]) - 1)] for t in hits]
    return ('<section id="multiplier-callout"><h2>Raw token price vs per-share price</h2>'
            f'<p>{esc(line)}</p>'
            + table(["Token / issuer", "Multiplier", "Raw price vs reference", "Per-share vs reference"], rows)
            + '</section>')


def alt_names(alt):
    """(long name, short name) of the onchain price behind an alt reference."""
    if alt and alt.get('unit') == 'per_troy_ounce':
        return "Pyth's onchain gold price", 'Pyth'
    return "Kamino's onchain stock price", 'Kamino'


def direction(gap, against):
    """Read gap = a / b - 1 as words: '3.63% above the perp index'."""
    if number(gap) is None:
        return '—'
    if gap == 0:
        return 'equal to ' + against
    return f"{pct(abs(gap), False)} {'above' if gap > 0 else 'below'} {against}"


def hhmm(iso):
    return f'{iso[11:16]} UTC' if isinstance(iso, str) and len(iso) >= 16 else '—'


def index_time(t, fetched_at):
    age = number(t.get('reference_age_min'))
    if age is None:
        return None
    return datetime.fromtimestamp(timestamp(fetched_at).timestamp() - age * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def quote_label(token, side, size, quote, fetched_at):
    what = f"{side.capitalize()} ${size:,.0f}: cost vs the perp index"
    if quote['label'] == 'between quoted sizes':
        return what + ' · estimate between quoted sizes, not a quote'
    at = next((q.get('at') for q in token['ladder'] if q['side'] == side and q['size_usd'] == size and not q.get('refine')), None)
    return what + f" · quoted {hhmm(at)} · index {hhmm(index_time(token, fetched_at))}"


def decision_cost(token, side, size):
    rows = sorted([q for q in token['ladder'] if q['side'] == side and q.get('size_usd')],
                  key=lambda q: q['size_usd'])
    if size < 1000 or not rows or size > rows[-1]['size_usd']:
        return {'cost': None, 'label': 'not quoted'}
    for q in rows:
        if q['size_usd'] == size:
            value = token.get(f'{side}_10k_cost_pct') if size == 10000 else q['cost_pct']
            return {'cost': value, 'label': '' if value is not None else 'no route'}
    for lo, hi in zip(rows, rows[1:]):
        if lo['size_usd'] < size < hi['size_usd']:
            if lo['cost_pct'] is None or hi['cost_pct'] is None:
                return {'cost': None, 'label': 'no route'}
            cost = lo['cost_pct'] + (hi['cost_pct'] - lo['cost_pct']) * (size - lo['size_usd']) / (hi['size_usd'] - lo['size_usd'])
            return {'cost': cost, 'label': 'between quoted sizes'}  # an estimate, never shown as a quote
    return {'cost': None, 'label': 'not quoted'}


def oracle_token_gap(t, side):
    alt = t.get('alt_reference')
    if not alt or alt.get('stale'):
        return None, False
    q = next((q for q in t['ladder'] if q['side'] == side and q['size_usd'] == 1000), None)
    last_trade = not q or q['cost_pct'] is None
    price = t.get('per_share_price') if last_trade else t['reference_price'] * (1 + (-q['cost_pct'] if side == 'sell' else q['cost_pct']))
    return (price / alt['price_per_share'] - 1 if price else None), last_trade


def decision_market(t, side, fetched_at):
    state = market_session(fetched_at, t.get('asset_type'))['state']
    gap, last = oracle_token_gap(t, side)
    label = 'Market ' + state
    alt = t.get('alt_reference')
    name, short = alt_names(alt)
    if gap is not None and (state == 'closed' or abs(gap) > .01 + 1e-12):
        held = ' (held at the last close)' if state == 'closed' and short == 'Kamino' else ''
        label += f" · {t['asset']} {'last trade' if last else 'token'} {direction(gap, name)}{held}"
    elif state == 'closed' and gap is None:
        label += ' · onchain price over 26 h old' if alt and alt.get('stale') else ' · no onchain stock price for this asset'
    return label, gap is not None and abs(gap) > .01 + 1e-12


def decision_assets(d):
    groups = group_assets([t for t in d['tokens'] if t.get('in_scope')])
    return sorted(groups, key=lambda g: (len({t['issuer'] for t in g[1]}) < 2, -group_reserve(g[1]), g[0]))


def default_decision_asset(d, fills=None):
    groups = decision_assets(d)
    ids = {rid for rid, _ in groups}
    for fill in sorted(_graded_fills(fills), key=lambda f: f.get('block_time') or '', reverse=True):
        if fill.get('rwa_id') in ids:
            return fill['rwa_id']
    multi = [rid for rid, ts in groups if len({t['issuer'] for t in ts}) >= 2]
    checked = [rid for rid, ts in groups if rid in multi
               and any(t.get('alt_reference') and not t['alt_reference'].get('stale') for t in ts)]
    return (checked or multi or [rid for rid, _ in groups] or [None])[0]


def decision_rows(tokens, side, size):
    return sorted([(t, decision_cost(t, side, size)) for t in tokens],
                  key=lambda x: (x[1]['cost'] is None, x[1]['cost'] or 0, x[0]['symbol']))


def decision_panel(d, fills=None):
    groups = decision_assets(d)
    rid = default_decision_asset(d, fills)
    if rid is None:
        return '<section id="decision"><p>What are you selling, and how much?</p><div class="primary bad" id="decision-primary">no route</div></section>'
    tokens = dict(groups)[rid]
    ordered = decision_rows(tokens, 'sell', 10000)
    best, quote = ordered[0]
    options = ''.join(f'<option value="{esc(ts[0]["asset"])}" data-rwa="{esc(key)}"></option>' for key, ts in groups)
    controls = ('<label for="decision-asset">What are you selling, and how much?</label>'
                f'<div class="decision-controls"><input id="decision-asset" type="search" list="decision-assets" value="{esc(best["asset"])}" autocomplete="off" aria-label="Asset">'
                f'<datalist id="decision-assets">{options}</datalist>'
                '<div><button type="button" data-side="sell" aria-pressed="true">Sell</button> '
                '<button type="button" data-side="buy" aria-pressed="false">Buy</button></div><div>'
                + ' '.join(f'<button type="button" data-size="{size}" aria-pressed="{str(size == 10000).lower()}">${size // 1000}k</button>' for size in (1000, 10000, 50000, 100000))
                + '</div><label>Custom $ <input id="decision-size" type="number" min="0" step="any" aria-label="Custom dollars"></label></div>')
    primary = pct(quote['cost'], False) if quote['cost'] is not None else quote['label']
    bad = quote['cost'] is None and quote['label'] == 'no route' or quote['cost'] is not None and quote['cost'] > .01 + 1e-12
    market, problem = decision_market(best, 'sell', d['fetched_at'])
    rows = []
    for t, q in ordered:
        gap, last = oracle_token_gap(t, 'sell')
        cost = badge(q['cost'], False) if q['cost'] is not None else f'<span class="{("bad" if q["label"] == "no route" else "")}">{esc(q["label"])}</span>'
        capacity = capacity_label(t).replace('class="bad"', '')
        rows.append(f'<div class="decision-row"><span>{symbol(t["symbol"])} · {esc(t["issuer"])}</span><span>{cost}</span>'
                    f'<span>{money(q["cost"] * 10000 if q["cost"] is not None else None)} lost</span>'
                    f'<span>Sale within 1% {capacity}</span><span>{esc(short_controls(t))}</span>'
                    f'<span>{esc(short_multiplier(t))}</span><span class="{("bad" if gap is not None and abs(gap) > .01 + 1e-12 else "")}">{esc(direction(gap, alt_names(t.get("alt_reference"))[1]))}{" · last trade" if last and gap is not None else ""}</span></div>')
    data = []
    for key, ts in groups:
        data.append({'id': key, 'name': ts[0]['asset'], 'tokens': [{
            'symbol': str(t['symbol']).upper(), 'issuer': t['issuer'], 'asset': t['asset'],
            'state': market_session(d['fetched_at'], t.get('asset_type'))['state'],
            'ladder': [{**{k: q[k] for k in ('side', 'size_usd', 'cost_pct', 'status')}, 'at': q.get('at'), 'refine': bool(q.get('refine'))} for q in t['ladder']],
            'index_time': index_time(t, d['fetched_at']), 'oracle': alt_names(t.get('alt_reference'))[1],
            'oracle_name': alt_names(t.get('alt_reference'))[0],
            'controls': short_controls(t), 'capacity': unescape(re.sub('<[^>]+>', ' ', capacity_label(t))),
            'multiplier': short_multiplier(t), 'gaps': {side: oracle_token_gap(t, side) for side in ('sell', 'buy')},
            'stale': bool((t.get('alt_reference') or {}).get('stale')),
        } for t in ts]})
    blob = json.dumps({'assets': data, 'default': rid}, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    return ('<section id="decision">' + controls
            + f'<div class="decision-result"><div class="primary{(" bad" if bad else "")}" id="decision-primary">{primary}</div>'
            + f'<span id="decision-winner">· {symbol(best["symbol"])} · {esc(best["issuer"])}</span><span id="decision-quote-label" class="meta">{esc(quote_label(best, "sell", 10000, quote, d["fetched_at"]))}</span></div>'
            + f'<p id="decision-market" class="{("bad" if problem else "")}">{esc(market)}</p>'
            + '<div id="decision-rows">' + ''.join(rows) + '</div><a class="meta" href="#tokens">All stocks</a>'
            + f'<script type="application/json" id="decision-data">{blob}</script></section>')


def headline_scope(d, enabled=False):
    if not enabled:
        return d
    from copy import deepcopy
    from .model import headlines
    result = deepcopy(d)
    excluded = {r['id'] for r in d['rwas'] if market_session(d['fetched_at'], r.get('asset_type'))['state'] == 'open'
                and (r.get('alt_reference') or {}).get('gap_pct') is not None
                and abs(r['alt_reference']['gap_pct']) > .01 + 1e-12}
    tokens = [t for t in d['tokens'] if t['rwa_id'] not in excluded]
    result['headline'] = headlines(tokens, d['rwas'], d['fetched_at'])
    result['alt_scope'] = {'excluded_assets': sorted(excluded),
                           'excluded_tokens': sum(t.get('in_scope', False) and t['rwa_id'] in excluded for t in d['tokens'])}
    return result


def index_page(d, history=None, tokens_src=None, fills=None):
    h = d["headline"]
    metric = f'{h["sell_10k_over_1pct_n"]} of {h["scope_n"]}'
    time_label = d["fetched_at"].replace("T", " ").replace("Z", " UTC")
    scope = ("tokenized stocks, ETFs and gold on Solana cost more than 1% to sell $10k against the real asset's perp index "
             f'on CoinGecko · {time_label} · US market {h["session"]["state"]}'
             + (f' · incl. {h["sell_10k_no_route_n"]} with no $10k route' if h["sell_10k_no_route_n"] else ''))
    metrics = [
        (metric, scope),
        ((f'{h["depth_10k_n"]} of {h["depth_known_n"]}', f'CoinGecko depth ≥ $10k within 2% · Jupiter confirms {h["depth_10k_confirmed_n"]}')
         if "depth_10k_n" in h else (money(h["median_depth_down_usd"]), "Median depth −2% · CoinGecko")),
        (f'{h["last_trade_holds_1k_n"]} of {h["over_1pct_n"]}', "Last-trade gaps over 1% that hold at $1k executable prices"),
    ]
    secondaries = "".join(f'<a class="metric" href="#tokens"><span class="sec"{(" id=" + chr(34) + "primary" + chr(34)) if i == 0 else ""}>{esc(value)}</span><span class="meta">{esc(label)}</span>'
                          + (headline_range(history, d["fetched_at"]) if i == 0 else '') + '</a>'
                          for i, (value, label) in enumerate(metrics))
    scope_label = (f'<p class="meta">Onchain scope filter on · {d["alt_scope"]["excluded_tokens"]} tokens excluded · open-session oracle gap over 1%</p>' if d.get('alt_scope') else '')
    body = decision_panel(d, fills) + f'<div class="kpi"><div class="secondaries">{secondaries}</div></div>' + scope_label
    if d.get("notes", {}).get("partial_snapshot"):
        body += '<p><span class="bad">Partial snapshot · fetch stopped at the call cap</span></p>'
    body += swaps_section(fills, rwas=d.get("rwas"))
    body += holdings_panel()
    scoped_tokens = [t for t in d["tokens"] if t.get("in_scope")]
    body += desk_table(scoped_tokens)
    body += issuer_comparison(scoped_tokens, d.get("rwas"))
    body += multiplier_callout(d["tokens"])
    outside_rows = []
    for t in sorted([t for t in d["tokens"] if t["tradeable"] and t["comparable"] and not t["in_scope"]],
                    key=lambda t: (t["sell_10k_cost_pct"] is not None, -(t["sell_10k_cost_pct"] or 0))):
        link = f'asset/{slug(t["rwa_id"])}.html'
        token = f'<a href="{link}">{symbol(t["symbol"])}<small>{esc(t["issuer"])}</small></a>'
        outside_rows.append([
            token, esc(t["asset"]),
            money(t["reference_price"]) + f'<small>{t["reference_venue_count"]} venues · {esc(t["reference_quality"])}'
            + (f' · quotes {t["quote_index_skew_min"]:.0f} min from index time' if t.get("quote_index_skew_min") is not None else "")
            + '</small>',
            badge(t["gap_pct"]), fill_label(t, "sell", 1000), fill_label(t, "sell"), fill_label(t, "buy"),
            badge(t["round_trip_10k_pct"], absolute=False), capacity_label(t),
            money(t["depth"]["down_usd"]) + ('<small>partial pool coverage</small>'
                 if t["depth"]["down_usd"] is not None and not t["depth"].get("complete") else ""),
            esc(short_controls(t)), esc(outside_reason(t)),
        ])
    outside_headers = ["Token / issuer", "Asset", "Reference (venues)", "Last trade vs reference", "Sell $1k cost", "Sell $10k cost", "Buy $10k cost", "Round trip $10k", "Sale within 1%", "Depth −2% · CoinGecko", "Controls", "Reason"]
    body += (f'<section id="outside-scope"><details><summary>Outside headline scope ({len(outside_rows)})</summary>'
             + table(outside_headers, outside_rows) + '</details></section>')
    not_comp_rows = [[f'<a href="asset/{slug(t["rwa_id"])}.html">{symbol(t["symbol"])}</a>', esc(t["issuer"]),
                      raw(t["raw_ratio"]), raw(t["ratio"]), esc(t["not_comparable_reason"])]
                     for t in d["tokens"] if t["tradeable"] and not t["comparable"]]
    body += (f'<section id="not-comparable"><details><summary>Not comparable · tradeable ({len(not_comp_rows)})</summary>'
             + table(["Token", "Issuer", "Raw price / reference", "After conversion", "Reason"], not_comp_rows)
             + '</details></section>')
    body += tokens_data(d, tokens_src)
    index_sources = ["identity", "price", "reference", "gap", "fills", "depth", "controls"]
    if _graded_fills(fills):
        index_sources += ["real_fill", "real_index", "real_pool"]
    extra_sources = [
        ("US session", "Supplied calendar"),
        ("Issuer chart", "One marker per in-scope token for assets with 2+ issuers · Triangles: above 5% or no $10k route · Negative costs at 0% · Accent: cost > 1% or no route"),
    ]
    return page("Snapshot", body, d, wallet=True, sources=index_sources, extra_sources=extra_sources).replace('</body>', '<script src="assets/decide.js" defer></script></body>')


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


def multiplier_label(t, fetched_at):
    label = "Multiplier in force: " + raw(t["multiplier"])
    scaled = t["controls"].get("scaled_ui_amount") or {}
    effective = number(scaled.get("new_multiplier_effective_timestamp"))
    if effective is not None and number(scaled.get("new_multiplier")) is not None:
        date = datetime.fromtimestamp(effective, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        line = ("multiplier changes to " + raw(scaled["new_multiplier"]) + " on "
                if effective > timestamp(fetched_at).timestamp() else "in force since ") + date
        label += "<small>" + esc(line) + "</small>"
    return label


def live_view(rwa_id, tokens):
    rows = []
    for t in tokens:
        if t.get("in_scope"):
            rows.append(f'<tr data-mint="{esc(t["mint"])}" data-decimals="{esc(t["decimals"])}" '
                        f'data-share-multiplier="{esc(t["share_multiplier"])}">'
                        f'<td>{symbol(t["symbol"])}<small>{esc(t["issuer"])}</small></td>'
                        '<td data-size="1000">—</td><td data-size="10000">—</td></tr>')
    return (f'<section id="live-now" data-rwa="{esc(rwa_id)}" data-prefix="../" hidden>'
            '<div class="table-bar"><p id="live-meta" class="meta" aria-live="polite"></p>'
            '<button id="live-refresh" type="button">Refresh</button></div>'
            '<div class="scroll" tabindex="0" role="region" aria-label="Sell now quotes"><table>'
            '<thead><tr><th scope="col">Token / issuer</th><th scope="col">Sell $1k now</th>'
            '<th scope="col">Sell $10k now</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div></section>')


AUDIT_COLUMNS = ('rwa_id', 'asset', 'token', 'issuer', 'reference', 'venue_count', 'quality', 'index_time',
                 'quote_first', 'quote_last', 'multiplier_used', 'last_trade_raw_price',
                 'last_trade_per_share_vs_reference', 'sell_1k_cost', 'sell_10k_cost', 'buy_10k_cost',
                 'alt_source', 'alt_per_share', 'alt_time', 'gap_to_alt', 'us_session_state',
                 'scope_decision', 'scope_reason')


def audit_records(d):
    assets = {r['id']: r for r in d['rwas']}
    rows = []
    for t in d['tokens']:
        if not t.get('in_scope'):
            continue
        r = assets[t['rwa_id']]
        ref = r['reference']
        alt = t.get('alt_reference') or {}
        times = sorted(q['at'] for q in t['ladder'] if q.get('at'))
        index_time = (datetime.fromtimestamp(timestamp(d['fetched_at']).timestamp() - ref['age_minutes'] * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                      if ref.get('age_minutes') is not None else None)
        excluded = t['rwa_id'] in d.get('alt_scope', {}).get('excluded_assets', [])
        gap = (t['per_share_price'] / alt['price_per_share'] - 1 if alt and not alt.get('stale') else None)
        rows.append(dict(zip(AUDIT_COLUMNS, (
            t['rwa_id'], t['asset'], str(t['symbol']).upper(), t['issuer'], t['reference_price'],
            ref['venue_count'], ref['quality'], index_time, times[0] if times else None, times[-1] if times else None,
            t['share_multiplier'], t.get('last_trade_raw_price', t.get('price_usd')), t.get('gap_pct'), _sell_1k_cost(t),
            t['sell_10k_cost_pct'], t['buy_10k_cost_pct'], alt.get('source'), alt.get('price_per_share'),
            alt.get('published_at'), gap, t['session']['state'], 'excluded' if excluded else 'included',
            'open-session oracle gap over 1%' if excluded else 'reserve ≥ $25k; volume > 0; comparable units; reference quality ok or single venue',
        ))))
    return rows


def audit_page(d, records):
    numeric = {'reference', 'venue_count', 'multiplier_used', 'last_trade_raw_price', 'last_trade_per_share_vs_reference',
               'sell_1k_cost', 'sell_10k_cost', 'buy_10k_cost', 'alt_per_share', 'gap_to_alt'}
    headers = ''.join(f'<th scope="col"><button class="sort-btn" data-column="{i}" data-numeric="{str(key in numeric).lower()}" type="button">{esc(key.replace("_", " "))}</button></th>' for i, key in enumerate(AUDIT_COLUMNS))
    rows = ''.join('<tr>'+''.join(f'<td data-value="{esc(row[key]) if row[key] is not None else ""}">{esc(row[key])}</td>' for key in AUDIT_COLUMNS)+'</tr>' for row in records)
    body = ('<section><h1>Run audit</h1><p class="meta">Derived values · Fractions for costs and gaps · '
            '<a href="audit.json">JSON</a> · <a href="audit.csv">CSV</a></p>'
            f'<div class="scroll"><table id="audit-table"><thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table></div></section>')
    return page('Run audit', body, d).replace('</body>', '<script src="assets/audit.js" defer></script></body>')


def independent_line(rwa, fetched_at=None):
    alt = rwa.get('alt_reference')
    if not alt:
        return ''
    state = market_session(fetched_at, rwa.get('asset_type'))['state'] if fetched_at else rwa['session']['state']
    closed = state != 'open'
    gap = alt.get('gap_pct')
    problem = gap is not None and abs(gap) > (.03 if closed else .01) + 1e-12
    name, short = alt_names(alt)
    unit = 'per ounce' if short == 'Pyth' else 'per share'
    held = ' · held at the last close while the market is shut' if closed and short == 'Kamino' else ''
    words = (f"{short}'s price is {direction(gap, 'the perp index')}" if gap is not None
             else 'no gap: price over 26 h old')
    return (f'<p class="meta onchain-check">{esc(name)} {money(alt["price_per_share"])} {unit}{held} · '
            + (f'<span class="bad">{esc(words)}</span>' if problem else esc(words))
            + f' · published {hhmm(alt["published_at"])}</p>')


def fill_page(d, fill):
    sig = str(fill.get('signature') or '')
    rows = [[esc(fill.get('side')), symbol(fill.get('symbol')), esc(fill.get('issuer')), raw(fill.get('shares')),
             money(fill.get('usdc')), money(fill.get('price_per_share')), badge(fill.get('cost_vs_index_pct'), False),
             badge(fill.get('cost_vs_alt_pct'), False)]]
    body = ('<section><h1>Fill</h1><p><a class="code" href="https://solscan.io/tx/' + esc(sig) + '">Solscan · '+esc(sig)+'</a></p>'
            + table(['Side', 'Token', 'Issuer', 'Shares', 'USDC', 'Per share', 'Cost vs reference', 'Cost vs oracle'], rows) + '</section>')
    balances = fill.get('balances') or {}
    rows = [[esc(mint), esc(b.get('decimals')), esc(b.get('before_raw')), esc(b.get('after_raw')), raw(b.get('before_shares')), raw(b.get('after_shares'))] for mint, b in balances.items()]
    body += '<section><h2>Balances before / after</h2>' + table(['Mint', 'Decimals', 'Before raw', 'After raw', 'Before shares / USDC', 'After shares / USDC'], rows) + '</section>'
    proceeds = money if fill.get('proceeds_unit', 'USDC') == 'USDC' else lambda value: raw(value) + ' shares'
    body += '<section><h2>Quoted vs actual</h2>' + table(['Quote age at signing (s)', 'Quoted proceeds', 'Actual proceeds', 'Actual minus quoted'], [[raw(fill.get('quote_age_at_signing_seconds')), proceeds(fill.get('quoted_proceeds')), proceeds(fill.get('actual_proceeds')), proceeds(fill.get('actual_minus_quoted_proceeds'))]]) + '</section>'
    rows = [[esc(m.get('minutes')), esc(m.get('target_at')), esc(m.get('observed_at')), raw(m.get('delay_seconds')),
             money(m.get('reference_price')) + '<small>Index age ' + raw(m.get('reference_age_minutes')) + ' min</small>',
             money(m.get('alt_price_per_share')) + '<small>' + esc((m.get('alt_reference') or {}).get('published_at')) + '</small>',
             badge(m.get('cost_vs_reference_pct'), False), badge(m.get('cost_vs_alt_pct'), False), esc(m.get('status'))] for m in fill.get('markouts', [])]
    body += '<section><h2>Markouts</h2>' + table(['Minutes', 'Target', 'Observed at', 'Delay (s)', 'Reference', 'Oracle', 'Cost vs reference', 'Cost vs oracle', 'Status'], rows) + '</section>'
    replay = fill.get('replay') or []
    body += '<section id="replay"><h2>Replay</h2><p class="meta">Recorded steps · No wallet</p>'
    if replay:
        body += ''.join(f'<details><summary>{esc(step.get("stage"))}</summary><pre class="code">{esc(json.dumps(step.get("details"), indent=2))}</pre></details>' for step in replay)
    else:
        body += '<p class="meta">Quote and simulation not recorded</p><p class="code">Signature · '+esc(sig)+'</p>'
    return page('Fill', body+'</section>', d, '../')


def asset_page(d, rwa, fills=None):
    tokens = [t for t in d["tokens"] if t["rwa_id"] == rwa["id"] and t["tradeable"]]
    ref, comp, hedge = rwa["reference"], rwa["comparison"], rwa["hedge"]
    age = ref.get("age_minutes")
    age_label = f" · {age:.0f} min old" if age is not None else ""
    session = market_session(d["fetched_at"], rwa.get("asset_type"))
    body = f'<section><h1>{esc(rwa["name"])}</h1><p class="meta">{esc(session["label"])}</p>'
    body += f'<div class="primary">{money(ref["price"])}</div><p class="scope">{"closed-session perp index" if session["state"] == "closed" else "Perp index median"} · {ref["venue_count"]} venues{age_label} · {esc(ref["quality"])} · interquartile spread {pct(ref.get("venue_iqr"), False)} · full range {pct(ref["venue_spread"], False)}</p></section>'
    body += independent_line(rwa, d["fetched_at"])
    body += live_view(rwa["id"], tokens)
    rows = [[symbol(t["symbol"]), esc(t["issuer"]), money(t["per_share_price"]), badge(t["gap_pct"]),
             fill_label(t, "buy"), fill_label(t, "sell"), esc(t["not_comparable_reason"]) if not t["comparable"] else "comparable"] for t in tokens]
    body += '<section><h2>Issuer comparison</h2>' + table(["Token", "Issuer", "Per-share price", "Last trade vs reference", "Buy $10k cost", "Sell $10k cost", "Units"], rows)
    # Issuer names stay exclusively in table data cells.
    best_buy, best_sell = comp["cheapest_buy_10k"], comp["best_sell_10k"]
    rows = [["Last trade vs reference spread between issuers", pct(comp["gap_spread"], False), "—"],
            ["Cheapest buy · $10k", badge(best_buy["buy_10k_cost_pct"], False) if best_buy else "—", esc(best_buy["issuer"]) if best_buy else "—"],
            ["Best sell · $10k", badge(best_sell["sell_10k_cost_pct"], False) if best_sell else "—", esc(best_sell["issuer"]) if best_sell else "—"]]
    body += table(["Measure", "Value", "Issuer"], rows) + '</section>'
    oi_note = "Open interest complete" if hedge["open_interest_complete"] else "Open interest partially reported"
    body += ('<section><h2>Reference venues and hedge</h2>'
             f'<p>Open interest: {money(hedge["total_open_interest_usd"])} · Median basis: {raw(hedge["median_basis"])}'
             f' <span class="meta">· Kept venues only · {oi_note}</span></p>')
    if isinstance(ref["kept"], list):
        rows = [[esc(v["market"]) + f'<small>{symbol(v["symbol"])}</small>', money(v["index"]), money(v["price"]),
                 raw(v["basis"]), raw(v["funding_rate"]), money(v["open_interest"]),
                 f'{v["age_seconds"] / 3600:.2f} h' if v["age_seconds"] is not None else "—", esc(v["reason"])]
                for v in ref["kept"] + ref["dropped"]]
        body += table(["Venue / contract", "Index", "Price", "Basis · raw", "Funding · as reported", "Open interest", "Age", "Disposition"], rows)
    else:
        body += '<p class="meta">Slim sample · per-venue rows omitted; counts by disposition below.</p>'
        rows = [[esc(reason), str(count)] for group in (ref["kept"], ref["dropped"]) for reason, count in group.items()]
        body += table(["Disposition", "Venue / contract count"], rows)
    body += '</section>'
    rows = []
    for t in tokens:
        for q in t["ladder"]:
            rows.append([symbol(t["symbol"]), esc(q["side"]), money(q["size_usd"]) + ('<small>bisection</small>' if q.get("refine") else ""),
                         esc(q["at"][11:19]) if q.get("at") else "—", raw(q["shares"]), money(q["cash_usd"]),
                         badge(q["cost_pct"], absolute=False),
                         '<span class="bad">no route at this size</span>' if q["status"] == "no route at this size" else esc(q["status"])])
    body += '<section><h2>Jupiter ladder</h2>' + table(["Token", "Side", "Nominal size", "Quoted at (UTC)", "Shares", "USDC", "Cost vs reference", "Route"], rows) + '</section>'
    rows = [[symbol(t["symbol"]) + f'<small class="code">{esc(t["mint"])}</small>', capacity_label(t), multiplier_label(t, d["fetched_at"]), raw(t["share_multiplier"]),
             esc(t["multiplier_flag"]) if t["multiplier_flag"] else "raw price ÷ multiplier",
             esc(short_controls(t)), f'<span class="code">{esc(control_details(t["controls"]))}</span>'] for t in tokens]
    body += '<section><h2>Controls and share conversion</h2>' + table(
        ["Token / mint", "Sale within 1%", "On-chain multiplier", "Fill multiplier", "Price rule", "Flags", "Mint controls"], rows) + '</section>'
    rows = [[symbol(t["symbol"]), esc(p["market"]), esc(p["target"]), money(p["down_usd"]), money(p["up_usd"])]
            for t in tokens for p in t["depth"]["pools"]]
    body += '<section><h2>CoinGecko pool depth</h2>' + table(["Token", "Pool venue", "Paired token", "Down 2%", "Up 2%"], rows) + '</section>'
    body += swaps_section(fills, rwa["id"], [rwa])
    body += '<section id="swap-preview"><h2>Swap preview</h2><p id="wallet-status" role="status" aria-live="polite"></p>'
    for t in tokens:
        if t["comparable"]:
            body += f'<div class="swap-host" data-swap-mint="{esc(t["mint"])}" data-session="{esc(t["session"]["state"])}" data-oracle-gap="{esc((t.get("alt_reference") or {}).get("gap_pct"))}"><h3>{symbol(t["symbol"])}</h3></div>'
    body += '</section>' + tokens_data({**d, "tokens": [t for t in d["tokens"] if t["rwa_id"] == rwa["id"]]})
    asset_sources = ["identity", "reference", "price", "gap", "fills", "controls", "depth", "hedge"]
    if _graded_fills(fills, rwa["id"]):
        asset_sources += ["real_fill", "real_index", "real_pool"]
    return page(rwa["name"], body, d, "../", wallet=True, sources=asset_sources,
                extra_sources=[("US session", "Supplied calendar"),
                               ("Perp index now", "CoinGecko /derivatives?rwa_ids= through this site's route (60 s cache)"),
                               ("Sell now", "Jupiter quote API from your browser")], live=True)


def method_page(d, fills=None, history=None):
    age = d["headline"].get("median_reference_age_min")
    reference_age = ("The perp index comes from CoinGecko's derivatives data, which is about "
                     f"{age:.0f} minutes old when this site fetches it (median across the venues used; the exact value is on each page). "
                     if age is not None else "The perp index comes from CoinGecko's derivatives data. Its age is unavailable for this snapshot. ")
    reference_age += ("Token prices and Jupiter quotes are near-live, so in a fast market every cost measured against the reference moves together. "
                      "The index page shows the range of the headline over the last 24 hours for that reason. The round trip hardly depends on the reference. "
                      "The perp index and token prices are fetched right after the main Jupiter quote ladder, so the reference falls inside the quote window shown on the index page. "
                      "Each quote records when it was answered; the index page shows how many minutes each token's quotes are from the index's own time (the median trade time of its venues), and the asset pages list every quote time.")
    sections = [
        ("Last trade vs reference and executable prices", "A last trade can be a buy or a sell; the cost to sell or buy now comes from executable quotes. Last trade vs reference is the per-share last-trade price divided by the reference, minus one. The executable mid is the mean of the $1k sell and buy effective per-share prices, divided by the reference, minus one; both quotes are required. Round trip $10k adds the buy and sell $10k costs; both quotes are required."),
        ("Reference", "The reference is the median of perpetual-contract indexes from CoinGecko /derivatives, rather than the exchange quote. An index is distinct from a perp's traded price. It provides a cross-venue reference when no exchange price is supplied by the RWA endpoints; it does not prove that the index follows the listed share while its market is closed."),
        ("Kamino's onchain stock price", "For the 10 xStocks tokens Kamino lends against, its Scope oracle on Solana takes Chainlink's price for the underlying stock (report schema v10), multiplies it by the token's current multiplier and clamps the result to that Chainlink value; Pyth Lazer's price for the token itself is a second source but cannot move the result outside the clamp. Dividing by the Token-2022 multiplier in force therefore gives the stock price per share. While the market is shut, the price is held at the last close: on Saturday 5 December 2026 the per-share values matched Friday's closing prices within 0.1% for NVIDIA, SPY, Circle, Tesla, Apple, Robinhood and Strategy (MSTR), including SPY, whose multiplier is 1.0075. The Kamino reserve names the mint, the Scope feed and the price chain; a chain multiplies its entries and uses the oldest timestamp. Gold uses Pyth XAU/USD per troy ounce, with full verification and the gold feed id checked; Pyth equity push accounts stopped updating in August–September 2026 and are not used. Prices older than 26 hours are stale and give no gap. A gap reads as this price against the perp index, in words (above or below). The unit rule is checked again against open-market prices on Monday 7 December."),
        ("Reference age", reference_age),
        ("Filters and quality", "Keep perpetuals with no expiry, a positive index and a trade in the preceding two hours. Exclude symbols containing a token symbol of the asset (upper case, letters and digits only, trailing token-symbol digits stripped, at least four characters, different from the asset symbol). Use one contract per named venue: freshest trade, then highest open interest. Drop indexes more than 5% from the first median, then recompute. Quality is ok with at least two venues whose middle half (interquartile range) spans at most 1% of the reference; a single venue needs at least $1 million open interest. Other references are weak. Hedge totals include kept venues only."),
        ("Shares and comparability", "Solana RPC getMultipleAccounts reads the mint's ScaledUiAmount multiplier. Divide the raw-token price from CoinGecko onchain tokens/multi by that multiplier. Raw token amounts in fills become shares using the same effective multiplier. If dividing leaves a gap beyond 10% while the original price is within 10%, retain the original price (the price source is already per share) and flag it; fills still convert raw amounts with the mint multiplier, and the quote ladder for such a token is re-sized with the per-raw-unit price. An unavailable or malformed multiplier is unknown. Pre-IPO tokens have no exchange price. Gold ratios near 1 / 31.1035 indicate grams rather than troy ounces. Remaining gaps beyond ±10% are not comparable; near-integer ratios are labelled as possible splits or ratios, without claiming the cause."),
        ("Scope", "A tradeable token has a positive price and at least $5,000 reserve. The headline includes stocks, ETFs and gold with at least $25,000 reserve, positive 24-hour volume, comparable units, and reference quality ok or single venue. Exclusion counts cover tradeable tokens. The main table contains headline-scope tokens only; a second table gives reasons for comparable tradeable tokens outside that scope. The headline counts sell $10k costs over 1%, including tokens with no $10k route. The no-route count is disclosed. Median costs, round trips and depth exclude missing values. A last-trade gap over +1% holds only if the $1k sell price is still over +1%; one below −1% holds only if the $1k buy price is still below −1%. Missing quotes do not confirm a gap. Quantiles interpolate linearly at (n − 1) × percentile. Issuer gap spread uses headline-scope tokens of different issuers; only headline-scope tokens enter that spread."),
        ("Depth and fills", "CoinGecko /coins/{id}/tickers?depth=true reports the cost to move each pool ±2%. Sum only mint-matched Solana DEX rows without stale or anomaly flags. Missing depth stays unknown. The index page counts tokens whose CoinGecko depth within 2% is at least $10k and how many of them Jupiter sells $10k within 2%; CoinGecko's depth sums the listed pools, while Jupiter can route across more pools, so CoinGecko's figure is the conservative one. This sum approximates what a router finds; cross-token pools can overlap and do not guarantee additive executable depth. Jupiter quote API fills verify size-specific costs: sell cost = 1 − USDC proceeds / (shares sold × reference); buy cost = USDC paid / (shares bought × reference) − 1. Quotes are point-in-time routes, not executed trades. USDC is treated as one US dollar; fees outside a quote and transaction costs are excluded."),
        ("Sale capacity", "The largest sale within 1% uses the first crossing of a sell cost above 1%, treating a missing route as a limit. Recorded bisection returns the largest passing quoted size and an upper bound, using at most five extra quotes. Without it, interpolate successful ladder costs linearly in dollar size and label the result ladder estimate. A failed route supplies a bound only. A passing highest rung is a lower bound, displayed with ≥. If the $1,000 rung fails, show under $1k. The median uses available numeric capacities, including estimates and lower bounds, with the sample count shown; under-$1k and missing capacities are excluded."),
        ("Session", "Stocks and ETFs use America/New_York, 09:30–16:00 weekdays, with the supplied holidays and 13:00 early closes. The calendar covers November 2026 through January 2027 only. Outside that window the session is unknown. Gold trading hours exclude Friday 17:00 through Sunday 18:00 and the daily 17:00–18:00 break in New York; its US-equity session field is n/a. A snapshot measures a gap at one time; it does not establish that gaps widen during closed sessions. History bands mark observed closed-session samples using midpoint boundaries, not exact session transitions."),
        ("While the US market is closed", "Measured over 18 hourly snapshots on 3-4 December 2026 (12 with the US market closed): the perp index kept moving while the exchange was closed (median move 2.45% between 22:25 and 05:25 UTC), and no venue moved toward the Solana token prices when the market closed; each venue's median distance to the token price was 0.30-0.40% both open and closed. Gaps were no smaller while closed (median 0.31% closed, 0.34% open). We found no sign that the index follows the tokens it is compared with."),
        ("Funding and controls", "Funding rates and basis are shown exactly in the reporting venue's units from CoinGecko /derivatives. Funding intervals differ and are unknown here; funding is never annualised. Mint controls report issuer powers found by Solana RPC, without judging the asset. Unknown controls are never treated as absent."),
        ("Data boundary", "Pages and history contain derived results and current-snapshot display values only. Raw API responses and credentials stay outside the published site. No page uses a live API key. The independent recheck replays reference, conversion, gap, scope and headline arithmetic from the private snapshot without importing the production model or reference module."),
        ("Holdings and swaps", "On request, the browser sends an address to Jupiter Ultra holdings and sums each mint's uiAmount across accounts. This amount already includes Token-2022 scaling. Holdings values use the snapshot reference; sell costs use the nearest dollar-size snapshot rung, including failed routes. Other issuers are shown when their gap or $10k buy cost is lower. Live swap previews use Jupiter with 50 basis points slippage and costs relative to the snapshot reference, treating USDC as $1. Signing requires an explicit second click, a connected Wallet Standard account and a quote younger than 30 seconds; a simulation error prevents signing. The wallet signs and sends the transaction. The browser never calls Solana RPC. No address or quote is stored by this site."),
    ]
    if _graded_fills(fills):
        sections.append((
            "Real swaps",
            "Each swap made through the page is read from Solana by its signature. "
            "Shares use the mint multiplier in force at the block time. "
            "The fill is compared with the perp-index reference fetched right after the swap (its index time is shown) "
            "and with the token/USDC pool's last 1-second candle before the fill, priced in USDC.",
        ))
    history_html = history_strip(history)
    body = '<section><h1>Method</h1></section>' + history_html + '<div class="method">' + "".join(
        f'<section><h2>{esc(title)}</h2><p>{esc(text)}</p></section>' for title, text in sections) + '</div>'
    method_sources = ["identity", "reference", "price", "gap", "fills", "depth", "controls", "hedge"]
    if _graded_fills(fills):
        method_sources += ["real_fill", "real_index", "real_pool"]
    extra_sources = [("US session", "Supplied calendar")]
    if history_html:
        extra_sources.append((
            "Headline count by snapshot",
            "Historical derived snapshots · Includes missing $10k routes · Old snapshots without this count omitted · Shaded bands: observed closed sessions, midpoint boundaries · Snapshot scopes may differ",
        ))
    return page("Method", body, d, sources=method_sources, extra_sources=extra_sources)


def render(derived, out, history=None, fills=_LOAD_FILLS, alt_scope=False):
    if fills is _LOAD_FILLS:
        from .run import load_fills
        fills = load_fills()
    derived = headline_scope(derived, alt_scope)
    out = Path(out)
    (out / "asset").mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    api = out / "api"
    package = api / "_rwadesk"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text('', encoding="utf-8")
    for name in ("common.py", "reference.py", "live.py", "mint.py", "feed.py"):
        shutil.copyfile(Path(__file__).with_name(name), package / name)
    shutil.copyfile(Path(__file__).with_name("vercel_api.py"), api / "live.py")
    shutil.copyfile(Path(__file__).with_name("vercel_feed.py"), api / "swaps.py")
    scoped = {t["rwa_id"] for t in derived["tokens"] if t.get("in_scope")}
    write_json(api / "_live_assets.json", {
        r["id"]: {"symbol": r["symbol"], "solana_tokens": [
            {"symbol": t["symbol"]} for t in derived["tokens"] if t["rwa_id"] == r["id"]]}
        for r in derived["rwas"] if r["id"] in scoped})
    write_json(out / "vercel.json", {"functions": {"api/live.py": {"maxDuration": 10}, "api/swaps.py": {"maxDuration": 15}}})
    # Only tradeable assets have public drill-downs. Both index tables link here.
    ids = {t["rwa_id"] for t in derived["tokens"] if t["tradeable"]}
    wanted = {slug(r["id"]) + ".html" for r in derived["rwas"] if r["id"] in ids}
    for old in (out / "asset").glob("*.html"):
        if old.name not in wanted:
            old.unlink()
    (out / "assets" / "tokens.js").write_text(
        "document.getElementById(\"tokens-data\").textContent=JSON.stringify(" + token_json(derived) + ");", encoding="utf-8")
    (out / "index.html").write_text(index_page(derived, history, "assets/tokens.js", fills), encoding="utf-8")
    records = audit_records(derived)
    write_json(out / "audit.json", records)
    with (out / "audit.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=AUDIT_COLUMNS)
        writer.writeheader()
        writer.writerows(records)
    (out / "audit.html").write_text(audit_page(derived, records), encoding="utf-8")
    (out / "fills").mkdir(exist_ok=True)
    wanted_fills = {slug(f['signature']) + '.html' for f in _graded_fills(fills) if f.get('signature')}
    for old in (out / "fills").glob("*.html"):
        if old.name not in wanted_fills:
            old.unlink()
    for fill in _graded_fills(fills):
        if fill.get('signature'):
            (out / "fills" / (slug(fill['signature']) + '.html')).write_text(fill_page(derived, fill), encoding="utf-8")
    (out / "method.html").write_text(method_page(derived, fills, history), encoding="utf-8")
    for rwa in derived["rwas"]:
        if rwa["id"] in ids:
            (out / "asset" / (slug(rwa["id"]) + ".html")).write_text(asset_page(derived, rwa, fills), encoding="utf-8")
    (out / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out / "assets" / "theme.js").write_text(THEME_JS, encoding="utf-8")
    (out / "assets" / "desk.js").write_text(DESK_JS, encoding="utf-8")
    for name in ("live.js", "decide.js", "audit.js"):
        shutil.copyfile(ASSETS / name, out / "assets" / name)
    for path in ASSETS.glob("*.svg"):
        shutil.copyfile(path, out / "assets" / path.name)
    if (ASSETS / "favicon.svg").is_file():
        shutil.copyfile(ASSETS / "favicon.svg", out / "favicon.svg")
    return out.resolve()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--derived", required=True)
    parser.add_argument("--history")
    parser.add_argument("--fills")
    parser.add_argument("--alt-scope", action="store_true")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    fills = read_json(args.fills)["fills"] if args.fills else _LOAD_FILLS
    result = render(read_json(args.derived), args.out, read_json(args.history) if args.history else None, fills, alt_scope=args.alt_scope)
    print(f"Render: {result}")


if __name__ == "__main__":
    main()
