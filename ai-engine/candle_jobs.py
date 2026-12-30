import datetime as dt, os, time, uuid, hashlib, logging
from pathlib import Path
import httpx, holidays
from functools import lru_cache
import numpy as np
from engine import read, save
from market import check
from agent import IST
from candle_book import SYMBOLS, BOOK, signals
from candle_study import fit, build, infer, explain


def today():
    return dt.datetime.now(IST)


def calendar():
    f = Path(__file__).with_name("sessions.json")
    return read(f) if f.exists() else {}


@lru_cache(maxsize=32)
def closed(year):
    return set(holidays.financial_holidays("XNSE", years=year)) | set(
        holidays.financial_holidays("XBOM", years=year)
    )


def session(d, overrides=None):
    default = [555, 930] if d.weekday() < 5 and d not in closed(d.year) else None
    return (calendar() if overrides is None else overrides).get(str(d), default)


def options(folder):
    file = folder / "learning.json"
    return (
        read(file)
        if file.exists()
        else dict(rules={}, accounts={}, active={}, schedules={})
    )


def queue(folder, cfg):
    p = folder / uuid.uuid4().hex
    p.mkdir()
    save(
        p / "config.json",
        dict(
            cfg,
            created=time.time(),
            action="learn",
            symbol=cfg.get("target") or "NIFTY 50 + SENSEX",
        ),
    )
    save(p / "state.json", dict(status="queued", progress=0, message="Waiting"))
    return dict(id=p.name)


def settings(folder, q):
    from master_rules import CAT

    state = options(folder)
    lessons = state.setdefault("lessons", {})
    target = q.symbol
    if q.action == "activate":
        target = read(folder / q.ref / "config.json").get("target", "")
    if q.action in ("activate", "scheduleOff", "learn"):
        check(not target or target in SYMBOLS, "Choose NIFTY 50 or SENSEX")
    key = str(q.connectionId) + ("|" + target if target else "")
    actions = list(signals(np.ones((40, 4)))[1])
    if q.action == "knowledge":
        return dict(**state, library=BOOK, actions=actions, catalog=CAT)
    if q.action == "teach":
        r = q.rule
        check(
            all(k in CAT or k in BOOK for k, v in r.conditions),
            "Use registered strategy IDs or TA-Lib codes",
        )
        check(
            len({k for k, v in r.conditions}) == len(r.conditions),
            "Duplicate condition",
        )
        check(len(lessons) < 50 or r.name in lessons, "Maximum 50 lessons")
        if q.saved:
            lessons[r.name] = dict(when=r.conditions, side=r.side)
        else:
            lessons.pop(r.name, None)
    if q.action == "manual":
        rule = q.rule.model_dump()
        check(
            all(k in BOOK or k in actions for k, v in rule["conditions"]),
            "Unknown condition",
        )
        check(
            len(state["rules"]) < 25 or rule["name"] in state["rules"],
            "Maximum 25 manual rules",
        )
        if q.saved:
            state["rules"][rule["name"]] = rule
        else:
            state["rules"].pop(rule["name"], None)
    if q.action == "evidence":
        src = folder / q.ref
        check(
            read(src / "state.json")["status"] == "done"
            and read(src / "config.json")["action"] == "learn",
            "Select completed learning run",
        )
        if q.section == "verification":
            from verification import page

            return page(src / str(q.trade), q)
        original = read(src / "config.json").get("verifyOnly")
        if original:
            src = folder / original
        base = src if q.section in ("portfolio", "shadow") else src / str(q.trade)
        check(
            (base / f"{q.section}.json").exists(),
            "Train a new version to see this analysis",
        )
        return dict(rows=read(base / f"{q.section}.json"))
    if q.action == "activate":
        src = folder / q.ref
        check(
            read(src / "state.json")["status"] == "done"
            and read(src / "config.json")["action"] == "learn"
            and read(src / "config.json")["connectionId"] == q.connectionId
            and read(src / "result.json").get("eligible"),
            "Only eligible versions for this account can be activated",
        )
        state["active"][key] = q.ref
    if q.action == "scheduleOff":
        state["schedules"].pop(key, None)
    if q.action == "learn" and q.ref:
        src = folder / q.ref
        check(
            q.rights
            and (src / "state.json").is_file()
            and read(src / "state.json")["status"] == "done"
            and (src / "0" / "pointModel.json").exists(),
            "Confirm data rights and select a completed point model",
        )
        old = read(src / "config.json")
        check(
            old["action"] == "learn"
            and old.get("target") in SYMBOLS
            and old["connectionId"] == q.connectionId,
            "Select the original broker account",
        )
        return queue(
            folder,
            dict(
                old,
                verifyOnly=q.ref,
                scheduled=False,
                roleId=q.roleId,
                cpu=q.cpu,
                ram=q.ram,
            ),
        )
    if q.action == "learn":
        check(
            q.rights and q.start < q.end <= today().date(),
            "Confirm research rights and choose historical dates",
        )
        check((q.end - q.start).days <= 3660, "Maximum ten years")
        cfg = q.model_dump(
            mode="json",
            include={
                "connectionId",
                "roleId",
                "start",
                "end",
                "cpu",
                "ram",
                "tax",
                "slip",
                "brokerage",
                "fees",
                "pointStop",
                "lossPct",
                "calls",
                "rights",
            },
        )
        cfg["target"] = target
        state["accounts"][key] = cfg
        if q.saved:
            state["schedules"][key] = dict(
                cfg,
                last=(
                    str(min(q.end, today().date() - dt.timedelta(days=1)))
                    if today().time() < dt.time(15, 50)
                    else str(q.end)
                ),
            )
        else:
            state["schedules"].pop(key, None)
        job = queue(
            folder,
            dict(
                cfg,
                rules=state["rules"],
                lessons=state.get("lessons", {}),
                previous=state["active"].get(key),
            ),
        )
        save(folder / "learning.json", state)
        return job
    save(folder / "learning.json", state)
    return dict(ok=True)


