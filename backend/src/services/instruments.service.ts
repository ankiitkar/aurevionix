import {
  parseMaster,
  normalize,
  type Asset,
  upKey,
} from "../utils/instrumentCatalog.js";
export { upKey };
import { gunzipSync } from "node:zlib";
import { assert, ErrorHandler } from "../config/requestContext.js";
import { find } from "../repository/broker.repository.js";
import { open } from "../utils/vault.js";
export interface Lookup {
  id: number;
  query: string;
}
export interface Archive {
  id: number;
  symbol: string;
  expiry?: string;
  contract?: string;
  from?: string;
  to?: string;
}
let master: { at: number; data: Promise<Asset[]> } | undefined;
async function catalog(headers: Record<string, string>) {
  const r = await fetch("https://api.kite.trade/instruments", {
    headers,
    redirect: "error",
    signal: AbortSignal.timeout(22000),
  });
  assert(r.ok, "Kite instrument list unavailable. Check session.", 502);
  const b = Buffer.from(await r.arrayBuffer());
  const data = parseMaster(
    (b[0] === 31 && b[1] === 139 ? gunzipSync(b) : b).toString("utf8"),
  );
  assert(data.length, "Empty Kite instrument list", 502);
  return data;
}
async function up(token: string, endpoint: string) {
  const r = await fetch("https://api.upstox.com/v2/" + endpoint, {
    headers: { Authorization: "Bearer " + token },
    redirect: "error",
    signal: AbortSignal.timeout(20000),
  });
  assert(
    r.ok,
    "Upstox HTTP " +
      r.status +
      ". Check credentials, subscription, expiry and request limits.",
    502,
  );
  const rows = (await r.json())?.data;
  assert(
    Array.isArray(rows) || Array.isArray(rows?.candles),
    "Upstox returned invalid instrument data",
    502,
  );
  return Array.isArray(rows) ? rows : rows.candles;
}
export async function lookup({ id, query }: Lookup) {
  const c = await find(id);
  assert(c.credentials, "Reconnect your broker first");
  const aad = [c.userId, c.id, c.code].join(":");
  const credentials = open(c.credentials, aad);
  if (c.code === "UPSTOX") {
    const rows = await up(
      credentials.analyticsToken,
      "instruments/search?" + new URLSearchParams({ query, records: "30" }),
    );
    return rows
      .filter((r: any) => r.instrument_key)
      .map((r: any) => ({
        symbol: r.instrument_key,
        label: [r.trading_symbol, r.name, r.instrument_key]
          .filter(Boolean)
          .join(" · "),
      }));
  }
  assert(
    c.code === "ZERODHA" &&
      c.session &&
      c.expiresAt &&
      +c.expiresAt > Date.now(),
    "Reconnect Zerodha",
  );
  const { token } = open(c.session, aad + ":session");
  if (!master || Date.now() - master.at > 3600000)
    master = {
      at: Date.now(),
      data: catalog({
        "X-Kite-Version": "3",
        Authorization: "token " + credentials.apiKey + ":" + token,
      }).catch(() => {
        master = undefined;
        throw new ErrorHandler(
          502,
          "Cannot load Kite instrument list. Reconnect or retry.",
        );
      }),
    };
  const q = normalize(query);
  if (!q) return [];
  return (await master.data)
    .filter((x) => normalize(x.label).includes(q))
    .sort((a, b) => rank(a) - rank(b) || a.label.length - b.label.length)
    .slice(0, 50);
  function rank(a: Asset) {
    const s = normalize(a.symbol.split(":")[1]);
    return s === q ? 0 : s.startsWith(q) ? 1 : 2;
  }
}
export async function archive(q: Archive) {
  const c = await find(q.id);
  assert(
    c.code === "UPSTOX" && c.credentials,
    "An entitled Upstox account is required for expired options.",
  );
  const { analyticsToken } = open(
    c.credentials,
    [c.userId, c.id, c.code].join(":"),
  );
  const base = "expired-instruments/";
  const instrument_key = upKey(q.symbol);
  if (!q.expiry)
    return (
      await up(
        analyticsToken,
        base + "expiries?" + new URLSearchParams({ instrument_key }),
      )
    )
      .filter(
        (d: unknown) => typeof d === "string" && /^\d{4}-\d\d-\d\d$/.test(d),
      )
      .sort();
  if (!q.contract) {
    const rows = await up(
      analyticsToken,
      base +
        "option/contract?" +
        new URLSearchParams({ instrument_key, expiry_date: q.expiry }),
    );
    return rows
      .filter(
        (r: any) =>
          ["CE", "PE"].includes(r.instrument_type) &&
          r.instrument_key &&
          r.strike_price > 0,
      )
      .map((r: any) => ({
        side: r.instrument_type,
        strike: r.strike_price,
        key: r.instrument_key,
      }));
  }
  assert(
    q.from &&
      q.to &&
      q.from <= q.to &&
      q.to <= q.expiry &&
      Date.parse(q.to) - Date.parse(q.from) < 28 * 86400000,
    "Check option history window",
  );
  const candles = await up(
    analyticsToken,
    base +
      "historical-candle/" +
      encodeURIComponent(q.contract) +
      "/1minute/" +
      q.to +
      "/" +
      q.from,
  );
  assert(
    candles.every(
      (r: any) =>
        Array.isArray(r) &&
        r.length >= 7 &&
        Number.isFinite(Date.parse(r[0])) &&
        r.slice(4, 7).every(Number.isFinite),
    ),
    "Missing option premium, volume or open interest",
    502,
  );
  return candles.map((r: any[]) => [
    new Date(Date.parse(r[0]) + 60000).toISOString(),
    r[4],
    r[5],
    r[6],
  ]);
}
