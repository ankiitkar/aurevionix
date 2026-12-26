import { PrismaClient } from "@prisma/client";
import { Redis } from "ioredis";
import { env } from "../config/index.js";
export const db = new PrismaClient();
export const redis = new Redis(env.REDIS_URL, {
  enableOfflineQueue: false,
  maxRetriesPerRequest: 1,
  connectTimeout: 2000,
  commandTimeout: 2000,
});
redis.on("error", () => {});