def schedule(root, lock, stop):
    while not stop.wait(60):
        try:
            now = today()
            d = now.date()
            if os.getenv("AVX_V2"):
                import kite_feed

                if not kite_feed.TOKEN:
                    continue
            hours = session(d)
            if not hours or now.hour * 60 + now.minute < hours[1] + 20:
                continue
            with lock:
                for f in root.glob("*/learning.json"):
                    state = read(f)
                    for key, cfg in state["schedules"].items():
                        if cfg["last"] >= str(d):
                            continue
                        queue(
                            f.parent,
                            dict(
                                cfg,
                                start=max(
                                    cfg["start"], str(d - dt.timedelta(days=3660))
                                ),
                                end=str(d),
                                scheduled=True,
                                rules=state["rules"],
                                lessons=state.get("lessons", {}),
                                previous=state["active"].get(key),
                            ),
                        )
                        cfg["last"] = str(d)
                        save(f, state)
        except Exception:
            logging.exception("Daily learning scheduler")


def request(user, cfg, symbol, start, end):
    for attempt in range(3):
        time.sleep(1.1 * (attempt + 1))
        try:
            if os.getenv("AVX_V2"):
                if os.getenv("AVX_WORKER"):
                    response = httpx.post(
                        "http://127.0.0.1:5173/internal/history",
                        headers={"x-key": os.environ["RESEARCH_KEY"]},
                        json=dict(symbol=symbol, start=str(start), end=str(end)),
                        timeout=30,
                        trust_env=False,
                    )
                    if response.is_success:
                        return response.json()["candles"]
                    if response.status_code == 400:
                        raise ValueError("Check Zerodha session and permissions")
                    continue
                import kite_feed

                return kite_feed.history(symbol, str(start), str(end))
            response = httpx.post(
                "http://127.0.0.1:8000/internal/candles",
                headers={
                    "x-key": os.environ["RESEARCH_KEY"],
                    "X-AVX": "1",
                    "Origin": os.environ.get("WEB_ORIGIN", "http://127.0.0.1:5173"),
                },
                json=dict(
                    user=int(user),
                    role=cfg["roleId"],
                    id=cfg["connectionId"],
                    symbol=symbol,
                    interval="minute",
                    fromDate=str(start),
                    to=str(end),
                ),
                timeout=30,
                trust_env=False,
            )
            if response.is_success:
                return response.json()["candles"]
            if response.status_code == 422:
                return []
            if response.status_code in (400, 401, 403, 409):
                raise ValueError("Check Kite session, permissions and account")
        except httpx.HTTPError:
            pass
    raise ValueError(
        "Historical download failed. Check local service and Zerodha connectivity"
    )


