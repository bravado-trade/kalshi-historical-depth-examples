"""Shared helpers for the Kalshi historical depth examples."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote

import requests

from auth import API_ORIGIN, signed_get

HISTORY_BASE = f"{API_ORIGIN}/market-data/v1"
BULK_BASE = f"{API_ORIGIN}/market-data/v1/bulk"
ONE = Decimal(1)


def encode_ticker(ticker: str) -> str:
    return quote(ticker, safe="")


def fail(resp: requests.Response) -> None:
    """Print a Bravado error (JSON with code / reason) and exit."""
    try:
        body = resp.json()
    except ValueError:
        body = resp.text[:500]
    print(f"HTTP {resp.status_code}: {body}", file=sys.stderr)
    if isinstance(body, dict) and body.get("reason"):
        print(
            "See https://docs.bravadotrade.com/kalshi/historical-depth#responses-and-what-to-do",
            file=sys.stderr,
        )
    raise SystemExit(1)


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def list_generations(session: requests.Session, instrument: str | None = None) -> list[dict]:
    """GET /market-data/v1/generations, following next_after until the index ends."""
    out: list[dict] = []
    after: str | None = None
    while True:
        params: dict = {"limit": 100}
        if instrument:
            params["instrument"] = instrument
        if after:
            params["after"] = after
        resp = signed_get(session, f"{HISTORY_BASE}/generations", params=params)
        if resp.status_code != 200:
            fail(resp)
        body = resp.json()
        out.extend(body.get("generations", []))
        after = body.get("next_after")
        if not after:
            return out


def find_generation(session: requests.Session, instrument: str, moment: str) -> str:
    """Pick the generation whose capture window [capture_from, capture_through) holds `moment` (UTC ISO)."""
    t = _parse_utc(moment)
    generations = list_generations(session, instrument)
    for g in generations:
        start, end = g.get("capture_from"), g.get("capture_through")
        if start and end and _parse_utc(start) <= t < _parse_utc(end):
            return g["generation"]
    # Some generations may end exactly at the boundary; fall back to an inclusive end check.
    for g in generations:
        start, end = g.get("capture_from"), g.get("capture_through")
        if start and end and _parse_utc(start) <= t <= _parse_utc(end):
            return g["generation"]
    names = ", ".join(g.get("generation", "?") for g in generations) or "none"
    raise SystemExit(
        f"No generation listed for {instrument} holds {moment}. Generations returned: {names}. "
        "Check https://docs.bravadotrade.com/kalshi/coverage"
    )


def best_bid(levels: list) -> Decimal | None:
    """Levels are [price, quantity] exact-decimal strings; the best bid is the highest price."""
    prices = [Decimal(p) for p, _ in levels]
    return max(prices) if prices else None


def top_of_book(book: dict) -> dict:
    """Books quote YES and NO bid ladders. YES ask = 1 - best NO bid; NO ask = 1 - best YES bid."""
    yes_bid = best_bid(book.get("yes_bid_levels") or [])
    no_bid = best_bid(book.get("no_bid_levels") or [])
    return {
        "yes_bid": yes_bid,
        "yes_ask": (ONE - no_bid) if no_bid is not None else None,
        "no_bid": no_bid,
        "no_ask": (ONE - yes_bid) if yes_bid is not None else None,
    }


def print_ladder(book: dict, depth: int = 5) -> None:
    yes = sorted(book.get("yes_bid_levels") or [], key=lambda l: Decimal(l[0]), reverse=True)[:depth]
    no = sorted(book.get("no_bid_levels") or [], key=lambda l: Decimal(l[0]), reverse=True)[:depth]
    print(f"  {'YES bids':<28}{'NO bids'}")
    for i in range(max(len(yes), len(no))):
        left = f"{yes[i][0]} x {yes[i][1]}" if i < len(yes) else ""
        right = f"{no[i][0]} x {no[i][1]}" if i < len(no) else ""
        print(f"  {left:<28}{right}")
