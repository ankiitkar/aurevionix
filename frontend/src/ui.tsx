import {
  Dialog,
  DialogContent,
  DialogTitle,
  Button,
  TextField,
  IconButton,
} from "@mui/material";
import { X } from "lucide-react";
import { useState, createContext, useContext, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, cache } from "./api";
export type Row = Record<string, any>;
export const AppContext = createContext<{
  me: Row;
  go: (page: string) => void;
  notify: (text: string, error?: boolean) => void;
  logout: () => void;
}>({} as any);
export function useApp() {
  const ctx = useContext(AppContext);
  const can = (p: string) => ctx.me.permissions.includes(p);
  const perform = async (
    path: string,
    data: Row = {},
    message = "Saved",
    done?: (d: any) => void,
  ) => {
    try {
      const result = await api(path, data);
      if (result?.url) {
        window.location.assign(result.url);
        return;
      }
      if (path === "auth/change-role") {
        location.reload();
        return;
      }
      if (path === "auth/change-password" || path === "auth/sign-out") {
        ctx.logout();
        ctx.notify("Signed out");
        return;
      }
      cache.invalidateQueries();
      ctx.notify(result?.message || message);
      done?.(result);
    } catch (e: any) {
      ctx.notify(e.message, true);
    }
  };
  return { ...ctx, perform, can, admin: ctx.me.currentRole.data.admin };
}
export function useData(path: string, body: Row = {}, enabled = true) {
  const { me } = useContext(AppContext);
  return useQuery({
    queryKey: [me.sessionId, me.currentRole.data.id, path, body],
    queryFn: () => api(path, body),
    enabled,
    throwOnError: false,
  });
}
export function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section>
      <header>
        <h3>{title}</h3>
        {action}
      </header>
      {children}
    </section>
  );
}
export function DataTable({
  heads,
  rows,
}: {
  heads: string[];
  rows: ReactNode[][];
}) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((c, j) => (
                <td key={j}>{c}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p className="empty">No records to display</p>}
    </div>
  );
}
export function Form({
  title,
  close,
  children,
  submit,
  button = "Save",
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  submit: (v: Row) => Promise<void>;
  button?: string;
}) {
  const [busy, set] = useState(false);
  return (
    <Dialog open onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>
        {title}
        <IconButton
          style={{ float: "right" }}
          onClick={close}
          aria-label="Close"
        >
          <X />
        </IconButton>
      </DialogTitle>
      <DialogContent>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const d = Object.fromEntries(new FormData(e.currentTarget));
            set(true);
            try {
              await submit(d);
            } finally {
              set(false);
            }
          }}
        >
          {children}
          <footer>
            <Button onClick={close}>Cancel</Button>
            <Button variant="contained" disabled={busy} type="submit">
              {button}
            </Button>
          </footer>
        </form>
      </DialogContent>
    </Dialog>
  );
}
export function Field({
  name,
  label,
  value = "",
  type = "text",
  required = true,
}: {
  name: string;
  label?: string;
  value?: any;
  type?: string;
  required?: boolean;
}) {
  return (
    <TextField
      label={
        label ||
        name.charAt(0).toUpperCase() + name.slice(1).replace(/([A-Z])/g, " $1")
      }
      name={name}
      type={type}
      defaultValue={value ?? ""}
      autoComplete={type === "password" ? "new-password" : "off"}
      required={required}
      fullWidth
    />
  );
}
export const date = (v: string) =>
  v
    ? new Date(v).toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "—";
export function Status({ text }: { text: string }) {
  return (
    <span
      className={
        "pill " +
        (["Active", "VERIFIED", "Online"].includes(text)
          ? "ok"
          : ["FAILED", "REJECTED", "EXPIRED", "Inactive"].includes(text)
            ? "bad"
            : "")
      }
    >
      {text}
    </span>
  );
}
export function Wait({ q }: { q: any }) {
  return (
    <section className="empty">
      {q.error?.message || "Loading…"}{" "}
      {q.error && <Button onClick={() => q.refetch()}>Retry</Button>}
    </section>
  );
}
