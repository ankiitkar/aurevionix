import { db } from "../db/client.js";
import { publicUser, active } from "./auth.repository.js";
import { assert } from "../config/requestContext.js";
import type { Prisma } from "@prisma/client";
export async function listUsers(input: {
  search: string;
  page: number;
  limit: number;
  sort: string;
  direction: "asc" | "desc";
}) {
  const { page, limit, sort, direction, search } = input;
  const where: Prisma.UserWhereInput = search
    ? {
        OR: ["name", "username", "email"].map((k) => ({
          [k]: { contains: search, mode: "insensitive" },
        })),
      }
    : {};
  const [rows, total] = await db.$transaction([
    db.user.findMany({
      where,
      select: publicUser,
      skip: (page - 1) * limit,
      take: limit,
      orderBy: [{ [sort]: direction }, { id: "asc" }],
    }),
    db.user.count({ where }),
  ]);
  return { rows, total };
}
export interface UserInput {
  id?: number;
  name: string;
  username: string;
  email: string | null;
  phone: string | null;
  roleIds: number[];
  maxSessionCount: number | null;
  isActive: boolean;
  password?: string;
}
export async function syncUserMappingsInDb({
  id,
  roleIds,
  password,
  ...fields
}: UserInput) {
  return db.$transaction(async (tx) => {
    const count = await tx.role.count({
      where: { id: { in: roleIds }, admin: false },
    });
    assert(count === roleIds.length, "Invalid or protected role");
    const create = roleIds.map((roleId) => ({ roleId }));
    if (!id)
      return tx.user.create({
        data: { ...fields, password: password!, roles: { create } },
        select: publicUser,
      });
    const user = await tx.user.update({
      where: { id },
      data: {
        ...fields,
        version: { increment: 1 },
        roles: { deleteMany: {}, create },
      },
      select: publicUser,
    });
    await tx.session.updateMany({
      where: { userId: id, ...active() },
      data: { revokedAt: new Date() },
    });
    return user;
  });
}
