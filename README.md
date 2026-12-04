# rwa-desk

What it costs to get in or out of a tokenized stock or gold token on Solana,
compared with a fresh perpetual-index median. Trading track: tokenized-asset
premium tracker, with funding, executable quote costs, and issuer controls.

## Try it without a key

Render the captured, derived judge sample with one command:

```sh
python3 -m rwadesk.render --derived docs/sample/derived.json --out site/
```

Open `site/index.html` directly. Python 3.11 and its standard library are enough;
no database, package install, API key or local server is needed. The snapshot
tables work offline. Wallet holdings and current swap previews require the
browser to reach Jupiter. The coordinator supplies `docs/sample/derived.json`
from a live run; `tests/fixtures/derived-slim.json` is a small synthetic test
fixture, not a market finding.

To prepare a public sample from a private derived run:

```sh
python3 -m rwadesk.model --slim data/derived/latest.json docs/sample/derived.json
```

This keeps derived token facts and quote ladders for tradeable tokens; other
tokens keep identity only. Raw token prices, reserves and volumes are omitted;
reserve bands and trading flags preserve scope reasons. Only assets with a
tradeable token retain reference and comparison records. Kept/dropped perp
contracts become counts by disposition, and both hedge copies omit per-venue
funding rows. Asset pages display those counts with an omission note. The
sample uses compact JSON.

## Your holdings and swaps

The headline counts tokens costing more than 1% to sell $10k against the
perp-index reference, including missing $10k routes (disclosed separately).
Small secondary values show median sell, buy and round trip $10k costs,
CoinGecko depth −2%, and last-trade gaps over 1% that hold at $1k executable
prices. Missing values are excluded from medians. A positive last-trade gap
holds only when the $1k sell price remains over +1%; a negative one needs the
$1k buy price below −1%. Missing quotes cannot confirm a gap.

The main snapshot table contains only headline-scope tokens, sorted by sell
$10k cost descending, with missing routes first.
Comparable tradeable tokens outside that scope have a separate table with
reserve, volume and reference-quality reasons. Non-comparable tokens follow.
On asset pages, the controls table shows the multiplier in force at the
snapshot, plus scheduled multiplier changes with UTC dates. Costs beyond
±100% use a capped display label; the derived data retains the exact value.
The hero strip plots sell $10k cost from 0% to 5%; triangles at the right edge
mark costs above 5% or missing routes. History plots the same headline count;
older observations without it are omitted.

Under **Your holdings**, enter a Solana address and choose **Look up**, or use
**Connect wallet** when a Wallet Standard wallet registers. Multiple wallets
appear by name in a selector. The address travels directly from the browser to
Jupiter's keyless `/ultra/v1/holdings/{address}` endpoint. This site has no
server and stores no address. The browser never calls Solana RPC.

Each tracked holding sums Jupiter's `uiAmount` across token accounts; those
amounts already include Token-2022 scaling. Rows sort by value at the snapshot
reference, flag frozen accounts, show issuer powers, and identify an issuer
with a lower “Last trade vs reference” value or lower $10k buy cost for the
same asset. Tokens outside the derived universe are counted separately.
The displayed sale cost comes from
the nearest dollar-size snapshot rung, including a failed route; its size and
snapshot time remain visible. It is an estimate for the holding, not a fresh
executable quote.

Full holdings facts are included only for tradeable tokens (positive price,
reserve at least $5k). Other mints retain identity fields and show
“No DEX exit at size (reserve under $5k): exit through the issuer”, with
controls unknown. The rendered index loads this pruned data from local
`assets/tokens.js`, which works with `file://` and keeps the HTML small.

Choose **Swap**, then a target of USDC or the cheaper issuer's token. The
default sale is the smaller of the holding and $50 at the reference. Amounts
are shares; conversion back to raw units divides by `share_multiplier`, then
multiplies by `10^decimals` and floors with integer arithmetic. Asset pages
also offer buy-with-USDC and sell-to-USDC previews, defaulting to $50.

**Preview** calls Jupiter `/swap/v1/quote` with `slippageBps=50`. It shows both
amounts, cost versus the dated snapshot reference, Jupiter's reported price
impact, route labels and the quote's age. A looked-up address can preview but
cannot sign. With a connected wallet, a separate **Sign in wallet** click
builds the transaction through `/swap/v1/swap`, with dynamic compute limits
and automatic priority fees. Quotes must be younger than 30 seconds both
before and after building. Simulation errors prevent signing; edited amounts
or changed accounts require another preview. The wallet receives the decoded
versioned transaction through `solana:signAndSendTransaction` on
`solana:mainnet`. A returned signature links to Solscan. The wallet sends the
transaction; this site does not relay it.

