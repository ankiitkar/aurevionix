import { callback } from "../config/index.js";
import { randomBytes } from "node:crypto";
import { db, redis } from "../db/client.js";
import { assert, current, ErrorHandler } from "../config/requestContext.js";
import { adapters, exchange, type Credentials } from "../connectors/factory.js";
import { own, find, record, list } from "../repository/broker.repository.js";
import { seal, open } from "../utils/vault.js";
import type { BrokerConnection } from "@prisma/client";
const aad = (c: BrokerConnection) => [c.userId, c.id, c.code].join(":");
export async function save({
  id,
  name,
  clientId,
  code,
  credentials,
}: {
  id?: number;
  name: string;
  clientId: string | null;
  code: string;
  credentials: Credentials;
}) {
  return db.$transaction(async (tx) => {
    const c = id
      ? await tx.brokerConnection.findFirstOrThrow({
          where: { id, code, ...own() },
        })
      : await tx.brokerConnection.create({
          data: { ...own(), name, clientId, code },
        });
    return tx.brokerConnection.update({
      where: { id: c.id, userId: c.userId },
      data: {
        name,
        clientId,
        status: "SAVED",
        revision: { increment: 1 },
        session: null,
        expiresAt: null,
        checkedAt: null,
        latency: null,
        credentials: seal(credentials, aad(c)),
        logs: { create: { message: "Configuration saved" } },
      },
      select: { id: true },
    });
  });
}
const key = (s: string) => "avx:kite:" + s;
export async function connect(id: number) {
  const c = await find(id);
  if (c.code !== "ZERODHA") return check(c);
  assert(c.credentials, "Enter credentials first");
  const { apiKey } = open(c.credentials, aad(c));
  const state = randomBytes(32).toString("hex");
  const { sessionId } = current();
  await redis
    .set(
      key(state),
      JSON.stringify({ id, sessionId, revision: c.revision }),
      "EX",
      300,
    )
    .catch(() => {
      throw new ErrorHandler(
        503,
        "Redis unavailable. Cannot start Kite login.",
      );
    });
  return {
    url:
      "https://kite.zerodha.com/connect/login?" +
      new URLSearchParams({
        v: "3",
        api_key: apiKey,
        redirect_params: new URLSearchParams({ state }).toString(),
      }),
  };
}
export async function finish(state: string, request: string) {
  const value = await redis.eval(
    "local v=redis.call('get',KEYS[1]); if v then redis.call('del',KEYS[1]) end; return v",
    1,
    key(state),
  );
  assert(typeof value === "string", "Login expired. Start again.", 403);
  const pending = JSON.parse(value);
  assert(pending.sessionId === current().sessionId, "Session mismatch", 403);
  const c = await find(pending.id);
  assert(
    c.code === "ZERODHA" && c.revision === pending.revision && c.credentials,
    "Stale login",
    403,
  );
  const token = await exchange(
    open(c.credentials, aad(c)),
    request,
    c.clientId!,
  );
  await check(c, token);
}
export async function check(c: BrokerConnection, newToken?: string) {
  assert(
    c.credentials,
    "Edit this connection and enter fresh credentials first.",
  );
  const creds = open(c.credentials, aad(c));
  const started = Date.now();
  let extra = {};
  if (c.code === "ZERODHA") {
    assert(
      newToken || (c.session && c.expiresAt && c.expiresAt.getTime() > started),
      "Connect to Zerodha first.",
    );
    creds.token = newToken ?? open(c.session!, aad(c) + ":session").token;
    if (newToken) {
      const expiresAt = new Date(started);
      expiresAt.setUTCHours(0, 30, 0, 0);
      if (+expiresAt <= started)
        expiresAt.setUTCDate(expiresAt.getUTCDate() + 1);
      extra = {
        session: seal({ token: newToken }, aad(c) + ":session"),
        expiresAt,
      };
    }
  }
  const a = adapters[c.code];
  try {
    await a.check(creds, c.clientId ?? "");
  } catch (e) {
    await record(
      c,
      {
        status:
          e instanceof ErrorHandler && e.status === 403 ? "REJECTED" : "FAILED",
        latency: Date.now() - started,
        checkedAt: new Date(),
      },
      "Verification failed",
    );
    throw e;
  }
  return record(
    c,
    {
      ...extra,
      checkedAt: new Date(),
      status: "VERIFIED",
      latency: Date.now() - started,
    },
    a.proof + " verified",
  );
}
export async function disconnect(id: number) {
  const c = await find(id);
  return record(
    c,
    {
      session: null,
      expiresAt: null,
      status: "DISCONNECTED",
      checkedAt: null,
      latency: null,
      ...(c.code === "ZERODHA" ? {} : { credentials: null }),
    },
    "Disconnected locally",
  );
}

export const getBrokers = async () => ({
  callback,
  adapters: Object.entries(adapters).map(([code, a]) => ({
    code,
    name: a.name,
    proof: a.proof,
    fields: Object.keys(a.fields),
  })),
  rows: await list(),
});
export const getOverview = () => list(true);
export const deleteBroker = ({ id }: { id: number }) =>
  db.brokerConnection.delete({ where: { id, ...own() }, select: { id: true } });
export const checkBroker = async ({ id }: { id: number }) =>
  check(await find(id));
export const connectBroker = ({ id }: { id: number }) => connect(id);
export const disconnectBroker = ({ id }: { id: number }) => disconnect(id);
