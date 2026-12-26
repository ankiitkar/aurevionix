import type { RequestHandler, ErrorRequestHandler } from "express";
import { handle } from "../base.js";
import * as service from "../../services/broker.service.js";
import { env } from "../../config/index.js";
export const getBrokers = handle(service.getBrokers);
export const getOverview = handle(service.getOverview);
export const createBroker = handle(service.save, true);
export const updateBroker = handle(service.save, true);
export const connectBroker = handle(service.connectBroker, true);
export const disconnectBroker = handle(service.disconnectBroker, true);
export const checkBroker = handle(service.checkBroker, true);
export const deleteBroker = handle(service.deleteBroker, true);
export const finishKite: RequestHandler = async (req, res) => {
  const { state, request_token } = res.locals.input;
  await service.finish(state, request_token);
  res.redirect(303, env.WEB_ORIGIN + "/?kite=verified#Brokers");
};
export const kiteError: ErrorRequestHandler = (err, req, res, next) => {
  if (res.headersSent) return next(err);
  res.redirect(303, env.WEB_ORIGIN + "/?kite=failed#Brokers");
};
