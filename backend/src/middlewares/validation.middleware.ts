import type { RequestHandler } from "express";
import type Joi from "joi";
import { validate } from "../validations/request/index.js";

export function validateRequest(
  schema: Joi.Schema,
  source: "body" | "query" = "body",
): RequestHandler {
  return (req, res, next) => {
    res.locals.input = validate(
      schema,
      source === "query" ? req.query : (req.body ?? {}),
    );
    next();
  };
}