def download(user, cfg, symbol, progress):
    start = dt.date.fromisoformat(cfg["start"])
    end = dt.date.fromisoformat(cfg["end"])
    cursor = start
    parts = []
    while cursor <= end:
        until = min(end, cursor + dt.timedelta(days=29))
        progress(
            (cursor - start).days / (1 + (end - start).days),
            f"{symbol} through {until}",
        )
        batch = request(user, cfg, symbol, cursor, until)
        if batch:
            stamps = [dt.datetime.fromisoformat(r[0]) for r in batch]
            check(
                all(x.tzinfo is not None for x in stamps), "Missing exchange timezone"
            )
            times = np.array([x.timestamp() for x in stamps])
            check(np.all(times % 60 == 0), "Unaligned timestamps")
            parts.append(
                np.column_stack((times / 60, np.array([r[1:5] for r in batch], float)))
            )
        cursor = until + dt.timedelta(days=1)
    check(parts, "No candles returned")
    values = np.vstack(parts)
    t = values[:, 0].astype(int)
    b = values[:, 1:]
    check(
        np.all(np.diff(t) > 0)
        and np.isfinite(b).all()
        and np.all(b > 0)
        and np.all(b[:, 1] >= b.max(1))
        and np.all(b[:, 2] <= b.min(1)),
        "Invalid or duplicate candles",
    )
    days = (t + 330) // 1440
    keep = np.zeros(len(t), bool)
    excluded = []
    overrides = calendar()
    for day in np.unique(days):
        d = dt.date(1970, 1, 1) + dt.timedelta(days=int(day))
        check(start <= d <= end, "Unexpected date")
        hours = session(d, overrides)
        left, right = np.searchsorted(days, [day, day + 1])
        if (
            hours == [555, 930]
            and np.array_equal((t[left:right] + 330) % 1440, np.arange(555, 930))
            and t[right - 1] + 1 <= today().timestamp() / 60
        ):
            keep[left:right] = True
        else:
            excluded.append(str(d))
    return t[keep], b[keep], excluded


