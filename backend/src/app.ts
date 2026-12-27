import express, { type ErrorRequestHandler } from "express";
import helmet from "helmet";
import cookieParser from "cookie-parser";
import { randomUUID } from "node:crypto";
import { Prisma } from "@prisma/client";
import { env } from "./config/index.js";
import { requestStorage, ErrorHandler } from "./config/requestContext.js";
import { registerRoutes } from "./routes/index.js";
import { db, redis } from "./db/client.js";
import { adapters } from "./connectors/factory.js";
const app = express();
app.use(
  helmet({ strictTransportSecurity: false, contentSecurityPolicy: false }),
  cookieParser(),
);
app.use((req, res, next) => {
  res.set("Cache-Control", "no-store");
  if (
    req.method !== "GET" &&
    (req.get("origin") !== env.WEB_ORIGIN ||
      !req.is("application/json") ||
      req.get("X-AVX") !== "1")
  ) {
    res.status(403).json({
      success: false,
      errorMessage: "Open the configured Aurevionix address.",
    });
    return;
  }
  requestStorage.run({ traceId: randomUUID() }, next);
});
const bodyParser = express.json({ limit: "40kb" });
app.use((req, res, next) =>
  req.path === "/api/v1/research" ? next() : bodyParser(req, res, next),
);
registerRoutes(app);
const errorHandler: ErrorRequestHandler = (e, req, res, next) => {
  let status = 500,
    message = "Unexpected server error";
  if (e instanceof ErrorHandler) {
    status = e.status;
    message = e.message;
  } else if (e instanceof Prisma.PrismaClientKnownRequestError) {
    status = 409;
    message =
      e.code === "P2002"
        ? "That username, email or name is already in use"
        : e.code === "P2025"
          ? "Record not available"
          : "Unable to save or retrieve record";
  } else if (e.status === 400 || e.status === 413) {
    status = e.status;
    message = "Invalid request body";
  }
  const traceId = requestStorage.getStore()?.traceId;
  console.error({
    traceId,
    status,
    path: req.path,
    code:
      e instanceof Prisma.PrismaClientKnownRequestError ? e.code : undefined,
  });
  res.status(status).json({
    success: false,
    message: "Error",
    errorCode: status,
    errorMessage: message,
    traceId,
  });
};
app.use(errorHandler);
try {
  await db.$connect();
  for (const [code, a] of Object.entries(adapters))
    await db.broker.upsert({
      where: { code },
      create: { code, name: a.name },
      update: { name: a.name },
    });
  app.listen(8000, "127.0.0.1", () =>
    console.log("Aurevionix • " + env.WEB_ORIGIN),
  );
} catch {
  console.error("Check DATABASE_URL and deploy migrations first.");
  redis.disconnect();
  process.exitCode = 1;
  await db.$disconnect();
}
