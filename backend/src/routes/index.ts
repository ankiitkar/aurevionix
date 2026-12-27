import { verifyToken, authorize } from "../middlewares/auth.middleware.js";
import { getPermission } from "../utils/permissions.utils.js";
import {
  searchInstruments,
  expiredOptions,
  runResearch,
  getSnapshot,
} from "../controllers/research.controller.js";
import {
  validateLookup,
  validateArchive,
  validateResearch,
  validateSnapshot,
} from "../validations/request/research.js";
import { historicalRouter } from "./broker/historical.route.js";
import express, { type Express } from "express";
import { authRouter } from "./auth/auth.route.js";
import { userRouter } from "./user/user.route.js";
import { accountRouter } from "./account/account.route.js";
import { brokerRouter } from "./broker/broker.route.js";
import { zerodhaRouter } from "./zerodha/zerodha.route.js";
export const registerRoutes = (app: Express) => {
  app.post(
    "/api/v1/research",
    verifyToken,
    authorize(
      getPermission("AVX", "Broker", "BROKER", "VIEW"),
      getPermission("AVX", "Broker", "BROKER", "CHECK"),
    ),
    express.json({ limit: "2mb" }),
    validateResearch,
    runResearch,
  );
  app.post(
    "/api/v1/research/instruments",
    verifyToken,
    authorize(
      getPermission("AVX", "Broker", "BROKER", "VIEW"),
      getPermission("AVX", "Broker", "BROKER", "CHECK"),
    ),
    validateLookup,
    searchInstruments,
  );
  app.post(
    "/api/v1/research/options",
    verifyToken,
    authorize(
      getPermission("AVX", "Broker", "BROKER", "VIEW"),
      getPermission("AVX", "Broker", "BROKER", "CHECK"),
    ),
    validateArchive,
    expiredOptions,
  );
  app.post(
    "/api/v1/research/snapshot",
    verifyToken,
    authorize(
      getPermission("AVX", "Broker", "BROKER", "VIEW"),
      getPermission("AVX", "Broker", "BROKER", "CHECK"),
    ),
    validateSnapshot,
    getSnapshot,
  );
  app.use("/api/v1/broker/historical", historicalRouter);
  app.use("/api/v1/auth", authRouter);
  app.use("/api/v1/user", userRouter);
  app.use("/api/v1", accountRouter);
  app.use("/api/v1/broker", brokerRouter);
  app.use("/api/zerodha", zerodhaRouter);

  app.use("/api", (_req, res) => {
    res.status(404).json({ success: false, errorMessage: "Unknown endpoint" });
  });
  app.use(express.static("../frontend/dist"));
};
