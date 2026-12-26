import { current, can } from "../config/requestContext.js";
import { db, redis } from "../db/client.js";
import { active, publicUser } from "../repository/auth.repository.js";
import { setPassword } from "./user.service.js";
export const logout = async () => {
  await db.session.update({
    where: { id: current().sessionId },
    data: { revokedAt: new Date() },
  });
};
export const changeRole = async ({ id }: { id: number }) => {
  const userId = current().id;
  await db.userRoleMapping.findUniqueOrThrow({
    where: { userId_roleId: { userId, roleId: id } },
  });
  await db.session.update({
    where: { id: current().sessionId },
    data: { roleId: id },
  });
};
export const changePassword = ({
  password,
  currentPassword,
}: {
  password: string;
  currentPassword: string;
}) => setPassword(current().id, password, currentPassword);
export const updateProfile = (data: {
  name: string;
  email: string | null;
  phone: string | null;
}) => db.user.update({ where: { id: current().id }, data, select: publicUser });
export const saveAppearance = (data: { dark: boolean; color: string }) =>
  db.userSettings.upsert({
    where: { userId: current().id },
    create: { userId: current().id, ...data },
    update: data,
  });
export const getRoles = async () => ({
  roles: await db.role.findMany({
    include: { permissions: { include: { permission: true } } },
    orderBy: { id: "asc" },
  }),
  groups: await db.permissionCategory.findMany({
    include: { permissions: true },
  }),
});
const scope = () => (can("SESSION_ADMIN") ? {} : { userId: current().id });

export const getSessions = () =>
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
  });
export const revokeSession = ({ id }: { id: string }) =>
  db.session.update({
    where: { id, ...scope() },
    data: { revokedAt: new Date() },
    select: { id: true },
  });
export const getHistory = () =>
  db.loginHistory.findMany({
    where: can("AUDIT_VIEW") ? {} : { userId: current().id },
    orderBy: { id: "desc" },
    take: 100,
  });
export const getSettings = () =>
  db.settings.findUniqueOrThrow({ where: { id: 1 } });
export const saveSettings = (data: { maxSessionCount: number }) =>
  db.settings.update({ where: { id: 1 }, data });
export const getDashboard = async () => ({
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
});
