import { assert, ErrorHandler } from "../config/requestContext.js";
import { find } from "../repository/broker.repository.js";
import { open } from "../utils/vault.js";
import type { HistoricalInput } from "../validations/request/historical.js";

type Candle = [string, number, number, number, number, number];
function valid(row: unknown): row is Candle {
  if (
    !Array.isArray(row) ||
    row.length !== 6 ||
    typeof row[0] !== "string" ||
    !Number.isFinite(Date.parse(row[0])) ||
    !row.slice(1).every(Number.isFinite)
  )
    return false;
  const [, o, h, l, c, v] = row;
  return h >= Math.max(o, c) && l <= Math.min(o, c) && l > 0 && v >= 0;
}
export async function historical({
  id,
  symbol,
  interval,
  from,
  to,
}: HistoricalInput) {
  const c = await find(id);
  assert(c.code === "ZERODHA", "Select a Zerodha connection.");
  assert(
    c.credentials && c.session && c.expiresAt && +c.expiresAt > Date.now(),
    "Session missing or expired. Select Connect and sign in to Kite.",
    403,
  );
  const aad = [c.userId, c.id, c.code].join(":");
  const { apiKey } = open(c.credentials, aad);
  const { token } = open(c.session, aad + ":session");
  assert(apiKey && token, "Reconnect to Zerodha first.");
  const start = Date.now();
  const signal = AbortSignal.timeout(24000);
  async function get(path: string, stage: string) {
    try {
      const r = await fetch("https://api.kite.trade/" + path, {
        headers: {
          "X-Kite-Version": "3",
          Authorization: "token " + apiKey + ":" + token,
        },
        signal,
        redirect: "error",
      });
      if (r.status === 429)
        throw new ErrorHandler(
          429,
          "Kite request limit reached. Wait a few seconds and retry.",
        );
      if ([401, 403].includes(r.status))
        throw new ErrorHandler(
          403,
          stage + " denied. Reconnect to Kite and check market data access.",
        );
      assert(r.ok, stage + " failed (HTTP " + r.status + ").", 502);
      const body = await r.json();
      assert(
        body?.status === "success" && body.data,
        stage + " returned an invalid response.",
        502,
      );
      return body.data;
    } catch (e) {
      if (e instanceof ErrorHandler) throw e;
      throw new ErrorHandler(
        502,
        stage + " unavailable. Check the connection and retry.",
      );
    }
  }
  const quotes = await get(
    "quote/ltp?" + new URLSearchParams({ i: symbol }),
    "Instrument lookup",
  );
  const instrument = quotes[symbol]?.instrument_token;
  assert(
    Number.isSafeInteger(instrument) && instrument > 0,
    "Kite did not return an instrument token for " + symbol + ".",
    502,
  );
  const params = new URLSearchParams({
    from: from + " 00:00:00",
    to: to + " 23:59:59",
    oi: "0",
    continuous: "0",
  });
  const result = await get(
    "instruments/historical/" + instrument + "/" + interval + "?" + params,
    "Historical data",
  );
  const rows: unknown[] = result.candles;
  assert(Array.isArray(rows), "Missing candle data from Kite.", 502);
  assert(
    rows.length,
    "No candles returned. Try dates that include a completed trading session.",
    422,
  );
  assert(rows.every(valid), "Kite returned malformed candles.", 502);
  const candles = rows.sort((a, b) => Date.parse(a[0]) - Date.parse(b[0]));
  return { symbol, interval, instrument, elapsed: Date.now() - start, candles };
}
