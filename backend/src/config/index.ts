import "dotenv/config";
import Joi from "joi";
const key = Joi.string().hex().length(64).required();
const config = Joi.object({
  DATABASE_URL: Joi.string()
    .uri({ scheme: ["postgresql", "postgres"] })
    .required(),
  REDIS_URL: Joi.string()
    .uri({ scheme: ["redis", "rediss"] })
    .required(),
  JWT_KEY: key,
  VAULT_KEY: key.invalid(Joi.ref("JWT_KEY")),
  WEB_ORIGIN: Joi.string()
    .valid("http://127.0.0.1:5173", "http://127.0.0.1:8000")
    .default("http://127.0.0.1:5173"),
}).unknown();
const result = config.validate(process.env);
if (result.error)
  throw Error("Check .env field " + result.error.details[0].path.join("."));
export const env = result.value as Record<string, string>;
export const callback = "http://127.0.0.1:8000/api/zerodha/callback";
export const groups = {
  Dashboard: ["DASHBOARD_VIEW"],
  Account: [
    "PROFILE_VIEW",
    "PROFILE_UPDATE",
    "SESSIONS_VIEW",
    "SESSIONS_REVOKE",
  ],
  Broker: [
    "BROKER_VIEW",
    "BROKER_CREATE",
    "BROKER_UPDATE",
    "BROKER_CONNECT",
    "BROKER_CHECK",
    "BROKER_DELETE",
  ],
  Administration: [
    "USER_VIEW",
    "USER_CREATE",
    "USER_UPDATE",
    "USER_RESET",
    "ROLE_VIEW",
    "ROLE_UPDATE",
    "SESSION_ADMIN",
    "SETTINGS_MANAGE",
    "AUDIT_VIEW",
    "BROKER_OVERVIEW",
  ],
} as const;
export const all = Object.values(groups).flat();
