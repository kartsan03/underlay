# RWA desk

What does it cost to get in or out of a tokenized stock, ETF or gold token on Solana right now, compared with the
real thing? And what can the token's issuer do to your balance? RWA desk answers both for every such token with at
least $25k of DEX liquidity, several times a day. It is built on CoinGecko's RWA data: the RWA endpoints map 782
real-world assets to 1,099 Solana mints, and CoinGecko's derivatives data lists perpetual contracts for 496 of those
assets, whose median index becomes the reference price. Executable Jupiter quotes are measured against that price,
each token's mint account is read on Solana, Kamino's onchain price gives an independent check for 11 assets, and
you can look up your own holdings and preview or sign a swap from your wallet. The first screen asks what you are
selling and how much, and answers with the cheapest issuer's cost at that size.

Live site: *(link added when published)* · Demo video: *(link added when published)*

![Index page: what are you selling and how much, the cheapest issuer's cost, the market state, then every token](docs/screenshots/index-1440.png)

## What I found (2026-12-04 11:20 UTC, US market closed)

- **Selling $10k costs more than 1% against CoinGecko's perp-index price for 49 of 82 tokenized stocks, ETFs and
  gold tokens.** That counts 2 with no $10k route at all. Over the previous 24 hours the count ranged from 40 to 49
  (6 runs). The median token costs 1.44% to sell $10k and 1.27% to buy $10k; a $10k round trip costs 2.48%. By
  issuer: 36 of 51 Backpack Securities tokens and 9 of 26 xStocks tokens cost more than 1% to sell $10k (median
  4.03% and 0.39%). CoinGecko's pool depth shows at least
  $10k within 2% below the price for 26 of 80 tokens, and Jupiter sells $10k within 2% for all 26. CoinGecko's depth
  is the conservative figure: Jupiter routes 20 of the other 54 within 2% as well, by using more pools.
- **A last trade is not a price you can get.** 8 tokens had a last trade more than 1% away from the reference. At
  $1k executable prices, none of them was still more than 1% away in the same direction. A last trade can be a buy or
  a sell; the price you get depends on which side you are on and how much you trade.
- **Token units hide corporate actions.** Most of these tokens use the Token-2022 scaled-amount extension: dividends
  and splits raise a multiplier, so one raw token unit can be worth more than one share. Price feeds quote the raw
  unit. xStocks' TQQQx (ProShares UltraPro QQQ) reads about 102% above its reference until its price is divided by
  the token's multiplier of about 2. After dividing, the gap is under 2%. The site reads the multiplier, including scheduled changes, from the
  mint account at every run.
- **The issuer keeps strong powers over every token in scope.** Every Backpack Securities and xStocks token in
  scope lets its issuer freeze accounts, pause transfers and move balances. These powers are read from each token's
  mint account on Solana. The site shows these next to the costs, so a buyer can compare issuers of the same stock on both.
- **Early data: closing time did not raise the cost.** This rests on little data so far: 12 quoted snapshots on 3-4
  December, only 3 of them with the US market open. In those, the median token's $10k sale cost 1.04% open and 1.10%
  closed, and 30 of 67 tokens cost more while closed. A full weekend is being recorded to test it properly. The reference kept moving overnight (median 2.45%), and no venue's index moved toward the Solana token
  prices when the market closed, so the gap is not measured against the tokens themselves.
- **An independent onchain price shows where the weekend gap sits.** On Saturday 5 December (23:21 UTC, US market
  closed), Kamino's price for each xStocks token, read from Solana and independent of CoinGecko, sat 0.3% above the
  perp index for SPY, 0.4% for QQQ and 0.6% for Tesla, but 3.1% for Robinhood, 3.6% for NVIDIA and 6.2% for Circle.
  Kamino's price did not move during Saturday (NVIDIA's was $138.74 per share at 15:22 and at 23:21 UTC) while the
  perp index kept trading, so a weekend sale can cost little against the index and still be several percent below
  Kamino's price. Gold's onchain Pyth price
  matched the gold perp index within 0.01%. One assumption is still open: that Kamino prices one raw token unit (it
  is divided by the token's multiplier, as everywhere else). Monday's open will confirm it and show which price the
  tokens follow.

## Who it is for

Someone on Solana who holds, or is about to buy, a tokenized stock or gold token. The decisions this helps with:
buy or sell now or wait, which issuer's token to hold, how much to trade at once, and whether a hedge is cheap.

- **Index page:** first the question "What are you selling, and how much?": pick a stock, sell or buy, and $1k to
  $100k (sizes between quoted rungs are interpolated and labelled). The big number is the cheapest issuer's cost at
  that size; under it, whether the stock's market is open and, when it is closed, the token's gap to Kamino's onchain
  price. One row per issuer follows. Then the headline and every token grouped by stock with its issuers side by side (largest DEX
  reserve first; filter and sort in the browser). Each token row shows sell $1k and $10k, buy $10k, the round trip,
  the largest sale that stays within 1%, CoinGecko depth, last trade vs reference, the issuer's powers and the
  multiplier; each stock's row shows the reference and its venue count. Below: the $10k sale cost by issuer for
  stocks with two or more issuers, and the tokens whose raw price is far off until divided by their multiplier. One
  "Method & sources" panel names the endpoint behind every column.
- **Asset pages:** every issuer's token for one stock side by side, the perp venues behind the reference, funding,
  basis and open interest for a hedge, the multiplier in force and any scheduled change, and an independent check against Kamino's onchain price (Pyth's
  for gold) with its time; a perp index measured while the market is closed is labelled as such. A "Now" view adds the perp
  index right now and live $1k and $10k sell quotes for each issuer's token.
