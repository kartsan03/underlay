# Underlay

Which token of the same stock can you actually sell, how much, and what can its issuer do to your balance: measured for every tokenized stock on Solana, with a wallet-signed switch between tokens after a fresh Jupiter quote.

[Live app](https://underlay.cryptobebra.xyz) · [Demo video (1:06)](https://youtu.be/BAIve9Wh428) · [Real swaps](https://underlay.cryptobebra.xyz/app/swaps) · [Method](https://underlay.cryptobebra.xyz/app/method)

![Underlay home page](docs/screenshots/home-1440.png)

## What it found (15 December, from 12 days of data)

- **The issuer decides the exit cost more than the stock does.** Over 127 runs from 3 to 14 December, selling $10k of a Backpack Securities token cost a median 3.47% against the stock's perp index; selling $10k of an xStocks token cost 0.58%. 69.6% of 5,998 Backpack quotes and 32.4% of 3,376 xStocks quotes were above 1%. Source: [`issuers.json`](web/public/data/issuers.json).
- **Same share, 5.8× apart.** S&P 500 ETF at $100k: SPYx (xStocks) costs a median 0.71% to sell (127 quotes), SPY (Backpack) 4.08% (126 quotes; one run had no route). The largest SPY sale that stays within 1% was about $40k; SPYx covered the whole $100k. Source: [`pairs.json`](web/public/data/pairs.json).
- **Most stock tokens cost more than 1% to sell $10k, or cannot be sold at that size.** Latest run (15 December 17:25 UTC): 49 of 83 tokens. 43 had a quote above 1% and 6 had no $10k route at all. Source: [`meta.json`](web/public/data/meta.json).
- **Weekends: CoinGecko's perp index was a slightly better guess for Monday's open than the token's own price.** The test was written down on 4 December before any weekend data existed ([plan](docs/weekend/prereg-2026-12-05.md), commit `813eefb`) and run on the next two weekends. Across 135 token-weekends the token's price missed Monday's opening price by a median 1.14% and the perp index by 1.04%; the token was closer in 55 of 135. The answer uses the same index, which favours it; the plan's offset-adjusted check is in the results. Source: [`weekend-summary.json`](web/public/data/weekend-summary.json).

## Try it in 60 seconds

1. On the [home page](https://underlay.cryptobebra.xyz), pick a size from $1k to $100k and compare what each token of the same stock costs to sell.
2. Open [SPY's page](https://underlay.cryptobebra.xyz/app/asset/spdr-s-p-500-etf-trust). The exit ladder shows the size at which each token's cost breaks away. "Tokens & Issuer Powers" shows who can freeze your account, pause transfers or move your tokens, read from each mint account on Solana.
3. Open [Real Swaps](https://underlay.cryptobebra.xyz/app/swaps) and pick a receipt. The three scripted receipts replay the recorded quote, simulation and signature. The hand-signed Phantom buy ran its quote and simulation in the signer's browser, so its receipt starts at the confirmed fill. Every receipt prices the fill against the stock and records later price checks aimed at 1, 5 and 30 minutes.
4. Connect a wallet and switch to the cheaper token, or sell. The page never holds keys or funds; your wallet signs.

## Real swaps on Solana mainnet

Four swaps made through the site's own swap card on 15 December: three $5 swaps by a scripted test wallet and one $6 buy signed by hand in Phantom, graded by `rwadesk.fills` from the confirmed transactions.

| What | Signed by | Quoted → received | Cost vs stock price | Transaction |
|---|---|---|---|---|
| Buy SPY (Backpack) with 5.00 USDC | Scripted test wallet, through the site | 0.007207 → 0.007207 SPY | 0.09% | [Solscan](https://solscan.io/tx/4UahJPUtP3VLKBuTrRfpcsiwRcwBPvLLiz3cBmyP8Kk3EQDn5t9TeRvbY8Vrq7JpAwtMJtuWMSxAfcx42chfuQqp) |
| Switch SPY → SPYx (xStocks) | Scripted test wallet, through the site | 0.0072164 → 0.0072164 SPYx | −0.13% | [Solscan](https://solscan.io/tx/41M9ZsbpuqtzGYK1h1DP8LDut5ZExzG2ag4qVizxUR47A7SbScpPcC66jfxdmR1vLMCThdyEjCfBNjStjyLJLrn7) |
| Sell SPYx for USDC | Scripted test wallet, through the site | 4.999331 → 4.999656 USDC | 0.08% | [Solscan](https://solscan.io/tx/3bBbgdDEY6VamMM7NR9H7NuR5CQSQbpGsfwNn1HLcpPbMPfgnfupYBae2YKw5FLnCnmdNHpo4CkK9CGa5P93ZrxE) |
| Buy SPYx (xStocks) with 6.00 USDC | By hand in Phantom, through the site | not recorded → 0.0086666 SPYx | −0.13% | [Solscan](https://solscan.io/tx/2WtgF6HVGcBQ7QgKyT52FAgr6S9ocN3XopqoMaL7Ps3GcdBJdFd9sNCAjs3AR1XewHmfxCBqPZNJEYqjgyr1DFzc) |

The cost is measured against CoinGecko's perp index for the S&P 500 ETF (53 venues), per share, with each token's Token-2022 multiplier applied. A negative cost means the fill beat the index. Each receipt lives at `/app/swaps/<signature>` and opens without a wallet.

**Live list.** Every swap the swap card builds carries one read-only marker account, [`CR7DcTZLhVXxv7Xjw6qRPrLFfRUv9e8QxTukzPT76u8K`](https://solscan.io/account/CR7DcTZLhVXxv7Xjw6qRPrLFfRUv9e8QxTukzPT76u8K) (Jupiter's `trackingAccount`; it is a bare address that never signs). `/api/swaps` (`rwadesk/feed.py`) reads the newest successful transactions with that marker from Solana RPC, 25 per page, and the Real Swaps page lists them under "Every Swap Through the Site", with amounts as a wallet shows them. The four swaps above predate the marker and are listed from their signatures. Their rows ship with the site (`web/public/data/feed_seed.json`, written by `python3 -m rwadesk.feed --seed-out`), so the list still shows them when the public RPC does not answer.

![Receipt of the switch swap](docs/screenshots/receipt-switch-1440.png)

## How CoinGecko API is used

| Endpoint | What it gives the product |
|---|---|
| `/rwas/markets`, `/rwas/{id}?tokens=true` | Which tokens exist: every real-world asset and its Solana mint per issuer |
| `/onchain/networks/solana/tokens/multi` | Last-trade price, DEX reserve and 24 h volume per mint: scope, and last trade vs the reference |
| `/derivatives?rwa_ids=` | Perp index per venue: the reference price (median of fresh venues), plus funding, basis and open interest |
| `/coins/{id}/tickers?depth=true` | Cost to move each pool 2% down: the depth check against Jupiter |

No RWA endpoint carries the exchange price of the underlying, so the reference is the median index of fresh perpetual contracts: one contract per venue, traded in the last two hours, outliers beyond 5% dropped, and perps on the tokenized version itself excluded. A token whose quotes are more than 30 minutes from the index time, or whose index is more than an hour old, stays out of the headline.

## How Solana is used

- **Mint accounts.** Token-2022 extensions are decoded at every run: the scaled-amount multiplier and any scheduled change, permanent delegate, pausable, freeze and mint authorities, transfer hook, default account state and transfer fee. These are the "issuer powers" on each asset page.
- **Kamino's onchain stock price.** For the xStocks tokens Kamino lends against, the Scope price account (Chainlink's stock price times the token's multiplier) is read at every run, along with Pyth's gold price, as a second price next to the perp index.
- **Jupiter quotes.** A sell and buy ladder per token from $1k up, plus extra quotes to find the largest sale within 1% of the reference. Costs are per share, using the multiplier in force.
- **Swap list.** `getSignaturesForAddress` on the marker account, then `getTransaction` and the mint accounts' multipliers for each swap (see Real swaps).
- **Swaps in your browser.** The wallet connects through Wallet Standard. Jupiter builds the transaction, the page refuses it if Jupiter's simulation fails or the quote is older than 30 seconds, and your wallet signs and sends it (`solana:signAndSendTransaction`).

## Checks

- 324 offline Python tests (2 skip without a private oracle capture): `python3 -m unittest discover -s tests`. The web app type-checks and builds in CI.
- Every run, `rwadesk.recheck` (called by `rwadesk.run`, result in `recheck.json`) recomputes the reference, unit conversions, every cost, the onchain price gaps, the freshness limits, the scope and the headline from the raw snapshot with separately written code. A mismatch stops the run. Latest: 160,871 values, 0 mismatches. This checks that the published numbers follow from the data; it does not check the market data itself.
- The weekend test was committed before its data existed: `docs/weekend/prereg-2026-12-05.md` in `813eefb` (4 December 14:59 UTC).

## Run it yourself

The site builds from the committed data, no key needed:

```sh
cd web && npm ci && npm run build && npx vite preview
```

To collect fresh data you need a CoinGecko API key with the onchain and RWA endpoints. Set `COINGECKO_API_KEY` (and optionally `SOLANA_RPC_URL`, see `.env.example`), then:

```sh
python3 -m unittest discover -s tests
python3 -m rwadesk.run --out data/
```

This collects and checks a fresh snapshot (the checker's result is `data/recheck.json`) and renders a standalone report in `data/site/`. Browse the committed graded swap receipts with the `web/` build above.

Python 3.11, standard library only. One run takes about 20 minutes and writes a private raw snapshot, the derived file and the recheck to `data/` (ignored by git). The site's data in `web/public/data` comes from `python3 -m rwadesk.export` (see `-h`): it combines a run's derived file, the study in `docs/study`, a 12-day panel that `python3 -m rwadesk.study panel` builds from the raw snapshots, and the swap fills in `docs/fills`. Only derived values are exported.

## Built during the hackathon

- 3 December: first commit (`fd64621`), the perp-index reference, exit costs, issuer powers and the recheck.
- 4 December: the weekend test written down (`813eefb`) before the first weekend.
- 3 to 14 December: 127 runs recorded for the 12-day study in `docs/study`.
- 15 December: the Underlay web app, the study export, four mainnet swaps through the site and their graded receipts with 30-minute price checks.

## Limitations

- The reference is a perp index, not the exchange quote. CoinGecko's derivatives rows were a median 5.1 minutes old when fetched.
- Sizes between quoted rungs are interpolated and labelled as estimates. Quotes are routes at one moment, not trades; USDC counts as $1.
- A Jupiter error counts as "no route". In the 12-day study that happened 4 times in 77,876 quotes (three HTTP 500s and one 403).
- Three graded swaps are $5 each, signed by a scripted test wallet through the site; one $6 buy was signed by hand in Phantom.
- The live list trusts the marker: anyone can add that account to their own transaction, so a listed swap is a real Solana swap but not proof that this site built it. It reads a configured Solana RPC first and falls back to public endpoints, which rate-limit.
- The US market calendar covers November 2026 to January 2027.
- Not investment advice. Tokenized stocks carry issuer terms and may be restricted where you live.

| Asset page | Phone, 390 px |
|---|---|
| ![SPY asset page](docs/screenshots/asset-spy-1440.png) | ![Home on a phone](docs/screenshots/home-390.png) |

Data provided by [CoinGecko](https://www.coingecko.com/en/api); onchain data provided by [GeckoTerminal](https://www.geckoterminal.com).

## License

Code: [MIT](LICENSE). Market data belongs to its providers (CoinGecko, GeckoTerminal, Jupiter) and stays under their terms; issuer names and logos belong to their owners.
