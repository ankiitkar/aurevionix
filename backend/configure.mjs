import { input, password } from "@inquirer/prompts";
import { randomBytes } from "node:crypto";
import { writeFileSync, existsSync } from "node:fs";
import Joi from "joi";
if (existsSync(".env")) {
  console.log("Keeping existing backend/.env and keys.");
  process.exit(0);
}
const user = await input({
  message: "PostgreSQL username",
  default: "postgres",
});
const pass = await password({ message: "PostgreSQL password (hidden)" });
const port = await input({ message: "PostgreSQL port", default: "5432" });
const redis =
  (await password({
    message: "Redis URL (hidden, Enter for redis://127.0.0.1:6379)",
  })) || "redis://127.0.0.1:6379";
const { error } = Joi.object({
  user: Joi.string().required(),
  port: Joi.number().port().required(),
  redis: Joi.string()
    .uri({ scheme: ["redis", "rediss"] })
    .required(),
}).validate({ user, port, redis });
if (error) throw Error("Invalid " + error.details[0].path[0]);
const key = () => randomBytes(32).toString("hex");
const url =
  "postgresql://" +
  encodeURIComponent(user) +
  ":" +
  encodeURIComponent(pass) +
  "@127.0.0.1:" +
  port +
  "/aurevionix_core";
writeFileSync(
  ".env",
  [
    "DATABASE_URL=" + url,
    "REDIS_URL=" + redis,
    "WEB_ORIGIN=http://127.0.0.1:8000",
    "JWT_KEY=" + key(),
    "VAULT_KEY=" + key(),
    "",
  ].join("\n"),
  { flag: "wx", mode: 0o600 },
);
console.log("Local configuration saved. Back up backend/.env securely.");
