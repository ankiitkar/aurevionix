import { current, assert, ErrorHandler } from "../config/requestContext.js";
import type { ResearchInput } from "../validations/request/research.js";
export async function research(input: ResearchInput) {
  const key = process.env.RESEARCH_KEY;
  assert(
    key && key.length >= 32,
    "Configure RESEARCH_KEY in backend/.env",
    503,
  );
  const response = await fetch(
    "http://127.0.0.1:8011/research/" + current().id,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-key": key },
      body: JSON.stringify(input),
      signal: AbortSignal.timeout(25000),
    },
  ).catch(() => {
    throw new ErrorHandler(
      503,
      "Start the local research service on port 8011",
    );
  });
  const body = await response.json();
  assert(
    response.ok,
    typeof body.detail === "string"
      ? body.detail
      : "Research service rejected this request",
    400,
  );
  return body;
}

import { find } from "../repository/broker.repository.js";
import { open } from "../utils/vault.js";
export async function priceSnapshot({
  id,
  symbol,
}: {
  id: number;
  symbol: string;
}) {
  const c = await find(id);
  assert(
    c.code === "ZERODHA" &&
      c.credentials &&
      c.session &&
      c.expiresAt &&
      +c.expiresAt > Date.now(),
    "Connect a Zerodha account first",
  );
  const aad = [c.userId, c.id, c.code].join(":");
  const { apiKey } = open(c.credentials, aad);
  const { token } = open(c.session, aad + ":session");
  const response = await fetch(
    "https://api.kite.trade/quote?" + new URLSearchParams({ i: symbol }),
    {
      headers: {
        "X-Kite-Version": "3",
        Authorization: "token " + apiKey + ":" + token,
      },
      redirect: "error",
      signal: AbortSignal.timeout(12000),
    },
  );
  assert(response.ok, "Market quote unavailable", 502);
  const quote = (await response.json())?.data?.[symbol];
  assert(quote && Number.isFinite(quote.last_price), "No price returned", 502);
  return {
    symbol,
    price: quote.last_price,
    exchangeTime: quote.timestamp ?? null,
    received: new Date().toISOString(),
  };
}
