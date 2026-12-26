import { db } from "../db/client.js";
import type { Prisma } from "@prisma/client";
export const publicUser = {
  id: true,
  name: true,
  username: true,
  phone: true,
  email: true,
  isActive: true,
  maxSessionCount: true,
  roles: { include: { role: true }, orderBy: { id: "asc" } },
  settings: true,
} satisfies Prisma.UserSelect;
export const active = () => ({
  revokedAt: null,
  expiresAt: { gt: new Date() },
});
export const fetchUserByUserNameFromDb = (username: string) =>
  db.user.findUnique({ where: { username } });
export const sessionFromDb = (id: string) =>
  db.session.findFirst({
    where: { id, ...active(), user: { isActive: true } },
    include: { user: { select: publicUser } },
  });
export const history = (userId: number | null, ip: string, action: string) =>
  db.loginHistory.create({ data: { userId, action, ip } });
export const revoke = (userId: number) =>
  db.session.updateMany({
    where: { userId, ...active() },
    data: { revokedAt: new Date() },
  });
