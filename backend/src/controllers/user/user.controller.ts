import { handle } from "../base.js";
import { listUsers } from "../../repository/user.repository.js";
import {
  saveUser,
  resetPassword as reset,
} from "../../services/user.service.js";
export const getUsers = handle(listUsers);
export const createUser = handle(saveUser, true);
export const updateUser = handle(saveUser, true);
export const resetPassword = handle(reset, true);
