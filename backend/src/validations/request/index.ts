import Joi from "joi";

import {
  strRequired as str,
  strOptional,
  idRequired as id,
  intRequired,
  boolRequired,
  arrayRequired,
  enumRequired,
} from "../../utils/joi.utils.js";

import { all } from "../../config/index.js";
import { ErrorHandler } from "../../config/requestContext.js";

export const validate = <T>(schema: Joi.Schema<T>, input: unknown): T => {
  const { value, error } = schema.required().validate(input, {
    abortEarly: true,
    allowUnknown: false,
  });

  if (error) {
    throw new ErrorHandler(
      400,
      error.details[0].message.replace(/"[^"]{100,}"/g, "field"),
    );
  }

  return value;
};

export interface LoginPayload {
  username: string;
  password: string;
}

export const username = str("Username", 1, 100).lowercase();

export const password = Joi.string()
  .strict()
  .custom((value, helpers) => {
    if (!value.trim()) {
      return helpers.error("string.empty");
    }

    if (Buffer.byteLength(value, "utf8") > 72) {
      return helpers.error("any.invalid");
    }

    return value;
  })
  .required()
  .label("Password")
  .messages({
    "string.base": "Password must be a string",
    "string.empty": "Password is required",
    "any.required": "Password is required",
    "any.invalid": "Password cannot exceed 72 bytes",
  });

export const signIn = Joi.object<LoginPayload>({
  username,
  password,
});

export const empty = Joi.object({});

export const byId = Joi.object({
  id: id("ID"),
});

export const session = Joi.object({
  id: Joi.string().uuid().required(),
});

export const profile = Joi.object({
  name: str("Name", 1, 150),

  email: strOptional("Email")
    .email({
      tlds: {
        allow: false,
      },
    })
    .lowercase()
    .empty("")
    .default(null),

  phone: strOptional("Phone", 30).empty("").default(null),
});

export const account = profile.keys({
  username,
  roleIds: arrayRequired("Roles", id("Role")).unique(),
  maxSessionCount: intRequired("Maximum sessions", 1, 100).allow(null),
  isActive: boolRequired("Active"),
});

export const role = Joi.object({
  name: str("Role", 1, 80),

  permissions: Joi.array()
    .items(
      Joi.string().valid(
        ...all.filter(
          (code) =>
            ![
              "USER_CREATE",
              "USER_UPDATE",
              "USER_RESET",
              "ROLE_UPDATE",
            ].includes(code),
        ),
      ),
    )
    .unique()
    .required(),
});

export const settings = Joi.object({
  maxSessionCount: intRequired("Sessions", 1, 100),
});

export const appearance = Joi.object({
  dark: boolRequired("Dark mode"),

  color: Joi.string()
    .pattern(/^#[a-f0-9]{6}$/i)
    .required(),
});

export const change = Joi.object({
  currentPassword: password.label("Current password"),
  password,
});

export const reset = Joi.object({
  id: id("User"),
  password,
});

export const list = Joi.object({
  search: strOptional("Search", 100).default(""),
  page: intRequired("Page", 1, 100000),
  limit: intRequired("Limit", 1, 100),

  sort: enumRequired("Sort", {
    name: "name",
    username: "username",
    id: "id",
  }),

  direction: enumRequired("Direction", {
    asc: "asc",
    desc: "desc",
  }),
});
