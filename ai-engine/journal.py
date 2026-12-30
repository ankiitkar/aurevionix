import os, json
from urllib.parse import urlsplit, parse_qsl, urlencode
import psycopg
from psycopg.types.json import Jsonb


def connect():
    url = urlsplit(os.environ["DATABASE_URL"])
    params = dict(parse_qsl(url.query))
    if params.pop("schema", "public") != "public":
        raise ValueError("Paper storage requires the public schema")
    for name in ("connection_limit", "pool_timeout", "pgbouncer"):
        params.pop(name, None)
    return psycopg.connect(
        url._replace(query=urlencode(params)).geturl(), connect_timeout=4
    )


def load(user, account):
    with connect() as db:
        row = db.execute(
            "SELECT state FROM avx_paper_desks WHERE user_id=%s AND connection_id=%s",
            (int(user), account),
        ).fetchone()
        return row[0] if row else None


def active():
    with connect() as db:
        return db.execute("""SELECT user_id,connection_id,state FROM avx_paper_desks
        WHERE state->>'enabled'='true' OR state->>'position' IS NOT NULL""").fetchall()


def persist(user, account, state):
    state = json.loads(json.dumps(state, allow_nan=False, default=lambda x: x.item()))
    old = state["revision"]
    state["revision"] += 1
    with connect() as db:
        row = db.execute(
            """INSERT INTO avx_paper_desks(user_id,connection_id,state) VALUES(%s,%s,%s)
        ON CONFLICT(user_id,connection_id) DO UPDATE SET state=excluded.state,updated_at=now()
        WHERE (avx_paper_desks.state->>'revision')::bigint=%s RETURNING user_id""",
            (int(user), account, Jsonb(state), old),
        ).fetchone()
        if not row:
            raise ValueError("Paper state changed. Refresh the account.")
        for p in ([state["position"]] if state["position"] else []) + state["records"][
            -1:
        ]:
            db.execute(
                """INSERT INTO avx_paper_trades(id,user_id,connection_id,opened_at,closed_at,details)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET closed_at=excluded.closed_at,details=excluded.details""",
                (
                    p["id"],
                    int(user),
                    account,
                    p["openedAt"],
                    p.get("closedAt"),
                    Jsonb(p),
                ),
            )
    return state