- **Your holdings:** paste an address or connect a wallet. Each tokenized holding shows its value at the reference,
  what selling it would cost at the nearest measured size, whether an account is frozen, the issuer's powers, and a
  cheaper issuer of the same stock when there is one.
- **Swap:** preview a Jupiter quote for selling to USDC or switching to the cheaper issuer, with the cost against the
  reference; a second click asks your wallet to sign. Default size $50. Before signing, the page shows the cost against
  the reference, whether the market is closed and the quote's age; it will not sign a quote older than 30 seconds, a
  failed simulation, or from a wallet with under 0.01 SOL for fees. Each recorded swap gets a replay page (balances
  before and after, quoted vs actual, price moves 1, 5 and 30 minutes later) that opens without a wallet.
- **Run audit:** one row per headline token for each run (reference, venues, index time, quote window, multiplier,
  last trade, costs, onchain price and gap, session, and whether it counts in the headline), as a page, JSON and CSV.
  Derived values only.

| Asset page (two issuers of one stock) | Phone, 375 px |
|---|---|
| ![Asset page](docs/screenshots/asset-nvidia-1440.png) | ![Index on a phone](docs/screenshots/index-375.png) |

## How CoinGecko API is used

| Endpoint | What it gives the product |
|---|---|
| `/rwas/markets`, `/rwas/{id}?tokens=true` | Which tokens exist: every RWA and its Solana mint per issuer (782 RWAs, 1,099 mints) |
| `/onchain/networks/solana/tokens/multi` | Last-trade price, DEX reserve and 24 h volume per mint: scope and last trade vs reference |
| `/derivatives?rwa_ids=` | Perp index per venue: the reference (median of fresh venues); funding, basis and open interest for the hedge view |
| `/coins/{id}/tickers?depth=true` | Cost to move each pool 2% down: depth per token |
| `/derivatives?rwa_ids=<id>`, live | The asset page's "Now" view, through the site's one server route `/api/live?rwa=<id>`: the reference right now, built by the same code as each run. The key stays on the server; answers are cached for 60 s, and each server instance makes at most 30 CoinGecko calls a minute |

No RWA endpoint carries the exchange price of the underlying, so the reference is the median index of fresh
perpetual contracts: one contract per venue, traded in the last two hours, outliers beyond 5% dropped. Perps on the
tokenized version itself are excluded. Quality is "ok" when at least two venues agree within 1% across their middle
half. Units are checked before any comparison: per-gram gold against a per-ounce index, pre-IPO tokens and possible
splits are flagged instead of shown. SpaceX is in scope because it trades as a listed US stock (SPCX), not as a
pre-IPO share. Each page names the endpoint behind each column.

