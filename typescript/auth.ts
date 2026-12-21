// HMAC-SHA256 request signing for the Bravado Partner API.
// Follows https://docs.bravadotrade.com/kalshi/authentication
//
// Signed payload: timestamp (ms) \n UPPERCASE_METHOD \n canonical_path_with_query \n sha256_hex(body)
// Credentials: BRAVADO_API_KEY / BRAVADO_API_SECRET (a Data API key).
import { createHash, createHmac } from "node:crypto";

const encode = (v: string): string =>
  encodeURIComponent(v).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);

export function signHeaders(
  url: string,
  method: string,
  body: string,
  key: string,
  secret: string,
  timestamp: string = String(Date.now()),
): Record<string, string> {
  const u = new URL(url);
  if (u.origin !== "https://partner-api.bravadotrade.com") throw new Error("Use the HTTPS Partner API origin");
  const entries = [...u.searchParams];
  let path = decodeURIComponent(u.pathname);
  if (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);
  entries.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  if (entries.length) path += "?" + entries.map(([k, v]) => `${encode(k)}=${encode(v)}`).join("&");
  const hash = createHash("sha256").update(body).digest("hex");
  const payload = [timestamp, method.toUpperCase(), path, hash].join("\n");
  return {
    "X-BRAVADO-API-KEY": key,
    "X-BRAVADO-TIMESTAMP": timestamp,
    "X-BRAVADO-SIGNATURE": createHmac("sha256", secret).update(payload).digest("hex"),
  };
}

export async function bravadoFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const key = process.env.BRAVADO_API_KEY;
  const secret = process.env.BRAVADO_API_SECRET;
  if (!key || !secret) {
    throw new Error("Set BRAVADO_API_KEY and BRAVADO_API_SECRET (Data API key from https://console.bravadotrade.com/overview)");
  }
  const body = options.body ?? "";
  if (typeof body !== "string") throw new Error("Serialize the body once before signing");
  const signed = signHeaders(url, options.method ?? "GET", body, key, secret);
  const headers = new Headers(options.headers);
  for (const [k, v] of Object.entries(signed)) headers.set(k, v);
  return fetch(url, { ...options, headers, redirect: "error" });
}
