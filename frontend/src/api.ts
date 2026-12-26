import axios from "axios";
import { QueryClient } from "@tanstack/react-query";
export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 15000 } },
});
const client = axios.create({
  baseURL: "/api/v1/",
  headers: { "X-AVX": "1" },
  timeout: 32000,
});
let pending: Promise<unknown> | undefined;
export async function api(
  path: string,
  data: unknown = {},
  retry = true,
): Promise<any> {
  try {
    return (
      await (path === "auth/get-user-details"
        ? client.get(path)
        : client.post(path, data))
    ).data.data;
  } catch (e: any) {
    if (e.response?.status === 401 && retry && path !== "auth/sign-in") {
      try {
        pending ??= client
          .post("auth/refresh-session", {})
          .finally(() => (pending = undefined));
        await pending;
      } catch {
        window.dispatchEvent(new Event("logout"));
        throw Error("Please sign in again");
      }
      return api(path, data, false);
    }
    throw Error(
      e.response?.data?.errorMessage ||
        "Cannot reach Aurevionix. Check the backend.",
    );
  }
}