## How Solana is used

- **Mint accounts (RPC `getMultipleAccounts`).** Token-2022 extensions decoded at every run: the scaled-amount
  multiplier and any scheduled new one, permanent delegate, pausable, freeze and mint authorities, transfer hook,
  default account state, transfer fee.
- **Independent price (RPC `getMultipleAccounts`, two reads per run).** Kamino lending reserves name each xStocks
  mint's Scope price feed and chain; the Scope price account and Pyth's XAU/USD account are decoded at every run
  (program owner, mint and feed id checked; prices over 26 hours old count as stale). No CoinGecko call is involved.
- **Jupiter quotes.** A sell and buy ladder per token ($1k to $1M by liquidity), plus up to five extra quotes to find
  the largest sale within 1% of the reference. Costs are measured per share, using the multiplier in force.
- **In your browser.** Holdings come from Jupiter's keyless holdings endpoint; a wallet connects through
  Wallet Standard; the swap is built by Jupiter, simulated, and signed and sent by your wallet
  (`solana:signAndSendTransaction`). The page never holds funds or keys, never calls Solana RPC, and stores nothing. The "Now" view's sell quotes also come from Jupiter in your browser.

## Checks

- 288 offline tests.
- On every run, `rwadesk.recheck` recomputes the reference, unit conversion, every cost, the onchain check, the scope and the headline
  from the raw snapshot with separately written code; a mismatch stops the run before anything is rendered. This
  checks that the published numbers follow from the data as described (latest run, 5 December 23:21 UTC: 153,548 values, all matched); it does not
  check the market data itself. The external checks are the cross-checks above: CoinGecko depth against Jupiter, and
  the closed-market test of the reference.
- The closed-market measurement above is in the method page with its numbers; the scripts that produced it read the
  same private snapshots.

## Try it without a key

```sh
python3 -m rwadesk.render --derived docs/sample/derived.json --out site/
```

Python 3.11, standard library only. Open `site/index.html`. The sample is a derived snapshot (no raw API responses);
holdings and swap previews still need the browser to reach Jupiter, and the "Now" view stays hidden without the
hosted route.

## Run it live

Needs a CoinGecko API key with the onchain and RWA endpoints. Export `COINGECKO_API_KEY` (and optionally
`SOLANA_RPC_URL`; both are listed in `.env.example`), then:

```sh
python3 -m unittest discover -s tests -v
python3 -m rwadesk.run --out data/
```

One run takes about 21 minutes (about 210 CoinGecko calls and 1,080 Jupiter quotes, paced, plus two Solana reads for the onchain check) and writes a private
snapshot, the derived file, the recheck and `data/site/`. Raw snapshots stay in `data/` (ignored by git).

## Real and simplified

Real: live CoinGecko data, live Jupiter routes and on-chain mint reads. The swap path is real too: Jupiter builds a
mainnet transaction, the page refuses it if Jupiter's simulation reports an error, and your wallet signs and sends it.
I checked that path with an unsigned mainnet simulation and with test wallets in code; I have not sent a signed swap
through the page myself. Simplified:

- The reference is a perp index, not the exchange quote. CoinGecko's derivatives rows are about 10 minutes old when
  fetched; the run fetches them right after the quote ladder so the reference falls inside the quote window.
- Quotes are routes at one moment, not executed trades. USDC counts as $1. Fees outside a quote are not counted.
- The holdings view uses the latest snapshot's costs, not fresh quotes; the swap preview is fresh.
- The US session calendar covers November 2026 to January 2027.
- The onchain check covers the 10 xStocks stocks and ETFs Kamino lends against, plus gold. It assumes Kamino's price is per raw
  token unit and divides by the token's multiplier; this is checked against open-market prices before any headline
  rests on it. On Saturday, Kamino's prices did not move while the perp index did.

Data provided by [CoinGecko](https://www.coingecko.com/en/api); on-chain data provided by
[GeckoTerminal](https://www.geckoterminal.com).
