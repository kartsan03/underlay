"""Static Rails UI. Receives derived values only, never raw API responses."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
import json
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
.wrap{max-width:1440px;margin:auto;padding:0 24px;overflow-wrap:break-word}.topbar{border-bottom:1px solid var(--line)}
.header-line{min-height:48px;display:flex;align-items:center;justify-content:space-between;gap:12px 24px;flex-wrap:wrap;padding-top:10px;padding-bottom:10px}
nav{display:flex;align-items:center;gap:20px;flex-wrap:wrap}button,input,select{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);padding:4px 8px;max-width:100%}button{cursor:pointer}button:disabled{color:var(--ink-2);cursor:default}[hidden]{display:none!important}
.wrap,.header-line>*,.kpi>*,.secondaries,.metric{min-width:0}.sources{overflow-wrap:anywhere}
.wallet-controls,.swap-inputs{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.wallet-controls input{width:26em;min-width:0}.swap-panel{border-top:1px solid var(--line);padding:12px 0;margin-top:12px}.swap-panel label{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.swap-panel input{width:12em}.swap-panel p{white-space:normal}.swap-host{min-width:0}
.kpi{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;margin:32px 0 24px}.primary{font-size:var(--t-primary);font-weight:500;line-height:1;letter-spacing:-.02em;white-space:nowrap;margin-bottom:12px}
.scope{max-width:66ch;color:var(--ink-2)}.secondaries{display:flex;flex-wrap:wrap;gap:16px 28px}.metric{display:flex;flex-direction:column;text-decoration:none}.sec{font-size:var(--t-secondary);font-weight:500}
section{margin:28px 0 36px}.scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}table{width:100%;border-collapse:collapse;font-size:var(--t-base)}
th{text-align:left;color:var(--ink-2);background:var(--surface);white-space:nowrap}th,td{border-bottom:1px solid var(--line);padding:10px 12px;vertical-align:top}
th:first-child,td:first-child{padding-left:0}td{min-width:108px;overflow-wrap:break-word}td:first-child{min-width:152px}.numeric{white-space:nowrap}td small{display:block;font-size:var(--t-meta);color:var(--ink-2)}
.sources{margin:10px 0 0}.bad{background:var(--accent);color:var(--accent-ink);padding:1px 4px}.code{font:400 var(--t-meta)/1.5 'Space Mono',monospace;overflow-wrap:anywhere}
.strip.phone-strip{display:none}.strip{display:block;width:100%;height:auto;color:var(--ink);overflow:visible}.axis,.tick,.history-line{stroke:var(--line);stroke-width:1}.point{fill:var(--ink)}.problem{fill:var(--accent)}.closed{fill:var(--surface)}.strip text{fill:var(--ink-2);font:400 var(--t-meta) 'Space Grotesk',sans-serif}.history-line{fill:none;stroke:var(--ink)}
.method{max-width:88ch}.method section{border-top:1px solid var(--line);padding-top:20px}.method h2{font-size:var(--t-secondary)}
footer{border-top:1px solid var(--line);padding:24px 0;margin-top:48px}.attribution{display:flex;align-items:center;gap:24px;flex-wrap:wrap}.attr-item{display:inline-flex;align-items:center;gap:10px;color:var(--ink-2);text-decoration:none}.attr-item img{height:22px;width:auto;filter:grayscale(1)}.logo-dark{display:block}.logo-light{display:none}html[data-theme=light] .logo-dark{display:none}html[data-theme=light] .logo-light{display:block}
:focus-visible{outline:1px solid var(--ink);outline-offset:3px}
@media(max-width:700px){.wrap{padding:0 16px}.header-line{padding-top:12px;padding-bottom:12px;align-items:flex-start}.header-line>*{max-width:100%}.kpi{flex-direction:column;align-items:stretch;gap:20px}.secondaries{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 24px}.primary{font-size:var(--t-primary);white-space:normal;overflow-wrap:break-word}.strip-wrap{min-width:0}.attribution{align-items:flex-start;flex-direction:column}td{padding:10px}}
@media(max-width:599px){.strip.desktop-strip{display:none}.strip.phone-strip{display:block}}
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

# Kept as readable source; embedded inline so file:// works without modules or a server.
WALLET_JS = (ASSETS / "wallet.js").read_text(encoding="utf-8")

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


def page(title, body, derived, prefix="", wallet=False):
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
            f'<script src="{prefix}assets/theme.js" defer></script>'
            + ('<script id="wallet-script">' + WALLET_JS + '</script>' if wallet else '') + '</body></html>')


def cost_strip(tokens):
    views = []
    for width, height, cls in ((1000, 108, "desktop-strip"), (360, 180, "phone-strip")):
        left, right = 24, width - 24
        baseline = height - 34
        dots = []
        for i, t in enumerate(sorted(tokens, key=lambda t: (t["sell_10k_cost_pct"] is None, t["sell_10k_cost_pct"] or 0))):
            cost = t["sell_10k_cost_pct"]
            clipped = cost is None or cost > .05
            x = left + min(.05, max(0, cost if cost is not None else .05)) / .05 * (right - left)
            y = 24 + i % 5 * (24 if width == 360 else 9)
            problem = cost is None or cost > .01 + 1e-12
            dot_cls = "problem" if problem else "point"
            title = (f'<title>{symbol(t["symbol"])} · Sell $10k cost '
                     + (cost_pct(cost) if cost is not None else "no $10k route")
                     + (" · clipped at axis limit" if clipped or cost is not None and cost < 0 else "") + '</title>')
            shape = (f'<path class="{dot_cls}" d="M{x-4:.2f},{y+4} L{x+4:.2f},{y+4} L{x:.2f},{y-4} Z">{title}</path>'
                     if clipped else f'<circle class="{dot_cls}" cx="{x:.2f}" cy="{y}" r="3">{title}</circle>')
            dots.append(f'<a href="asset/{slug(t["rwa_id"])}.html">{shape}</a>')
        ticks = "".join(f'<text x="{left + value / 5 * (right-left):.2f}" y="{height-9}" text-anchor="middle">{value}%</text>'
                        for value in (0, 1, 3, 5))
        views.append(f'<svg class="strip {cls}" viewBox="0 0 {width} {height}" role="img" aria-label="Sell $10k cost, 0 to 5 percent; one marker per in-scope token">'
                     f'<line class="axis" x1="{left}" x2="{right}" y1="{baseline}" y2="{baseline}"/>'
                     + ticks + "".join(dots) + '</svg>')
    return ('<section aria-label="Executable sell cost distribution"><div class="strip-wrap">' + "".join(views)
            + '</div><p class="sources">Sources: ' + esc(SOURCES["fills"])
            + ' · One marker per in-scope token · Triangles: above 5% or no $10k route · Negative costs at 0% · Accent: cost &gt; 1% or no route</p></section>')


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
        xs = [left + (t - times[0]) / span * (right-left) if span else width / 2 for t in times]
        ys = [height - 34 - (height - 60) * (r["sell_10k_over_1pct_n"] - minimum) / (maximum - minimum)
              if maximum > minimum else (height - 8) / 2 for r in history]
        bands, dots = [], []
        for i, row in enumerate(history):
            start = (xs[i - 1] + xs[i]) / 2 if i else left
            end = (xs[i] + xs[i + 1]) / 2 if i + 1 < len(xs) else right
            if row["session"]["state"] == "closed":
                bands.append(f'<rect class="closed" x="{start:.2f}" y="15" width="{end-start:.2f}" height="{height-47}"/>')
            dot_cls = "problem" if row["sell_10k_over_1pct_n"] > 0 else "point"
            dots.append(f'<circle class="{dot_cls}" cx="{xs[i]:.2f}" cy="{ys[i]:.2f}" r="3"><title>'
                        f'{esc(row["fetched_at"])} · {row["sell_10k_over_1pct_n"]} of {row["scope_n"]}</title></circle>')
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in zip(xs, ys))
        labels = (f'<text x="{left-8}" y="{height-34}" text-anchor="end" aria-label="Minimum count">{minimum}</text>'
                  f'<text x="{left-8}" y="26" text-anchor="end" aria-label="Maximum count">{maximum}</text>'
                  if maximum > minimum else
                  f'<text x="{left-8}" y="{ys[0]:.2f}" text-anchor="end" aria-label="Minimum and maximum count">{minimum}</text>')
        labels += (f'<text x="{xs[-1]+8:.2f}" y="{ys[-1]:.2f}" aria-label="Latest count">'
                   f'{history[-1]["sell_10k_over_1pct_n"]}</text>')
        # Dates only on the axis; exact timestamps are in the marker tooltips.
        views.append(f'<svg class="strip {cls}" viewBox="0 0 {width} {height}" role="img" aria-label="Historical sell $10k over-one-percent count; shaded bands mark closed US sessions">'
                     + "".join(bands) + f'<polyline class="history-line" points="{points}"/>' + "".join(dots) + labels
                     + f'<text x="{left}" y="{height-9}">{esc(history[0]["fetched_at"][:10])}</text>'
                     + f'<text x="{right}" y="{height-9}" text-anchor="end">{esc(history[-1]["fetched_at"][:10])}</text></svg>')
    return ('<section><h2>Sell $10k cost over 1% by snapshot</h2><div class="strip-wrap">' + "".join(views)
            + '</div><p class="sources">Sources: historical derived snapshots · ' + esc(SOURCES["fills"])
            + ' · Includes missing $10k routes · Old snapshots without this count omitted · Shaded bands: observed closed sessions, midpoint boundaries · Snapshot scopes may differ</p></section>')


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
        return '<span class="bad">no $10k route</span>'
    return '<span class="bad">no route at this size</span>' if quote and quote["status"] == "no route at this size" else esc(quote["status"]) if quote else "—"


def token_records(d):
    """Explicit public allowlist: derived token facts, never venue rows or credentials."""
    fields = ("mint", "symbol", "issuer", "asset", "rwa_id", "decimals", "share_multiplier",
              "per_share_price", "reference_price", "gap_pct", "comparable", "in_scope")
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


def wallet_controls(holdings=False):
    return ('<div class="wallet-controls">' +
            ('<label for="holdings-address">Solana address</label><input id="holdings-address" type="text" spellcheck="false" autocomplete="off">'
             '<button id="holdings-lookup" type="button">Look up</button>' if holdings else '') +
            '<select id="wallet-select" aria-label="Wallet" hidden></select>'
            '<button id="wallet-connect" type="button" hidden>Connect wallet</button></div>'
            '<p id="wallet-status" role="status" aria-live="polite"></p>'
            '<p class="meta">Your address goes from your browser to Jupiter\'s API. This site has no server.</p>')


def holdings_panel():
    # Dynamic rows use the same table wrapper and typography as snapshot rows.
    html = table(["Token / issuer", "Shares", "Value at reference", "Last trade vs reference", "Sell now", "Sale within 1%",
                  "Controls", "Cheaper issuer", "Swap"], [], ["fills", "reference", "controls"],
                 empty="Look up an address or connect a wallet")
    return ('<section id="your-holdings"><h2>Your holdings</h2>' + wallet_controls(True)
            + html.replace('<tbody>', '<tbody id="holdings-body">')
            + '<p id="holdings-other"></p></section>')


def outside_reason(t):
    return " · ".join(label for condition, label in (
        (t["reserve_usd"] < 25000 if "reserve_usd" in t else t.get("reserve_band") == "$5k-$25k", "reserve under $25k"),
        (t["volume_24h_usd"] <= 0 if "volume_24h_usd" in t else t.get("traded_24h") is False, "no trades in 24 h"),
        (t["reference_quality"] not in ("ok", "single venue"), "reference weak")) if condition)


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
                       f'target="_blank" rel="noopener noreferrer">{esc(short_sig)}</a>')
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
            + lead + table(headers, rows, ["real_fill", "real_index", "real_pool"]) + "</section>")


def index_page(d, history=None, tokens_src=None, fills=None):
    h = d["headline"]
    metric = f'{h["sell_10k_over_1pct_n"]} of {h["scope_n"]}'
    time_label = d["fetched_at"].replace("T", " ").replace("Z", " UTC")
    scope = (f'tokenized stocks, ETFs and gold on Solana cost more than 1% to sell $10k, against CoinGecko\'s perp-index price (median of fresh venues, /derivatives) '
             f'· reserve ≥ $25k · {time_label} · US market {h["session"]["state"]} '
             f'· incl. {h["sell_10k_no_route_n"]} with no $10k route')
    metrics = [
        (pct(h["median_sell_10k_pct"], False), "Median sell $10k cost"),
        (pct(h["median_buy_10k_pct"], False), "Median buy $10k cost"),
        (pct(h["median_round_trip_10k_pct"], False), "Median round trip $10k"),
        ((f'{h["depth_10k_n"]} of {h["depth_known_n"]}', f'CoinGecko depth ≥ $10k within 2% · Jupiter confirms {h["depth_10k_confirmed_n"]}')
         if "depth_10k_n" in h else (money(h["median_depth_down_usd"]), "Median depth −2% · CoinGecko")),
        (f'{h["last_trade_holds_1k_n"]} of {h["over_1pct_n"]}', "Last-trade gaps over 1% that hold at $1k executable prices"),
    ]
    secondaries = "".join(f'<a class="metric" href="#tokens"><span class="sec">{esc(value)}</span><span class="meta">{esc(label)}</span></a>'
                          for value, label in metrics)
    body = (f'<div class="kpi"><div><div class="primary" id="primary">{metric}</div><div class="scope">{esc(scope)}</div>'
            + headline_range(history, d["fetched_at"]) + f'</div><div class="secondaries">{secondaries}</div></div>')
    age = h.get("median_reference_age_min")
    age_label = f", median {age:.0f} min old" if age is not None else ""
    window = d.get("quote_window")
    quotes_label = (f' · Jupiter quotes {timestamp(window["start"]):%H:%M}–{timestamp(window["end"]):%H:%M} UTC'
                    if window else "")
    skew = h.get("median_quote_index_skew_min")
    skew_label = (f' · quotes a median {skew:.0f} min from the index time (90th percentile {h["p90_quote_index_skew_min"]:.0f} min)'
                  if skew is not None and h.get("p90_quote_index_skew_min") is not None else "")
    body += (f'<p class="meta">Reference: perp index median, not the exchange quote{age_label}{quotes_label}{skew_label} · Fresh venues only · '
             'Volume &gt; 0 · Reference quality: ok or single venue · Medians exclude missing values'
             + (f' · Median CoinGecko depth −2% {esc(money(h["median_depth_down_usd"]))}' if "depth_10k_n" in h else "") + '</p>'
             f'<p class="sources">Sources: {esc(SOURCES["fills"])} · {esc(SOURCES["depth"])} · '
             f'{esc(SOURCES["gap"])} · Scope: {esc(SOURCES["price"])} · US session: supplied calendar</p>')
    if d.get("notes", {}).get("partial_snapshot"):
        body += '<p><span class="bad">Partial snapshot · fetch stopped at the call cap</span></p>'
    body += swaps_section(fills, rwas=d.get("rwas"))
    body += cost_strip([t for t in d["tokens"] if t.get("in_scope")])
    body += holdings_panel()
    body += history_strip(history)
    scoped_rows, outside_rows = [], []
    for t in sorted([t for t in d["tokens"] if t["tradeable"] and t["comparable"]],
                    key=lambda t: (t["sell_10k_cost_pct"] is not None, -(t["sell_10k_cost_pct"] or 0))):
        link = f'asset/{slug(t["rwa_id"])}.html'
        token = f'<a href="{link}">{symbol(t["symbol"])}<small>{esc(t["issuer"])}</small></a>'
        row = [token, esc(t["asset"]),
               money(t["reference_price"]) + f'<small>{t["reference_venue_count"]} venues · {esc(t["reference_quality"])}'
               + (f' · quotes {t["quote_index_skew_min"]:.0f} min from index time' if t.get("quote_index_skew_min") is not None else "")
               + '</small>',
               badge(t["gap_pct"]), fill_label(t, "sell", 1000), fill_label(t, "sell"), fill_label(t, "buy"),
               badge(t["round_trip_10k_pct"], absolute=False), capacity_label(t),
               money(t["depth"]["down_usd"]) + ('<small>partial pool coverage</small>'
                    if t["depth"]["down_usd"] is not None and not t["depth"].get("complete") else ""),
               esc(short_controls(t))]
        if t["in_scope"]:
            scoped_rows.append(row)
        else:
            outside_rows.append(row + [esc(outside_reason(t))])
    headers = ["Token / issuer", "Asset", "Reference (venues)", "Last trade vs reference", "Sell $1k cost", "Sell $10k cost", "Buy $10k cost", "Round trip $10k", "Sale within 1%", "Depth −2% · CoinGecko", "Controls"]
    sources = ["identity", "price", "reference", "gap", "fills", "depth", "controls"]
    body += '<section id="tokens"><h2>Headline scope</h2>' + table(headers, scoped_rows, sources) + '</section>'
    body += '<section id="outside-scope"><h2>Outside headline scope</h2>' + table(headers + ["Reason"], outside_rows, sources) + '</section>'
    rows = [[f'<a href="asset/{slug(t["rwa_id"])}.html">{symbol(t["symbol"])}</a>', esc(t["issuer"]),
             raw(t["raw_ratio"]), raw(t["ratio"]), esc(t["not_comparable_reason"])]
            for t in d["tokens"] if t["tradeable"] and not t["comparable"]]
    body += '<section id="not-comparable"><h2>Not comparable · tradeable</h2>' + table(
        ["Token", "Issuer", "Raw price / reference", "After conversion", "Reason"], rows,
        ["identity", "price", "reference", "controls"]) + '</section>'
    body += tokens_data(d, tokens_src)
    return page("Snapshot", body, d, wallet=True)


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


def asset_page(d, rwa, fills=None):
    tokens = [t for t in d["tokens"] if t["rwa_id"] == rwa["id"] and t["tradeable"]]
    ref, comp, hedge = rwa["reference"], rwa["comparison"], rwa["hedge"]
    age = ref.get("age_minutes")
    age_label = f" · {age:.0f} min old" if age is not None else ""
    body = f'<section><h1>{esc(rwa["name"])}</h1><p class="meta">{esc(rwa["session"]["label"])} · {esc(SOURCES["identity"])}</p>'
    body += f'<div class="primary">{money(ref["price"])}</div><p class="scope">Perp index median · {ref["venue_count"]} venues{age_label} · {esc(ref["quality"])} · interquartile spread {pct(ref.get("venue_iqr"), False)} · full range {pct(ref["venue_spread"], False)}</p>'
    body += f'<p class="sources">Sources: {esc(SOURCES["reference"])}</p></section>'
    rows = [[symbol(t["symbol"]), esc(t["issuer"]), money(t["per_share_price"]), badge(t["gap_pct"]),
             fill_label(t, "buy"), fill_label(t, "sell"), esc(t["not_comparable_reason"]) if not t["comparable"] else "comparable"] for t in tokens]
    body += '<section><h2>Issuer comparison</h2>' + table(["Token", "Issuer", "Per-share price", "Last trade vs reference", "Buy $10k cost", "Sell $10k cost", "Units"], rows,
                                                       ["identity", "price", "reference", "fills", "controls"])
    # Issuer names stay exclusively in table data cells.
    best_buy, best_sell = comp["cheapest_buy_10k"], comp["best_sell_10k"]
    rows = [["Last trade vs reference spread between issuers", pct(comp["gap_spread"], False), "—"],
            ["Cheapest buy · $10k", badge(best_buy["buy_10k_cost_pct"], False) if best_buy else "—", esc(best_buy["issuer"]) if best_buy else "—"],
            ["Best sell · $10k", badge(best_sell["sell_10k_cost_pct"], False) if best_sell else "—", esc(best_sell["issuer"]) if best_sell else "—"]]
    body += table(["Measure", "Value", "Issuer"], rows, ["gap", "fills", "identity"]) + '</section>'
    body += ('<section><h2>Reference venues and hedge</h2>'
             f'<p>Open interest: {money(hedge["total_open_interest_usd"])} · Median basis: {raw(hedge["median_basis"])}</p>'
             f'<p class="sources">Sources: {esc(SOURCES["hedge"])} · Kept venues only · '
             + ("Open interest complete" if hedge["open_interest_complete"] else "Open interest partially reported") + '</p>')
    if isinstance(ref["kept"], list):
        rows = [[esc(v["market"]) + f'<small>{symbol(v["symbol"])}</small>', money(v["index"]), money(v["price"]),
                 raw(v["basis"]), raw(v["funding_rate"]), money(v["open_interest"]),
                 f'{v["age_seconds"] / 3600:.2f} h' if v["age_seconds"] is not None else "—", esc(v["reason"])]
                for v in ref["kept"] + ref["dropped"]]
        body += table(["Venue / contract", "Index", "Price", "Basis · raw", "Funding · as reported", "Open interest", "Age", "Disposition"], rows, ["hedge"])
    else:
        body += '<p class="meta">Slim sample · per-venue rows omitted; counts by disposition below.</p>'
        rows = [[esc(reason), str(count)] for group in (ref["kept"], ref["dropped"]) for reason, count in group.items()]
        body += table(["Disposition", "Venue / contract count"], rows, ["hedge"])
    body += '</section>'
    rows = []
    for t in tokens:
        for q in t["ladder"]:
            rows.append([symbol(t["symbol"]), esc(q["side"]), money(q["size_usd"]) + ('<small>bisection</small>' if q.get("refine") else ""),
                         esc(q["at"][11:19]) if q.get("at") else "—", raw(q["shares"]), money(q["cash_usd"]),
                         badge(q["cost_pct"], absolute=False),
                         '<span class="bad">no route at this size</span>' if q["status"] == "no route at this size" else esc(q["status"])])
    body += '<section><h2>Jupiter ladder</h2>' + table(["Token", "Side", "Nominal size", "Quoted at (UTC)", "Shares", "USDC", "Cost vs reference", "Route"],
                                                     rows, ["fills", "reference", "controls"]) + '</section>'
    rows = [[symbol(t["symbol"]) + f'<small class="code">{esc(t["mint"])}</small>', capacity_label(t), multiplier_label(t, d["fetched_at"]), raw(t["share_multiplier"]),
             esc(t["multiplier_flag"]) if t["multiplier_flag"] else "raw price ÷ multiplier",
             esc(short_controls(t)), f'<span class="code">{esc(control_details(t["controls"]))}</span>'] for t in tokens]
    body += '<section><h2>Controls and share conversion</h2>' + table(
        ["Token / mint", "Sale within 1%", "On-chain multiplier", "Fill multiplier", "Price rule", "Flags", "Mint controls"], rows,
        ["controls", "fills"]) + '</section>'
    rows = [[symbol(t["symbol"]), esc(p["market"]), esc(p["target"]), money(p["down_usd"]), money(p["up_usd"])]
            for t in tokens for p in t["depth"]["pools"]]
    body += '<section><h2>CoinGecko pool depth</h2>' + table(["Token", "Pool venue", "Paired token", "Down 2%", "Up 2%"], rows, ["depth"]) + '</section>'
    body += swaps_section(fills, rwa["id"], [rwa])
    body += '<section id="swap-preview"><h2>Swap preview</h2>' + wallet_controls()
    for t in tokens:
        if t["comparable"]:
            body += f'<div class="swap-host" data-swap-mint="{esc(t["mint"])}"><h3>{symbol(t["symbol"])}</h3></div>'
    body += '</section>' + tokens_data({**d, "tokens": [t for t in d["tokens"] if t["rwa_id"] == rwa["id"]]})
    return page(rwa["name"], body, d, "../", wallet=True)


def method_page(d, fills=None):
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
        ("Reference age", reference_age),
        ("Filters and quality", "Keep perpetuals with no expiry, a positive index and a trade in the preceding two hours. Exclude symbols containing a token symbol of the asset (upper case, letters and digits only, trailing token-symbol digits stripped, at least four characters, different from the asset symbol). Use one contract per named venue: freshest trade, then highest open interest. Drop indexes more than 5% from the first median, then recompute. Quality is ok with at least two venues whose middle half (interquartile range) spans at most 1% of the reference; a single venue needs at least $1 million open interest. Other references are weak. Hedge totals include kept venues only."),
        ("Shares and comparability", "Solana RPC getMultipleAccounts reads the mint's ScaledUiAmount multiplier. Divide the raw-token price from CoinGecko onchain tokens/multi by that multiplier. Raw token amounts in fills become shares using the same effective multiplier. If dividing leaves a gap beyond 10% while the original price is within 10%, retain the original price (the price source is already per share) and flag it; fills still convert raw amounts with the mint multiplier, and the quote ladder for such a token is re-sized with the per-raw-unit price. An unavailable or malformed multiplier is unknown. Pre-IPO tokens have no exchange price. Gold ratios near 1 / 31.1035 indicate grams rather than troy ounces. Remaining gaps beyond ±10% are not comparable; near-integer ratios are labelled as possible splits or ratios, without claiming the cause."),
        ("Scope", "A tradeable token has a positive price and at least $5,000 reserve. The headline includes stocks, ETFs and gold with at least $25,000 reserve, positive 24-hour volume, comparable units, and reference quality ok or single venue. Exclusion counts cover tradeable tokens. The main table contains headline-scope tokens only; a second table gives reasons for comparable tradeable tokens outside that scope. The headline counts sell $10k costs over 1%, including tokens with no $10k route. The no-route count is disclosed. Median costs, round trips and depth exclude missing values. A last-trade gap over +1% holds only if the $1k sell price is still over +1%; one below −1% holds only if the $1k buy price is still below −1%. Missing quotes do not confirm a gap. Quantiles interpolate linearly at (n − 1) × percentile. Issuer gap spread uses headline-scope tokens of different issuers; only headline-scope tokens enter that spread."),
        ("Depth and fills", "CoinGecko /coins/{id}/tickers?depth=true reports the cost to move each pool ±2%. Sum only mint-matched Solana DEX rows without stale or anomaly flags. Missing depth stays unknown. The index page counts tokens whose CoinGecko depth within 2% is at least $10k and how many of them Jupiter sells $10k within 2%; CoinGecko's depth sums the listed pools, while Jupiter can route across more pools, so CoinGecko's figure is the conservative one. This sum approximates what a router finds; cross-token pools can overlap and do not guarantee additive executable depth. Jupiter quote API fills verify size-specific costs: sell cost = 1 − USDC proceeds / (shares sold × reference); buy cost = USDC paid / (shares bought × reference) − 1. Quotes are point-in-time routes, not executed trades. USDC is treated as one US dollar; fees outside a quote and transaction costs are excluded."),
        ("Sale capacity", "The largest sale within 1% uses the first crossing of a sell cost above 1%, treating a missing route as a limit. Recorded bisection returns the largest passing quoted size and an upper bound, using at most five extra quotes. Without it, interpolate successful ladder costs linearly in dollar size and label the result ladder estimate. A failed route supplies a bound only. A passing highest rung is a lower bound, displayed with ≥. If the $1,000 rung fails, show under $1k. The median uses available numeric capacities, including estimates and lower bounds, with the sample count shown; under-$1k and missing capacities are excluded."),
        ("Session", "Stocks and ETFs use America/New_York, 09:30–16:00 weekdays, with the supplied holidays and 13:00 early closes. The calendar covers November 2026 through January 2027 only. Outside that window the session is unknown. Gold is n/a. A snapshot measures a gap at one time; it does not establish that gaps widen during closed sessions. History bands mark observed closed-session samples using midpoint boundaries, not exact session transitions."),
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
    body = '<section><h1>Method</h1></section><div class="method">' + "".join(
        f'<section><h2>{esc(title)}</h2><p>{esc(text)}</p></section>' for title, text in sections) + '</div>'
    return page("Method", body, d)


def render(derived, out, history=None, fills=None):
    out = Path(out)
    (out / "asset").mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    # Only tradeable assets have public drill-downs. Both index tables link here.
    ids = {t["rwa_id"] for t in derived["tokens"] if t["tradeable"]}
    wanted = {slug(r["id"]) + ".html" for r in derived["rwas"] if r["id"] in ids}
    for old in (out / "asset").glob("*.html"):
        if old.name not in wanted:
            old.unlink()
    (out / "assets" / "tokens.js").write_text(
        "document.getElementById(\"tokens-data\").textContent=JSON.stringify(" + token_json(derived) + ");", encoding="utf-8")
    (out / "index.html").write_text(index_page(derived, history, "assets/tokens.js", fills), encoding="utf-8")
    (out / "method.html").write_text(method_page(derived, fills), encoding="utf-8")
    for rwa in derived["rwas"]:
        if rwa["id"] in ids:
            (out / "asset" / (slug(rwa["id"]) + ".html")).write_text(asset_page(derived, rwa, fills), encoding="utf-8")
    (out / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out / "assets" / "theme.js").write_text(THEME_JS, encoding="utf-8")
    for path in ASSETS.glob("*.svg"):
        shutil.copyfile(path, out / "assets" / path.name)
    return out.resolve()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--derived", required=True)
    parser.add_argument("--history")
    parser.add_argument("--fills")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    fills = read_json(args.fills)["fills"] if args.fills else None
    result = render(read_json(args.derived), args.out, read_json(args.history) if args.history else None, fills)
    print(f"Render: {result}")


if __name__ == "__main__":
    main()
