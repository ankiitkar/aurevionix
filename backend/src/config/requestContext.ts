import { AsyncLocalStorage } from "node:async_hooks";
import type { Request } from "express";
import type { Role } from "@prisma/client";
export const requestStorage = new AsyncLocalStorage<{
  traceId: string;
  user?: { id: number; role: Role; sessionId: string };
  perms?: Set<string>;
}>();
export const current = () => requestStorage.getStore()!.user!;
export const can = (p: string) => !!requestStorage.getStore()?.perms?.has(p);
export class ErrorHandler extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export function assert(ok: unknown, message: string, status = 400): asserts ok {
  if (!ok) throw new ErrorHandler(status, message);
}
export const clientIp = (req: Request) => req.ip || "local";
