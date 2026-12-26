import type { RequestHandler } from "express";
import { rateLimit } from "express-rate-limit";
import { assert, current, requestStorage } from "../config/requestContext.js";
import { authenticateSession } from "../services/auth.service.js";
import type { Permission } from "../utils/permissions.utils.js";

export const signInLimiter = rateLimit({
  windowMs: 60000,
  limit: 15,
  skipSuccessfulRequests: true,
  message: {
    success: false,
    errorMessage: "Too many attempts. Try again in a minute.",
  },
});

function authenticate(mode: "access" | "refresh" | "callback"): RequestHandler {
  return async (req, res, next) => {
    const refresh =
      mode === "refresh" || (mode === "callback" && !req.cookies.avx_access);
    res.locals.account = await authenticateSession(req, res, refresh);
    next();
  };
}
export const verifyToken = authenticate("access");
export const verifyRefreshToken = authenticate("refresh");
export const verifyCallbackToken = authenticate("callback");

export const authorize =
  (...required: [Permission, ...Permission[]]): RequestHandler =>
  (_req, _res, next) => {
    const permissions = requestStorage.getStore()?.perms;
    assert(permissions, "Please sign in again", 401);
    assert(
      current().role.admin ||
        required.every(
          (code) => code !== "SUPER_ADMIN" && permissions.has(code),
        ),
      "You are not authorized.",
      403,
    );
    next();
  };
