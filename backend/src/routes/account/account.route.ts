import { Router } from "express";
import { getPermission } from "../../utils/permissions.utils.js";
import { authorize, verifyToken } from "../../middlewares/auth.middleware.js";
import {
  validateAppearance,
  validateEmpty,
  validateProfile,
  validateRole,
  validateRoleUpdate,
  validateSession,
  validateSettings,
} from "../../validations/request/validators.js";
import {
  createRole,
  getDashboard,
  getHistory,
  getRoles,
  getSessions,
  getSettings,
  revokeSession,
  saveAppearance,
  saveSettings,
  updateProfile,
  updateRole,
} from "../../controllers/account/account.controller.js";
export const accountRouter = Router();
accountRouter.post(
  "/profile/update",
  verifyToken,
  authorize(getPermission("AVX", "Account", "PROFILE", "UPDATE")),
  validateProfile,
  updateProfile,
);
accountRouter.post(
  "/appearance",
  verifyToken,
  validateAppearance,
  saveAppearance,
);
accountRouter.post(
  "/roles",
  verifyToken,
  authorize(getPermission("AVX", "Administration", "ROLE", "VIEW")),
  validateEmpty,
  getRoles,
);
accountRouter.post(
  "/role/create",
  verifyToken,
  authorize(
    getPermission("AVX", "Administration", "ROLE", "UPDATE"),
    "SUPER_ADMIN",
  ),
  validateRole,
  createRole,
);
accountRouter.post(
  "/role/update",
  verifyToken,
  authorize(
    getPermission("AVX", "Administration", "ROLE", "UPDATE"),
    "SUPER_ADMIN",
  ),
  validateRoleUpdate,
  updateRole,
);
accountRouter.post(
  "/sessions",
  verifyToken,
  authorize(getPermission("AVX", "Account", "SESSIONS", "VIEW")),
  validateEmpty,
  getSessions,
);
accountRouter.post(
  "/session/revoke",
  verifyToken,
  authorize(getPermission("AVX", "Account", "SESSIONS", "REVOKE")),
  validateSession,
  revokeSession,
);
accountRouter.post("/history", verifyToken, validateEmpty, getHistory);
accountRouter.post(
  "/settings",
  verifyToken,
  authorize(getPermission("AVX", "Administration", "SETTINGS", "MANAGE")),
  validateEmpty,
  getSettings,
);
accountRouter.post(
  "/settings/save",
  verifyToken,
  authorize(getPermission("AVX", "Administration", "SETTINGS", "MANAGE")),
  validateSettings,
  saveSettings,
);
accountRouter.post(
  "/dashboard",
  verifyToken,
  authorize(getPermission("AVX", "Dashboard", "DASHBOARD", "VIEW")),
  validateEmpty,
  getDashboard,
);
