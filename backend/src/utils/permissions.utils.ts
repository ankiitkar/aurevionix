import { groups } from "../config/index.js";
type Groups = typeof groups;
type Code = Groups[keyof Groups][number];
export type Permission = Code | "SUPER_ADMIN";
type Pair<T extends string> = T extends `${infer R}_${infer A}`
  ? [resource: R, action: A]
  : never;
export function getPermission<D extends keyof Groups>(
  app: "AVX",
  domain: D,
  ...parts: Pair<Groups[D][number]>
): Code {
  const code = parts.join("_");
  const permission = groups[domain].find((item) => item === code);
  if (app !== "AVX" || !permission)
    throw new Error("Unknown permission " + domain + "/" + code);
  return permission;
}
