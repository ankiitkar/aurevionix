import { handle } from "../base.js";
import { historical } from "../../services/historical.service.js";
export const getHistorical = handle(historical);
