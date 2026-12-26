import { assert, current } from "../config/requestContext.js";

import { db } from "../db/client.js";

import { active } from "../repository/auth.repository.js";

import {
  syncUserMappingsInDb,
  type UserInput,
} from "../repository/user.repository.js";

import { validateUserUpdate } from "../validations/service/user.js";

import {
  hashPasswordBcrypt,
  verifyPasswordBcrypt,
} from "../utils/passwordHash.utils.js";

export async function saveUser(input: UserInput) {
  if (input.id) {
    await validateUserUpdate(input.id);

    return syncUserMappingsInDb(input);
  }

  assert(input.password, "Password is required");

  const hashedPassword = await hashPasswordBcrypt(input.password);

  return syncUserMappingsInDb({
    ...input,
    password: hashedPassword,
  });
}

export async function setPassword(id: number, password: string, old?: string) {
  const user = await db.user.findUniqueOrThrow({
    where: {
      id,
    },
  });

  if (id === current().id) {
    assert(old, "Current password is required");

    const isPasswordValid = await verifyPasswordBcrypt(old, user.password);

    assert(isPasswordValid, "Current password is incorrect");
  } else {
    await validateUserUpdate(id);
  }

  const hashedPassword = await hashPasswordBcrypt(password);

  await db.$transaction([
    db.user.update({
      where: {
        id,
        version: user.version,
      },
      data: {
        password: hashedPassword,
        version: {
          increment: 1,
        },
      },
    }),

    db.session.updateMany({
      where: {
        userId: id,
        ...active(),
      },
      data: {
        revokedAt: new Date(),
      },
    }),
  ]);
}

export async function saveRole({
  id,
  name,
  permissions,
}: {
  id?: number;
  name: string;
  permissions: string[];
}) {
  const items = await db.permission.findMany({
    where: {
      code: {
        in: permissions,
      },
    },
  });

  assert(items.length === permissions.length, "Invalid permissions");

  const create = items.map((permission) => ({
    permissionId: permission.id,
  }));

  if (id) {
    return db.role.update({
      where: {
        id,
        admin: false,
      },
      data: {
        name,
        version: {
          increment: 1,
        },
        permissions: {
          deleteMany: {},
          create,
        },
      },
    });
  }

  return db.role.create({
    data: {
      name,
      permissions: {
        create,
      },
    },
  });
}

export async function resetPassword({
  id,
  password,
}: {
  id: number;
  password: string;
}) {
  assert(id !== current().id, "Use change password");
  await setPassword(id, password);
}
