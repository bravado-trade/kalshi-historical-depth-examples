#!/usr/bin/env python3
"""Estimate market-order slippage from historical Kalshi L2 books in `book_snapshots` Parquet.

For every published book of one market, walk the ladder for a market order of a given size and
compare the volume-weighted average fill price with the best price at that moment.

Kalshi books quote YES and NO *bid* ladders only:
    YES asks = NO bids flipped:  price_yes_ask = 1 - price_no_bid   (same size)
    NO asks  = YES bids flipped
Buying YES walks the YES asks (best = lowest); selling YES walks the YES bids (best = highest).

All prices and sizes are exact decimal strings in the files and are kept as Decimal here.
Runs fully offline on files you already downloaded (see 03_bulk_parquet_sample.py).

Docs: https://docs.bravadotrade.com/kalshi/schemas  |  https://docs.bravadotrade.com/kalshi/quickstart

Usage:
    python 04_slippage_backtest.py ./kalshi/book_snapshots --ticker KXBTCD-26DEC1317-T47999.99 \
        --sizes 100,1000,5000 --side buy_yes [--csv slippage.csv]
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
from decimal import Decimal

import polars as pl

ONE = Decimal(1)
SIDES = ("buy_yes", "sell_yes", "buy_no", "sell_no")


def load(path: str, ticker: str | None) -> pl.DataFrame:
    files = [path] if os.path.isfile(path) else sorted(glob.glob(os.path.join(path, "**", "*.parquet"), recursive=True))
    if not files:
        raise SystemExit(f"No .parquet files found under {path}")
    lf = pl.scan_parquet(files)
    if ticker is None:
        ticker = lf.select("market_ticker").first().collect().item()
        print(f"no --ticker given, using {ticker}")
    return lf.filter(pl.col("market_ticker") == ticker).collect(), ticker


def ladder(rows: list[dict], action: str) -> list[tuple[Decimal, Decimal]]:
    """Return [(price, size)] in execution order for the requested action."""
    yes = [(Decimal(r["price_text"]), Decimal(r["size_text"])) for r in rows if r["side"] == "yes"]
    no = [(Decimal(r["price_text"]), Decimal(r["size_text"])) for r in rows if r["side"] == "no"]
    if action == "buy_yes":  # YES asks = flipped NO bids, cheapest first
        return sorted(((ONE - p, s) for p, s in no), key=lambda x: x[0])
    if action == "sell_yes":  # YES bids, highest first
        return sorted(yes, key=lambda x: x[0], reverse=True)
    if action == "buy_no":  # NO asks = flipped YES bids, cheapest first
        return sorted(((ONE - p, s) for p, s in yes), key=lambda x: x[0])
    return sorted(no, key=lambda x: x[0], reverse=True)  # sell_no: NO bids, highest first


def fill(levels: list[tuple[Decimal, Decimal]], size: Decimal) -> dict:
    remaining, cost, filled, worst, used = size, Decimal(0), Decimal(0), None, 0
    for price, qty in levels:
        if remaining <= 0:
            break
        take = min(qty, remaining)
        if take <= 0:
            continue
        cost += take * price
        filled += take
        remaining -= take
        worst = price
        used += 1
    return {
        "filled": filled,
        "unfilled": size - filled,
        "avg_price": (cost / filled) if filled else None,
        "worst_price": worst,
        "levels_consumed": used,
        "best_price": levels[0][0] if levels else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", help="A book_snapshots .parquet file or a directory of them")
    ap.add_argument("--ticker", help="Market ticker (defaults to the first ticker in the files)")
    ap.add_argument("--sizes", default="100,1000,5000", help="Comma-separated contract sizes")
    ap.add_argument("--side", choices=SIDES, default="buy_yes")
    ap.add_argument("--csv", help="Write per-book results to CSV")
    args = ap.parse_args()

    df, ticker = load(args.path, args.ticker)
    if df.is_empty():
        raise SystemExit(f"No rows for {ticker}")
    sizes = [Decimal(s) for s in args.sizes.split(",")]

    results = []
    for (ts,), book in df.sort("snapshot_ts_ms").group_by(["snapshot_ts_ms"], maintain_order=True):
        levels = ladder(book.select("side", "price_text", "size_text").to_dicts(), args.side)
        for size in sizes:
            f = fill(levels, size)
            slip = None
            if f["avg_price"] is not None and f["best_price"] is not None:
                slip = f["avg_price"] - f["best_price"]
                if args.side.startswith("sell"):
                    slip = -slip  # selling lower than the best bid is slippage too
            results.append(
                {
                    "snapshot_ts_ms": ts,
                    "side": args.side,
                    "size": size,
                    "best_price": f["best_price"],
                    "avg_price": f["avg_price"],
                    "slippage_per_contract": slip,
                    "worst_price": f["worst_price"],
                    "filled": f["filled"],
                    "unfilled": f["unfilled"],
                    "levels_consumed": f["levels_consumed"],
                }
            )

    books = df["snapshot_ts_ms"].n_unique()
    print(f"{ticker}: {books} published books, action={args.side}")
    print(f"{'size':>10} {'books':>7} {'full fills':>11} {'avg slippage/contract':>23} {'max slippage':>14}")
    for size in sizes:
        rs = [r for r in results if r["size"] == size and r["slippage_per_contract"] is not None]
        full = [r for r in rs if r["unfilled"] == 0]
        avg = (sum(r["slippage_per_contract"] for r in full) / len(full)) if full else None
        mx = max((r["slippage_per_contract"] for r in full), default=None)
        fmt = lambda d: f"{d:.5f}" if d is not None else "n/a"
        print(f"{size:>10} {len(rs):>7} {len(full):>11} {fmt(avg):>23} {fmt(mx):>14}")
    print("Slippage is in dollars per contract (0.01 = 1 cent). Partial fills are excluded from the averages.")

    if args.csv:
        with open(args.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(results[0].keys()))
            w.writeheader()
            w.writerows(results)
        print(f"wrote {args.csv}")


if __name__ == "__main__":
    main()
