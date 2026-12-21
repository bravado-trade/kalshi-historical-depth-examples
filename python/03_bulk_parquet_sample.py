#!/usr/bin/env python3
"""Bulk Parquet export for Kalshi L2 order-book depth: browse -> estimate -> sample -> (optional) export.

Base: https://partner-api.bravadotrade.com/market-data/v1/bulk
    GET /bulk/catalog                 datasets, schemas, coverage            (analytics.read)
    GET /bulk/datasets                exportable datasets and limits          (analytics.read)
    GET /bulk/estimate                bytes and cost for a range, before buying (analytics.read)
    GET /bulk/{dataset}/sample        presigned link to a pre-cut sample      (analytics.read)
    GET /bulk/{dataset}?from=&to=     manifest of presigned Parquet links     (analytics.read + historic_depth.read)

Docs: https://docs.bravadotrade.com/kalshi/bulk-export

By default this script only browses, estimates and downloads the free sample (no bytes metered).
Pass --export to request the full manifest for the range; that download is billed per GB delivered.

Usage:
    python 03_bulk_parquet_sample.py --dataset book_snapshots --from 2026-12-10T05 --to 2026-12-10T05
    python 03_bulk_parquet_sample.py --dataset book_events --from 2026-12-12 --to 2026-12-13 --ticker KXBTCD-26DEC13-T101999.99 --export
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import time
from urllib.parse import urlsplit

import requests

from auth import make_session, signed_get
from common import BULK_BASE, fail

DATASETS = ("book_snapshots", "book_events")


def browse(session) -> None:
    resp = signed_get(session, f"{BULK_BASE}/catalog")
    if resp.status_code != 200:
        fail(resp)
    for venue in resp.json().get("venues", []):
        if venue.get("venue") != "kalshi":
            continue
        for d in venue.get("datasets", []):
            cov = d.get("coverage") or {}
            print(
                f"catalog: {d.get('dataset')}  status={d.get('status')}  "
                f"days={cov.get('first_day')}..{cov.get('last_day')}  declared_gaps={cov.get('declared_gaps')}"
            )


def estimate(session, dataset: str, start: str, end: str, ticker: str | None) -> None:
    params = {"dataset": dataset, "from": start, "to": end}
    if ticker:
        params["tickers"] = ticker
    resp = signed_get(session, f"{BULK_BASE}/estimate", params=params)
    if resp.status_code != 200:
        fail(resp)
    e = resp.json()
    print(
        f"estimate: bytes={e.get('bytes')} credits={e.get('credits')} usd={e.get('usd')} "
        f"exact={e.get('exact')} missing_hours={e.get('missing_hours')} declared_gaps={e.get('declared_gaps')}"
    )


def _presigned_links(body) -> list[str]:
    """Collect https links from a sample response without assuming its exact layout."""
    links: list[str] = []
    if isinstance(body, dict):
        for v in body.values():
            links.extend(_presigned_links(v))
    elif isinstance(body, list):
        for v in body:
            links.extend(_presigned_links(v))
    elif isinstance(body, str) and body.startswith("https://"):
        links.append(body)
    return links


def download(url: str, dest: str, sha_b64: str | None = None) -> None:
    """Download a presigned link WITHOUT Bravado credentials (plain GET to storage)."""
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    if sha_b64:
        digest = base64.b64encode(hashlib.sha256(open(dest, "rb").read()).digest()).decode()
        print(f"  {'checksum ok' if digest == sha_b64 else 'CHECKSUM DIFFERS'}: {dest}")


def sample(session, dataset: str, out: str) -> None:
    resp = signed_get(session, f"{BULK_BASE}/{dataset}/sample")
    if resp.status_code != 200:
        print(f"sample unavailable (HTTP {resp.status_code}): {resp.text[:300]}")
        print("Check GET /bulk/catalog for whether a sample is published for this dataset.")
        return
    body = resp.json()
    links = _presigned_links(body)
    if not links:
        print("sample response carried no download link:", json.dumps(body)[:500])
        return
    for i, link in enumerate(links):
        name = os.path.basename(urlsplit(link).path) or f"sample-{i}.parquet"
        dest = os.path.join(out, dataset, "sample", name)
        download(link, dest)
        print(f"sample saved: {dest}")
        inspect(dest, dataset)


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._=-]", "_", text)


def export(session, dataset: str, start: str, end: str, ticker: str | None, out: str) -> None:
    params = {"from": start, "to": end}
    if ticker:
        params["ticker"] = ticker
    while True:  # a single-market slice answers 202 while it is being cut; repeat the same request
        resp = signed_get(session, f"{BULK_BASE}/{dataset}", params=params)
        if resp.status_code == 202:
            wait = float(resp.json().get("retry_after_seconds", 10))
            print(f"slice is being cut, checking again in {wait:.0f}s")
            time.sleep(wait)
            continue
        break
    if resp.status_code != 200:
        fail(resp)
    manifest = resp.json()
    objects = manifest.get("objects") or []
    print(
        f"manifest: {manifest.get('object_count', len(objects))} objects, "
        f"total_bytes={manifest.get('total_bytes')}, links valid until {manifest.get('presign_expires_at')}"
    )
    for i, obj in enumerate(objects):
        key = str(obj.get("key", f"object-{i}"))
        m = re.search(r"dt=(\d{4}-\d{2}-\d{2})(?:/hh=(\d{2}))?", key)
        if ticker:
            rel = os.path.join(dataset, f"ticker={safe_name(ticker)}", f"{start}_{end}", f"part-{i:05d}.parquet")
        elif m:
            rel = os.path.join(dataset, f"dt={m.group(1)}", *([f"hh={m.group(2)}"] if m.group(2) else []), f"part-{i:05d}.parquet")
        else:
            rel = os.path.join(dataset, f"part-{i:05d}.parquet")
        dest = os.path.join(out, rel)
        download(obj["url"], dest, obj.get("content_sha256"))
        print(f"saved {dest}")
    first = next((os.path.join(out, dataset)), None)
    if first:
        print(f"load with: python -c \"import polars as pl; print(pl.scan_parquet('{first}/**/*.parquet').head().collect())\"")


def inspect(path: str, dataset: str) -> None:
    try:
        import polars as pl
    except ImportError:
        return
    df = pl.read_parquet(path)
    print(f"  {df.height} rows; columns: {df.columns}")
    print(df.head(5))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", choices=DATASETS, default="book_snapshots")
    ap.add_argument("--from", dest="start", default="2026-12-10T05", help="YYYY-MM-DD or YYYY-MM-DDTHH (UTC, inclusive)")
    ap.add_argument("--to", dest="end", default="2026-12-10T05", help="YYYY-MM-DD or YYYY-MM-DDTHH (UTC, inclusive)")
    ap.add_argument("--ticker", help="Optional market ticker (not a series or event ticker)")
    ap.add_argument("--out", default="./kalshi", help="Download directory")
    ap.add_argument("--export", action="store_true", help="Also request and download the full range (billed per GB)")
    args = ap.parse_args()

    session = make_session()
    browse(session)
    estimate(session, args.dataset, args.start, args.end, args.ticker)
    sample(session, args.dataset, args.out)
    if args.export:
        export(session, args.dataset, args.start, args.end, args.ticker, args.out)
    else:
        print("Skipping the full export. Re-run with --export to download the range (billed per GB delivered).")


if __name__ == "__main__":
    main()
