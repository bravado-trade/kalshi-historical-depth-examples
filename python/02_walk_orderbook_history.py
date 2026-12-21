#!/usr/bin/env python3
"""Walk every published Kalshi order book over a time window.

    GET https://partner-api.bravadotrade.com/market-data/v1/history/{instrument}
        ?generation=...&from=...&until=...&limit=200[&after=<ordinal>]

The window is (from, until]. The response has an `initial_book` (the book in force at the start)
plus ordered `points[]`. Page by copying `next_after` into `after` until `next_after` is 0.

Docs: https://docs.bravadotrade.com/kalshi/historical-depth

Usage:
    python 02_walk_orderbook_history.py KXBTCD-26DEC13-T101999.99 \
        2026-12-13T15:00:00.000000000Z 2026-12-13T15:05:00.000000000Z [--csv out.csv]
"""

from __future__ import annotations

import argparse
import csv

from auth import make_session, signed_get
from common import HISTORY_BASE, encode_ticker, fail, find_generation, top_of_book


def walk(session, ticker: str, generation: str, start: str, end: str):
    after = None
    first = True
    while True:
        params = {"generation": generation, "from": start, "until": end, "limit": 200}
        if after is not None:
            params["after"] = after
        resp = signed_get(session, f"{HISTORY_BASE}/history/{encode_ticker(ticker)}", params=params)
        if resp.status_code != 200:
            fail(resp)
        page = resp.json()
        if first:
            yield page, None  # page-level metadata (initial_book, gaps)
            first = False
        for point in page.get("points", []):
            yield page, point
        nxt = page.get("next_after")
        if nxt in (None, 0, "0"):
            return
        after = nxt


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("start", metavar="from", help="UTC start, e.g. 2026-12-13T15:00:00.000000000Z")
    ap.add_argument("end", metavar="until", help="UTC end, e.g. 2026-12-13T15:05:00.000000000Z")
    ap.add_argument("--generation")
    ap.add_argument("--csv", help="Write one row per published book to this CSV file")
    args = ap.parse_args()

    session = make_session()
    generation = args.generation or find_generation(session, args.ticker, args.start)

    rows = []
    for page, point in walk(session, args.ticker, generation, args.start, args.end):
        if point is None:
            initial = page.get("initial_book")
            print(f"{args.ticker}  generation={generation}  window=({args.start}, {args.end}]")
            if initial:
                print(f"initial_book as_of={initial.get('as_of')}")
            elif page.get("initial_book_reason"):
                print(f"initial_book: none ({page.get('initial_book_reason')})")
            for gap in page.get("gaps") or []:
                print(f"gap: {gap}")
            continue
        book = point["book"]
        top = top_of_book(book)
        rows.append(
            {
                "ordinal": point.get("ordinal"),
                "as_of": book.get("as_of"),
                "yes_bid": top["yes_bid"],
                "yes_ask": top["yes_ask"],
                "no_bid": top["no_bid"],
                "no_ask": top["no_ask"],
                "yes_bid_levels": len(book.get("yes_bid_levels") or []),
                "no_bid_levels": len(book.get("no_bid_levels") or []),
            }
        )

    print(f"{len(rows)} published books in the window")
    for r in rows[:20]:
        print(f"  {r['as_of']}  YES {r['yes_bid']} / {r['yes_ask']}   NO {r['no_bid']} / {r['no_ask']}")
    if len(rows) > 20:
        print(f"  ... {len(rows) - 20} more")

    if args.csv:
        with open(args.csv, "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["ordinal"])
            writer.writeheader()
            writer.writerows(rows)
        print(f"wrote {args.csv}")


if __name__ == "__main__":
    main()
