import { handle } from "../base.js";
import * as account from "../../services/account.service.js";
import * as auth from "../../services/auth.service.js";
export const login = handle(auth.login);
export const getUserDetails = handle((_, req, res) => res.locals.account);
export const logout = handle(async (_, req, res) => {
  await account.logout();
  res.clearCookie("avx_access").clearCookie("avx_refresh");
}, true);
export const changeRole = handle(account.changeRole, true);
export const changePassword = handle(account.changePassword, true);
