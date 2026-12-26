import Joi from "joi";
import {
  enumRequired,
  idRequired,
  strRequired,
} from "../../utils/joi.utils.js";
import { validateRequest } from "../../middlewares/validation.middleware.js";

const symbols = { nifty: "NSE:NIFTY 50", sensex: "BSE:SENSEX" } as const;
const intervals = {
  minute: "minute",
  five: "5minute",
  fifteen: "15minute",
  hour: "60minute",
  day: "day",
} as const;
export interface HistoricalInput {
  id: number;
  symbol: (typeof symbols)[keyof typeof symbols];
  interval: (typeof intervals)[keyof typeof intervals];
  from: string;
  to: string;
}
const day = (label: string) =>
  strRequired(label, 10, 10)
    .pattern(/^\d{4}-\d{2}-\d{2}$/)
    .custom((v, h) => {
      const d = new Date(v + "T00:00:00Z");
      return Number.isFinite(+d) && d.toISOString().slice(0, 10) === v
        ? v
        : h.error("any.invalid");
    });
export const historicalSchema = Joi.object<HistoricalInput>({
  id: idRequired("Connection"),
  symbol: enumRequired("Instrument", symbols),
  interval: enumRequired("Interval", intervals),
  from: day("From"),
  to: day("To"),
})
  .custom((v: HistoricalInput, h) => {
    const today = new Date(Date.now() + 19800000).toISOString().slice(0, 10);
    if (
      v.to > today ||
      v.from > v.to ||
      Date.parse(v.to) - Date.parse(v.from) >= 31 * 86400000
    )
      return h.error("any.invalid");
    return v;
  })
  .messages({
    "any.invalid":
      "Select 1 to 31 calendar days ending today or earlier (IST).",
  });
export const validateHistorical = validateRequest(historicalSchema);