def unmatched_sessions(series):
    sessions = [set((entry[0] + 330) // 1440) for entry in series]
    return [
        f"{dt.date(1970, 1, 1) + dt.timedelta(days=int(day))} missing from {SYMBOLS[int(day in sessions[0])]}"
        for day in sorted(sessions[0] ^ sessions[1])
    ]


def research(p, cfg, progress):
    if cfg.get("verifyOnly"):
        from verification import rebuild

        return rebuild(p, cfg, progress)
    series = [
        download(p.parent.name, cfg, s, lambda z, m: progress(int(i * 10 + z * 10), m))
        for i, s in enumerate(SYMBOLS)
    ]
    both = np.intersect1d(series[0][0], series[1][0])
    unmatched = unmatched_sessions(series)
    check(
        len(both) >= 37500,
        "Need 100 complete shared sessions. Check dates and data coverage.",
    )
    if cfg.get("scheduled"):
        check(
            str(dt.datetime.fromtimestamp(int(both[-1]) * 60, IST).date())
            == cfg["end"],
            "No complete regular session today. Check holiday, feed or calendar.",
        )
    start = dt.date.fromisoformat(cfg["start"])
    end = dt.date.fromisoformat(cfg["end"])
    overrides = calendar()
    expected = {
        str(d)
        for offset in range((end - start).days + 1)
        if session((d := start + dt.timedelta(days=offset)), overrides) == [555, 930]
    }
    result = []
    targets = [cfg["target"]] if cfg.get("target") else list(SYMBOLS)
    for slot, s in enumerate(targets):
        i = SYMBOLS.index(s)
        src = p / str(slot)
        src.mkdir()
        b = series[i][1][np.searchsorted(series[i][0], both)]
        peer = (both, series[1 - i][1][np.searchsorted(series[1 - i][0], both)])
        r = fit(
            src,
            both,
            b,
            peer,
            cfg,
            lambda z, m: progress(
                int(20 + (slot + z / 100) * 64 / len(targets)), s + " · " + m
            ),
        )
        import master

        r["research"] = master.run(
            src,
            both,
            b,
            peer[1],
            cfg,
            lambda n: progress(
                20 + int((slot + 0.97) * 64 / len(targets)),
                f"{s} · Strategy validation {n} minutes",
            ),
        )
        observed = set(
            str(dt.date(1970, 1, 1) + dt.timedelta(days=int(day)))
            for day in np.unique((series[i][0] + 330) // 1440)
        )
        r.update(
            missing=sorted(expected - observed - set(series[i][2])),
            symbol=s,
            excluded=series[i][2],
            dropped=len(unmatched),
            unmatchedSessions=unmatched,
            digest=hashlib.sha256(both.tobytes() + b.tobytes()).hexdigest(),
        )
        if cfg.get("previous"):
            old = p.parent / cfg["previous"] / str(slot)
            meta = read(old / "model.json")
            oldEnd = read(old.parent / "result.json")["indices"][slot]["last"]
            if oldEnd < r["last"]:
                times, base, day, data, _, _, events = build(
                    both,
                    b,
                    r["firstTest"],
                    meta["fee"],
                    meta["rules"],
                    lambda *args: None,
                    centers=np.array(meta["centers"]),
                    peer=peer,
                )
                idx = np.flatnonzero(
                    (day > oldEnd)
                    & (day == np.roll(day, -3))
                    & (np.arange(len(day)) % 3 == 0)
                )
                check(len(idx), "No forward outcomes")
                preds = infer(
                    old, meta, np.column_stack([data[k][idx] for k in meta["features"]])
                )
                returns = (base[idx + 3, 3] / base[idx + 1, 0] - 1) * 1e4
                y = np.where(
                    returns > meta["fee"], 2, np.where(returns < -meta["fee"], 0, 1)
                )
                r["forwardAccuracy"] = 100 * np.mean(preds.argmax(1) == y)
                r["deterioration"] = bool(
                    r["forwardAccuracy"] + 5
                    < read(old.parent / "result.json")["indices"][slot]["score"][
                        "accuracy"
                    ]
                )
                save(
                    src / "forward.json",
                    [
                        dict(
                            **explain(j, q, data, events, meta, times),
                            actual=float(ret),
                        )
                        for j, q, ret in zip(idx, preds, returns)
                    ],
                )
        if not (src / "forward.json").exists():
            save(src / "forward.json", [])
        if cfg.get("target"):
            from execution import simulate

            r["execution"] = simulate(src, both, b, cfg)
            import points

            r["points"] = points.fit(
                src, both, b, peer[1], cfg, lambda n, m: progress(85 + int(n * 0.13), m)
            )
        result.append(r)
    import talib, lightgbm, sklearn, scipy

    portfolio = account_replay(p, cfg, "decisions")
    shadow = account_replay(
        p,
        (
            read(p.parent / cfg["previous"] / "config.json")
            if cfg.get("previous")
            else cfg
        ),
        "forward",
    )
    eligible = (
        portfolio["netPct"] > 0
        and portfolio["trades"] >= 30
        and all(
            not r["missing"]
            and not r["unverifiedFeatures"]
            and not r["dropped"]
            and not r.get("deterioration")
            and not r["overfit"]
            and r["score"]["trades"] >= 30
            and r["score"]["netPct"] > 0
            and r["score"]["accuracy"] > r["score"]["baseline"]
            and all(v["accuracy"] > v["baseline"] for v in r["folds"])
            for r in result
        )
    )
    legacyEligible = eligible
    if cfg.get("target"):
        eligible = bool(
            result[0]["points"]["passed"]
            and not result[0]["missing"]
            and not result[0]["dropped"]
        )
    return dict(
        legacyEligible=legacyEligible,
        schema=1,
        portfolio=portfolio,
        shadow=shadow,
        calendarVersion=holidays.__version__,
        overrides=overrides,
        numpy=np.__version__,
        scikit=sklearn.__version__,
        scipy=scipy.__version__,
        indices=result,
        eligible=eligible,
        talib=talib.__version__,
        lightgbm=lightgbm.__version__,
        seed=42,
    )


def account_replay(p, cfg, section):
    symbols = [cfg["target"]] if cfg.get("target") else SYMBOLS
    streams = [read(p / str(i) / (section + ".json")) for i in range(len(symbols))]
    fee = 2 * sum(cfg[k] for k in ("tax", "fees", "slip", "brokerage"))
    equity = peak = 1.0
    trades = []
    days = {}
    dd = 0.0
    for pair in zip(*streams, strict=True):
        minute = pair[0]["minute"]
        check(all(x["minute"] == minute for x in pair), "Index signals are not aligned")
        day = (minute + 330) // 1440
        summary = days.setdefault(day, dict(start=equity, count=0, locked=False))
        start = summary["start"]
        if (
            summary["count"] >= cfg["calls"]
            or equity <= start * (1 - cfg["lossPct"] / 100)
            or equity >= start * 1.05
        ):
            continue
        options = [i for i in range(len(pair)) if pair[i]["signal"] != "WAIT"]
        if not options:
            continue
        i = max(options, key=lambda j: abs(pair[j]["movement"]))
        row = pair[i]
        side = 1 if row["signal"] == "LONG" else -1
        size = equity - start * 1.02 if summary["locked"] else equity
        if size <= 0:
            continue
        net = size * (row["actual"] * side - fee) / 10000
        equity += net
        peak = max(peak, equity)
        dd = max(dd, 1 - equity / peak)
        summary["count"] += 1
        summary["locked"] |= equity >= start * 1.02
        trades.append(
            dict(
                minute=minute,
                symbol=symbols[i],
                signal=row["signal"],
                entryNumber=summary["count"],
                confidence=row["confidence"],
                netPct=100 * net / start,
                dayPct=100 * (equity / start - 1),
                totalPct=100 * (equity - 1),
            )
        )
        if equity <= 0:
            break
    save(p / ("portfolio.json" if section == "decisions" else "shadow.json"), trades)
    return dict(
        sessions=len(days),
        trades=len(trades),
        netPct=100 * (equity - 1),
        drawdownPct=100 * dd,
        winPct=(
            100 * sum(r["netPct"] > 0 for r in trades) / len(trades) if trades else None
        ),
    )
