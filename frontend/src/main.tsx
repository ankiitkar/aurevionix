import { useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  CssBaseline,
  FormControlLabel,
  MenuItem,
  Stack,
  Tab,
  Tabs,
  TextField,
  ThemeProvider,
  Typography,
  createTheme,
} from "@mui/material";
import { Activity } from "lucide-react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api, cache } from "./api";
import { CandleLab } from "./CandleLab";
import { AppContext, DataTable, Row } from "./ui";
import "./style.css";
const theme = createTheme({
  palette: {
    mode: "dark",
    primary: { main: "#5bd3cd" },
    background: { default: "#10161e", paper: "#19222e" },
  },
  shape: { borderRadius: 10 },
  typography: {
    fontFamily: "Inter, Segoe UI, Arial, sans-serif",
    button: { textTransform: "none", fontWeight: 600 },
  },
  components: { MuiTextField: { defaultProps: { size: "small" } } },
});
const token = new URLSearchParams(location.search).get("request_token");
if (location.search) history.replaceState({}, "", "/");
const connected = token
  ? api("connect", { request_token: token }).then(
      () => "",
      (e) => String(e),
    )
  : Promise.resolve("");
const stamp = (ms: number) =>
  new Date(ms).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour12: false,
  });
const money = (x: number) => (x == null ? "—" : "₹" + x.toFixed(2));
const name = (x: Row) =>
  x.strike + (x.side === 1 ? " CE" : " PE") + " · " + x.expiry;
