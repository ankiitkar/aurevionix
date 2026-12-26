import Joi from "joi";
import { adapters } from "../../connectors/factory.js";
import { strRequired, idRequired } from "../../utils/joi.utils.js";
export const brokerForm = (edit: boolean) =>
  Joi.alternatives()
    .try(
      ...Object.entries(adapters).map(([code, a]) =>
        Joi.object({
          ...(edit ? { id: idRequired("Connection") } : {}),
          name: strRequired("Connection name", 1, 80),
          code: Joi.string().valid(code).required(),
          clientId: ["UPSTOX", "KOTAK"].includes(code)
            ? Joi.valid(null).required()
            : strRequired("Client ID", 1, 50).alphanum().uppercase(),
          credentials: Joi.object(a.fields).required(),
        }),
      ),
    )
    .messages({
      "alternatives.match":
        "Check the broker, client ID and all credential fields.",
    });
export const callbackSchema = Joi.object({
  state: Joi.string().hex().length(64).required(),
  request_token: strRequired("Request token", 1, 512),
  status: Joi.string().valid("success"),
  action: Joi.string().max(40),
  type: Joi.string().max(40),
});
