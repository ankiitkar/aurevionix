import { Router } from "express";
import { getPermission } from "../../utils/permissions.utils.js";
import { authorize, verifyToken } from "../../middlewares/auth.middleware.js";
import {
  validateBrokerCreate,
  validateBrokerUpdate,
  validateById,
  validateEmpty,
} from "../../validations/request/validators.js";
import {
  checkBroker,
  connectBroker,
  createBroker,
  deleteBroker,
  disconnectBroker,
  getBrokers,
  getOverview,
  updateBroker,
} from "../../controllers/broker/broker.controller.js";
export const brokerRouter = Router();
brokerRouter.post(
  "/list",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "VIEW")),
  validateEmpty,
  getBrokers,
);
brokerRouter.post(
  "/overview",
  verifyToken,
  authorize(getPermission("AVX", "Administration", "BROKER", "OVERVIEW")),
  validateEmpty,
  getOverview,
);
brokerRouter.post(
  "/create",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "CREATE")),
  validateBrokerCreate,
  createBroker,
);
brokerRouter.post(
  "/update",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "UPDATE")),
  validateBrokerUpdate,
  updateBroker,
);
brokerRouter.post(
  "/connect",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "CONNECT")),
  validateById,
  connectBroker,
);
brokerRouter.post(
  "/check",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "CHECK")),
  validateById,
  checkBroker,
);
brokerRouter.post(
  "/disconnect",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "CONNECT")),
  validateById,
  disconnectBroker,
);
brokerRouter.post(
  "/delete",
  verifyToken,
  authorize(getPermission("AVX", "Broker", "BROKER", "DELETE")),
  validateById,
  deleteBroker,
);
