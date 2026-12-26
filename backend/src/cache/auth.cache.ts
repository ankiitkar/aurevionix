import { redis, db } from "../db/client.js";
import { all } from "../config/index.js";
export async function permissions(role: {
  id: number;
  version: number;
  admin: boolean;
}) {
  if (role.admin) return all;
  const key = "avx:role:" + role.id + ":" + role.version;
  const cached = await redis.get(key).catch(() => null);
  if (cached) return JSON.parse(cached) as string[];
  const grants = (
    await db.rolePermissionMapping.findMany({
      where: { roleId: role.id },
      include: { permission: true },
    })
  ).map((m) => m.permission.code);
  await redis.set(key, JSON.stringify(grants), "EX", 1800).catch(() => {});
  return grants;
}
