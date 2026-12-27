import { Research } from "./Research";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ThemeProvider,
  createTheme,
  CssBaseline,
  Button,
  Snackbar,
  Alert,
  TextField,
  MenuItem,
  Drawer,
  IconButton,
} from "@mui/material";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  Activity,
  LayoutDashboard,
  Users,
  PlugZap,
  ShieldCheck,
  Monitor,
  History,
  Settings,
  LogOut,
  Menu,
  Network,
  ArrowRight,
  Layers,
} from "lucide-react";
import { api, cache } from "./api";
import {
  AppContext,
  useApp,
  useData,
  Panel,
  DataTable,
  Wait,
  date,
  Status,
} from "./ui";
import {
  Users as Directory,
  Roles,
  History as Audit,
  Sessions,
  Profile,
} from "./Manage";
import { Brokers } from "./Brokers";
// @ts-expect-error CSS is loaded by the bundler; it has no TypeScript declarations.
import "./style.css";
function Logo() {
  return (
    <div className="logo">
      <i>
        <Activity size={23} />
      </i>
      Aurevionix
    </div>
  );
}
function Home() {
  const { me, can, go } = useApp();
  const q = useData("dashboard");
  if (!q.data) return <Wait q={q} />;
  const d = q.data;
  return (
    <>
      <div className="hero">
        <div>
          <small>ACCOUNT OVERVIEW</small>
          <h2>Welcome, {me.user.name}</h2>
          <div>Signed in as {me.currentRole.data.value}</div>
        </div>
        {can("BROKER_VIEW") && (
          <Button endIcon={<ArrowRight />} onClick={() => go("Brokers")}>
            Manage brokers
          </Button>
        )}
      </div>
      <div className="stats">
        {[
          [Monitor, "Active sessions", d.sessions],
          [PlugZap, "My connections", d.connections],
          [
            Layers,
            "Redis cache",
            <Status text={d.cache ? "Online" : "Offline"} />,
          ],
          [Users, "Active users", d.users],
        ]
          .filter((x) => x[2] != null)
          .map(([Icon, label, value]) => (
            <section key={label} className="pad">
              <Icon size={21} />
              <small>{label}</small>
              <h2>{value}</h2>
            </section>
          ))}
      </div>
      <Panel
        title="My recent activity"
        action={<Button onClick={() => go("History")}>View history</Button>}
      >
        <DataTable
          heads={["Activity", "Time · IST", "IP address"]}
          rows={d.events.map((e: any) => [e.action, date(e.createdAt), e.ip])}
        />
      </Panel>
    </>
  );
}
const pages = [
  ["Dashboard", LayoutDashboard, "DASHBOARD_VIEW", <Home />],
  ["Brokers", PlugZap, "BROKER_VIEW", <Brokers />],
  ["Research", Activity, "BROKER_CHECK", <Research />],
  ["Overview", Network, "BROKER_OVERVIEW", <Brokers overview />],
  ["Users", Users, "USER_VIEW", <Directory />],
  ["Roles", ShieldCheck, "ROLE_VIEW", <Roles />],
  ["Sessions", Monitor, "SESSIONS_VIEW", <Sessions />],
  ["History", History, "", <Audit />],
  ["Settings", Settings, "", <Profile />],
] as const;
function Shell() {
  const { me, perform, can, go } = useApp();
  const [page, set] = useState(location.hash.slice(1)),
    [mobile, toggle] = useState(false);
  useEffect(() => {
    const on = () => {
      set(location.hash.slice(1));
      toggle(false);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const menu = pages.filter(
    (p) => (!p[2] || can(p[2])) && (p[0] !== "Research" || can("BROKER_VIEW")),
  );
  const chosen = menu.find((p) => p[0] === page) ?? menu[0];
  const nav = (
    <aside>
      <Logo />
      <small>WORKSPACE</small>
      {menu.map(([title, Icon]) => (
        <button
          key={title}
          className={chosen[0] === title ? "selected" : ""}
          onClick={() => {
            go(title);
            toggle(false);
          }}
        >
          <Icon size={19} />
          {title === "Overview" ? "All connections" : title}
        </button>
      ))}
      <div style={{ flex: 1 }} />
      <button onClick={() => perform("auth/sign-out")}>
        <LogOut size={18} />
        Sign out
      </button>
    </aside>
  );
  return (
    <>
      <div className="desktop">{nav}</div>
      <Drawer
        sx={{
          "& .MuiDrawer-paper": {
            backgroundColor: me.settings?.dark ? "#19222e" : "white",
          },
        }}
        open={mobile}
        onClose={() => toggle(false)}
      >
        {nav}
      </Drawer>
      <main>
        <div className="top">
          <div className="mobile">
            <IconButton aria-label="Menu" onClick={() => toggle(true)}>
              <Menu />
            </IconButton>
          </div>
          <h3>{chosen[0]}</h3>
          <div style={{ flex: 1 }} />
          {me.roles.length > 1 ? (
            <TextField
              select
              size="small"
              value={me.currentRole.data.id}
              onChange={(e) =>
                perform("auth/change-role", { id: Number(e.target.value) })
              }
            >
              {me.roles.map((r: any) => (
                <MenuItem key={r.mappingId} value={r.data.id}>
                  {r.data.value}
                </MenuItem>
              ))}
            </TextField>
          ) : (
            <small>{me.currentRole.data.value}</small>
          )}
          <button
            className="avatar"
            aria-label="My profile"
            onClick={() => go("Settings")}
          >
            {me.user.name.slice(0, 2).toUpperCase()}
          </button>
        </div>
        <article key={chosen[0]}>{chosen[3]}</article>
      </main>
    </>
  );
}
function App() {
  const [toast, show] = useState<{ text: string; error: boolean } | null>(null),
    [busy, set] = useState(false);
  const notify = (text: string, error = false) => show({ text, error });
  const q = useQuery({
    queryKey: ["me"],
    queryFn: () => api("auth/get-user-details"),
    retry: false,
    refetchInterval: (query) => (query.state.data ? 240000 : false),
  });
  const me = q.data;
  function logout() {
    cache.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    cache.setQueryData(["me"], null);
    location.hash = "";
  }
  useEffect(() => {
    window.addEventListener("logout", logout);
    const k = new URLSearchParams(location.search).get("kite");
    if (k) {
      notify(
        k === "verified"
          ? "Zerodha login returned. Check the last result below."
          : "Kite verification failed. Check session, callback URL, client ID and credentials.",
        k !== "verified",
      );
      history.replaceState(null, "", "/#Brokers");
    }
    return () => window.removeEventListener("logout", logout);
  }, []);
  const dark = !!me?.settings?.dark,
    color = me?.settings?.color || "#087d79";
  const theme = createTheme({
    palette: {
      mode: dark ? "dark" : "light",
      primary: { main: color },
      background: {
        default: dark ? "#10161e" : "#f4f7f9",
        paper: dark ? "#19222e" : "#fff",
      },
    },
    shape: { borderRadius: 10 },
    typography: {
      fontFamily: "Inter, Segoe UI, Arial, sans-serif",
      button: { textTransform: "none", fontWeight: 600 },
    },
    components: {
      MuiButton: { defaultProps: { disableElevation: true } },
      MuiTextField: { defaultProps: { size: "small" } },
    },
  });
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <div
        className={dark ? "dark" : ""}
        style={{ "--a": color } as React.CSSProperties}
      >
        {q.isPending ? (
          <div className="empty">Opening workspace…</div>
        ) : me ? (
          <AppContext.Provider
            value={{ me, notify, go: (p) => (location.hash = p), logout }}
          >
            <Shell key={me.sessionId} />
          </AppContext.Provider>
        ) : (
          <div className="login">
            <section>
              <Logo />
              <h2>Sign in</h2>
              <p>Access your broker workspace.</p>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  set(true);
                  try {
                    await api(
                      "auth/sign-in",
                      Object.fromEntries(new FormData(e.currentTarget)),
                    );
                    const user = await api("auth/get-user-details");
                    cache.setQueryData(["me"], user);
                    notify("Signed in");
                  } catch (e: any) {
                    notify(e.message, true);
                  } finally {
                    set(false);
                  }
                }}
              >
                <TextField
                  name="username"
                  label="User ID"
                  autoComplete="username"
                  required
                  size="medium"
                />
                <TextField
                  name="password"
                  label="Password"
                  type="password"
                  autoComplete="current-password"
                  required
                  size="medium"
                />
                <Button
                  variant="contained"
                  size="large"
                  type="submit"
                  disabled={busy}
                  endIcon={<ArrowRight size={18} />}
                >
                  Sign in
                </Button>
              </form>
              <small>Accounts are created by your administrator.</small>
            </section>
          </div>
        )}
        <Snackbar
          open={!!toast}
          anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
          autoHideDuration={4800}
          onClose={() => show(null)}
        >
          <Alert
            variant="filled"
            severity={toast?.error ? "error" : "success"}
            onClose={() => show(null)}
          >
            {toast?.text}
          </Alert>
        </Snackbar>
      </div>
    </ThemeProvider>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <App />
  </QueryClientProvider>,
);
