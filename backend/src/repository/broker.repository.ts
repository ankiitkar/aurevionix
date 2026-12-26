import type { BrokerConnection, Prisma } from "@prisma/client";
import { db } from "../db/client.js";
import { assert, current } from "../config/requestContext.js";
export const own = () => ({ userId: current().id });
export const find = (id: number) =>
  db.brokerConnection.findFirstOrThrow({ where: { id, ...own() } });
export const mask = (v: string | null) => (v ? v.slice(0, 2) + "••••" : "—");
export const fields = {
  id: true,
  code: true,
  name: true,
  status: true,
  clientId: true,
  expiresAt: true,
  latency: true,
  checkedAt: true,
} as const;
export async function list(overview = false) {
  const rows = await db.brokerConnection.findMany({
    where: overview ? {} : own(),
    select: {
      ...fields,
      user: { select: { username: true } },
      logs: overview ? false : { take: 8, orderBy: { id: "desc" } },
    },
    orderBy: { id: "desc" },
  });
  return rows.map((x) => ({
    ...x,
    clientId: mask(x.clientId),
    status: x.expiresAt && x.expiresAt <= new Date() ? "EXPIRED" : x.status,
  }));
}
export function record(
  c: BrokerConnection,
  data: Prisma.BrokerConnectionUpdateManyMutationInput,
  message: string,
) {
  return db.$transaction(async (tx) => {
    const r = await tx.brokerConnection.updateMany({
      where: { id: c.id, userId: c.userId, revision: c.revision },
      data: { ...data, revision: { increment: 1 } },
    });
    assert(r.count, "Connection changed. Reload and retry.", 409);
    await tx.brokerConnectionLog.create({
      data: { connectionId: c.id, message },
    });
    return { message };
  });
}
