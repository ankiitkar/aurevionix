import { InstrumentSearch } from "./InstrumentSearch";
import { collectOptions } from "./optionHistory";
const duration = (sec: number) =>
  [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, Math.floor(sec) % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
import { useState, useRef } from "react";
import {
  Alert,
  Button,
  Stack,
  TextField,
  MenuItem,
  Tabs,
  Tab,
  LinearProgress,
  Checkbox,
  FormControlLabel,
  Box,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { Panel, useData, useApp, DataTable } from "./ui";
type Job = {
  minutes: number;
  elapsed?: number;
  remaining?: number;
  dataset?: string;
  id: string;
  action: string;
  created: number;
  status: string;
  progress: number;
  message: string;
  category: string;
  source: string;
  symbol: string;
  model: string;
  result: Record<string, any>;
};
const underlying = (s: string) =>
  s
    .toUpperCase()
    .replace(/^NSE_INDEX[|]NIFTY 50$/, "NSE:NIFTY 50")
    .replace(/^BSE_INDEX[|]SENSEX$/, "BSE:SENSEX");
const pages = [
  "Datasets",
  "Sources & coverage",
  "News & events",
  "AI training",
  "Progress",
  "Models",
  "Strategy builder",
  "Library",
  "Backtesting",
  "Comparison",
  "Analytics",
];
const call = (action: string, payload: object = {}) =>
  api("research", { action, ...payload });
const date = (t: number) => new Date(t).toISOString().slice(0, 10);
const label = (j: Job) =>
  [
    j.id.slice(0, 7),
    j.action === "import"
      ? j.symbol +
        " " +
        j.category +
        (j.category === "candles" ? " · " + j.minutes + "m" : "")
      : j.action === "train"
        ? j.symbol + " · " + (j.result.model || j.model)
        : [j.symbol, j.action].filter(Boolean).join(" · "),
  ].join(" · ");
const fmt = (v: unknown) =>
  typeof v === "number"
    ? Number(v.toFixed(4)).toLocaleString("en-IN", { maximumFractionDigits: 4 })
    : String(v ?? "—");
function Report({ job }: { job: Job }) {
  const r = job.result,
    curve: [string, number][] = r.curve || [],
    v = curve.map((x) => x[1]),
    lo = Math.min(...v),
    hi = Math.max(...v);
  return (
    <Panel title={label(job)}>
      {v.length > 0 && (
        <Box p={2}>
          Daily equity · {curve[0][0]} — {curve.at(-1)?.[0]} · ₹{fmt(lo)} to ₹
          {fmt(hi)}
          <svg viewBox="0 0 780 160" width="100%">
            <polyline
              fill="none"
              stroke="#19b895"
              strokeWidth="2"
              points={v
                .map((n, i) =>
                  [
                    (i * 778) / Math.max(1, v.length - 1),
                    158 - (156 * (n - lo)) / (hi - lo || 1),
                  ].join(","),
                )
                .join(" ")}
            />
          </svg>
        </Box>
      )}
      <DataTable
        heads={["Measure", "Result"]}
        rows={Object.entries(r)
          .filter(([k]) => k !== "curve")
          .map(([k, x]) => [
            k,
            x && typeof x === "object" ? (
              <pre style={{ whiteSpace: "pre-wrap", maxWidth: 620 }}>
                {JSON.stringify(x, null, 2)}
              </pre>
            ) : (
              fmt(x)
            ),
          ])}
      />
    </Panel>
  );
}
export function Research() {
  const { me } = useApp(),
    brokers = useData("broker/list");
  const query = useQuery({
    queryKey: ["research", me.sessionId, me.currentRole.data.id],
    queryFn: () => call("list"),
    refetchInterval: 4000,
  });
  const jobs: Job[] = [...(query.data?.jobs || [])].sort(
    (a, b) => b.created - a.created,
  );
  const completed = (a: string) =>
    jobs.filter((j) => j.action === a && j.status === "done");
  const datasets = completed("import"),
    events = datasets.filter((j) =>
      ["rbi", "news", "calendar"].includes(j.category),
    );
  const [tab, go] = useState(0),
    [error, warn] = useState(""),
    [busy, setBusy] = useState(""),
    [file, selectFile] = useState<File>(),
    [rights, confirm] = useState(false),
    [report, show] = useState<Job>();
  const [context, include] = useState<string[]>([]);
  const [quote, setQuote] = useState<string>("");
  const [frames, setFrames] = useState(
    "1,3,5,10,15,30,60,120,240,1440,10080,43200",
  );
  const [multi, enableMulti] = useState(true),
    [pipeline, auto] = useState(true),
    [archive, fetchChain] = useState(false),
    [strict, needChain] = useState(true);
  const stop = useRef(false);
  const [f, set] = useState<Record<string, string>>({
    symbol: "NSE:NIFTY 50",
    category: "candles",
    minutes: "1",
    source: "",
    provider: "CSV",
    start: date(Date.now() - 90 * 86400000),
    end: date(Date.now() + 19800000),
    cpu: "2",
    ram: "6",
    gpu: "0",
    model: "auto",
    tuning: "1",
    trials: "30",
    capital: "100000",
    tax: "2",
    brokerage: "2",
    fees: "1",
    slip: "2",
  });
  const selected = datasets.find((j) => j.id === f.dataset);
  const matches = datasets.filter(
    (j) =>
      j.category === "chain" &&
      selected &&
      underlying(j.symbol) === underlying(selected.symbol) &&
      Date.parse(j.result.start) < Date.parse(f.end) - 19800000 &&
      Date.parse(j.result.end) >= Date.parse(f.start) - 19800000,
  );
  const [chainId, chooseChain] = useState("");
  const chain = matches.find((j) => j.id === chainId)?.id || matches[0]?.id;
  const broker = brokers.data?.rows?.find(
    (b: any) => String(b.id) === f.provider,
  )?.code;
  const previous = datasets.find(
    (j) =>
      j.category === "candles" &&
      j.source === broker &&
      j.minutes === +f.minutes &&
      j.symbol === f.symbol,
  );
  const [related, requestRelated] = useState(false);
  const [extend, appendOnly] = useState(false);
  const up =
    brokers.data?.rows?.find((b: any) => String(b.id) === f.provider)?.code ===
    "UPSTOX";
  const wantsArchive = up && archive;
  const extending = !wantsArchive && extend && previous;
  const fields = query.data?.fields || {};
  const input = (
    k: string,
    title: string,
    options?: (string | string[])[],
    type = "text",
  ) => (
    <TextField
      key={k}
      size="small"
      sx={{ minWidth: 190, flex: 1 }}
      type={type}
      select={!!options}
      label={title}
      value={f[k] ?? ""}
      onChange={(e) => {
        const v = e.target.value;
        if (k === "provider") {
          requestRelated(false);
          appendOnly(false);
          fetchChain(false);
          confirm(false);
          setQuote("");
          set({ ...f, provider: v, symbol: "NSE:NIFTY 50", minutes: "1" });
          return;
        }
        if (k === "dataset") {
          chooseChain("");
          include([]);
          const d = datasets.find((j) => j.id === v);
          enableMulti(d?.minutes === 1);
          if (d) {
            const day = (stamp: string, extra = 0) =>
              date(Date.parse(stamp) + 19800000 + extra * 86400000);
            set({
              ...f,
              dataset: v,
              start: day(d.result.start),
              end: day(d.result.end, 1),
              sentiment: "",
            });
            return;
          }
        }
        set({ ...f, [k]: v });
      }}
    >
      {options?.map((o) =>
        typeof o === "string" ? (
          <MenuItem key={o} value={o}>
            {o}
          </MenuItem>
        ) : (
          <MenuItem key={o[0]} value={o[0]}>
            {o[1]}
          </MenuItem>
        ),
      )}
    </TextField>
  );
  const numeric = (k: string, title: string) =>
    input(k, title, undefined, "number");
  const pick = (k: string, title: string, items: Job[]) =>
    input(k, title, [["", "None"], ...items.map((j) => [j.id, label(j)])]);
  const resources = { cpu: +f.cpu, ram: +f.ram, gpu: +f.gpu };
  const dates = [
    input("start", "First day", undefined, "date"),
    input("end", "End (exclusive)", undefined, "date"),
  ];
  async function run(fn: () => Promise<void>) {
    setBusy("Working");
    warn("");
    stop.current = false;
    try {
      await fn();
      await query.refetch();
    } catch (e) {
      warn((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  const submit = (action: string, data: object, title: string) => (
    <Button
      disabled={!!busy}
      variant="contained"
      onClick={() =>
        run(async () => {
          await call(action, { ...data, ...resources });
          go(4);
        })
      }
    >
      {title}
    </Button>
  );
  async function upload() {
    await collect(f.symbol);
    if (related && !extending && !csv && !wantsArchive) {
      const peers = up
        ? ["NSE_INDEX|Nifty 50", "BSE_INDEX|SENSEX", "NSE_INDEX|India VIX"]
        : ["NSE:NIFTY 50", "BSE:SENSEX", "NSE:INDIA VIX"];
      const key = (x: string) =>
        x.split(/[:|]/).at(-1)?.toUpperCase().replaceAll(" ", "");
      for (const peer of peers)
        if (key(peer) !== key(f.symbol) && !stop.current) await collect(peer);
    }
  }
  async function collect(symbol: string) {
    const kite = f.provider !== "CSV";
    if (!rights || (!kite && !file))
      throw Error("Confirm rights and choose the data source.");
    const { id } = await call("upload", {
      ...resources,
      rights,
      source: kite
        ? brokers.data.rows.find((b: any) => String(b.id) === f.provider)?.code
        : f.source,
      symbol: symbol,
      extend: extending && symbol === f.symbol ? extending.id : undefined,
      category: wantsArchive ? "chain" : kite ? "candles" : f.category,
      minutes: wantsArchive ? 1 : +f.minutes,
    });
    let offset = 0;
    async function append(bytes: Uint8Array) {
      if (stop.current) throw Error("Stopped");
      let str = "";
      for (let i = 0; i < bytes.length; i += 8192)
        str += String.fromCharCode(...bytes.slice(i, i + 8192));
      offset = (await call("append", { ref: id, offset, chunk: btoa(str) }))
        .offset;
    }
    try {
      if (wantsArchive) {
        await collectOptions(
          +f.provider,
          symbol,
          f.start,
          f.end,
          append,
          setBusy,
          () => stop.current,
        );
      } else if (kite) {
        const encode = (s: string) => new TextEncoder().encode(s);
        await append(encode("timestamp,open,high,low,close,volume\n"));
        const interval: Record<string, string> = {
          "1": "minute",
          "3": "3minute",
          "30": "30minute",
          "5": "5minute",
          "15": "15minute",
          "60": "60minute",
          "1440": "day",
        };
        const first =
          extending && symbol === f.symbol
            ? date(Date.parse(extending.result.end) + 19800000 + 86400000)
            : f.start;
        const day = 86400000,
          end = Date.parse(f.end);
        if (!(Date.parse(first) < end)) throw Error("Choose a valid range");
        const began = Date.now();
        for (let t = Date.parse(first); t < end; t += 28 * day) {
          if (stop.current) throw Error("Stopped");
          const frac = (t - Date.parse(first)) / (end - Date.parse(first));
          setBusy(
            symbol +
              " · Fetching " +
              date(t) +
              " · " +
              Math.round(frac * 100) +
              "% " +
              (frac > 0
                ? " · estimated remaining " +
                  duration((((Date.now() - began) / 1000) * (1 - frac)) / frac)
                : ""),
          );
          const r = await api("broker/historical", {
            id: +f.provider,
            symbol: symbol,
            interval: interval[f.minutes],
            from: date(t),
            to: date(Math.min(end - day, t + 27 * day)),
          });
          await append(
            encode(
              r.candles.map((x: number[]) => x.join(",")).join("\n") + "\n",
            ),
          );
          await new Promise((resolve) => setTimeout(resolve, 650));
        }
      } else if (file) {
        while (offset < file.size) {
          setBusy("Uploading " + Math.floor((offset / file.size) * 100) + "%");
          await append(
            new Uint8Array(
              await file.slice(offset, offset + 524288).arrayBuffer(),
            ),
          );
        }
      }
      await call("finish", { ref: id });
      go(4);
    } catch (e) {
      await call("cancel", { ref: id }).catch(() => {});
      throw e;
    }
  }
  const inspect = (j: Job) => (
    <Button
      onClick={() =>
        run(async () => {
          show(await call("report", { ref: j.id }));
          go(10);
        })
      }
    >
      Details
    </Button>
  );
  const table = (items: Job[], keys: string[]) => (
    <DataTable
      heads={["Version", ...keys, ""]}
      rows={items.map((j) => [
        label(j),
        ...keys.map((k) => fmt(j.result[k] ?? (j as any)[k])),
        inspect(j),
      ])}
    />
  );
  const csv = f.provider === "CSV";
  return (
    <Stack spacing={2}>
      <Tabs
        variant="scrollable"
        scrollButtons="auto"
        value={tab}
        onChange={(_, t) => go(t)}
      >
        {pages.map((t) => (
          <Tab key={t} label={t} />
        ))}
      </Tabs>
      {(error || query.error) && (
        <Alert severity="error">{error || query.error?.message}</Alert>
      )}
      {busy && (
        <Alert
          severity="info"
          action={
            <Button onClick={() => (stop.current = true)}>Stop import</Button>
          }
        >
          {busy}
        </Alert>
      )}
      {[0, 3, 6, 8].includes(tab) && (
        <Panel title="Worker limits">
          <Box display="flex" gap={2} flexWrap="wrap" p={2}>
            {numeric("cpu", "CPU threads")}
            {numeric("ram", "RAM per job (GiB)")}
            {numeric("gpu", "GRU GPU % · 0 CPU")}
          </Box>
        </Panel>
      )}
      <Panel title={pages[tab]}>
        <Stack gap={2} p={2}>
          {tab === 0 && (
            <>
              <Alert severity="info">
                Collect 1-minute candles for joint learning. Larger source
                intervals cannot recreate smaller candles. Use a separate chain
                import for each underlying.
              </Alert>
              {input("provider", "Provider", [
                "CSV",
                ...(brokers.data?.rows || [])
                  .filter((b: any) => ["ZERODHA", "UPSTOX"].includes(b.code))
                  .map((b: any) => [String(b.id), b.name]),
              ])}
              {csv ? (
                input("symbol", "Instrument")
              ) : (
                <InstrumentSearch
                  key={f.provider}
                  id={+f.provider}
                  value={f.symbol}
                  select={(symbol) => {
                    set({ ...f, symbol });
                    setQuote("");
                  }}
                  disabled={!!busy}
                />
              )}
              {up && (
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={archive}
                      onChange={(e) => fetchChain(e.target.checked)}
                    />
                  }
                  label="Import expired front-month or weekly options · Upstox Plus · all available strikes, 1m"
                />
              )}
              {wantsArchive && (
                <Alert severity="info">
                  One request per contract. Start with a single expired week.
                  Keep this tab open. Rows are timed at candle close. Volume
                  does not identify the aggressive buyer.
                </Alert>
              )}
              {!csv &&
                brokers.data?.rows?.find(
                  (b: any) => String(b.id) === f.provider,
                )?.code === "ZERODHA" && (
                  <>
                    <Button
                      onClick={() =>
                        run(async () => {
                          const q = await api("research/snapshot", {
                            id: +f.provider,
                            symbol: f.symbol,
                          });
                          setQuote(
                            q.symbol +
                              " · ₹" +
                              fmt(q.price) +
                              " · Exchange time " +
                              (q.exchangeTime || "unknown") +
                              " · May be delayed or stale",
                          );
                        })
                      }
                    >
                      Fetch latest quote
                    </Button>
                    {quote}
                    <Alert severity="warning">
                      Kite restricts permanent storage. Obtain permission before
                      importing.
                    </Alert>
                  </>
                )}
              {csv ? (
                <>
                  {input("source", "Provider / licence reference")}
                  {input("category", "Category", Object.keys(fields))}CSV header
                  · timestamp,{fields[f.category]?.replaceAll(" ", ",")} ·
                  Include timezone
                  <input
                    type="file"
                    accept=".csv"
                    onChange={(e) => selectFile(e.target.files?.[0])}
                  />
                </>
              ) : (
                dates
              )}
              {csv && f.category === "chain" && (
                <Alert severity="info">
                  Use the same instrument ID as the underlying. CE and PE rows
                  need a publication timestamp. Optional columns: volume, bid,
                  ask, iv, delta, gamma, theta, vega, rho, buy_volume,
                  sell_volume.
                </Alert>
              )}
              {!wantsArchive &&
                input("minutes", "Candle minutes", [
                  "1",
                  "3",
                  "30",
                  "5",
                  "15",
                  "60",
                  "1440",
                ])}
              {!csv && !wantsArchive && !extending && (
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={related}
                      onChange={(e) => requestRelated(e.target.checked)}
                    />
                  }
                  label="Also collect NIFTY 50, SENSEX and India VIX for the same dates · skip the primary"
                />
              )}
              {!wantsArchive && previous && (
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={extend}
                      onChange={(e) => appendOnly(e.target.checked)}
                    />
                  }
                  label={
                    "Extend " +
                    previous.id.slice(0, 7) +
                    " · ignore first day, start after " +
                    previous.result.end +
                    " · only use after complete sessions"
                  }
                />
              )}
              <FormControlLabel
                control={
                  <Checkbox
                    checked={rights}
                    onChange={(e) => confirm(e.target.checked)}
                  />
                }
                label="I have permission to store and use this dataset for research."
              />
              <Button
                variant="contained"
                disabled={!!busy || !rights}
                onClick={() => run(upload)}
              >
                Collect and validate
              </Button>
              {table(datasets, ["source", "rows", "start", "end", "gaps"])}
            </>
          )}
          {tab === 1 && (
            <>
              <Alert severity="info">
                Kite and Upstox connectors · searchable broker instruments,
                candle history. All categories accept licensed CSV. Availability
                depends on provider and instrument. Long gaps include market
                closures. Upstox intraday history starts January 2022 at the
                earliest. Tick, depth, expiry, news and macro history require
                separate datasets.
              </Alert>
              <DataTable
                heads={["Category", "Required after timestamp", "Imports"]}
                rows={Object.keys(fields).map((k) => [
                  k,
                  fields[k],
                  datasets.filter((j) => j.category === k).length,
                ])}
              />
            </>
          )}
          {tab === 2 && (
            <>
              {table(events, ["source", "rows", "start", "end"])}
              {pick("event", "Event source", events)}
              {submit(
                "sentiment",
                { dataset: f.event },
                "Score local FinBERT · noncommercial only",
              )}
            </>
          )}
          {tab === 3 && (
            <>
              {pick(
                "dataset",
                "Candles",
                datasets.filter((j) => j.category === "candles"),
              )}
              {selected && (
                <Alert severity="info">
                  {selected.symbol} · {fmt(selected.result.rows)} bars ·{" "}
                  {selected.minutes} min · {selected.result.start} —{" "}
                  {selected.result.end}
                </Alert>
              )}
              {pick(
                "sentiment",
                "Optional event scores",
                completed("sentiment"),
              )}
              {selected && (
                <Button
                  onClick={() => {
                    const keys = new Set<string>();
                    const ids: string[] = [];
                    for (const j of datasets) {
                      if (
                        j.category !== "candles" ||
                        j.minutes !== selected.minutes ||
                        j.source !== selected.source ||
                        j.symbol === selected.symbol ||
                        Date.parse(j.result.start) >
                          Date.parse(selected.result.end) ||
                        Date.parse(j.result.end) <
                          Date.parse(selected.result.start)
                      )
                        continue;
                      const key =
                        j.symbol
                          .split(/[:|]/)
                          .at(-1)
                          ?.toUpperCase()
                          .replaceAll(" ", "") || "";
                      if (
                        [
                          "NIFTY50",
                          "SENSEX",
                          "INDIAVIX",
                          "BANKNIFTY",
                          "NIFTYBANK",
                        ].includes(key) &&
                        !keys.has(key)
                      ) {
                        ids.push(j.id);
                        keys.add(key);
                      }
                    }
                    include(ids);
                    if (!ids.length)
                      warn(
                        "No related candles found with the same provider and interval.",
                      );
                  }}
                >
                  Select matching index and volatility datasets
                </Button>
              )}
              <TextField
                select
                label="Context datasets · optional"
                value={context}
                slotProps={{ select: { multiple: true } }}
                onChange={(e) =>
                  include(
                    Array.isArray(e.target.value)
                      ? e.target.value
                      : e.target.value.split(","),
                  )
                }
              >
                {datasets
                  .filter(
                    (j) =>
                      j.id !== f.dataset &&
                      ![
                        "chain",
                        "news",
                        "rbi",
                        "calendar",
                        "sessions",
                        "contracts",
                      ].includes(j.category),
                  )
                  .map((j) => (
                    <MenuItem key={j.id} value={j.id}>
                      {label(j)}
                    </MenuItem>
                  ))}
              </TextField>
              {dates}
              <FormControlLabel
                control={
                  <Checkbox
                    disabled={selected?.minutes !== 1}
                    checked={multi && selected?.minutes === 1}
                    onChange={(e) => enableMulti(e.target.checked)}
                  />
                }
                label="Combine completed intervals · 1-minute source required"
              />
              {multi && selected?.minutes === 1 && (
                <TextField
                  size="small"
                  label="Minutes · 1, 3, 5, 15 always included · day 1440, week 10080, month 43200"
                  value={frames}
                  onChange={(e) => setFrames(e.target.value)}
                />
              )}
              {selected && (
                <Alert severity={chain ? "success" : "warning"}>
                  {chain
                    ? "Matching options · " +
                      chain.slice(0, 7) +
                      " · verify actual coverage in model details"
                    : "No matching option history. Import a matching chain first or clear Require matching option data for a candle-only run."}
                </Alert>
              )}
              {matches.length > 1 && (
                <TextField
                  select
                  size="small"
                  label="Option history"
                  value={chain || ""}
                  onChange={(e) => chooseChain(e.target.value)}
                >
                  {matches.map((j) => (
                    <MenuItem key={j.id} value={j.id}>
                      {label(j)} · {j.result.start} to {j.result.end}
                    </MenuItem>
                  ))}
                </TextField>
              )}
              <FormControlLabel
                control={
                  <Checkbox
                    checked={strict}
                    onChange={(e) => needChain(e.target.checked)}
                  />
                }
                label="Require matching option data before training"
              />
              {input("model", "Estimator", [
                ["auto", "Auto · Ridge, LightGBM, XGBoost"],
                "ridge",
                "lightgbm",
                "xgboost",
                "gru",
                "pysr",
                "ensemble",
              ])}
              {numeric("tuning", "Model trials (1–3)")}
              {selected && (
                <Box>
                  {(() => {
                    const last = completed("train").find(
                      (j) =>
                        j.model === f.model &&
                        j.minutes === selected.minutes &&
                        j.elapsed &&
                        j.result.sampleCount,
                    );
                    return last
                      ? "Previous " +
                          last.symbol +
                          " training · " +
                          duration(last.elapsed!) +
                          " for " +
                          fmt(last.result.sampleCount) +
                          " rows. Live estimate after first stage."
                      : "First run · estimated time will appear in Progress once training is underway.";
                  })()}
                </Box>
              )}
              <FormControlLabel
                control={
                  <Checkbox
                    checked={pipeline}
                    onChange={(e) => auto(e.target.checked)}
                  />
                }
                label="After training, search strategies and run the reserved test automatically"
              />
              {pipeline && (
                <>
                  <Alert severity="warning">
                    Use a fresh holdout for final evaluation. Costs are
                    illustrative basis points per side. Repeated tuning against
                    test results invalidates independence.
                  </Alert>
                  {numeric("capital", "Research capital ₹")}
                  {numeric("trials", "Strategy candidates")}
                  {["brokerage", "tax", "fees", "slip"].map((k) =>
                    numeric(k, k),
                  )}
                </>
              )}
              <Button
                variant="contained"
                disabled={!!busy || !selected || (strict && !chain)}
                onClick={() =>
                  run(async () => {
                    const widths =
                      multi && selected?.minutes === 1
                        ? [...new Set(frames.split(",").map(Number))]
                        : [];
                    if (
                      widths.some(
                        (v) =>
                          !Number.isInteger(v) ||
                          v < 1 ||
                          (v > 375 && ![1440, 10080, 43200].includes(v)),
                      )
                    )
                      throw Error(
                        "Choose minutes from 1 to 375, or day/week/month codes",
                      );
                    await call("train", {
                      ...resources,
                      pipeline,
                      frames: widths,
                      dataset: f.dataset,
                      context: [
                        ...new Set([...context, ...(chain ? [chain] : [])]),
                      ],
                      sentiment: f.sentiment || undefined,
                      start: f.start,
                      end: f.end,
                      model: f.model,
                      tuning: +f.tuning,
                      ...Object.fromEntries(
                        [
                          "capital",
                          "trials",
                          "brokerage",
                          "tax",
                          "fees",
                          "slip",
                        ].map((k) => [k, +f[k]]),
                      ),
                    });
                    go(4);
                  })
                }
              >
                {pipeline ? "Queue research" : "Queue training"}
              </Button>
            </>
          )}
          {tab === 4 &&
            jobs.map((j) => (
              <Box key={j.id}>
                {label(j)} · {j.status} · {j.message} · {j.progress}%
                {j.elapsed != null && (
                  <Box>
                    Elapsed {duration(j.elapsed)}{" "}
                    {j.status === "running" &&
                      (j.remaining
                        ? " · Estimated remaining " +
                          duration(j.remaining) +
                          " · Finish around " +
                          new Date(
                            Date.now() + j.remaining * 1000,
                          ).toLocaleTimeString()
                        : " · Estimating from completed stages")}
                  </Box>
                )}
                <LinearProgress variant="determinate" value={j.progress} />
                {["queued", "running", "uploading"].includes(j.status) ? (
                  <Button
                    onClick={() => run(() => call("cancel", { ref: j.id }))}
                  >
                    Cancel
                  </Button>
                ) : (
                  inspect(j)
                )}
              </Box>
            ))}
          {tab === 5 &&
            table(completed("train"), [
              "elapsed",
              "sampleCount",
              "featureCount",
              "testStart",
              "parameter",
              "onnxMaxError",
            ])}
          {tab === 6 && (
            <>
              {pick("modelId", "Model", completed("train"))}
              {numeric("capital", "Initial capital ₹")}
              {numeric("trials", "Candidates")}Estimated basis points per side ·
              verify for your instrument
              {["brokerage", "tax", "fees", "slip"].map((k) => numeric(k, k))}
              {submit(
                "build",
                {
                  modelId: f.modelId,
                  ...Object.fromEntries(
                    [
                      "capital",
                      "trials",
                      "brokerage",
                      "tax",
                      "fees",
                      "slip",
                    ].map((k) => [k, +f[k]]),
                  ),
                },
                "Search validation folds",
              )}
            </>
          )}
          {tab === 7 &&
            table(completed("build"), ["modelId", "score", "capital"])}
          {tab === 8 && (
            <>
              {pick("strategy", "Frozen strategy", completed("build"))}
              <Alert severity="warning">
                Reserve the final 20% for one evaluation. Repeated selection on
                test results invalidates independence.
              </Alert>
              {submit(
                "test",
                { strategy: f.strategy },
                "Evaluate held-out period",
              )}
            </>
          )}
          {tab === 9 &&
            table(completed("test"), [
              "strategy",
              "trades",
              "wins",
              "losses",
              "winPct",
              "lossPct",
              "net",
              "returnPct",
              "drawdownPct",
              "sharpe",
            ])}
          {tab === 10 &&
            (report ? (
              <Report job={report} />
            ) : (
              table(completed("test"), ["net", "returnPct"])
            ))}
        </Stack>
      </Panel>
    </Stack>
  );
}
