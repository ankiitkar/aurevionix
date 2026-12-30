import secrets
import live_orders
from pydantic import SecretStr
import avx_sessions as sessions_api
import datetime as dt, threading, subprocess, os, sys, logging, json, time
from pathlib import Path
import numpy as np
import candle_jobs as jobs, paper, points, kite_feed, journal, afterclose
from engine import save, read
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal

ROOT = Path(os.getenv("AVX_DATA", "./store")).resolve() / "1"
BIN = (
    Path(__file__).resolve().parents[1]
    / "trading-engine"
    / "target"
    / "release"
    / ("stream.exe" if os.name == "nt" else "stream")
)
guard = threading.RLock()
process = None
live = None
worker = None
latest = {}
notice = "Stopped"
warning = ""
database = "Local journal"
cache = "Local memory"
review = "Waiting for session close"
paths = {"NSE:NIFTY 50": "nifty", "BSE:SENSEX": "sensex"}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    symbol: Literal["NSE:NIFTY 50", "BSE:SENSEX"]
    capital: float = Field(ge=1000, le=1e8)
    risk: float = Field(gt=0, le=100)
    limit: float = Field(gt=0, le=100)
    fees: float = Field(ge=0, le=1000)
    bps: float = Field(ge=0, le=500)
    cap: int = Field(default=3, ge=1, le=4294967295, strict=True)
    new_session: bool = False
    live: live_orders.Budget | None = None
    confirm_live: str = ""
    local_pin: SecretStr = SecretStr("")
    armed: bool
    rights: Literal[True]
    ref: str = Field(default="", pattern=r"^([0-9a-f]{32})?$")


def root(symbol):
    return ROOT / "stream" / paths[symbol]


def in_session():
    now = jobs.today()
    hours = jobs.session(now.date())
    return bool(hours and hours[0] <= now.hour * 60 + now.minute < hours[1])


def send(p, msg):
    with guard:
        if p and p.poll() is None:
            p.stdin.write(json.dumps(msg, allow_nan=False) + "\n")
            p.stdin.flush()


def events(folder):
    path = folder / "ledger.jsonl"
    if not path.exists():
        return []
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        time.sleep(0.05)
        data = path.read_bytes()
        if not data.endswith(b"\n"):
            raise ValueError("Incomplete journal entry. Inspect before resuming.")
    return [json.loads(s) for s in data.splitlines() if s.strip()]


def context(symbol, minute, ref):
    args = dict(connectionId=1, roleId=1)
    t, b = paper.series(ROOT, args, symbol, minute)
    other = next(s for s in paths if s != symbol)
    t2, b2 = paper.series(ROOT, args, other, minute)
    common, i, j = np.intersect1d(t, t2, return_indices=True)
    if len(common) < 60 * 375 or common[-1] != minute - 1:
        raise ValueError("Missing aligned candle history")
    data = points.features(common, b[i], b2[j])
    snapshots = {k: float(v[-1]) for k, v in data.items() if ".CDL" in k and v[-1]}
    votes = sum(
        int(k.split(".")[-1]) * int(v[-1])
        for k, v in data.items()
        if k.startswith("master.")
    )
    prior = 0.0
    evidence = {}
    if ref:
        folder = ROOT / ref / "0"
        meta = read(folder / "pointModel.json")
        prob = points.score([data[k][-1] for k in meta["features"]], meta["weights"])
        if meta.get("schema") == 3:
            _, _, evidence = points.cm.live(folder, data, meta, prob, points.PRIMARY)
        up, down = prob[points.PRIMARY]
        prior = float(up - down)
        evidence.update(up=float(up), down=float(down), ref=ref)
    return dict(
        at=minute * 60000,
        trend=float(data["15.trend"][-1]),
        votes=float(np.tanh(votes / 20)),
        candles=float(np.tanh(sum(snapshots.values()) / 5)),
        vol=float(data["1.volatility"][-1]),
        momentum=float(data["1.momentum"][-1]),
        patterns=list(snapshots),
        prior=prior,
        reference=evidence,
    )


