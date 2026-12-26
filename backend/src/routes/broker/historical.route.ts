import { Router } from "express";
import { authorize, verifyToken } from "../../middlewares/auth.middleware.js";
import { getPermission } from "../../utils/permissions.utils.js";
import { validateHistorical } from "../../validations/request/historical.js";
import { getHistorical } from "../../controllers/broker/historical.controller.js";
export const historicalRouter = Router();
historicalRouter.post(
  "/",
  verifyToken,
  authorize(
    getPermission("AVX", "Broker", "BROKER", "VIEW"),
    getPermission("AVX", "Broker", "BROKER", "CHECK"),
  ),
  validateHistorical,
  getHistorical,
);
