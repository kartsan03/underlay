# rwa-desk

What it costs to get in or out of a tokenized stock or gold token on Solana,
compared with a fresh perpetual-index median. Trading track: tokenized-asset
premium tracker, with funding, executable quote costs, and issuer controls.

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
every invocation, including odd UTC hours. Depth and RPC controls cover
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
only. Fixtures are small and synthetic. No wallet access, swaps or deployment
is implemented in this round. See the generated Method page for the full rules.

Mint parsing, pacing/bisection patterns, CSS approach, and CoinGecko and
GeckoTerminal attribution lockups are adapted from LTVProof. Data provided by
[CoinGecko](https://www.coingecko.com/en/api); on-chain data provided by
[GeckoTerminal](https://www.geckoterminal.com).
