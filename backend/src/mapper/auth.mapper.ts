import type { Role, UserRoleMapping } from "@prisma/client";
export const toRoleDTO = (m: UserRoleMapping & { role: Role }) => ({
  mappingId: m.id,
  data: { id: m.roleId, value: m.role.name, admin: m.role.admin },
});