def refresh(p, s):
    global warning
    last = 0
    while p.poll() is None:
        minute = int(time.time() / 60)
        if minute != last and time.time() % 60 >= 3:
            try:
                value = context(s.symbol, minute, s.ref)
                send(p, value)
                last = minute
                warning = ""
            except Exception as exc:
                warning = "Candle context unavailable · " + type(exc).__name__
                logging.warning(warning)
                time.sleep(8)
        time.sleep(0.5)


def authorize(s):
    account = kite_feed.TOKEN.get("user")
    expected = os.getenv("AVX_LIVE_PIN", "")
    if (os.getenv("AVX_REAL_ORDERS") != "YES" or not account
            or account != os.getenv("KITE_USER_ID") or len(expected) < 12
            or s.confirm_live != "LIVE " + account
            or not secrets.compare_digest(s.local_pin.get_secret_value().encode(), expected.encode())):
        raise ValueError("Real orders locked. Verify backend/.env, account, confirmation and local passphrase.")
    return account


def control(action):
    with guard:
        if action == "verify_flat":
            if (process and process.poll() is None) or (worker and worker.is_alive()):
                raise ValueError("Stop the stream first")
            account = kite_feed.TOKEN.get("user")
            if not account or account != os.getenv("KITE_USER_ID"):
                raise ValueError("Reconnect the configured Kite account")
            api = live_orders.Kite(kite_feed.TOKEN)
            try:
                live_orders.verify_flat(api, live_orders.Journal(ROOT, account))
            except live_orders.Halt as error:
                raise ValueError(str(error)) from None
            finally:
                api.close()
            return
        if action in ("real_exit","real_off","stop") and live:
            live.disarm("Real entries disabled. Existing exits remain active.")
            if action == "real_exit":
                live.exit.set()
            if action == "stop" and (live.s["pending"] or live.s["position"]):
                send(process, {"paper_off": True})
                raise ValueError("Real position or order remains. Feed kept running. Check Kite before stopping.")
        if action in ("paper_off","stop","flatten"):
            send(process, {action: True})


def real_status():
    account = kite_feed.TOKEN.get("user")
    if not account:
        return {}
    journal = live_orders.Journal(ROOT, account)
    if live and live.journal.account == account and not live.done.is_set():
        result = live.status()
    else:
        state = journal.last()
        result = dict(enabled=False, state=state or None)
        if state.get("pending") or state.get("position"):
            result["message"]="Live management offline. Check Kite immediately. Reconnect with saved limits for same-day recovery."
    return dict(**result, log=journal.log())


def consume(p, folder, broker):
    global latest, notice
    try:
        with (folder / "samples.jsonl").open("a", buffering=1) as out:
            for line in p.stdout:
                value = json.loads(line)
                if "live_tick" in value:
                    if broker:
                        broker.push(value)
                    continue
                if "status" in value:
                    notice = value["status"]
                if "at" in value:
                    latest = value
                    if isinstance(value["decision"], list):
                        for item in value["decision"]:
                            out.write(json.dumps(item) + "\n")
                elif "state" in value:
                    latest = {**latest, "state": value["state"]}
    except Exception:
        logging.exception("Recorder stopped")
        p.terminate()
    finally:
        if broker:
            broker.disarm("Feed ended. Check Kite for any remaining exposure.")
            broker.done.set()
        code = p.wait()
        notice = (
            "Stopped"
            if code == 0
            else "Stream stopped unexpectedly. Check logs and journal."
        )


