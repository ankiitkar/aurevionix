import "dotenv/config";

import { db, redis } from "../db/client.js";
import { open } from "../utils/vault.js";

const USERNAME = "ankit";
const CONNECTION_NAME = "Zerodha Main Account";

const INSTRUMENT_TOKEN = 256265;
const INTERVAL = "5minute";

async function checkHistoricalData() {
  console.log("Checking Zerodha historical data...");

  const connection = await db.brokerConnection.findFirst({
    where: {
      code: "ZERODHA",
      name: CONNECTION_NAME,
      user: {
        username: USERNAME,
        isActive: true,
      },
    },
  });

  if (!connection) {
    throw new Error("Zerodha connection not found.");
  }

  if (!connection.credentials || !connection.session) {
    throw new Error("Please connect Zerodha first.");
  }

  if (!connection.expiresAt || connection.expiresAt.getTime() <= Date.now()) {
    throw new Error("Zerodha session expired. Please reconnect.");
  }

  const aad = [connection.userId, connection.id, connection.code].join(":");

  const credentials = open(connection.credentials, aad);

  const session = open(connection.session, aad + ":session");

  const apiKey = credentials.apiKey;
  const accessToken = session.token;

  if (!apiKey || !accessToken) {
    throw new Error("API credentials unavailable.");
  }

  const now = new Date();

  const fromDate = new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000);

  const formatDate = (date: Date) => {
    const ist = new Date(date.getTime() + 330 * 60 * 1000);

    return ist.toISOString().slice(0, 10);
  };

  const from = `${formatDate(fromDate)} 09:15:00`;
  const to = `${formatDate(now)} 15:30:00`;

  const params = new URLSearchParams({
    from,
    to,
    continuous: "0",
    oi: "0",
  });

  const url =
    `https://api.kite.trade/instruments/historical/` +
    `${INSTRUMENT_TOKEN}/${INTERVAL}?${params}`;

  console.log("Broker:", connection.name);
  console.log("Instrument: NIFTY 50");
  console.log("Interval:", INTERVAL);
  console.log("From:", from);
  console.log("To:", to);

  const startedAt = Date.now();

  const response = await fetch(url, {
    method: "GET",
    headers: {
      "X-Kite-Version": "3",
      Authorization: `token ${apiKey}:${accessToken}`,
    },
    redirect: "error",
    signal: AbortSignal.timeout(20000),
  });

  const result = (await response.json()) as {
    status: string;
    message?: string;
    error_type?: string;
    data?: {
      candles?: [string, number, number, number, number, number][];
    };
  };

  if (!response.ok || result.status !== "success") {
    throw new Error(
      result.message || `Historical API failed. HTTP ${response.status}`,
    );
  }

  const candles = result.data?.candles;

  if (!Array.isArray(candles) || candles.length === 0) {
    throw new Error("Historical API responded but no candles were returned.");
  }

  const valid = candles.every(
    (candle) =>
      Array.isArray(candle) &&
      candle.length >= 6 &&
      Number.isFinite(Date.parse(candle[0])) &&
      candle
        .slice(1, 6)
        .every((value) => typeof value === "number" && Number.isFinite(value)),
  );

  if (!valid) {
    throw new Error("Invalid historical candle response.");
  }

  const formattedData = candles.map((candle) => ({
    dateTime: candle[0],
    open: candle[1],
    high: candle[2],
    low: candle[3],
    close: candle[4],
    volume: candle[5],
  }));

  console.log("----------------------------------------");
  console.log("HISTORICAL DATA FETCHED SUCCESSFULLY");
  console.log("----------------------------------------");
  console.log("Total candles:", formattedData.length);
  console.log("Response time:", Date.now() - startedAt, "ms");

  console.log("First candle:");
  console.table(formattedData.slice(0, 1));

  console.log("Latest 10 candles:");
  console.table(formattedData.slice(-10));

  console.log("Historical API verification completed.");
}

checkHistoricalData()
  .catch((error: unknown) => {
    if (error instanceof Error) {
      console.error("Historical data verification failed:", error.message);
    }

    process.exitCode = 1;
  })
  .finally(async () => {
    redis.disconnect();
    await db.$disconnect();
  });
