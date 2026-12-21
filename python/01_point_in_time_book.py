#!/usr/bin/env python3
"""Read a Kalshi market's L2 order book as it looked at a past moment.

    GET https://partner-api.bravadotrade.com/market-data/v1/books/{instrument}?generation=...&at=...

Docs: https://docs.bravadotrade.com/kalshi/historical-depth

Usage:
    python 01_point_in_time_book.py KXBTCD-26DEC13-T101999.99 2026-12-13T15:00:00.000000000Z [--generation NAME]
"""

from __future__ import annotations

import argparse
import json

from auth import make_session, signed_get
from common import HISTORY_BASE, encode_ticker, fail, find_generation, print_ladder, top_of_book


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker", help="Kalshi market ticker, e.g. KXBTCD-26DEC13-T101999.99")
    ap.add_argument("at", help="UTC moment, e.g. 2026-12-13T15:00:00.000000000Z")
    ap.add_argument("--generation", help="Generation name from /generations (auto-detected if omitted)")
    ap.add_argument("--json", action="store_true", help="Print the raw JSON response")
    args = ap.parse_args()

    session = make_session()
    generation = args.generation or find_generation(session, args.ticker, args.at)
    resp = signed_get(
        session,
        f"{HISTORY_BASE}/books/{encode_ticker(args.ticker)}",
        params={"generation": generation, "at": args.at},
    )
    if resp.status_code != 200:
        fail(resp)
    data = resp.json()
    if args.json:
        print(json.dumps(data, indent=2))
        return

    book = data["book"]
    top = top_of_book(book)
    print(f"{args.ticker}  generation={data.get('generation')}  requested at={args.at}")
    print(f"book as_of={book.get('as_of')}  quality={data.get('quality')}")
    print(
        f"YES bid {top['yes_bid']}  YES ask {top['yes_ask']}   "
        f"NO bid {top['no_bid']}  NO ask {top['no_ask']}   (asks are 1 - opposite best bid)"
    )
    print_ladder(book)


if __name__ == "__main__":
    main()
