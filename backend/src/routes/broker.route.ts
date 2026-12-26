import { Router } from "express";
import { controller } from "../controllers/base.js";
import { adapters } from "../connectors/factory.js";
import { callback, env } from "../config/index.js";
import { byId, empty, validate } from "../validations/request/index.js";
import { brokerForm, callbackSchema } from "../validations/request/broker.js";
import { find, list, own } from "../repository/broker.repository.js";
import {
  save,
  connect,
  disconnect,
  finish,
  check,
} from "../services/broker.service.js";
import { verifyToken } from "../services/auth.service.js";
import { authorize } from "../middlewares/auth.middleware.js";
import { db } from "../db/client.js";
export const brokerRouter = Router();
const add = controller(brokerRouter);
add("/broker/list", empty, "BROKER_VIEW", async () => ({
  callback,
  adapters: Object.entries(adapters).map(([code, a]) => ({
    code,
    name: a.name,
    proof: a.proof,
    fields: Object.keys(a.fields),
  })),
  rows: await list(),
}));
add("/broker/overview", empty, "BROKER_OVERVIEW", async () => list(true));
add("/broker/create", brokerForm(false), "BROKER_CREATE", save, true);
add("/broker/update", brokerForm(true), "BROKER_UPDATE", save, true);
add(
  "/broker/connect",
  byId,
  "BROKER_CONNECT",
  async (d) => connect(d.id),
  true,
);
add(
  "/broker/check",
  byId,
  "BROKER_CHECK",
  async (d) => check(await find(d.id)),
  true,
);
add(
  "/broker/disconnect",
  byId,
  "BROKER_CONNECT",
  async (d) => disconnect(d.id),
  true,
);
add(
  "/broker/delete",
  byId,
  "BROKER_DELETE",
  async (d) =>
    db.brokerConnection.delete({
      where: { id: d.id, ...own() },
      select: { id: true },
    }),
  true,
);
export const callbackRouter = Router();
callbackRouter.get("/api/zerodha/callback", async (req, res) => {
  let status = "failed";
  try {
    await verifyToken(req, res, !req.cookies.avx_access);
    authorize("BROKER_CONNECT");
    const q = validate(callbackSchema, req.query);
    await finish(q.state, q.request_token);
    status = "verified";
  } catch {
    status = "failed";
  }
  res.redirect(303, env.WEB_ORIGIN + "/?kite=" + status + "#Brokers");
});
