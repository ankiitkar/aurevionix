import { validateRequest } from "../../middlewares/validation.middleware.js";
import { idRequired } from "../../utils/joi.utils.js";
import * as schema from "./index.js";
import { brokerForm, callbackSchema } from "./broker.js";
export const validateEmptyQuery = validateRequest(schema.empty, "query");
export const validateCallback = validateRequest(callbackSchema, "query");
export const validateBrokerCreate = validateRequest(brokerForm(false));
export const validateBrokerUpdate = validateRequest(brokerForm(true));
export const validateUserCreate = validateRequest(
  schema.account.keys({ password: schema.password }),
);
export const validateUserUpdate = validateRequest(
  schema.account.keys({ id: idRequired("User") }),
);
export const validateRoleUpdate = validateRequest(
  schema.role.keys({ id: idRequired("Role") }),
);
export const validateSignIn = validateRequest(schema.signIn);
export const validateEmpty = validateRequest(schema.empty);
export const validateById = validateRequest(schema.byId);
export const validateChange = validateRequest(schema.change);
export const validateProfile = validateRequest(schema.profile);
export const validateAppearance = validateRequest(schema.appearance);
export const validateList = validateRequest(schema.list);
export const validateReset = validateRequest(schema.reset);
export const validateRole = validateRequest(schema.role);
export const validateSession = validateRequest(schema.session);
export const validateSettings = validateRequest(schema.settings);
