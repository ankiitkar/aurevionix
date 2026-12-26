import { Router } from "express";
import { rateLimit } from "express-rate-limit";
import { controller, BaseResponse } from "../controllers/base.js";
import { db, redis } from "../db/client.js";
import { current, can, assert } from "../config/requestContext.js";
import { active, publicUser } from "../repository/auth.repository.js";
import { listUsers } from "../repository/user.repository.js";
import { login, verifyToken } from "../services/auth.service.js";
import { saveRole, saveUser, setPassword } from "../services/user.service.js";
import * as v from "../validations/request/index.js";
import { idRequired } from "../utils/joi.utils.js";
export const authRouter = Router();
const add = controller(authRouter);
authRouter.post(
  "/auth/sign-in",
  rateLimit({
    windowMs: 60000,
    limit: 15,
    skipSuccessfulRequests: true,
    message: {
      success: false,
      errorMessage: "Too many attempts. Try again in a minute.",
    },
  }),
  async (req, res) => {
    res.json(
      BaseResponse.success(
        await login(v.validate(v.signIn, req.body), req, res),
      ),
    );
  },
);
authRouter.post("/auth/refresh-session", async (req, res) => {
  v.validate(v.empty, req.body ?? {});
  res.json(BaseResponse.success(await verifyToken(req, res, true)));
});
authRouter.get("/auth/get-user-details", async (req, res) => {
  v.validate(v.empty, req.query);
  res.json(BaseResponse.success(await verifyToken(req, res)));
});
add(
  "/auth/sign-out",
  v.empty,
  "",
  async (_, req, res) => {
    await db.session.update({
      where: { id: current().sessionId },
      data: { revokedAt: new Date() },
    });
    res.clearCookie("avx_access").clearCookie("avx_refresh");
  },
  true,
);
add(
  "/auth/change-role",
  v.byId,
  "",
  async ({ id }) => {
    const userId = current().id;
    await db.userRoleMapping.findUniqueOrThrow({
      where: { userId_roleId: { userId, roleId: id } },
    });
    await db.session.update({
      where: { id: current().sessionId },
      data: { roleId: id },
    });
  },
  true,
);
add(
  "/auth/change-password",
  v.change,
  "",
  async (d) => setPassword(current().id, d.password, d.currentPassword),
  true,
);
add(
  "/profile/update",
  v.profile,
  "PROFILE_UPDATE",
  async (data) =>
    db.user.update({ where: { id: current().id }, data, select: publicUser }),
  true,
);
add("/appearance", v.appearance, "", async (data) =>
  db.userSettings.upsert({
    where: { userId: current().id },
    create: { userId: current().id, ...data },
    update: data,
  }),
);
add("/user/list", v.list, "USER_VIEW", listUsers);
add(
  "/user/create",
  v.account.keys({ password: v.password }),
  "OWNER",
  saveUser,
  true,
);
add(
  "/user/update",
  v.account.keys({ id: idRequired("User") }),
  "OWNER",
  saveUser,
  true,
);
add(
  "/user/reset-password",
  v.reset,
  "OWNER",
  async (d) => {
    assert(d.id !== current().id, "Use change password");
    await setPassword(d.id, d.password);
  },
  true,
);
add("/roles", v.empty, "ROLE_VIEW", async () => ({
  roles: await db.role.findMany({
    include: { permissions: { include: { permission: true } } },
    orderBy: { id: "asc" },
  }),
  groups: await db.permissionCategory.findMany({
    include: { permissions: true },
  }),
}));
add("/role/create", v.role, "OWNER", saveRole, true);
add(
  "/role/update",
  v.role.keys({ id: idRequired("Role") }),
  "OWNER",
  saveRole,
  true,
);
const scope = () => (can("SESSION_ADMIN") ? {} : { userId: current().id });
add("/sessions", v.empty, "SESSIONS_VIEW", async () =>
  db.session.findMany({
    where: { ...scope(), ...active() },
    select: {
      id: true,
      user: { select: { username: true } },
      ip: true,
      userAgent: true,
      expiresAt: true,
      createdAt: true,
    },
    orderBy: { createdAt: "desc" },
  }),
);
add(
  "/session/revoke",
  v.session,
  "SESSIONS_REVOKE",
  async ({ id }) =>
    db.session.update({
      where: { id, ...scope() },
      data: { revokedAt: new Date() },
      select: { id: true },
    }),
  true,
);
add("/history", v.empty, "", async () =>
  db.loginHistory.findMany({
    where: can("AUDIT_VIEW") ? {} : { userId: current().id },
    orderBy: { id: "desc" },
    take: 100,
  }),
);
add("/settings", v.empty, "SETTINGS_MANAGE", async () =>
  db.settings.findUniqueOrThrow({ where: { id: 1 } }),
);
add(
  "/settings/save",
  v.settings,
  "SETTINGS_MANAGE",
  async (data) => db.settings.update({ where: { id: 1 }, data }),
  true,
);
add("/dashboard", v.empty, "DASHBOARD_VIEW", async () => ({
  users: can("USER_VIEW")
    ? await db.user.count({ where: { isActive: true } })
    : undefined,
  sessions: await db.session.count({ where: { ...scope(), ...active() } }),
  connections: await db.brokerConnection.count({
    where: { userId: current().id },
  }),
  cache: redis.status === "ready",
  events: await db.loginHistory.findMany({
    where: { userId: current().id },
    orderBy: { id: "desc" },
    take: 6,
  }),
}));