## Run it

Python 3.11+, standard library only. Tests and the captured-data path are offline:

```sh
python3 -m unittest discover -s tests -v
python3 -m rwadesk.model --snapshot PRIVATE_SNAPSHOT.json.gz --universe PRIVATE_UNIVERSE.json --out data/derived/latest.json
python3 -m rwadesk.recheck --snapshot PRIVATE_SNAPSHOT.json.gz --universe PRIVATE_UNIVERSE.json --derived data/derived/latest.json
python3 -m rwadesk.history summarize --derived data/derived/latest.json --out data/history
python3 -m rwadesk.history build --dir data/history --out data/history.json
python3 -m rwadesk.render --derived data/derived/latest.json --history data/history.json --out site/
```

Open `site/index.html`; `t` toggles the theme. Fonts use the same Google Fonts
link as LTVProof, with a system fallback offline. No external JavaScript.

The coordinator can run the **live** pipeline after exporting
`COINGECKO_API_KEY` (optional `SOLANA_RPC_URL`):

```sh
python3 -m rwadesk.run --out data/
```

This reuses a complete universe younger than 24 hours, fetches a private gzip
snapshot, models it, independently rechecks it, and renders `data/site/` with
history. CoinGecko's default run cap is 1,500 attempts including retries;
`--cg-call-cap` overrides it. A cap or provider error stops the run before
rendering partial results. Individual commands:

```sh
python3 -m rwadesk.universe --out data/universe.json
python3 -m rwadesk.fetch --universe data/universe.json --out data/snapshots/2026-12-03/1225.json.gz
```

Fetch supports `--no-jupiter`, `--no-depth`, `--no-rpc`. Explicit runs quote on
every invocation, including odd UTC hours. Every quoted mint (reserve at
least $1k) gets both sell and buy $1k rungs. The executable mid averages those
two effective per-share prices before comparing with the reference; it is
unknown if either quote is missing. Round trip $10k adds buy and sell costs,
and is unknown if either is missing. Old snapshots without buy $1k still model.
Depth and RPC controls cover
tradeable mints (price positive, reserve at least $5k); skipped or unavailable
controls remain unknown, including the multiplier. Headline scope includes
stocks, ETFs and gold, with reserve at least $25k, volume positive, comparable
units and reference quality ok or single venue. Exclusion counts cover
tradeable tokens. Public asset pages cover tradeable assets.

The index is a reference, **not an exchange quote**. One freshest contract per
named venue prevents duplicate contracts from inflating reference quality;
ties use highest open interest. Closed sessions do not establish index
independence. The session calendar covers November 2026–January 2027 only.
Unknown dates stay unknown. Funding is shown raw, never annualised.

Pool depth is CoinGecko's ±2% approximation; Jupiter quotes are point-in-time
routes, not executed trades. Sale capacities show interpolation, bisection
bounds or a highest-rung lower bound. The median excludes unknown and under-$1k
capacities, includes numeric estimates and lower bounds, and shows its sample
count. USDC is assumed to equal $1; transaction costs outside quotes are omitted.

`data/` and `site/` are ignored. Keep raw API data private; publish derived pages
only. Fixtures are small and synthetic. No deployment is performed here. See
the generated Method page for the full rules.

## Real versus simplified

The measured headline uses Jupiter quote API execution costs against
CoinGecko's median fresh index from `/derivatives`.
CoinGecko `/onchain/networks/solana/tokens/multi` supplies the last-trade price,
reserve and volume. A last trade can be a buy or a sell; the cost to sell or
buy now comes from executable quotes. `/rwas/{id}?tokens=true` supplies identity and
issuer mapping; `/coins/{id}/tickers?depth=true` supplies pool depth. These
sources are named alongside the generated tables. Jupiter supplies
size-specific execution costs, live holdings and swap execution;
it does not replace the CoinGecko reference.

The snapshot reference is not live during wallet interaction. Current balances
can therefore be valued against an older reference or multiplier. Pool depth
is an approximation, other-issuer comparisons use snapshot gaps and $10k buy
costs, USDC is assumed to equal $1, and fees outside the quote are omitted.
Signing tests use fake wallets and fake HTTP responses; real extension
discovery, CORS, wallet approval and mainnet submission need coordinator
verification in a browser. Node 22 is used only for the offline JavaScript
tests; no npm packages are required.

Mint parsing, pacing/bisection patterns, CSS approach, and CoinGecko and
GeckoTerminal attribution lockups are adapted from LTVProof. Data provided by
[CoinGecko](https://www.coingecko.com/en/api); on-chain data provided by
[GeckoTerminal](https://www.geckoterminal.com).
