import Joi from "joi";
import { createHash } from "node:crypto";
import { assert, ErrorHandler } from "../config/requestContext.js";
import { strRequired } from "../utils/joi.utils.js";
export type Credentials = Record<string, string>;
export interface Adapter {
  name: string;
  fields: Record<string, Joi.Schema>;
  proof: string;
  check: (c: Credentials, client: string) => Promise<void>;
}
const token = strRequired("Access token", 1, 12000).pattern(/^[!-~]+$/);
const ip = Joi.string()
  .ip({ version: ["ipv4"], cidr: "forbidden" })
  .required();
export async function call(
  url: string,
  headers: Credentials,
  body?: URLSearchParams,
) {
  try {
    const res = await fetch(url, {
      method: body ? "POST" : "GET",
      headers,
      body,
      redirect: "error",
      signal: AbortSignal.timeout(12000),
    });
    if ([401, 403].includes(res.status))
      throw new ErrorHandler(
        403,
        "Broker rejected credentials or access. Reconnect or check your plan.",
      );
    assert(res.ok, "Broker returned HTTP " + res.status, 502);
    return (await res.json()) as any;
  } catch (e) {
    if (e instanceof ErrorHandler) throw e;
    throw new ErrorHandler(502, "Broker unavailable or invalid response");
  }
}
function match(value: unknown, id: string) {
  assert(
    typeof value === "string" && value.toUpperCase() === id.toUpperCase(),
    "Broker account mismatch or unavailable profile",
    403,
  );
}
export async function exchange(c: Credentials, request: string, id: string) {
  const checksum = createHash("sha256")
    .update(c.apiKey + request + c.apiSecret)
    .digest("hex");
  const reply = await call(
    "https://api.kite.trade/session/token",
    { "X-Kite-Version": "3" },
    new URLSearchParams({
      api_key: c.apiKey,
      request_token: request,
      checksum,
    }),
  );
  assert(
    reply?.status === "success" && typeof reply.data?.access_token === "string",
    "Kite authorization failed",
    403,
  );
  match(reply.data.user_id, id);
  return reply.data.access_token as string;
}
export const adapters: Record<string, Adapter> = {
  ZERODHA: {
    name: "Zerodha",
    fields: { apiKey: token, apiSecret: token },
    proof: "Kite profile and client ID",
    async check(c, id) {
      const r = await call("https://api.kite.trade/user/profile", {
        "X-Kite-Version": "3",
        Authorization: "token " + c.apiKey + ":" + c.token,
      });
      match(r?.data?.user_id, id);
    },
  },
  UPSTOX: {
    name: "Upstox",
    fields: { analyticsToken: token },
    proof: "Market quote access only",
    async check(c) {
      const r = await call(
        "https://api.upstox.com/v3/market-quote/ltp?instrument_key=NSE_INDEX%7CNifty%2050",
        { Authorization: "Bearer " + c.analyticsToken },
      );
      assert(
        r?.status === "success" &&
          Object.values(r.data ?? {}).some((x: any) =>
            Number.isFinite(x?.last_price),
          ),
        "No valid quote returned",
        502,
      );
    },
  },
  DHAN: {
    name: "Dhan",
    fields: { accessToken: token },
    proof: "Dhan profile and client ID",
    async check(c, id) {
      const r = await call("https://api.dhan.co/v2/profile", {
        "access-token": c.accessToken,
      });
      match(String(r?.dhanClientId ?? r?.clientId ?? ""), id);
    },
  },
  ANGEL: {
    name: "Angel One",
    fields: {
      apiKey: token,
      jwtToken: token,
      localIP: ip,
      publicIP: ip,
      macAddress: Joi.string()
        .pattern(/^([a-f0-9]{2}[:-]){5}[a-f0-9]{2}$/i)
        .required(),
    },
    proof: "SmartAPI profile via existing JWT",
    async check(c, id) {
      const r = await call(
        "https://apiconnect.angelone.in/rest/secure/angelbroking/user/v1/getProfile",
        {
          Authorization: "Bearer " + c.jwtToken,
          "X-PrivateKey": c.apiKey,
          "X-UserType": "USER",
          "X-SourceID": "WEB",
          "X-ClientLocalIP": c.localIP,
          "X-ClientPublicIP": c.publicIP,
          "X-MACAddress": c.macAddress,
          Accept: "application/json",
          "Content-Type": "application/json",
        },
      );
      match(r?.data?.clientcode, id);
    },
  },
  KOTAK: {
    name: "Kotak Neo",
    fields: { accessToken: token },
    proof: "Scrip master access only · CIS host",
    async check(c) {
      const r = await call(
        "https://cis.kotaksecurities.com/script-details/1.0/masterscrip/file-paths",
        { Authorization: c.accessToken },
      );
      const files = r?.data?.filesPaths ?? r?.filesPaths ?? r?.data?.filePaths;
      assert(
        Array.isArray(files) &&
          files.some((x) => typeof x === "string" && x.startsWith("https://")),
        "Scrip master unavailable. Check the token and CIS host assignment.",
        502,
      );
    },
  },
};
