import { useState } from "react";
import {
  Button,
  Checkbox,
  FormControlLabel,
  TextField,
  TablePagination,
  MenuItem,
} from "@mui/material";
import { Plus } from "lucide-react";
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
export function Users() {
  const { perform, me, admin } = useApp();
  const [editing, edit] = useState<Row | null>(null),
    [ids, select] = useState<number[]>([]);
  const [search, filter] = useState(""),
    [page, go] = useState(0),
    [limit, size] = useState(10),
    [sort, order] = useState("id");
  const q = useData("user/list", {
    search,
    page: page + 1,
    limit,
    sort,
    direction: sort === "id" ? "desc" : "asc",
  });
  const roles = useData("roles", {}, admin);
  const close = () => edit(null);
  function start(u: Row) {
    edit(u);
    select(u.roles?.map((r: Row) => r.roleId) ?? []);
  }
  const allowed = (u: Row) =>
    admin && me.user.id !== u.id && !u.roles.some((r: Row) => r.role.admin);
  return (
    <Panel
      title="User directory"
      action={
        admin && (
          <Button
            variant="contained"
            startIcon={<Plus size={16} />}
            onClick={() => start({})}
          >
            Add user
          </Button>
        )
      }
    >
      <div className="tools">
        <TextField
          placeholder="Search name, login, email"
          value={search}
          onChange={(e) => {
            go(0);
            filter(e.target.value);
          }}
        />
        <TextField
          select
          label="Sort by"
          value={sort}
          onChange={(e) => {
            order(e.target.value);
            go(0);
          }}
        >
          {["id", "name", "username"].map((s, i) => (
            <MenuItem key={s} value={s}>
              {["Newest", "Name", "Username"][i]}
            </MenuItem>
          ))}
        </TextField>
      </div>
      {q.data ? (
        <>
          <DataTable
            heads={[
              "Name",
              "Username",
              "Roles",
              "Status",
              "Sessions limit",
              "Actions",
            ]}
            rows={q.data.rows.map((u: Row) => [
              <>
                <strong>{u.name}</strong>
                <small>{u.email || u.phone}</small>
              </>,
              u.username,
              u.roles.map((r: Row) => r.role.name).join(", "),
              <Status text={u.isActive ? "Active" : "Inactive"} />,
              u.maxSessionCount ?? "Default",
              allowed(u) ? (
                <>
                  <Button onClick={() => start(u)}>Edit</Button>
                  <Button onClick={() => edit({ ...u, reset: true })}>
                    Reset password
                  </Button>
                </>
              ) : (
                "—"
              ),
            ])}
          />
          <TablePagination
            component="div"
            count={q.data.total}
            page={page}
            rowsPerPage={limit}
            onPageChange={(_, p) => go(p)}
            onRowsPerPageChange={(e) => {
              size(+e.target.value);
              go(0);
            }}
          />
        </>
      ) : (
        <Wait q={q} />
      )}
      {editing &&
        (editing.reset ? (
          <Form
            title={"Reset password · " + editing.username}
            close={close}
            submit={(d) =>
              perform(
                "user/reset-password",
                { id: editing.id, password: d.password },
                "Password changed and sessions revoked",
                close,
              )
            }
          >
            <Field name="password" label="New password" type="password" />
          </Form>
        ) : (
          <Form
            title={editing.id ? "Edit user" : "Add user"}
            close={close}
            submit={(d) =>
              perform(
                "user/" + (editing.id ? "update" : "create"),
                {
                  ...d,
                  id: editing.id,
                  maxSessionCount: d.maxSessionCount
                    ? Number(d.maxSessionCount)
                    : null,
                  isActive: !!d.isActive,
                  roleIds: ids,
                },
                "User saved",
                close,
              )
            }
          >
            <Field name="name" value={editing.name} />
            <Field name="username" value={editing.username} />
            {!editing.id && <Field name="password" type="password" />}
            <Field name="email" value={editing.email} required={false} />
            <Field name="phone" value={editing.phone} required={false} />
            <Field
              name="maxSessionCount"
              label="Session limit · blank uses default"
              value={editing.maxSessionCount}
              type="number"
              required={false}
            />
            <div>
              <strong>Assigned roles</strong>
              <small>
                Choose at least one. The first selected role opens at login.
              </small>
              {roles.data?.roles
                .filter((r: Row) => !r.admin)
                .map((r: Row) => (
                  <FormControlLabel
                    key={r.id}
                    label={r.name}
                    control={
                      <Checkbox
                        checked={ids.includes(r.id)}
                        onChange={(_, on) =>
                          select(
                            on ? [...ids, r.id] : ids.filter((n) => n !== r.id),
                          )
                        }
                      />
                    }
                  />
                ))}
            </div>
            <FormControlLabel
              label="Active"
              control={
                <Checkbox
                  name="isActive"
                  defaultChecked={editing.isActive ?? true}
                />
              }
            />
            {editing.id && (
              <small>Saving signs this user out of all sessions.</small>
            )}
          </Form>
        ))}
    </Panel>
  );
}
export function Roles() {
  const { admin, perform } = useApp();
  const q = useData("roles");
  const [editing, edit] = useState<Row | null>(null),
    [selected, set] = useState<string[]>([]);
  if (!q.data) return <Wait q={q} />;
  function start(r: Row) {
    edit(r);
    set(r.permissions?.map((m: Row) => m.permission.code) ?? []);
  }
  const close = () => edit(null);
  return (
    <Panel
      title="Roles & permissions"
      action={
        admin && (
          <Button variant="contained" onClick={() => start({})}>
            Add role
          </Button>
        )
      }
    >
      <DataTable
        heads={["Role", "Permissions", "Access"]}
        rows={q.data.roles.map((r: Row) => [
          r.name,
          r.permissions.length,
          <Button onClick={() => start(r)}>
            {admin && !r.admin ? "Edit permissions" : "View"}
          </Button>,
        ])}
      />
      {editing && (
        <Form
          title="Permission matrix"
          close={close}
          button={editing.admin || !admin ? "Done" : "Save"}
          submit={async (d) => {
            if (editing.admin || !admin) {
              close();
              return;
            }
            await perform(
              "role/" + (editing.id ? "update" : "create"),
              { id: editing.id, name: d.name, permissions: selected },
              "Role saved",
              close,
            );
          }}
        >
          <TextField
            name="name"
            label="Role name"
            required
            disabled={editing.admin || !admin}
            defaultValue={editing.name}
          />
          {q.data.groups.map((g: Row) => (
            <div key={g.id}>
              <strong>{g.name}</strong>
              <div className="matrix">
                {g.permissions.map(({ code }: Row) => (
                  <FormControlLabel
                    key={code}
                    disabled={
                      editing.admin ||
                      !admin ||
                      [
                        "USER_CREATE",
                        "USER_UPDATE",
                        "USER_RESET",
                        "ROLE_UPDATE",
                      ].includes(code)
                    }
                    label={code.replaceAll("_", " ").toLowerCase()}
                    control={
                      <Checkbox
                        checked={selected.includes(code)}
                        onChange={(_, on) =>
                          set(
                            on
                              ? [...selected, code]
                              : selected.filter((s) => s !== code),
                          )
                        }
                      />
                    }
                  />
                ))}
              </div>
            </div>
          ))}
          <small>
            User administration and role changes are reserved for the owner.
            Session admin extends session access to all users.
          </small>
        </Form>
      )}
    </Panel>
  );
}
export function Sessions() {
  const { me, perform, can, logout } = useApp();
  const q = useData("sessions");
  return !q.data ? (
    <Wait q={q} />
  ) : (
    <Panel title="Active sessions">
      <DataTable
        heads={["User", "Device", "IP", "Expires · IST", "Action"]}
        rows={q.data.map((s: Row) => [
          s.user.username,
          <small style={{ maxWidth: 270, whiteSpace: "normal" }}>
            {s.userAgent}
          </small>,
          s.ip,
          date(s.expiresAt),
          can("SESSIONS_REVOKE") && (
            <Button
              color="error"
              onClick={() =>
                confirm("Revoke this session?") &&
                perform(
                  "session/revoke",
                  { id: s.id },
                  "Session revoked",
                  () => {
                    if (s.id === me.sessionId) logout();
                  },
                )
              }
            >
              {s.id === me.sessionId ? "Revoke current" : "Revoke"}
            </Button>
          ),
        ])}
      />
    </Panel>
  );
}
export function History() {
  const q = useData("history");
  return !q.data ? (
    <Wait q={q} />
  ) : (
    <Panel title="Recent activity">
      <DataTable
        heads={["Time · IST", "User ID", "Action", "IP"]}
        rows={q.data.map((s: Row) => [
          date(s.createdAt),
          s.userId || "—",
          s.action,
          s.ip,
        ])}
      />
    </Panel>
  );
}
export function Profile() {
  const { me, can, perform } = useApp();
  const q = useData("settings", {}, can("SETTINGS_MANAGE"));
  const [dialog, set] = useState("");
  const close = () => set("");
  const dark = !!me.settings?.dark,
    color = me.settings?.color || "#087d79";
  const appearance = (dark: boolean, color: string) =>
    perform("appearance", { dark, color }, "Appearance updated");
  return (
    <div className="grid">
      <Panel title="My account">
        <div className="stack pad">
          <strong>{me.user.name}</strong>
          <small>
            {me.user.username} · {me.currentRole.data.value}
          </small>
          <span>
            {me.user.email} {me.user.phone}
          </span>
          {can("PROFILE_UPDATE") && (
            <Button variant="outlined" onClick={() => set("Profile")}>
              Edit profile
            </Button>
          )}
          <Button onClick={() => set("Password")}>Change password</Button>
        </div>
      </Panel>
      <Panel title="Appearance">
        <div className="pad stack">
          <FormControlLabel
            label="Dark mode"
            control={
              <Checkbox
                checked={dark}
                onChange={() => appearance(!dark, color)}
              />
            }
          />
          <div className="actions">
            {["#087d79", "#6246c7", "#285fc2", "#bc4157", "#a7520f"].map(
              (c) => (
                <button
                  aria-label={c}
                  key={c}
                  className="dot"
                  style={{
                    background: c,
                    outline: c === color ? "2px solid currentColor" : "",
                  }}
                  onClick={() => appearance(dark, c)}
                />
              ),
            )}
            <input
              key={color}
              type="color"
              aria-label="Custom accent"
              defaultValue={color}
              onBlur={(e) => {
                if (e.target.value !== color) appearance(dark, e.target.value);
              }}
            />
          </div>
        </div>
      </Panel>
      {q.data && (
        <Panel title="Application settings">
          <form
            className="pad"
            onSubmit={(e) => {
              e.preventDefault();
              perform("settings/save", {
                maxSessionCount: Number(
                  new FormData(e.currentTarget).get("maxSessionCount"),
                ),
              });
            }}
          >
            <Field
              name="maxSessionCount"
              value={q.data.maxSessionCount}
              type="number"
              label="Default concurrent sessions"
            />
            <Button type="submit">Save default</Button>
          </form>
        </Panel>
      )}
      {dialog && (
        <Form
          title={dialog}
          close={close}
          submit={(d) =>
            perform(
              dialog === "Profile" ? "profile/update" : "auth/change-password",
              d,
              "Saved",
              close,
            )
          }
        >
          {dialog === "Profile" ? (
            ["name", "email", "phone"].map((f) => (
              <Field
                key={f}
                name={f}
                value={me.user[f]}
                required={f === "name"}
              />
            ))
          ) : (
            <>
              <Field type="password" name="currentPassword" />
              <Field type="password" name="password" label="New password" />
              <small>Changing your password signs out every session.</small>
            </>
          )}
        </Form>
      )}
    </div>
  );
}
