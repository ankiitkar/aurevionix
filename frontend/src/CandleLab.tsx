import { Teacher } from "./Teacher";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Stack,
  Button,
  TextField,
  MenuItem,
  Alert,
  FormControlLabel,
  Checkbox,
  Typography,
  Box,
} from "@mui/material";
import { DataTable, useApp } from "./ui";
import { api } from "./api";
type Row = Record<string, any>;
const call = (action: string, args: Row = {}) =>
  api("research", { action, ...args });
const day = (n: number) => new Date(n * 86400000).toISOString().slice(0, 10);
const sections: Row = {
  dailySignals: "Daily opportunities · qualified and watch forecasts",
  pointForecasts: "10-point forecast audit · last 500 test minutes",
  pointTrades: "10-point simulation · trade history",
  execution: "Rust · trailing stop replay",
  registry: "Strategy coverage",
  screen: "Independent strategy results",
  variants: "All parameter tests",
  contexts: "Strategy by regime",
  master: "Master decisions · final 10%",
  patterns: "Patterns, failures & timeframes",
  studies: "Discovered sequences & manual tests",
  decisions: "Prediction explanations",
  daily: "Daily backtest",
  forward: "Previous model review",
  portfolio: "Combined account · simulated entries",
  shadow: "Combined account · prior model replay",
};
function render(k: string, v: any) {
  if (v == null) return "—";
  if (Array.isArray(v)) return v.join(", ") || "—";
  if (typeof v !== "number") return String(v);
  if (["day", "start", "end"].includes(k) && v > 10000 && v < 50000)
    return day(v);
  if (k === "minute" || k === "entryMinute" || k === "exitMinute")
    return new Date((v + 330) * 60000)
      .toISOString()
      .slice(0, 16)
      .replace("T", " ");
  if (k === "frame") return v === 375 ? "Daily" : v + "m";
  const bps = ["movement", "actual", "reward", "risk"].includes(k);
  if (bps) v /= 100;
  const pct =
    bps ||
    /Pct$|accuracy|^baseline$|confidence|success|failure|^up$|^down$|^flat$/i.test(
      k,
    );
  const signed =
    /^points$|grossPoints|lowerDailyPoints|net|expectancy|movement|actual|^mean$|drawdown/i.test(
      k,
    );
  return (
    <span
      style={{
        color: signed && v ? (v > 0 ? "#20b486" : "#ed6262") : undefined,
      }}
    >
      {signed && v > 0 ? "+" : ""}
      {v.toLocaleString("en-IN", { maximumFractionDigits: k === "p" ? 7 : 4 })}
      {pct ? "%" : ""}
    </span>
  );
}
function Grid({ rows }: { rows: Row[] }) {
  const [filter, set] = useState(""),
    [page, turn] = useState(0);
  const list = filter
    ? rows.filter((r) =>
        Object.values(r).join(" ").toLowerCase().includes(filter.toLowerCase()),
      )
    : rows;
  const keys = Array.from(new Set(list.flatMap((r) => Object.keys(r))));
  return (
    <Stack gap={1}>
      <Stack direction="row" alignItems="center" gap={1}>
        <TextField
          label="Search results"
          value={filter}
          onChange={(e) => {
            set(e.target.value);
            turn(0);
          }}
        />
        <Button disabled={!page} onClick={() => turn(page - 1)}>
          Previous
        </Button>
        {list.length ? 1 + page * 25 : 0}–
        {Math.min((page + 1) * 25, list.length)} of {list.length}
        <Button
          disabled={(page + 1) * 25 >= list.length}
          onClick={() => turn(page + 1)}
        >
          Next
        </Button>
      </Stack>
      {list.length ? (
        <Box sx={{ overflowX: "auto" }}>
          <DataTable
            heads={keys.map((k) => k.replace(/([A-Z])/g, " $1"))}
            rows={list
              .slice(page * 25, page * 25 + 25)
              .map((r) => keys.map((k) => render(k, r[k])))}
          />
        </Box>
      ) : (
        <Alert severity="info">No matching observations in this version.</Alert>
      )}
    </Stack>
  );
}
export function CandleLab({
  jobs,
  brokers,
  resources,
  run,
  go,
  busy,
  initial,
}: {
  jobs: Row[];
  brokers: Row[];
  resources: Row;
  run: (fn: () => Promise<void>) => Promise<void>;
  go: (n: number) => void;
  busy: boolean;
  initial: string;
}) {
  const { me } = useApp(),
    key = [me.sessionId, me.currentRole.data.id];
  const book = useQuery({
    queryKey: ["knowledge", ...key],
    queryFn: () => call("knowledge"),
  });
  const data = book.data,
    accounts = brokers.filter((b) => b.code === "ZERODHA");
  const history = jobs.filter((j) => j.action === "learn");
  const [target, setTarget] = useState<string>(
    history.find((j) => j.id === initial)?.target || "NSE:NIFTY 50",
  );
  const versions = history.filter((j) => (j.target || "") === target);
  const [id, choose] = useState(
    String(versions.find((j) => j.id === initial)?.connectionId || ""),
  );
  const account = id || String(accounts[0]?.id || "");
  const done = versions.filter(
    (j) => String(j.connectionId) === account && j.status === "done",
  );
  const [ref, pick] = useState(initial),
    [index, select] = useState(0),
    [section, view] = useState("patterns"),
    [frame, change] = useState("5");
  const job = done.find((j) => j.id === ref) || done[0],
    result = job?.result.indices[index];
  const [start, from] = useState(""),
    [end, to] = useState(""),
    [rights, confirm] = useState(false),
    [daily, schedule] = useState<boolean | null>(null);
  const [settings, update] = useState<Row>({
    pointStop: 10,
    calls: 3,
    lossPct: 1,
    brokerage: 2,
    tax: 2,
    fees: 1,
    slip: 2,
  });
  const [name, label] = useState(""),
    [side, aim] = useState(1),
    [conditions, edit] = useState<[string, number][]>([["HammerSupport", 1]]);
  const [code, show] = useState("CDLHAMMER");
  const proof = useQuery({
    queryKey: ["evidence", ...key, job?.id, index, section],
    enabled: !!job,
    queryFn: () => call("evidence", { ref: job.id, trade: index, section }),
  });
  if (!data)
    return (
      <Alert severity={book.error ? "error" : "info"}>
        {book.error?.message || "Loading candle library…"}
      </Alert>
    );
  const lib = data.library,
    d = lib[code],
    scope = account + (target ? "|" + target : ""),
    scheduled = !!data.schedules[scope],
    active = data.active[scope];
  const send = (action: string, args: Row) =>
    run(async () => {
      await call(action, args);
      await book.refetch();
      if (action === "learn") go(4);
      if (action === "watchDesk") go(13);
    });
  const input = (
    title: string,
    value: string,
    items: string[][],
    fn: (s: string) => void,
  ) => (
    <TextField
      fullWidth
      select
      label={title}
      value={value}
      onChange={(e) => fn(e.target.value)}
    >
      {items.map(([k, n]) => (
        <MenuItem key={k} value={k}>
          {n}
        </MenuItem>
      ))}
    </TextField>
  );
  const evidence = proof.data?.rows;
  const rows = !evidence
    ? []
    : section === "studies"
      ? Object.entries(evidence).flatMap(([event, v]: [string, any]) =>
          ["development", "test"].map((split) => ({
            event,
            split,
            status: v.status,
            side: v.side > 0 ? "Long" : "Short",
            ...v[split],
          })),
        )
      : section === "patterns"
        ? evidence.filter((r: Row) => String(r.frame) === frame)
        : evidence;
  return (
    <Stack gap={2} sx={{ minWidth: 0 }}>
      <Typography variant="h6">
        {target || "NIFTY 50 + SENSEX"} · Adaptive learning
      </Typography>
      <Alert severity="info">
        Use at least 100 complete shared sessions. Both indices supply
        comparison data. Only the selected model is trained. This tab shows
        historical results. Use Trading to manage paper entries.
      </Alert>
      {input(
        "Training instrument",
        target,
        [
          ["NSE:NIFTY 50", "NIFTY 50"],
          ["BSE:SENSEX", "SENSEX"],
          ...(history.some((j) => !j.target)
            ? [["", "Both indices (legacy)"]]
            : []),
        ],
        (v) => {
          setTarget(v);
          pick("");
          select(0);
          schedule(null);
          view("patterns");
        },
      )}
      {accounts.length ? (
        input(
          "Zerodha connection",
          account,
          accounts.map((b) => [String(b.id), b.name]),
          (v) => {
            choose(v);
            schedule(null);
            pick("");
          },
        )
      ) : (
        <Alert severity="warning">Connect Zerodha in Brokers first.</Alert>
      )}
      <Stack direction={{ xs: "column", sm: "row" }} gap={2}>
        {[
          ["From", start, from],
          ["Through", end, to],
        ].map(([title, value, fn]: any) => (
          <TextField
            key={title}
            type="date"
            fullWidth
            label={title}
            value={value}
            onChange={(e) => fn(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
        ))}
      </Stack>
      <Alert severity="info">
        Point forecasts · 10, 15 and 20 index points within 1, 3, 5 and 10
        minutes. Initial stop {settings.pointStop} points. Trail by 5 points
        after +10. Change the initial stop below before training.
      </Alert>
      <details>
        <summary>
          Simulation limits for combined and separate tests and costs in basis
          points per side
        </summary>
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit,minmax(140px,1fr))",
            gap: 2,
            mt: 2,
          }}
        >
          {Object.keys(settings).map((k) => (
            <TextField
              key={k}
              type="number"
              label={
                k === "pointStop"
                  ? "Initial stop (index points)"
                  : k === "calls"
                    ? "Daily entry limit"
                    : k === "lossPct"
                      ? "Loss cutoff %"
                      : k
              }
              value={settings[k]}
              onChange={(e) => update({ ...settings, [k]: +e.target.value })}
            />
          ))}
        </Box>
      </details>
      <FormControlLabel
        control={
          <Checkbox
            checked={rights}
            onChange={(e) => confirm(e.target.checked)}
          />
        }
        label="I have permission to process these data for research and retain derived results."
      />
      <FormControlLabel
        control={
          <Checkbox
            checked={daily ?? scheduled}
            onChange={(e) => schedule(e.target.checked)}
          />
        }
        label="Schedule daily retraining after close when I submit this run"
      />
      {scheduled && (
        <Button
          onClick={() =>
            send("scheduleOff", {
              connectionId: +account,
              ...(target ? { symbol: target } : {}),
            }).then(() => schedule(null))
          }
        >
          Disable current schedule
        </Button>
      )}
      <Button
        variant="contained"
        disabled={busy || !rights || !account || !start || !end || start >= end}
        onClick={() =>
          send("learn", {
            ...settings,
            ...(target ? { symbol: target } : {}),
            cpu: resources.cpu,
            ram: resources.ram,
            connectionId: +account,
            start,
            end,
            rights,
            saved: daily ?? scheduled,
          })
        }
      >
        Train AI
      </Button>
      {data.catalog && <Teacher data={data} send={send} busy={busy} />}
      <Typography variant="h6">
        Candlestick library · {Object.keys(lib).length} definitions
      </Typography>
      {input(
        "Formation",
        code,
        Object.keys(lib).map((k) => [k, lib[k].name]),
        show,
      )}
      <Box>
        {d.rule} · {d.bars} candle(s) · {d.lookback} warm-up bars
        <br />
        {d.kind} · Prior trend {d.trend} · Traditional direction {d.direction}
        <br />
        Signed patterns follow the detector sign. For directional events, a next
        close beyond the corresponding high or low confirms. A break of the
        opposite extreme invalidates.
        <br />
        Related by classification — {d.related.join(", ") || "None"}
        <Button href={d.formula} target="_blank" rel="noopener noreferrer">
          OHLC formula
        </Button>
      </Box>
      <Typography variant="h6">
        Manual knowledge · 5-minute conditions
      </Typography>
      <TextField
        label="Rule name"
        value={name}
        onChange={(e) => label(e.target.value)}
      />
      {conditions.map(([k, v], i) => (
        <Stack key={i} direction={{ xs: "column", sm: "row" }} gap={1}>
          {input(
            i ? "And" : "When",
            k,
            [...data.actions, ...Object.keys(lib)].map((x) => [
              x,
              lib[x]?.name || x,
            ]),
            (s) => edit(conditions.map((a, j) => (i === j ? [s, 1] : a))),
          )}
          {lib[k] &&
            input(
              "Detector sign",
              String(v),
              [
                ["1", "Positive"],
                ["-1", "Negative"],
              ],
              (s) => edit(conditions.map((a, j) => (i === j ? [k, +s] : a))),
            )}
          <Button
            disabled={conditions.length === 1}
            onClick={() => edit(conditions.filter((_, j) => i !== j))}
          >
            Remove
          </Button>
        </Stack>
      ))}
      {input(
        "Hypothesis",
        String(side),
        [
          ["1", "Long"],
          ["-1", "Short"],
        ],
        (v) => aim(+v),
      )}
      <Stack direction="row">
        <Button
          disabled={conditions.length >= 6}
          onClick={() => edit([...conditions, ["Support", 1]])}
        >
          Add condition
        </Button>
        <Button
          disabled={busy || !name.trim()}
          onClick={() =>
            send("manual", { saved: true, rule: { name, conditions, side } })
          }
        >
          Save for next training
        </Button>
      </Stack>
      {Object.values(data.rules).map((r: any) => (
        <Stack key={r.name} direction="row" alignItems="center">
          {r.name} · {r.side > 0 ? "Long" : "Short"} ·{" "}
          {r.conditions
            .map(([k, v]: any) => k + (v < 0 ? " −" : " +"))
            .join(" AND ")}
          <Button onClick={() => send("manual", { saved: false, rule: r })}>
            Delete
          </Button>
        </Stack>
      ))}
      <Typography variant="h6">Learning history & versions</Typography>
      <DataTable
        heads={["Version", "Through", "Trigger", "Status", "Review"]}
        rows={versions
          .filter((j) => String(j.connectionId) === account)
          .map((j) => [
            j.id.slice(0, 8),
            j.end,
            j.verifyOnly ? "Verification" : j.scheduled ? "Daily" : "Manual",
            j.message,
            j.status === "done" ? (
              <Button onClick={() => pick(j.id)}>
                {j.id === active ? "Active" : "Inspect"}
              </Button>
            ) : (
              <Button onClick={() => go(4)}>Progress</Button>
            ),
          ])}
      />
      {job && result && (
        <>
          {input(
            "Version",
            job.id,
            done.map((j) => [
              j.id,
              j.id.slice(0, 8) + " · " + j.start + " – " + j.end,
            ]),
            pick,
          )}
          {!target &&
            input(
              "Index",
              String(index),
              [
                ["0", "NIFTY 50"],
                ["1", "SENSEX"],
              ],
              (v) => select(+v),
            )}
          {result.execution && (
            <>
              <Typography variant="subtitle1">
                Rust replay · index points, simulated costs and trailing stops
              </Typography>
              <Grid key={job.id + "risk"} rows={[result.execution]} />
            </>
          )}
          {result.research && (
            <>
              <Typography variant="h6">
                Master library · historical research only
              </Typography>
              <Alert severity="info">
                {result.research.tested} rules tested including detectors and
                lessons · {result.research.variants} variants ·{" "}
                {result.research.verified} distinct verified signals. Candle AI
                activation is separate. Master decisions never route orders.
              </Alert>
              <Grid
                key={"master" + job.id + index}
                rows={[
                  Object.fromEntries(
                    Object.entries(result.research).filter(
                      ([k]) => !["digest", "split"].includes(k),
                    ),
                  ),
                ]}
              />
            </>
          )}
          <Alert severity={job.result.eligible ? "success" : "info"}>
            {job.verifyOnly
              ? "Verification only · source " + job.verifyOnly.slice(0, 8)
              : job.id === active
                ? "Active research version"
                : job.result.eligible
                  ? "Eligible for research activation"
                  : "Research only · validation gate failed"}{" "}
            · {result.sessions} sessions · Held out {day(result.firstTest)} –{" "}
            {day(result.last)} · {result.excluded.length} excluded ·{" "}
            {result.missing.length} missing · {result.dropped} unmatched ·
            Legacy 15-minute overfit flag {String(result.overfit)}
            {result.forwardAccuracy != null &&
              " · Prior model accuracy " +
                result.forwardAccuracy.toFixed(2) +
                "% · Deterioration " +
                String(result.deterioration)}
          </Alert>
          {result.points ? (
            <>
              {result.points.dailyTests ? (
                <>
                  <Button onClick={() => go(13)}>
                    Open Trading for recording or paper mode
                  </Button>
                  <Typography variant="h6">
                    Daily opportunities · walk-forward test
                  </Typography>
                  <Alert severity={job.result.eligible ? "success" : "info"}>
                    {job.result.eligible
                      ? "Eligible for paper simulation"
                      : "Research only"}{" "}
                    ·{" "}
                    {result.points.dailyPassed
                      ? "Daily model passed. Check session coverage and run type."
                      : "Daily target unverified."}{" "}
                    Qualified requires a 70% forecast, 20 percentage points of
                    lead and 80 matching historical minutes. Up to three signals
                    per day. Each window selects its target and duration before
                    testing.
                  </Alert>
                  <Typography>
                    Hit % measures whether the index reached the target before
                    the {result.points.stop}-point stop. Same-minute ties count
                    as misses. Lower 95 % estimates a one-sided lower bound by
                    resampling five-session blocks.
                  </Typography>
                  <Grid
                    key={job.id + "daily"}
                    rows={result.points.dailyTests.filter(
                      (r: Row) => r.policy === "Qualified",
                    )}
                  />
                  <Typography>
                    Paper approval requires at least one qualified signal every
                    evaluated day, 300 total signals, and a lower accuracy bound
                    of 70% in each test. Development screening, coverage and
                    gross trailing-stop replay must also pass. These are index
                    results. Option profit remains unverified.
                  </Typography>
                  {result.points.dailyComparison && (
                    <>
                      <Typography variant="h6">
                        Daily model comparison
                      </Typography>
                      <Typography>
                        Coverage is the percentage of test days with a qualified
                        signal. Lower Brier scores mean smaller probability
                        errors. Compare each row with its own historical
                        baseline because targets can differ. The previous model
                        is retrained for comparison only.
                      </Typography>
                      <Typography>
                        Available context ·{" "}
                        {result.points.contextSource?.fields?.join(", ") ||
                          "Index candles only"}
                        . The external column lists inputs used by each model.
                      </Typography>
                      <Grid
                        key={job.id + "comparison"}
                        rows={result.points.dailyComparison}
                      />
                      <details>
                        <summary>Where did forecasts succeed or fail?</summary>
                        <Typography>
                          Filter by Qualified, Watch, CALL, PUT, volatility,
                          momentum, trend or confidence. Each signal appears
                          once per factor. Small groups are exploratory. Watch
                          outcomes include a one-minute entry delay. Forecasts
                          estimate immediate entry.
                        </Typography>
                        {result.points.diagnostics?.length ? (
                          <Grid
                            key={job.id + "diagnostics"}
                            rows={result.points.diagnostics}
                          />
                        ) : (
                          <Typography>No evaluated signals.</Typography>
                        )}
                      </details>
                    </>
                  )}
                  <details open>
                    <summary>
                      What happens with one, two or three daily forecasts?
                    </summary>
                    <Typography>
                      Watch rows are historical diagnostics only. Each time slot
                      takes the first strong candidate or falls back to a
                      scheduled minute. This measures the cost of insisting on
                      daily forecasts. Watch rows never open positions.
                    </Typography>
                    <Grid
                      key={job.id + "watch"}
                      rows={result.points.dailyTests.filter(
                        (r: Row) => r.policy !== "Qualified",
                      )}
                    />
                  </details>
                  <Typography>
                    For timestamps and outcomes open Analysis → Daily
                    opportunities below.
                  </Typography>
                  <Typography variant="h6">
                    Original 10-point, 5-minute benchmark
                  </Typography>
                </>
              ) : (
                <Typography variant="h6">
                  Point forecasts · original version
                </Typography>
              )}
              {result.points.opportunities && (
                <>
                  <Typography variant="h6">
                    Master AI · {result.points.folds.at(-1)?.model}
                  </Typography>
                  <Typography>
                    Final window winner for the 10-point, 5-minute forecast. The
                    specialist stack competes against the existing models. Each
                    window selects the lowest development Brier error before
                    testing.
                  </Typography>
                  <Alert severity="info">
                    Signal screen · at least 65% forecast, 20 percentage points
                    of directional lead and {result.points.minimumMatches}{" "}
                    historical matches. Each signal reserves five minutes. Daily
                    limits apply. Counts include sessions with no signals and
                    exclude option execution checks.
                  </Alert>
                  <Grid
                    key={job.id + "frequency"}
                    rows={result.points.opportunities}
                  />
                  <details open>
                    <summary>Specialist models · final window</summary>
                    <Typography>
                      Used in stack means the specialist beat its event
                      frequency on the screening dates. The specialist stack
                      competes for the benchmark. Daily opportunity results are
                      evaluated separately. Test error is shown separately.
                      Lower Brier is better.
                    </Typography>
                    <Typography>
                      Sweep rejection uses index price action. Historical order
                      flow and order-book depth are unavailable.
                    </Typography>
                    <Grid
                      key={job.id + "specialists"}
                      rows={result.points.expertReports.filter(
                        (r: Row) => r.fold === 3,
                      )}
                    />
                  </details>
                  <details>
                    <summary>Earlier specialist windows</summary>
                    <Grid
                      key={job.id + "past-experts"}
                      rows={result.points.expertReports.filter(
                        (r: Row) => r.fold !== 3,
                      )}
                    />
                  </details>
                </>
              )}
              {result.points.previousReview?.length > 0 && (
                <>
                  <Typography>
                    Previous active point model · replay on newly completed
                    dates
                  </Typography>
                  <Grid rows={result.points.previousReview} />
                </>
              )}
              {result.points.verification ? (
                <Verification
                  key={job.id + index}
                  job={job}
                  index={index}
                  scope={key}
                />
              ) : result.points.comparisons ? (
                <Stack gap={1}>
                  <Alert severity="info">
                    This version retained 500 rows. Confirm research rights
                    above to download the original dates and replay the saved
                    model. The original run stays unchanged.
                  </Alert>
                  <Button
                    variant="outlined"
                    disabled={busy || !rights}
                    onClick={() =>
                      send("learn", {
                        ref: job.id,
                        connectionId: +account,
                        rights,
                        cpu: resources.cpu,
                        ram: resources.ram,
                      })
                    }
                  >
                    Verify saved predictions
                  </Button>
                </Stack>
              ) : (
                <Alert severity="info">
                  Train a new context model to enable full verification.
                </Alert>
              )}
              <Grid rows={[result.points.counts]} />
              <Grid rows={result.points.folds} />
              {result.points.comparisons && (
                <details open>
                  <summary>Historical matches and model selection</summary>
                  <Typography>
                    Each minute is grouped by 5m and 15m trend, 1m volatility
                    level and change, momentum change and candle balance. Fewer
                    than {result.points.minimumMatches} matching training
                    minutes means WAIT. Overlapping minutes are correlated. See
                    the forecast audit for actual outcomes.
                  </Typography>
                  <Typography>
                    Lowest development Brier error wins each window. Threshold
                    and lead apply to the 10-point, 5-minute decision only.
                  </Typography>
                  <Grid rows={result.points.comparisons} />
                </details>
              )}
              <details>
                <summary>All 24 forecasts · final holdout</summary>
                <Grid rows={result.points.report} />
              </details>
            </>
          ) : (
            <Alert severity="warning">
              Earlier model. Train a single index for point forecasts.
            </Alert>
          )}
          <details>
            <summary>Session coverage</summary>Missing —{" "}
            {result.missing.join(", ") || "None"}
            <br />
            Excluded — {result.excluded.join(", ") || "None"}
            {result.unmatchedSessions?.length > 0 && (
              <Typography>
                Unmatched sessions · {result.unmatchedSessions.join(", ")}
              </Typography>
            )}
          </details>
          <Typography variant="subtitle1">
            Reference simulation · legacy 15-minute model
          </Typography>
          <Grid
            key={"combined" + job.id}
            rows={[
              { period: "Held out", ...job.result.portfolio },
              { period: "Prior model on later dates", ...job.result.shadow },
            ]}
          />
          <Button
            disabled={
              busy ||
              !result.points ||
              !job.result.eligible ||
              job.id === active
            }
            onClick={() =>
              send("activate", { connectionId: +account, ref: job.id })
            }
          >
            Activate this research version / roll back
          </Button>
          <Typography variant="subtitle1">
            Held-out results · 15-minute forecast
          </Typography>
          <Grid key={job.id + index} rows={[result.score]} />
          <details>
            <summary>Walk-forward folds and market regimes</summary>
            <Grid rows={result.folds} />
            <Grid
              rows={Object.entries(result.regimes).map(
                ([regime, val]: any) => ({ regime, ...val }),
              )}
            />
          </details>
          {input("Analysis", section, Object.entries(sections), view)}
          {section === "patterns" &&
            input(
              "Timeframe",
              frame,
              ["1", "3", "5", "10", "15", "30", "60", "375"].map((k) => [
                k,
                k === "375" ? "Daily" : k + " min",
              ]),
              change,
            )}
          <Typography variant="body2">
            Times in IST. Point forecast audit shows the 10-point, five-minute
            test before entry limits. Reached columns show later outcomes only.
            Forecast movement and risk are shown in percent. Body and wicks are
            fractions of range. Risk and reward are historical class averages.
            Pattern rows can overlap. Forward review uses the prior active
            version on later sessions.
          </Typography>
          {proof.error ? (
            <Alert severity="error">{proof.error.message}</Alert>
          ) : proof.isLoading ? (
            "Loading evidence…"
          ) : (
            <Grid key={[section, frame, index, job.id].join()} rows={rows} />
          )}
        </>
      )}
    </Stack>
  );
}
function Verification({
  job,
  index,
  scope,
}: {
  job: Row;
  index: number;
  scope: unknown[];
}) {
  const [side, setSide] = useState(0),
    [target, setTarget] = useState(10),
    [minutes, setMinutes] = useState(5),
    [band, setBand] = useState(-1),
    [trend, setTrend] = useState(-1),
    [sort, setSort] = useState("highest"),
    [offset, move] = useState(0),
    [exported, status] = useState(""),
    [running, working] = useState(false);
  const args = {
    section: "verification",
    ref: job.id,
    trade: index,
    auditTask:
      side * 12 +
      [10, 15, 20].indexOf(target) * 4 +
      [1, 3, 5, 10].indexOf(minutes),
    auditBand: band,
    auditRegime: trend,
    auditSort: sort,
  };
  const pageSize = 20;
  const query = useQuery({
    queryKey: ["verification", ...scope, args, offset],
    queryFn: () => call("evidence", { ...args, offset, auditLimit: pageSize }),
  });
  const data = query.data;
  const field = (
    label: string,
    value: number,
    options: number[],
    setter: (v: number) => void,
    names?: string[],
  ) => (
    <TextField
      select
      size="small"
      label={label}
      key={label}
      sx={{ minWidth: 135 }}
      disabled={running}
      value={value}
      onChange={(e) => {
        setter(+e.target.value);
        move(0);
        status("");
      }}
    >
      {options.map((v, i) => (
        <MenuItem key={v} value={v}>
          {names?.[i] ?? v}
        </MenuItem>
      ))}
    </TextField>
  );
  async function download() {
    working(true);
    try {
      const chunks: string[] = [];
      for (let i = 0; i < data.total; i += 2000) {
        status("Exporting " + i + " / " + data.total);
        const batch = await call("evidence", {
          ...args,
          offset: i,
          auditLimit: 2000,
        });
        if (!batch.rows.length) throw Error("Incomplete response");
        if (!i)
          chunks.push(
            "direction,targetPoints,horizonMinutes,timeIST," +
              Object.keys(batch.rows[0]).join(",") +
              "\r\n",
          );
        chunks.push(
          batch.rows
            .map((r: Row) =>
              [
                side ? "PUT" : "CALL",
                target,
                minutes,
                render("minute", r.minute),
                ...Object.values(r),
              ]
                .map((v) => '"' + String(v).replaceAll('"', '""') + '"')
                .join(","),
            )
            .join("\r\n") + "\r\n",
        );
      }
      const url = URL.createObjectURL(
        new Blob(chunks, { type: "text/csv;charset=utf-8" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download =
        job.id.slice(0, 8) +
        "-" +
        (side ? "PUT" : "CALL") +
        "-" +
        target +
        "pt-" +
        minutes +
        "m.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      status("Exported " + data.total + " rows");
    } catch (e) {
      status(String(e));
    } finally {
      working(false);
    }
  }
  return (
    <Stack gap={2}>
      <Typography variant="h6">Historical prediction verification</Typography>
      <Typography>
        Final test period · all eligible minutes including WAIT. CALL measures
        an upward index move and PUT a downward move from the next open. Stop
        distance {job.result.indices[index].points.stop} points. Index outcomes
        do not measure option profits.
      </Typography>
      <Stack direction="row" gap={1} flexWrap="wrap">
        {field("Direction", side, [0, 1], setSide, ["CALL", "PUT"])}
        {field("Target points", target, [10, 15, 20], setTarget)}
        {field("Minutes", minutes, [1, 3, 5, 10], setMinutes)}
        {field("15m trend", trend, [-1, 0, 1, 2], setTrend, [
          "All",
          "Downtrend",
          "Sideways",
          "Uptrend",
        ])}
        {field(
          "Probability",
          band,
          Array.from({ length: 21 }, (_, i) => i - 1),
          setBand,
          [
            "All",
            ...Array.from(
              { length: 20 },
              (_, i) => i * 5 + "–" + (i + 1) * 5 + "%",
            ),
          ],
        )}
        <TextField
          label="Sort"
          select
          size="small"
          disabled={running}
          value={sort}
          onChange={(e) => {
            setSort(e.target.value);
            move(0);
          }}
        >
          <MenuItem value="highest">Highest probability</MenuItem>
          <MenuItem value="latest">Latest first</MenuItem>
          <MenuItem value="earliest">Earliest first</MenuItem>
        </TextField>
      </Stack>
      {query.error ? (
        <Alert severity="error">{query.error.message}</Alert>
      ) : !data ? (
        "Loading verification…"
      ) : !data.total ? (
        "No matching forecasts."
      ) : (
        <>
          <Alert severity="info">
            Mean forecast {data.overview.meanPct.toFixed(2)}% · Actual target
            first {data.overview.hitPct.toFixed(2)}% ·{" "}
            {data.overview.target.toLocaleString()} of{" "}
            {data.total.toLocaleString()} minutes. Overlapping forecasts are
            correlated. Same-minute ties count as unsuccessful.
          </Alert>
          <Typography>
            Probability bands · upper bound excluded except 100%
          </Typography>
          <Grid key={JSON.stringify(args)} rows={data.bands} />
          <Typography>Market regime · completed 15-minute trend</Typography>
          <Grid key={"trend" + JSON.stringify(args)} rows={data.regimes} />
          <Typography>
            Forecasts in IST · Minutes to first event or timeout. Favorable and
            adverse points cover the full window. Primary decision refers to the
            10-point, 5-minute policy.
          </Typography>
          <Stack direction="row" flexWrap="wrap" alignItems="center" gap={1}>
            <Button
              disabled={offset === 0 || running}
              onClick={() => move(offset - pageSize)}
            >
              Previous
            </Button>
            {offset + 1}–{offset + data.rows.length} of {data.total}
            <Button
              disabled={offset + pageSize >= data.total || running}
              onClick={() => move(offset + pageSize)}
            >
              Next
            </Button>
            <Button disabled={running} onClick={download}>
              Export all filtered rows to CSV
            </Button>
            {exported}
          </Stack>
          <DataTable
            heads={Object.keys(data.rows[0])}
            rows={data.rows.map((r: Row) =>
              Object.entries(r).map(([k, v]) => render(k, v)),
            )}
          />
        </>
      )}
    </Stack>
  );
}
