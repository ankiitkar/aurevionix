import type { Request, Response, RequestHandler } from "express";
import { current, clientIp } from "../config/requestContext.js";
import { history } from "../repository/auth.repository.js";
export const BaseResponse = {
  success: (data: unknown) => ({
    success: true,
    message: "Success",
    data: data ?? null,
  }),
};
export function handle<T = Record<string, never>>(
  run: (data: T, req: Request, res: Response) => unknown,
  audit = false,
): RequestHandler {
  return async (req, res) => {
    const input = res.locals.input;
    const output = await run(input, req, res);
    if (audit) {
      const path = req.originalUrl.split("?")[0].replace(/^\/api\/v1/, "");
      await history(
        current().id,
        clientIp(req),
        path + (input.id ? " #" + input.id : ""),
      );
    }
    res.json(BaseResponse.success(output));
  };
}
