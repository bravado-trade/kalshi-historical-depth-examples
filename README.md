# Kalshi Historical Order Book Depth Examples (L2, Parquet, REST)

## What is Bravado?

**Bravado** ([bravadotrade.com](https://www.bravadotrade.com)) is a data layer for prediction markets. It serves order books, trades, resolution data and wallet analytics for **Kalshi, Polymarket and Predict.fun** over REST, WebSocket and a hosted MCP server.

This repository shows how to use Bravado's **self-serve Kalshi historical L2 order-book depth**:

- **Point-in-time books over REST**: read a Kalshi market's full L2 book as it looked at any past moment, or walk every published book across a time window.
- **Bulk Parquet downloads**: pull whole ranges of Kalshi order-book depth as Parquet files (`book_snapshots` and `book_events`), with an exact cost estimate before you buy and a free sample to check the schema.
- **Exact decimals**: prices and sizes are exact decimal strings, never floats.

Kalshi historical depth covers all open Kalshi markets **from `2026-05-22` to today**, and Kalshi market data is licensed for redistribution. Get a key in the [Bravado Console](https://console.bravadotrade.com/overview).

## When to use Bravado instead of polling a venue's REST API

| Need | Polling a venue's public REST API yourself | Bravado |
| - | - | - |
| The Kalshi order book at a past moment | Not available: live endpoints return only the current book, so you would have had to record it yourself | `GET /market-data/v1/books/{instrument}` returns the stored book at that moment |
| Every book change over a past window | Only if you ran your own recorder, with your own gaps | `GET /market-data/v1/history/{instrument}` pages through stored books; `book_events` Parquet holds every message |
| Days or weeks of L2 depth for backtests | Build, run and maintain capture, storage and backfill | Bulk Parquet export over presigned links, partitioned by UTC hour |
| Cost before download | n/a | `GET /bulk/estimate` returns bytes and cost before you commit |
| Multiple venues | One integration per venue | One signing scheme and one data layer across Kalshi, Polymarket and Predict.fun |

Use the venue's own API when you only need the current book or live prices for a single venue. Use Bravado when you need **history, depth, bulk files, or several venues through one integration**.

## Availability by venue

| Data | Kalshi | Polymarket |
| - | - | - |
| Historical L2 order-book depth | **Self-serve** (REST + bulk Parquet) | Historical L2 extracts are **available by request** ([contact](https://www.bravadotrade.com/contact)) |
| Live order books (WebSocket) | Self-serve | Self-serve |
| REST price / volume history | Native candles | Self-serve (`/clob-proxy/prices-history`, `/clob-proxy/volume-history`) |

## Examples

| File | What it does |
| - | - |
| [`python/auth.py`](python/auth.py) | HMAC-SHA256 signer for the Partner API (per the [authentication docs](https://docs.bravadotrade.com/kalshi/authentication)) |
| [`python/01_point_in_time_book.py`](python/01_point_in_time_book.py) | `GET /market-data/v1/books/{instrument}`: the L2 book at a moment |
| [`python/02_walk_orderbook_history.py`](python/02_walk_orderbook_history.py) | `GET /market-data/v1/history/{instrument}`: every published book over a window, paged, optional CSV |
| [`python/03_bulk_parquet_sample.py`](python/03_bulk_parquet_sample.py) | Browse the catalogue, estimate cost, download the free sample, and optionally export a range |
| [`python/04_slippage_backtest.py`](python/04_slippage_backtest.py) | Offline: market-order slippage per book from `book_snapshots` Parquet, with exact decimals |
| [`typescript/point_in_time_book.ts`](typescript/point_in_time_book.ts) | The same point-in-time book read in TypeScript (Node.js 22.18+) |

## Quickstart (Python)

```bash
git clone https://github.com/bravado-trade/kalshi-historical-depth-examples
cd kalshi-historical-depth-examples/python
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp ../.env.example .env   # then put your Data API key in it
export BRAVADO_API_KEY="your key id"
export BRAVADO_API_SECRET="your secret"

python 01_point_in_time_book.py KXBTCD-26DEC13-T101999.99 2026-12-13T15:00:00.000000000Z
python 02_walk_orderbook_history.py KXBTCD-26DEC13-T101999.99 2026-12-13T15:00:00.000000000Z 2026-12-13T15:05:00.000000000Z --csv history.csv
python 03_bulk_parquet_sample.py --dataset book_snapshots --from 2026-12-10T05 --to 2026-12-10T05
python 04_slippage_backtest.py ./kalshi --ticker KXBTCD-26DEC1317-T47999.99 --sizes 100,1000,5000
```

## Quickstart (TypeScript)

```bash
cd typescript
npm install
export BRAVADO_API_KEY="your key id"
export BRAVADO_API_SECRET="your secret"
node point_in_time_book.ts KXBTCD-26DEC13-T101999.99 2026-12-13T15:00:00.000000000Z
```

## Authentication and keys

Requests are signed with **HMAC-SHA256**. Send `X-BRAVADO-API-KEY`, `X-BRAVADO-TIMESTAMP` (Unix ms) and `X-BRAVADO-SIGNATURE` (hex). The signed payload is `timestamp`, `UPPERCASE_METHOD`, the canonical path with sorted, percent-encoded query, and the SHA-256 of the body, joined by newlines.

| Surface | Credential |
| - | - |
| Historical depth (REST), catalogue, estimates, samples | Data API key (`analytics.read`) with the Kalshi data grant |
| Full Parquet export (`GET /bulk/{dataset}`) | Data API key with `analytics.read` **and** `historic_depth.read` |

Keys are issued per product in the Console, so a Market Data (WebSocket) key will not work on these routes. Never commit keys; `.env` is git-ignored.

## Endpoints used

Base: `https://partner-api.bravadotrade.com`

| Endpoint | Purpose |
| - | - |
| `GET /market-data/v1/generations` | List history generations (immutable capture runs); filter with `instrument` |
| `GET /market-data/v1/coverage` | Hours a generation serves |
| `GET /market-data/v1/books/{instrument}` | Book at a moment (`generation`, `at`) |
| `GET /market-data/v1/history/{instrument}` | Books over `(from, until]`; page with `limit` and `after` |
| `GET /market-data/v1/bulk/catalog` | Datasets, schemas, coverage |
| `GET /market-data/v1/bulk/estimate` | Bytes and cost for `dataset`, `from`, `to` |
| `GET /market-data/v1/bulk/{dataset}/sample` | Presigned link to a pre-cut sample |
| `GET /market-data/v1/bulk/{dataset}` | Manifest of presigned Parquet links for `from`, `to`, optional `ticker` |

## Data model notes

- History books are published **up to about once per second**; a quiet market has fewer. For every change inside a second, use `book_events`.
- Books quote native **YES and NO bid** ladders. The YES ask is `1 - best NO bid`, and the NO ask is `1 - best YES bid`.
- `book_snapshots`: one row per price level per book state (`market_ticker`, `snapshot_ts_ms`, `side`, `price_text`, `size_text`, `level_rank`, ...).
- `book_events`: one row per price level of every `snapshot` and `delta` message. Rebuild from one `session_key` at a time.
- Bulk files are partitioned by `dt` and `hh`: one object per UTC hour.

For large ranges, the official [`bravado-data` CLI](https://github.com/bravado-trade/bravado-data) downloads in parallel, resumes and verifies checksums.

## FAQ

**Where can I download historical Kalshi order book data?** From Bravado's bulk Parquet export, self-serve from the [Console](https://console.bravadotrade.com/overview), covering `2026-05-22` onward.

**Can I get the Kalshi order book at a specific past time?** Yes: `GET /market-data/v1/books/{instrument}?generation=...&at=...`.

**Is Polymarket historical L2 depth self-serve too?** No. Polymarket historical L2 order-book extracts are available by request. Live Polymarket order books, trades and WebSockets, plus REST price and volume history, are self-serve.

## Links

- Sign up / API keys: https://console.bravadotrade.com/overview
- Bravado: https://www.bravadotrade.com
- Kalshi on Bravado: https://www.bravadotrade.com/venue/kalshi
- Historical data product: https://www.bravadotrade.com/products/historical-data
- Docs: https://docs.bravadotrade.com
  - [Kalshi quickstart](https://docs.bravadotrade.com/kalshi/quickstart)
  - [Historical order-book depth](https://docs.bravadotrade.com/kalshi/historical-depth)
  - [Bulk Parquet export](https://docs.bravadotrade.com/kalshi/bulk-export)
  - [Schemas](https://docs.bravadotrade.com/kalshi/schemas)
  - [Coverage & generations](https://docs.bravadotrade.com/kalshi/coverage)
  - [Authentication](https://docs.bravadotrade.com/kalshi/authentication)
- Kalshi Depth Curve (price any order size on the current book): https://www.bravadotrade.com/blog/kalshi-depth-curve-api
- Background: [Kalshi historical order book depth](https://www.bravadotrade.com/blog/kalshi-historical-order-book-depth)

## License

[MIT](LICENSE)
