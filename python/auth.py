"""HMAC-SHA256 request signing for the Bravado Partner API.

Follows https://docs.bravadotrade.com/kalshi/authentication.

Every request carries three headers:
    X-BRAVADO-API-KEY, X-BRAVADO-TIMESTAMP, X-BRAVADO-SIGNATURE

The signed payload is four fields joined with newlines (no trailing newline):
    timestamp (Unix ms)
    UPPERCASE_METHOD
    canonical_path_with_query
    sha256_hex_of_exact_body_bytes

Credentials are read from BRAVADO_API_KEY / BRAVADO_API_SECRET (a Data API key).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from urllib.parse import parse_qsl, quote, urlsplit

import requests

API_ORIGIN = "https://partner-api.bravadotrade.com"


def canonical_path(url: str) -> str:
    """Decode the path, drop a trailing slash, sort query keys, percent-encode keys and values."""
    u = urlsplit(url)
    path = u.path[:-1] if len(u.path) > 1 and u.path.endswith("/") else u.path
    pairs = parse_qsl(u.query, keep_blank_values=True)
    if pairs:
        pairs.sort(key=lambda kv: kv[0])
        path += "?" + "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in pairs)
    return path


def load_credentials() -> tuple[str, str]:
    try:
        return os.environ["BRAVADO_API_KEY"], os.environ["BRAVADO_API_SECRET"]
    except KeyError as missing:
        raise SystemExit(
            f"Missing {missing.args[0]}. Copy .env.example to .env and export a Data API key "
            "from https://console.bravadotrade.com/overview"
        ) from None


class BravadoAuth(requests.auth.AuthBase):
    def __init__(self, key: str | None = None, secret: str | None = None):
        if key is None or secret is None:
            key, secret = load_credentials()
        self.key, self.secret = key, secret

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        if urlsplit(request.url or "").netloc != "partner-api.bravadotrade.com":
            raise ValueError("Send Bravado credentials only to the HTTPS Partner API")
        body = request.body or b""
        if isinstance(body, str):
            body = body.encode()
        ts = str(time.time_ns() // 1_000_000)
        payload = "\n".join(
            [ts, (request.method or "GET").upper(), canonical_path(request.url or ""), hashlib.sha256(body).hexdigest()]
        )
        request.headers.update(
            {
                "X-BRAVADO-API-KEY": self.key,
                "X-BRAVADO-TIMESTAMP": ts,
                "X-BRAVADO-SIGNATURE": hmac.new(self.secret.encode(), payload.encode(), hashlib.sha256).hexdigest(),
            }
        )
        return request


def make_session() -> requests.Session:
    session = requests.Session()
    session.auth = BravadoAuth()
    session.headers["User-Agent"] = "bravado-kalshi-historical-depth-examples/1.0"
    return session


def signed_get(session: requests.Session, url: str, params: dict | None = None, retries: int = 5) -> requests.Response:
    """Signed GET with retries on 429/503 (honours Retry-After) - every read is a GET, so retrying is safe."""
    for attempt in range(retries + 1):
        resp = session.get(url, params=params, timeout=30)
        if resp.status_code in (429, 503) and attempt < retries:
            wait = resp.headers.get("Retry-After")
            try:
                delay = float(wait) if wait else 2.0 * (attempt + 1)
            except ValueError:
                delay = 2.0 * (attempt + 1)
            time.sleep(min(delay, 60.0))
            continue
        return resp
    return resp
