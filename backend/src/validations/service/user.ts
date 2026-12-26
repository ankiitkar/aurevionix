import { db } from "../../db/client.js";
import { assert, current } from "../../config/requestContext.js";
export async function validateUserUpdate(id: number) {
  const target = await db.user.findUnique({
    where: { id },
    include: { roles: { include: { role: true } } },
  });
  assert(target, "User unavailable", 404);
  assert(id !== current().id, "Use My profile to change your own account");
  assert(
    !target.roles.some((r) => r.role.admin),
    "The owner account is protected",
    403,
  );
}
