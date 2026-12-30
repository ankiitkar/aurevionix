import { useState } from "react";
import { Button, TextField, Stack, Alert, Typography } from "@mui/material";
type Row = Record<string, any>;
export function Teacher({
  data,
  send,
  busy,
}: {
  data: Row;
  send: (action: string, args: Row) => Promise<void>;
  busy: boolean;
}) {
  const [draft, set] = useState("Reversal: LONG IF +1.2 AND +3.1");
  const [find, search] = useState("");
  const defs: Row = { ...data.catalog, ...data.library };
  function parse(line: string) {
    const m = line.match(
      /^([a-z0-9][a-z0-9 _-]{0,59}):\s*(long|short)\s+if\s+(.+)$/i,
    );
    if (!m) return null;
    const conditions = m[3]
      .split(/\s+AND\s+/i)
      .map(
        (x) =>
          [
            x.slice(1).trim().toUpperCase(),
            x[0] === "+" ? 1 : x[0] === "-" ? -1 : 0,
          ] as const,
      );
    if (
      conditions.length > 6 ||
      conditions.some(([k, v]) => !v || !Object.hasOwn(defs, k)) ||
      new Set(conditions.map((x) => x[0])).size !== conditions.length
    )
      return null;
    return {
      name: m[1].trim(),
      side: m[2].toUpperCase() === "LONG" ? 1 : -1,
      conditions,
    };
  }
  const rules = draft.trim().split(/\r?\n/).map(parse);
  const hits = Object.keys(defs).filter((k) =>
    (k + " " + defs[k].name + " " + (defs[k].category || ""))
      .toLowerCase()
      .includes(find.toLowerCase()),
  );
  return (
    <details>
      <summary>
        AI Teacher · {Object.keys(data.catalog).length} library entries +{" "}
        {Object.keys(data.library).length} detectors
      </summary>
      <Stack gap={2} mt={2}>
        <Alert severity="info">
          Search the full inventory here. Check Strategy coverage after training
          for executable rules. Use + for an upward signal and − for a downward
          signal. Unsupported combinations stay inactive.
        </Alert>
        <TextField
          label="Search names and IDs"
          value={find}
          onChange={(e) => search(e.target.value)}
        />
        <div style={{ maxHeight: 180, overflow: "auto" }}>
          {hits.map((k) => (
            <div key={k}>
              {k} · {defs[k].name} · {defs[k].category || "TA-Lib"}
            </div>
          ))}
        </div>
        <Typography>
          Enter one lesson per line, for example Trend: LONG IF +2.2 AND +4.3
        </Typography>
        <TextField
          multiline
          minRows={3}
          value={draft}
          label="Teach a rule"
          onChange={(e) => set(e.target.value)}
        />
        <input
          type="file"
          accept=".txt,.json"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try {
              if (f.size > 50000) throw Error();
              const content = await f.text();
              if (f.name.endsWith(".json")) {
                const a = JSON.parse(content);
                if (!Array.isArray(a) || a.some((x) => typeof x !== "string"))
                  throw Error();
                set(a.join("\n"));
              } else set(content);
            } catch {
              set(
                "Invalid import. Use plain text or a JSON array of rule strings up to 50 KB.",
              );
            }
          }}
        />
        {rules.map((r, i) =>
          r ? (
            <div key={i}>
              {r.name} · {r.side === 1 ? "LONG" : "SHORT"} when{" "}
              {r.conditions
                .map(([k, v]) => defs[k].name + (v === 1 ? " ↑" : " ↓"))
                .join(" and ")}
            </div>
          ) : (
            <Alert key={i} severity="warning">
              Check line {i + 1}. Use a name, direction and 1–6 signed IDs.
            </Alert>
          ),
        )}
        <Button
          disabled={
            busy ||
            rules.some((r) => !r) ||
            rules.length > 50 ||
            new Set(rules.map((r) => r?.name)).size !== rules.length
          }
          onClick={async () => {
            for (const rule of rules)
              await send("teach", { rule, saved: true });
          }}
        >
          Save lessons for next run
        </Button>
        {Object.entries(data.lessons || {}).map(([name, v]: [string, any]) => (
          <div key={name}>
            {name} · {v.side === 1 ? "LONG" : "SHORT"} ·{" "}
            {v.when.map(([k, s]: any) => (s > 0 ? "+" : "-") + k).join(" AND ")}
            <Button
              disabled={busy}
              onClick={() =>
                send("teach", {
                  rule: { name, conditions: v.when, side: v.side },
                  saved: false,
                })
              }
            >
              Remove
            </Button>
          </div>
        ))}
      </Stack>
    </details>
  );
}