def start(s):
    global process, notice, latest, warning, live, worker
    with guard:
        if process and process.poll() is None:
            raise ValueError("Stop the current feed first")
        if worker and worker.is_alive():
            raise ValueError("Previous live worker is stopping. Wait for reconciliation.")
        account = authorize(s) if s.live else None
        user = kite_feed.TOKEN.get("user")
        if not account and user:
            saved = live_orders.Journal(ROOT,user).last()
            if saved.get("pending") or saved.get("position"):
                raise ValueError("Unresolved real order or position. Check Kite before paper or recording mode.")
        now = jobs.today()
        day = str(now.date())
        if (
            jobs.session(now.date()) != [555, 930]
            or not 540 <= now.hour * 60 + now.minute < 930
        ):
            raise ValueError("Start on a regular session between 09:00 and 15:30 IST")
        if s.ref:
            cfg = read(ROOT / s.ref / "config.json")
            if (
                cfg.get("target") != s.symbol
                or not (ROOT / s.ref / "0" / "pointModel.json").exists()
            ):
                raise ValueError("Select an original completed model for this index")
        folder = root(s.symbol) / day
        folder.mkdir(parents=True, exist_ok=True)
        cfg = s.model_dump(exclude={"ref", "rights", "new_session", "live", "local_pin", "confirm_live"})
        if s.armed:
            for old in ROOT.glob("stream/*/*/ledger.jsonl"):
                if old.parent.name != day:
                    rows = events(old.parent)
                    if rows and rows[-1]["state"]["position"]:
                        raise ValueError(
                            "Previous session has an unpriced position. Reconcile offline before new entries."
                        )
        for sym in paths:
            rows = events(root(sym) / day)
            if rows and sym != s.symbol and s.armed:
                raise ValueError("One paper account and index per trading day")
        prior = events(folder)
        if prior and prior[-1]["state"]["position"] and not s.armed:
            raise ValueError(
                "An unresolved position exists. Restore settings and enable paper to resume management."
            )
        settings = {k: v for k, v in cfg.items() if k != "armed"}
        if s.armed:
            sessions, cfg["cap"] = sessions_api.plan(folder, prior, settings, s.new_session)
        contracts = kite_feed.universe(s.symbol, day)
        contracts["contracts"].sort(key=lambda row: row["id"])
        if (folder / "universe.json").exists() and read(
            folder / "universe.json"
        ) != contracts:
            raise ValueError(
                "Intraday instrument list changed. Review contract mapping."
            )
        save(folder / "universe.json", contracts)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        version = "experimental rules"
        weights = []
        active = root(s.symbol) / "active.json"
        if active.exists():
            version = read(active)["day"]
            model = read(root(s.symbol) / version / "candidate.json")
            if not model["approved"] or version >= day:
                raise ValueError("Invalid active model")
            weights = model["weights"]
        payload = dict(
            **cfg,
            **contracts,
            day=day,
            live_scan=bool(s.live),
            url=kite_feed.ws_url(),
            weights=weights,
            version=version,
            start=int((midnight + 555 * 60) * 1000),
            end=int((midnight + 930 * 60) * 1000)
        )
        broker = None
        watch = []
        if s.live:
            api = live_orders.Kite(kite_feed.TOKEN)
            try:
                broker = live_orders.Live(api, live_orders.Journal(ROOT, account), payload, s.live, watch.append)
                broker.prepare()
            except live_orders.Halt as error:
                api.close()
                raise ValueError(str(error)) from None
            except Exception:
                api.close()
                raise
        p = subprocess.Popen(
            [str(BIN)],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
            bufsize=1,
            env={
                k: v
                for k, v in os.environ.items()
                if k
                not in {"KITE_API_SECRET", "DATABASE_URL", "REDIS_URL", "RESEARCH_KEY", "AVX_LIVE_PIN", "AVX_REAL_ORDERS"}
            },
        )
        try:
            if s.armed:
                save(folder / "sessions.json", sessions)
                save(folder / "limits.json", settings)
            elif not prior and not (folder / "sessions.json").exists():
                save(folder / "limits.json", settings)
        except Exception:
            p.terminate()
            p.wait()
            raise
        process = p
        live = broker
        latest = {}
        notice = "Connecting"
        warning = ""
        send(p, payload)
        if broker:
            broker.watch = lambda instrument: send(p, {"watch":instrument})
            for instrument in watch:
                broker.watch(instrument)
            broker.last_feed = live_orders.clock()
            worker = threading.Thread(target=broker.work, daemon=True)
            worker.start()
        for fn, args in [(consume, (p, folder, broker)), (refresh, (p, s))]:
            threading.Thread(target=fn, args=args, daemon=True).start()


