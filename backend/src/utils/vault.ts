import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { env } from "../config/index.js";
const key = Buffer.from(env.VAULT_KEY, "hex");
export function seal(value: unknown, context: string) {
  const iv = randomBytes(12),
    cipher = createCipheriv("aes-256-gcm", key, iv);
  cipher.setAAD(Buffer.from(context));
  const data = Buffer.concat([
    cipher.update(JSON.stringify(value), "utf8"),
    cipher.final(),
  ]);
  return Buffer.concat([iv, cipher.getAuthTag(), data]).toString("base64");
}
export function open(value: string, context: string): Record<string, string> {
  const b = Buffer.from(value, "base64"),
    dec = createDecipheriv("aes-256-gcm", key, b.subarray(0, 12));
  dec.setAAD(Buffer.from(context));
  dec.setAuthTag(b.subarray(12, 28));
  return JSON.parse(
    Buffer.concat([dec.update(b.subarray(28)), dec.final()]).toString("utf8"),
  );
}
