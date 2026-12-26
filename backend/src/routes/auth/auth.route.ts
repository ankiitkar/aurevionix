import { Router } from "express";
import {
  signInLimiter,
  verifyRefreshToken,
  verifyToken,
} from "../../middlewares/auth.middleware.js";
import {
  validateById,
  validateChange,
  validateEmpty,
  validateEmptyQuery,
  validateSignIn,
} from "../../validations/request/validators.js";
import {
  changePassword,
  changeRole,
  getUserDetails,
  login,
  logout,
} from "../../controllers/auth/auth.controller.js";
export const authRouter = Router();
authRouter.post("/sign-in", signInLimiter, validateSignIn, login);
authRouter.post(
  "/refresh-session",
  validateEmpty,
  verifyRefreshToken,
  getUserDetails,
);
authRouter.get(
  "/get-user-details",
  verifyToken,
  validateEmptyQuery,
  getUserDetails,
);
authRouter.post("/sign-out", verifyToken, validateEmpty, logout);
authRouter.post("/change-role", verifyToken, validateById, changeRole);
authRouter.post(
  "/change-password",
  verifyToken,
  validateChange,
  changePassword,
);
