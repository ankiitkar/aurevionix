import { Router } from "express";
import { getPermission } from "../../utils/permissions.utils.js";
import { authorize, verifyToken } from "../../middlewares/auth.middleware.js";
import {
  validateList,
  validateReset,
  validateUserCreate,
  validateUserUpdate,
} from "../../validations/request/validators.js";
import {
  createUser,
  getUsers,
  resetPassword,
  updateUser,
} from "../../controllers/user/user.controller.js";
export const userRouter = Router();
userRouter.post(
  "/list",
  verifyToken,
  authorize(getPermission("AVX", "Administration", "USER", "VIEW")),
  validateList,
  getUsers,
);
userRouter.post(
  "/create",
  verifyToken,
  authorize(
    getPermission("AVX", "Administration", "USER", "CREATE"),
    "SUPER_ADMIN",
  ),
  validateUserCreate,
  createUser,
);
userRouter.post(
  "/update",
  verifyToken,
  authorize(
    getPermission("AVX", "Administration", "USER", "UPDATE"),
    "SUPER_ADMIN",
  ),
  validateUserUpdate,
  updateUser,
);
userRouter.post(
  "/reset-password",
  verifyToken,
  authorize(
    getPermission("AVX", "Administration", "USER", "RESET"),
    "SUPER_ADMIN",
  ),
  validateReset,
  resetPassword,
);
