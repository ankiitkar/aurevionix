import { handle } from "./base.js";
import { research, priceSnapshot } from "../services/research.service.js";
export const runResearch = handle(research);
export const getSnapshot = handle(priceSnapshot);
import { lookup, archive } from "../services/instruments.service.js";
export const searchInstruments = handle(lookup);
export const expiredOptions = handle(archive);
