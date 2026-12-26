import { Router } from "express";
import { getPermission } from "../../utils/permissions.utils.js";
import {
  authorize,
  verifyCallbackToken,
} from "../../middlewares/auth.middleware.js";
import { validateCallback } from "../../validations/request/validators.js";
import {
  finishKite,
  kiteError,
} from "../../controllers/broker/broker.controller.js";
export const zerodhaRouter = Router();
zerodhaRouter.get(
  "/callback",
  verifyCallbackToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "CONNECT")),
  validateCallback,
  finishKite,
  kiteError,
);
