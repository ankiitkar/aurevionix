import { HistoricalData } from "./HistoricalData";
import { useState } from "react";
import { Button, TextField, MenuItem } from "@mui/material";
import { Plus, PlugZap, RefreshCw } from "lucide-react";
import {
  useApp,
  useData,
  Field,
  Form,
  DataTable,
  date,
  Panel,
  Wait,
  Status,
  type Row,
} from "./ui";
export function Brokers({ overview = false }) {
  const { can, perform } = useApp();
  const q = useData(overview ? "broker/overview" : "broker/list");
  const [editing, edit] = useState<Row | null>(null),
    [code, select] = useState("ZERODHA"),
    [busy, set] = useState(0),
    [search, filter] = useState("");
  if (!q.data) return <Wait q={q} />;
  const adapters: Row[] = q.data.adapters || [];
  const provider = adapters.find((a) => a.code === code);
  const rows: Row[] = (overview ? q.data : q.data.rows).filter((x: Row) =>
    (x.code + x.name + x.user.username)
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  function start(c: Row) {
    edit(c);
    select(c.code || "ZERODHA");
  }
  async function run(c: Row, action: string) {
    if (
      ["disconnect", "delete"].includes(action) &&
      !confirm(
        action === "delete"
          ? "Remove local credentials and history? Revoke access at the broker separately."
          : "Disconnect locally? For token providers this removes the saved token. Revoke broker access separately.",
      )
    )
      return;
    set(c.id);
    try {
      await perform("broker/" + action, { id: c.id }, "Connection updated");
    } finally {
      set(0);
    }
  }
  return (
    <>
      <Panel
        title={overview ? "All users · read only" : "My connections"}
        action={
          !overview &&
          can("BROKER_CREATE") && (
            <Button
              variant="contained"
              startIcon={<Plus size={16} />}
              onClick={() => start({})}
            >
              Add broker
            </Button>
          )
        }
      >
        <div className="tools">
          <TextField
            placeholder="Search connections"
            value={search}
            onChange={(e) => filter(e.target.value)}
          />
          <Button
            startIcon={<RefreshCw size={15} />}
            onClick={() => q.refetch()}
          >
            Refresh list
          </Button>
        </div>
        {!rows.length ? (
          <div className="empty">
            <PlugZap size={36} />
            <h3>No matching connections</h3>Save your broker details, then
            select Connect to verify access.
          </div>
        ) : (
          <DataTable
            heads={[
              "Broker",
              overview ? "Owner" : "Client ID",
              "Last result",
              "Last check · IST",
              "Latency",
              overview ? "Account" : "Actions",
            ]}
            rows={rows.map((c) => [
              <>
                <strong>{c.name}</strong>
                <small>{c.code}</small>
              </>,
              overview ? c.user.username : c.clientId,
              <Status text={c.status} />,
              date(c.checkedAt),
              c.latency == null ? "—" : c.latency + " ms",
              overview ? (
                c.clientId
              ) : (
                <div className="actions">
                  {can("BROKER_CONNECT") && (
                    <Button disabled={!!busy} onClick={() => run(c, "connect")}>
                      {busy === c.id ? "Working…" : "Connect"}
                    </Button>
                  )}
                  {["ZERODHA", "UPSTOX"].includes(c.code) &&
                    can("BROKER_CHECK") && (
                      <HistoricalData id={c.id} name={c.name} />
                    )}
                  {can("BROKER_CHECK") && (
                    <Button disabled={!!busy} onClick={() => run(c, "check")}>
                      Check connection
                    </Button>
                  )}
                  {can("BROKER_UPDATE") && (
                    <Button onClick={() => start(c)}>Edit</Button>
                  )}
                  {can("BROKER_CONNECT") && (
                    <Button onClick={() => run(c, "disconnect")}>
                      Disconnect
                    </Button>
                  )}
                  {can("BROKER_DELETE") && (
                    <Button color="error" onClick={() => run(c, "delete")}>
                      Delete
                    </Button>
                  )}
                </div>
              ),
            ])}
          />
        )}
      </Panel>
      {!overview && (
        <Panel title="Connection history">
          <DataTable
            heads={["Time · IST", "Connection", "Event"]}
            rows={rows
              .flatMap((c) => c.logs.map((l: Row) => ({ ...l, name: c.name })))
              .sort((a, b) => b.id - a.id)
              .slice(0, 25)
              .map((l) => [date(l.createdAt), l.name, l.message])}
          />
        </Panel>
      )}
      {editing && (
        <Form
          title={editing.id ? "Replace connection details" : "Add broker"}
          close={() => edit(null)}
          submit={async (d) => {
            const credentials = Object.fromEntries(
              provider!.fields.map((f: string) => [f, d[f]]),
            );
            await perform(
              "broker/" + (editing.id ? "update" : "create"),
              {
                id: editing.id,
                name: d.name,
                code,
                clientId: d.clientId || null,
                credentials,
              },
              "Saved. Select Connect to verify.",
              () => edit(null),
            );
          }}
        >
          <TextField
            select
            label="Broker"
            disabled={!!editing.id}
            value={code}
            onChange={(e) => select(e.target.value)}
          >
            {adapters.map((a) => (
              <MenuItem key={a.code} value={a.code}>
                {a.name}
              </MenuItem>
            ))}
          </TextField>
          <Field name="name" label="Connection name" value={editing.name} />
          <div key={code} className="stack">
            <div className="note">
              Checks {provider?.proof}.{" "}
              {editing.id
                ? "Re-enter all fields. Saving replaces existing credentials."
                : "Credentials are encrypted on the server."}
            </div>
            {!["UPSTOX", "KOTAK"].includes(code) && (
              <Field name="clientId" label="Broker client ID" />
            )}
            {provider?.fields.map((f: string) => (
              <Field
                key={f}
                name={f}
                label={
                  (
                    {
                      apiKey: "API key",
                      apiSecret: "API secret",
                      localIP: "Local IPv4",
                      publicIP: "Public IPv4",
                      macAddress: "MAC address",
                      jwtToken: "JWT token",
                    } as Row
                  )[f]
                }
                type={/IP|macAddress/.test(f) ? "text" : "password"}
              />
            ))}
            {code === "ZERODHA" ? (
              <TextField
                label="Registered callback"
                value={q.data.callback}
                slotProps={{ input: { readOnly: true } }}
              />
            ) : (
              <small>
                Use a current token issued by this broker. Never enter a trading
                password, PIN or OTP.
              </small>
            )}
          </div>
        </Form>
      )}
    </>
  );
}
