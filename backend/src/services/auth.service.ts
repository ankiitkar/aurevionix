import jwt from "jsonwebtoken";

import { randomUUID, createHash } from "node:crypto";

import type { Request, Response } from "express";

import { env } from "../config/index.js";
import { db } from "../db/client.js";

import { assert, clientIp, requestStorage } from "../config/requestContext.js";

import {
  active,
  fetchUserByUserNameFromDb,
  history,
  sessionFromDb,
} from "../repository/auth.repository.js";

import { permissions } from "../cache/auth.cache.js";

import { toRoleDTO } from "../mapper/auth.mapper.js";

import type { LoginPayload } from "../validations/request/index.js";

import {
  hashPasswordBcrypt,
  verifyPasswordBcrypt,
} from "../utils/passwordHash.utils.js";

const hash = (value: string) => {
  return createHash("sha256").update(value).digest("hex");
};

const duration = 8 * 3600000;

const token = (id: string, kind: string, ms: number) => {
  return jwt.sign(
    {
      id,
      kind,
    },
    env.JWT_KEY,
    {
      expiresIn: Math.max(1, Math.floor(ms / 1000)),
      jwtid: randomUUID(),
    },
  );
};

const cookie = {
  httpOnly: true,
  sameSite: "lax" as const,
  path: "/",
};

function issue(res: Response, id: string, refresh: string, ms: number) {
  res.cookie("avx_access", token(id, "access", 900000), {
    ...cookie,
    maxAge: 900000,
  });

  res.cookie("avx_refresh", refresh, {
    ...cookie,
    maxAge: ms,
  });
}

const dummyPasswordHash = hashPasswordBcrypt(randomUUID());

export async function login(input: LoginPayload, req: Request, res: Response) {
  const userData = await fetchUserByUserNameFromDb(input.username);

  const storedPassword = userData?.password ?? (await dummyPasswordHash);

  const isPasswordValid = await verifyPasswordBcrypt(
    input.password,
    storedPassword,
  );

  if (!userData || !isPasswordValid || !userData.isActive) {
    await history(userData?.id ?? null, clientIp(req), "Login rejected");

    assert(false, "Invalid username or password", 401);
  }

  const id = randomUUID();

  const refresh = token(id, "refresh", duration);

  await db.$transaction(async (tx) => {
    await tx.$queryRaw`
      SELECT id
      FROM avx_users
      WHERE id = ${userData.id}
      FOR UPDATE
    `;

    const user = await tx.user.findUniqueOrThrow({
      where: {
        id: userData.id,
      },
      include: {
        roles: {
          orderBy: {
            id: "asc",
          },
        },
      },
    });

    assert(
      user.isActive &&
        user.version === userData.version &&
        user.roles.length > 0,
      "Account changed or has no roles",
      403,
    );

    const maxSessionCount =
      user.maxSessionCount ??
      (
        await tx.settings.findUniqueOrThrow({
          where: {
            id: 1,
          },
        })
      ).maxSessionCount;

    const overflow = await tx.session.findMany({
      where: {
        userId: userData.id,
        ...active(),
      },
      orderBy: {
        createdAt: "desc",
      },
      skip: maxSessionCount - 1,
    });

    if (overflow.length > 0) {
      await tx.session.updateMany({
        where: {
          id: {
            in: overflow.map((session) => session.id),
          },
        },
        data: {
          revokedAt: new Date(),
        },
      });
    }

    await tx.session.create({
      data: {
        id,
        userId: userData.id,
        roleId: user.roles[0].roleId,
        refreshTokenHash: hash(refresh),
        expiresAt: new Date(Date.now() + duration),
        userAgent: (req.get("user-agent") || "Unknown").slice(0, 300),
        ip: clientIp(req),
      },
    });

    await tx.loginHistory.create({
      data: {
        userId: userData.id,
        ip: clientIp(req),
        action: "Signed in",
      },
    });
  });

  issue(res, id, refresh, duration);

  return {
    message: "Logged in",
  };
}

export async function authenticateSession(
  req: Request,
  res: Response,
  refresh = false,
) {
  const raw = req.cookies[refresh ? "avx_refresh" : "avx_access"];

  let payload: jwt.JwtPayload;

  try {
    payload = jwt.verify(raw, env.JWT_KEY, {
      algorithms: ["HS256"],
    }) as jwt.JwtPayload;
  } catch {
    assert(false, "Please sign in again", 401);
  }

  assert(
    payload.kind === (refresh ? "refresh" : "access"),
    "Invalid session",
    401,
  );

  const session = await sessionFromDb(payload.id);

  assert(session, "Session expired or revoked", 401);

  const role = session.user.roles.find(
    (item) => item.roleId === session.roleId,
  );

  assert(role, "Role no longer available", 401);

  if (refresh) {
    const ms = session.expiresAt.getTime() - Date.now();

    const next = token(session.id, "refresh", ms);

    const updated = await db.session.updateMany({
      where: {
        id: session.id,
        ...active(),
        refreshTokenHash: hash(raw),
      },
      data: {
        refreshTokenHash: hash(next),
      },
    });

    assert(updated.count, "Session already refreshed", 401);

    issue(res, session.id, next, ms);
  }

  const grants = await permissions(role.role);

  const store = requestStorage.getStore()!;

  store.user = {
    id: session.userId,
    role: role.role,
    sessionId: session.id,
  };

  store.perms = new Set(grants);

  const { roles, settings, ...user } = session.user;

  return {
    user,
    settings,
    currentRole: toRoleDTO(role),
    roles: roles.map(toRoleDTO),
    permissions: grants,
    sessionId: session.id,
  };
}
