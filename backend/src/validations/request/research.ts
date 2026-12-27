import Joi from "joi";
import { strRequired, intOptional } from "../../utils/joi.utils.js";
import { validateRequest } from "../../middlewares/validation.middleware.js";
export interface ResearchInput {
  extend?: string;
  frames?: number[];
  pipeline?: boolean;
  context?: string[];
  action: string;
  ref?: string;
  dataset?: string;
  modelId?: string;
  strategy?: string;
  sentiment?: string;
  symbol?: string;
  source?: string;
  category?: string;
  rights?: boolean;
  minutes?: number;
  chunk?: string;
  offset?: number;
  model?: string;
  start?: string;
  end?: string;
  cpu?: number;
  ram?: number;
  gpu?: number;
  capital?: number;
  trials?: number;
  tuning?: number;
  tax?: number;
  fees?: number;
  brokerage?: number;
  slip?: number;
}
const ref = Joi.string().pattern(/^[a-f0-9]{32}$/);
const cost = Joi.number().min(0).max(500);
const day = Joi.string().pattern(/^\d{4}-\d\d-\d\d$/);
export const validateResearch = validateRequest(
  Joi.object<ResearchInput>({
    action: strRequired("Action").valid(
      "list",
      "upload",
      "append",
      "finish",
      "cancel",
      "train",
      "build",
      "test",
      "report",
      "sentiment",
    ),
    extend: ref,
    frames: Joi.array()
      .items(Joi.number().integer().min(1).max(43200))
      .unique()
      .max(24),
    pipeline: Joi.boolean().strict(),
    context: Joi.array().items(ref).unique().max(8),
    ref,
    dataset: ref,
    modelId: ref,
    strategy: ref,
    sentiment: ref,
    symbol: Joi.string().trim().min(1).max(100),
    source: Joi.string().trim().min(1).max(100),
    category: Joi.string().max(40),
    rights: Joi.boolean().strict(),
    minutes: intOptional("Minutes", 1, 1440),
    chunk: Joi.string().base64().max(1500000),
    offset: intOptional("Offset", 0),
    model: Joi.string().valid(
      "auto",
      "ridge",
      "lightgbm",
      "xgboost",
      "gru",
      "pysr",
      "ensemble",
    ),
    start: day,
    end: day,
    cpu: intOptional("Threads", 1, 8),
    ram: intOptional("Memory", 2, 12),
    gpu: intOptional("GPU", 0, 90),
    capital: Joi.number().positive().max(1e12),
    trials: intOptional("Candidates", 1, 500),
    tuning: intOptional("Trials", 1, 3),
    tax: cost,
    fees: cost,
    brokerage: cost,
    slip: cost,
  }),
);
import { idRequired } from "../../utils/joi.utils.js";
export const validateSnapshot = validateRequest(
  Joi.object<{ id: number; symbol: string }>({
    id: idRequired("Connection"),
    symbol: strRequired("Instrument", 2, 100),
  }),
);
import type { Lookup, Archive } from "../../services/instruments.service.js";
export const validateLookup = validateRequest(
  Joi.object<Lookup>({
    id: idRequired("Connection"),
    query: strRequired("Search", 2, 75),
  }),
);
export const validateArchive = validateRequest(
  Joi.object<Archive>({
    id: idRequired("Connection"),
    symbol: strRequired("Instrument", 2, 100),
    expiry: day,
    contract: Joi.string().pattern(/^[A-Z_]+\|[A-Za-z0-9_-]+(?:\|[0-9-]+)?$/),
    from: day,
    to: day,
  }),
);