function App({ error }: { error: string }) {
  const [tab, go] = useState(0),
    [busy, setBusy] = useState(false),
    [msg, notify] = useState(error);
  const [pin, setPin] = useState("");
  const [real, setReal] = useState(false);
  const [budget, setBudget] = useState<Row>({premium: 0, loss: 0, entries: 3});
  const [fresh, setFresh] = useState(false);
  const [s, set] = useState<Row>({
    symbol: "NSE:NIFTY 50",
    capital: 50000,
    risk: 25,
    limit: 1,
    cap: 3,
    fees: 20,
    bps: 12,
    rights: false,
    armed: false,
    ref: "",
  });
  const q = useQuery({
    queryKey: ["status"],
    queryFn: () => api("status"),
    refetchInterval: 2000,
  });
  const h = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api("research", { action: "list" }),
    refetchInterval: (query) =>
      query.state.data?.jobs?.some((j: Row) =>
        ["running", "queued"].includes(j.status),
      )
        ? 4000
        : 30000,
  });
  const state = q.data || {},
    d = state.current || {},
    jobs: Row[] = h.data?.jobs || [],
    ctx = d.context || {};
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    notify("");
    try {
      await fn();
      await cache.invalidateQueries();
    } catch (e) {
      notify(String(e));
    } finally {
      setBusy(false);
    }
  };
  const send = (path: string, data: Row = {}) =>
    run(async () => {
      const r = await api(path, data);
      if (path === "start") { setFresh(false); setReal(false); }
      if (r.url) location.assign(r.url);
    });
  const live = state.live || {};
  const startSession = () => {
    const data: Row = { ...s, new_session: s.armed && fresh };
    if (real) {
      if (!(budget.premium > 0 && budget.loss > 0 && Number.isInteger(budget.entries) && budget.entries > 0)) {
        notify("Enter positive real-money limits and an integer entry count.");
        return;
      }
      const phrase = "LIVE " + state.user;
      const input = window.prompt(
        "Actual Zerodha orders · " + s.symbol + " · " + state.user +
        "\nMaximum premium per entry ₹" + budget.premium + " · Daily stop ₹" + budget.loss +
        " · " + budget.entries + " entries per day. Stops can slip or fail." +
        "\nExperimental rules may trade without an approved model. Keep Kite open. Type " + phrase);
      if (input !== phrase) return;
      if (!pin) {notify("Enter your local AVX_LIVE_PIN."); return;}
      setPin("");
      Object.assign(data, {live: budget, confirm_live: input, local_pin: pin});
    }
    send("start", data);
  };
  const fields: Row = {
    capital: "Paper capital ₹",
    risk: "Premium allocation %",
    limit: "Daily loss stop %",
    cap: "Max entries per session",
    fees: "Fixed ₹ per side",
    bps: "Variable bps per side",
  };
  return (
    <AppContext.Provider
      value={{
        me: { sessionId: 1, currentRole: { data: { id: 1 } }, permissions: [] },
        go: () => go(0),
        notify,
        logout: () => {},
      }}
    >
      <Box
        className="dark"
        sx={{
          maxWidth: 1440,
          mx: "auto",
          p: { xs: 1, md: 3 },
          "--a": "#5bd3cd",
        }}
      >
        <Stack direction="row" alignItems="center" gap={1}>
          <Activity color="#5bd3cd" />
          <Typography variant="h6" sx={{ flex: 1 }}>
            Aurevionix · {live.enabled ? "REAL MONEY" : "Trading"}
          </Typography>
          <Button
            disabled={busy || state.running}
            onClick={() => send("login")}
          >
            {state.user ? "Reconnect · " + state.user : "Connect Zerodha"}
          </Button>
        </Stack>
        <Tabs variant="scrollable" value={tab} onChange={(_, v) => go(v)}>
          {[
            "Trading",
            "Candle AI",
            "Progress",
            "Trade journal",
            "Daily learning",
          ].map((v) => (
            <Tab label={v} key={v} />
          ))}
        </Tabs>
        <Stack
          sx={{
            bgcolor: "background.paper",
            border: "1px solid #2c3847",
            borderRadius: 2,
            my: 2,
            p: 2,
          }}
          gap={2}
        >
          {(msg || q.error || h.error) && (
            <Alert severity="error" onClose={() => notify("")}>
              {msg || String(q.error || h.error)}
            </Alert>
          )}
          {tab === 0 && (
            <>
              <Alert severity={live.enabled || live.state?.position || live.state?.pending ? "error" : "info"}>
                {live.enabled ? "REAL MONEY · Zerodha automatic orders enabled" :
                 live.state?.position || live.state?.pending ? "Real exposure or pending order · check Kite" :
                 "Live quotes · real entries off"} · All times IST
              </Alert>
              <Typography variant="h6">
                {state.notice || "Loading"} · {state.running && d.armed ? "Paper enabled" : "Paper entries off"}
              </Typography>
              <Stack direction="row" flexWrap="wrap" gap={2}>
                <Button variant={(state.running ? d.armed : s.armed) ? "contained" : "outlined"}
                  disabled={busy || (state.running && !d.armed)}
                  onClick={() => state.running ? send("paper_off") : set({...s,armed:!s.armed})}>
                  Paper trading · {(state.running ? d.armed : s.armed) ? "ON" : "OFF"}
                </Button>
                <Button color="error" variant={(state.running ? live.enabled : real) ? "contained" : "outlined"}
                  disabled={busy || (state.running && !live.enabled)}
                  onClick={() => state.running ? send("real_off") : (setPin(""),setReal(!real))}>
                  Real money · {(state.running ? live.enabled : real) ? "ON" : "OFF"}
                </Button>
              </Stack>
              {!state.running && <Typography>Choose either or both, then start. Both off records only. Restart the stream to enable a mode.</Typography>}
              {real && !state.running && <>
                <Alert severity="warning">Real orders use MIS limits. Local exits require working feed, computer and broker. Use a dedicated account without other derivatives positions or open orders. Live limits lock for the day.</Alert>
                <Stack direction="row" flexWrap="wrap" gap={2}>
                  <TextField type="password" label="Local AVX_LIVE_PIN" autoComplete="off" value={pin} onChange={e=>setPin(e.target.value)}/>
                  {Object.entries({premium:"Live premium cap ₹",loss:"Live daily loss stop ₹",entries:"Live entries per day"}).map(([key,label]) =>
                    <TextField key={key} label={label} type="number" value={budget[key]}
                      onChange={e => setBudget({...budget,[key]:Number(e.target.value)})}/>)}
                  {live.state?.budget && <Button onClick={()=>setBudget(live.state.budget)}>Load saved live limits</Button>}
                </Stack>
              </>}
              {live.message && <Alert severity={live.enabled ? "info" : "warning"}>{live.message}</Alert>}
              {live.state?.budget && <Typography>
                Real · {live.state.day} · {live.state.symbol} · {live.state.count}/{live.state.budget.entries} entries · Estimated day P&amp;L incl. estimated fees {money(live.state.pnl)}
                {live.state.position && <> · {name(live.state.position.contract)} × {live.state.position.qty} at {money(live.state.position.entry)}</>}
                {live.state.pending && <> · Pending {live.state.pending.fields.transaction_type} · {live.state.pending.fields.tag}</>}
              </Typography>}
              {!state.running && (live.state?.pending || live.state?.position) &&
                <Button color="warning" disabled={busy} onClick={()=>{
                  if (window.confirm("Only after manual reconciliation in Kite. Verify broker flat and close the local incident? This locks real entries for the rest of the day.")) send("verify_flat");
                }}>Verify flat in Kite after manual exit</Button>}
              {state.running && live.active && <Button color="error" variant="outlined"
                onClick={() => {if(window.confirm("Disarm real entries, cancel pending buy and request an exit for the managed real position? Verify fills in Kite.")) send("real_exit")}}>
                Emergency real exit and disarm
              </Button>}
              {state.warning && (
                <Alert severity="warning">{state.warning}</Alert>
              )}
              {d.at && (
                <Typography>
                  {stamp(d.at)} · Feed age {d.feed_age_ms ?? "—"} ms · Local p99{" "}
                  {d.us} μs · Paper · {d.state?.count} entries today · Closed P&amp;L{" "}
                  {money(d.state?.pnl)} · Drawdown {money(d.state?.drawdown)}
                </Typography>
              )}
              {state.running && Date.now() - d.at > 6000 && (
                <Alert severity="warning">
                  Stream stale. Check the feed and any open position.
                </Alert>
              )}
              <Typography>
                {state.storage} · {state.cache}
              </Typography>
              {(state.open || []).map((v: Row) => (
                <Alert key={v.day + v.symbol} severity="warning">
                  Open or unresolved · {v.day} ·{" "}
                  {name(v.state.position.contract)} ×{" "}
                  {v.state.position.quantity} · Entry{" "}
                  {money(v.state.position.entry)} · Index stop{" "}
                  {v.state.position.stop.toFixed(2)}
                </Alert>
              ))}
              <Box
                sx={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))",
                  gap: 2,
                }}
              >
                <TextField
                  select
                  disabled={state.running}
                  label="Index"
                  value={s.symbol}
                  onChange={(e) =>
                    set({ ...s, symbol: e.target.value, ref: "" })
                  }
                >
                  {["NSE:NIFTY 50", "BSE:SENSEX"].map((k) => (
                    <MenuItem key={k} value={k}>
                      {k}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  disabled={state.running}
                  select
                  label="Historical reference"
                  value={s.ref}
                  onChange={(e) => set({ ...s, ref: e.target.value })}
                >
                  <MenuItem value="">Candle and rule context</MenuItem>
                  {jobs
                    .filter(
                      (v) =>
                        v.target === s.symbol &&
                        v.status === "done" &&
                        !v.verifyOnly,
                    )
                    .map((v) => (
                      <MenuItem key={v.id} value={v.id}>
                        {v.id.slice(0, 8)} · {v.end}
                      </MenuItem>
                    ))}
                </TextField>
                {Object.keys(fields).map((k) => (
                  <TextField
                    key={k}
                    disabled={state.running}
                    type="number"
                    label={fields[k]}
                    value={s[k]}
                    onChange={(e) => set({ ...s, [k]: Number(e.target.value) })}
                  />
                ))}
              </Box>
              {(state.sessions || []).filter((v: Row) => v.symbol === s.symbol && v.today).slice(-1).map((v: Row) => (
                <Typography key={v.id}>
                  Session {v.id} · {v.entries}/{v.settings.cap} entries · Session net {money(v.net)} · Daily net {money(v.daily)}
                </Typography>
              ))}
              {s.armed && !state.running && (
                <FormControlLabel
                  control={<Checkbox checked={fresh} onChange={e => setFresh(e.target.checked)} />}
                  label="New paper session · fresh entry allowance, daily P&L and triggered loss stop carry forward"
                />
              )}
              {(state.limits || [])
                .filter((v: Row) => v.symbol === s.symbol)
                .map((v: Row) => (
                  <Button
                    key={v.symbol}
                    disabled={state.running}
                    onClick={() => set({ ...s, ...v })}
                  >
                    Restore last session settings
                  </Button>
                ))}
              <Typography>
                Paper settings · Initial stop 10 index points. After +10 the stop follows the
                best move by 5 points. Simulated fills use displayed depth and
                one tick of slippage per side. Premium allocation limits capital
                spent. Gaps can exceed the daily stop.
              </Typography>
              <FormControlLabel
                control={
                  <Checkbox
                    disabled={state.running}
                    checked={s.rights}
                    onChange={(e) => set({ ...s, rights: e.target.checked })}
                  />
                }
                label="I have permission to record and process this feed for research."
              />
              <Stack direction="row" flexWrap="wrap" gap={2}>
                <Button
                  variant="contained"
                  disabled={busy || !s.rights || state.running || !state.user}
                  onClick={startSession}
                >
                  {real ? (s.armed ? "Start paper + REAL" : "Start REAL") : s.armed ? (fresh ? "Start new paper session" : "Start / resume paper trading") : "Start recording only"}
                </Button>
                <Button disabled={!state.running} onClick={() => send("stop")}>
                  Stop stream when flat
                </Button>
                <Button
                  color="warning"
                  disabled={!state.running}
                  onClick={() => send("flatten")}
                >
                  Exit paper and disarm paper
                </Button>
              </Stack>
              {Array.isArray(d.decision) ? (
                <DataTable
                  heads={[
                    "Contract",
                    "Index",
                    "Bid",
                    "Ask",
                    "Est. IV",
                    "Est. delta",
                    "Volume Δ",
                    "OI Δ",
                    "Support",
                    "Resistance",
                    "Qty",
                    "Setup",
                    "Model",
                  ]}
                  rows={d.decision.map((v: Row) => [
                    name(v.contract),
                    v.index,
                    v.quote.bid,
                    v.quote.ask,
                    v.greeks ? (100 * v.greeks.iv).toFixed(2) + "%" : "—",
                    v.greeks?.delta?.toFixed(3) ?? "—",
                    v.quote.delta_volume,
                    v.quote.delta_oi,
                    v.support,
                    v.resistance,
                    v.quantity,
                    v.setup ? "Aligned" : "WAIT",
                    v.prob == null ? v.model : (100 * v.prob).toFixed(1) + "%",
                  ])}
                />
              ) : (
                <Typography>
                  {typeof d.decision === "string"
                    ? d.decision
                    : d.decision?.open
                      ? "Open · estimated net " + money(d.decision.net)
                      : "Waiting for quotes"}
                </Typography>
              )}
              {ctx.at && (
                <Typography>
                  Completed candles · {stamp(ctx.at)} · 15m trend {ctx.trend} ·
                  Rule balance {ctx.votes.toFixed(2)} ·{" "}
                  {ctx.patterns.join(", ") || "No patterns"}
                </Typography>
              )}
            </>
          )}
          {tab === 1 && (
            <CandleLab
              jobs={jobs}
              brokers={[{ id: 1, code: "ZERODHA", name: "Zerodha · local" }]}
              resources={{ cpu: 2, ram: 6 }}
              run={run}
              go={(n) => go(n === 4 ? 2 : 0)}
              busy={busy}
              initial=""
            />
          )}
          {tab === 2 && (
            <>
              <Alert severity="info">
                Training waits during market hours. Keep the app open and the
                broker connected for downloads.
              </Alert>
              <DataTable
                heads={[
                  "Run",
                  "Index",
                  "Through",
                  "Status",
                  "Stage",
                  "Progress",
                  "Action",
                ]}
                rows={jobs.map((j) => [
                  j.id.slice(0, 8),
                  j.target,
                  j.end,
                  j.status,
                  j.message,
                  j.progress + "%",
                  ["queued", "running"].includes(j.status) ? (
                    <Button
                      onClick={() =>
                        send("research", { action: "cancel", ref: j.id })
                      }
                    >
                      Cancel
                    </Button>
                  ) : (
                    <Button onClick={() => go(1)}>Candle AI</Button>
                  ),
                ])}
              />
            </>
          )}
          {tab === 3 && (
            <>
              <Typography variant="h6">Real Zerodha orders · latest 200 events</Typography>
              <DataTable heads={["Time","Event","Contract","Side","Filled","Avg price","Order ID","Evidence"]}
                rows={(live.log || []).map((v: Row) => [stamp(v.at),v.event,v.fields?.tradingsymbol || "—",
                  v.fields?.transaction_type || "—",v.filled ?? "—",money(v.average),v.id || "—",
                  <details><summary>Review</summary><pre>{JSON.stringify(v,null,2)}</pre></details>])}/>
              <Typography>
                Closed paper trades · net{" "}
                {money(
                  (state.records || []).reduce(
                    (a: number, v: Row) => a + v.net,
                    0,
                  ),
                )}
              </Typography>
              <DataTable
                heads={["Day", "Index", "Session", "Entries", "Session net", "Settings"]}
                rows={[...(state.sessions || [])].reverse().map((v: Row) => [
                  v.day, v.symbol, v.id, v.entries + " / " + v.settings.cap, money(v.net),
                  <details><summary>View</summary><pre>{JSON.stringify(v.settings, null, 2)}</pre></details>
                ])}
              />
              <DataTable
                heads={[
                  "Index",
                  "Session",
                  "Contract",
                  "Qty",
                  "Entered",
                  "Buy",
                  "Exited",
                  "Sell",
                  "Gross",
                  "Costs",
                  "Net",
                  "Exit",
                  "Evidence",
                ]}
                rows={(state.records || []).map((v: Row) => [
                  v.symbol,
                  v.session,
                  name(v.position.contract),
                  v.position.quantity,
                  stamp(v.position.entry_ms),
                  money(v.position.entry),
                  stamp(v.exit_ms),
                  money(v.price),
                  money(v.gross),
                  money(v.charges),
                  money(v.net),
                  v.why,
                  <details>
                    <summary>Review</summary>
                    <pre>{JSON.stringify(v.position.reason, null, 2)}</pre>
                  </details>,
                ])}
              />
            </>
          )}
          {tab === 4 && (
            <>
              <Typography>{state.review}</Typography>
              <Alert severity="info">
                Candidates measure a 10-point index move before the 10-point
                stop within five minutes. Approval only allows an experimental
                paper filter. Setup counts use sampled observations, including
                overlapping horizons. Paper wins use closed option trades after
                estimated costs.
              </Alert>
              <DataTable
                heads={[
                  "Day",
                  "Index",
                  "Recorded setups",
                  "Hits 10 / 15 / 20",
                  "Paper wins / exits",
                  "Net",
                  "Drift",
                  "Sessions",
                  "Signals",
                  "Hits",
                  "Brier",
                  "Review",
                  "Version",
                ]}
                rows={(state.models || []).map((m: Row) => [
                  m.day,
                  m.symbol,
                  m.setups ?? "—",
                  m.correct == null
                    ? "—"
                    : [m.correct, m.correct15, m.correct20].join(" / "),
                  m.exits == null ? "—" : m.wins + " / " + m.exits,
                  money(m.net),
                  m.deterioration == null
                    ? "—"
                    : m.deterioration
                      ? "Higher error"
                      : "Stable or better",
                  m.sessions,
                  m.signals ?? "—",
                  m.hits ?? "—",
                  m.brier?.toFixed(4),
                  m.reason,
                  <Button
                    disabled={!m.approved || state.running}
                    onClick={() =>
                      send("model", { symbol: m.symbol, day: m.day })
                    }
                  >
                    {m.active ? "Selected" : "Use next session"}
                  </Button>,
                ])}
              />
              <Button
                disabled={state.running}
                onClick={() =>
                  send("model", { symbol: s.symbol, day: "rules" })
                }
              >
                Restore experimental rules for {s.symbol}
              </Button>
            </>
          )}
        </Stack>
      </Box>
    </AppContext.Provider>
  );
}
connected.then((error) =>
  createRoot(document.getElementById("root")!).render(
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <QueryClientProvider client={cache}>
        <App error={error} />
      </QueryClientProvider>
    </ThemeProvider>,
  ),
);
