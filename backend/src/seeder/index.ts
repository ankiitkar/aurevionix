import "dotenv/config";

import { groups } from "../config/index.js";
import { db, redis } from "../db/client.js";
import { hashPasswordBcrypt } from "../utils/passwordHash.utils.js";
import { validate, signIn } from "../validations/request/index.js";

const SUPER_ADMIN = {
  username: "ankit",
  password: "abc@123",
  name: "Super Admin",
};

async function seed() {
  console.log("Starting database seeding...");

  const existingUserCount = await db.user.count();

  if (existingUserCount > 0) {
    console.log("Database already initialized.");
    console.log("No credentials changed.");
    return;
  }

  if (!SUPER_ADMIN.password)
    throw new Error(
      "Set SUPER_ADMIN.password in backend/src/seeder/index.ts for first setup.",
    );
  const data = validate(signIn, {
    username: SUPER_ADMIN.username,
    password: SUPER_ADMIN.password,
  });

  const hashedPassword = await hashPasswordBcrypt(data.password);

  await db.$transaction(
    async (tx) => {
      await tx.settings.create({
        data: {
          id: 1,
        },
      });

      const adminRole = await tx.role.create({
        data: {
          name: "Super Admin",
          admin: true,
        },
      });

      const userRole = await tx.role.create({
        data: {
          name: "User",
          admin: false,
        },
      });

      for (const [name, codes] of Object.entries(groups)) {
        const permissionCategory = await tx.permissionCategory.create({
          data: {
            name,
          },
        });

        for (const code of codes) {
          const roles =
            name === "Administration" ? [adminRole] : [adminRole, userRole];

          await tx.permission.create({
            data: {
              categoryId: permissionCategory.id,
              code,
              roles: {
                create: roles.map((role) => ({
                  roleId: role.id,
                })),
              },
            },
          });
        }
      }

      await tx.user.create({
        data: {
          username: data.username,
          name: SUPER_ADMIN.name,
          password: hashedPassword,
          isActive: true,
          roles: {
            create: {
              roleId: adminRole.id,
            },
          },
        },
      });
    },
    {
      maxWait: 10000,
      timeout: 30000,
    },
  );

  console.log("Default settings created successfully.");
  console.log("Roles created successfully.");
  console.log("Permissions created successfully.");
  console.log("Role permission mappings created successfully.");
  console.log("Super Admin created successfully.");
  console.log("Database seeding completed successfully.");
}

seed()
  .catch((error: unknown) => {
    if (error instanceof Error) {
      console.error("Database seeding failed:", error.message);
    } else {
      console.error("Database seeding failed.");
    }

    process.exitCode = 1;
  })
  .finally(async () => {
    redis.disconnect();
    await db.$disconnect();
  });