def status():
    results = []
    models = []
    opened = []
    limits = []
    summary = []
    today = str(jobs.today().date())
    for symbol in paths:
        base = root(symbol)
        folders = {f.parent for pattern in ("*/ledger.jsonl", "*/sessions.json")
                   for f in base.glob(pattern)}
        for folder in sorted(folders):
            rows = events(folder)
            sessions = sessions_api.load_sessions(folder, rows)
            daily = rows[-1]["state"]["pnl"] if rows else 0
            for number, cfg, block in sessions_api.segments(sessions, rows):
                exits = [r["event"] for r in block if r["event"]["kind"] == "exit"]
                results.extend(dict(symbol=symbol, session=number, **e) for e in exits)
                summary.append(dict(day=folder.name, today=folder.name == today, symbol=symbol,
                                    id=number, settings=cfg, daily=daily,
                                    entries=sum(r["event"]["kind"] == "entry" for r in block),
                                    net=sum(e["net"] for e in exits)))
            if rows and rows[-1]["state"]["position"]:
                opened.append(rows[-1])
        for f in sorted(base.glob("*/candidate.json"), reverse=True):
            obj = read(f)
            obj.pop("weights", None)
            models.append(
                dict(
                    symbol=symbol,
                    active=(base / "active.json").exists()
                    and read(base / "active.json")["day"] == obj["day"],
                    **obj
                )
            )
        path = base / str(jobs.today().date()) / "limits.json"
        if path.exists():
            limits.append(read(path))
    return dict(
        live=real_status(),
        user=kite_feed.TOKEN.get("user"),
        running=bool(process and process.poll() is None),
        notice=notice,
        warning=warning,
        current=latest,
        cache=cache,
        storage=database,
        review=review,
        models=models,
        open=opened,
        limits=limits,
        sessions=sorted(summary, key=lambda v: (v["day"], v["id"])),
        records=sorted(results, key=lambda x: -x["exit_ms"]),
    )


def mirror():
    global database, cache
    if os.getenv("REDIS_URL") and latest:
        try:
            import redis

            with redis.Redis.from_url(
                os.environ["REDIS_URL"], protocol=2, socket_timeout=0.5, socket_connect_timeout=0.5
            ) as client:
                client.setex("avx:v2:paper", 10, json.dumps(latest))
                cache = "Redis · 10s"
        except Exception:
            cache = "Redis offline"
    if not os.getenv("DATABASE_URL"):
        return
    try:
        from psycopg.types.json import Jsonb

        with journal.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS avx_v2_events (symbol text,day date,seq int,payload jsonb NOT NULL,PRIMARY KEY(symbol,day,seq))"
            )
            for f in ROOT.glob("stream/*/*/ledger.jsonl"):
                if f.stat().st_size == mirror.synced.get(f):
                    continue
                size = f.stat().st_size
                for i, row in enumerate(events(f.parent)):
                    db.execute(
                        "INSERT INTO avx_v2_events VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                        (row["symbol"], row["day"], i, Jsonb(row)),
                    )
                db.commit()
                mirror.synced[f] = size
        database = "PostgreSQL + local journal"
    except Exception:
        database = "PostgreSQL unavailable · local journal retained"


mirror.synced = {}


def housekeeping(stop):
    global review
    last = None
    while not stop.wait(5):
        try:
            mirror()
            now = jobs.today()
            hours = jobs.session(now.date())
            phase = (
                now.date(),
                bool(hours and now.hour * 60 + now.minute < hours[0] - 30),
            )
            if (
                not (process and process.poll() is None)
                and (
                    not hours or phase[1] or now.hour * 60 + now.minute >= hours[1] + 5
                )
                and last != phase
            ):
                for s in paths:
                    afterclose.process(root(s), now)
                last = phase
                review = "Review complete · " + str(last)
        except Exception as exc:
            logging.exception("After-close review")
            review = "Check logs · " + type(exc).__name__
            stop.wait(60)
