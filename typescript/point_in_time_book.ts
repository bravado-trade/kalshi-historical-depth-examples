// Read a Kalshi market's L2 order book as it looked at a past moment (TypeScript / Node.js 22.18+).
//
//   GET https://partner-api.bravadotrade.com/market-data/v1/books/{instrument}?generation=...&at=...
//
// Docs: https://docs.bravadotrade.com/kalshi/historical-depth
//
// Usage:
//   node point_in_time_book.ts KXBTCD-26DEC13-T101999.99 2026-12-13T15:00:00.000000000Z [generation]
import { bravadoFetch } from "./auth.ts";

const BASE = "https://partner-api.bravadotrade.com/market-data/v1";

type Level = [string, string]; // [price, quantity] exact-decimal strings
interface Book {
  instrument: string;
  as_of: string;
  yes_bid_levels: Level[];
  no_bid_levels: Level[];
}
interface Generation {
  generation: string;
  capture_from?: string;
  capture_through?: string;
}

async function getJson(url: string): Promise<any> {
  const res = await bravadoFetch(url);
  const text = await res.text();
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${text.slice(0, 500)}`);
  return JSON.parse(text);
}

async function findGeneration(ticker: string, at: string): Promise<string> {
  const t = Date.parse(at);
  let after: string | undefined;
  do {
    const u = new URL(`${BASE}/generations`);
    u.searchParams.set("instrument", ticker);
    u.searchParams.set("limit", "100");
    if (after) u.searchParams.set("after", after);
    const body = await getJson(u.toString());
    for (const g of (body.generations ?? []) as Generation[]) {
      if (g.capture_from && g.capture_through && Date.parse(g.capture_from) <= t && t < Date.parse(g.capture_through)) {
        return g.generation;
      }
    }
    after = body.next_after || undefined;
  } while (after);
  throw new Error(`No generation listed for ${ticker} holds ${at}. See https://docs.bravadotrade.com/kalshi/coverage`);
}

const bestBid = (levels: Level[]): number | null =>
  levels.length ? Math.max(...levels.map(([p]) => Number(p))) : null;

async function main(): Promise<void> {
  const [ticker, at, generationArg] = process.argv.slice(2);
  if (!ticker || !at) {
    console.error("Usage: node point_in_time_book.ts <ticker> <at UTC ISO> [generation]");
    process.exit(2);
  }
  const generation = generationArg ?? (await findGeneration(ticker, at));
  const u = new URL(`${BASE}/books/${encodeURIComponent(ticker)}`);
  u.searchParams.set("generation", generation);
  u.searchParams.set("at", at);
  const data = await getJson(u.toString());
  const book = data.book as Book;

  const yesBid = bestBid(book.yes_bid_levels ?? []);
  const noBid = bestBid(book.no_bid_levels ?? []);
  console.log(`${ticker}  generation=${data.generation}  requested at=${at}`);
  console.log(`book as_of=${book.as_of}  quality=${data.quality}`);
  console.log(
    `YES bid ${yesBid}  YES ask ${noBid === null ? null : (1 - noBid).toFixed(4)}   ` +
      `NO bid ${noBid}  NO ask ${yesBid === null ? null : (1 - yesBid).toFixed(4)}`,
  );
  const byPriceDesc = (a: Level, b: Level) => Number(b[0]) - Number(a[0]);
  const yes = [...(book.yes_bid_levels ?? [])].sort(byPriceDesc).slice(0, 5);
  const no = [...(book.no_bid_levels ?? [])].sort(byPriceDesc).slice(0, 5);
  console.log("  YES bids".padEnd(30) + "NO bids");
  for (let i = 0; i < Math.max(yes.length, no.length); i++) {
    const l = yes[i] ? `${yes[i][0]} x ${yes[i][1]}` : "";
    const r = no[i] ? `${no[i][0]} x ${no[i][1]}` : "";
    console.log("  " + l.padEnd(28) + r);
  }
}

main().catch((err) => {
  console.error(err.message ?? err);
  process.exit(1);
});
