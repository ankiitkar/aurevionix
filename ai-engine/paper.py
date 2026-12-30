"""One intraday, long-premium virtual position per owned connection."""

import datetime as dt
import logging
import math
import os
import points, journal, uuid, time
from pathlib import Path

import httpx
import numpy as np
import candle_jobs as jobs
from engine import read
from market import check

CACHE = {}


def command(folder, q):
    state = journal.load(folder.name, q.connectionId) or dict(
        enabled=False,
        live=False,
        records=[],
        revision=0,
        message="Paper trading is off",
        position=None,
    )
    if q.action == "desk":
        return state
    if q.action == "watchDesk":
        check(
            q.rights and q.ref and q.symbol in jobs.SYMBOLS,
            "Select a completed model and confirm data rights",
        )
        check(
            not state["enabled"] and not state["position"],
            "Stop existing entries or watch first",
        )
        src = folder / q.ref
        check(
            (src / "state.json").is_file()
            and read(src / "state.json")["status"] == "done"
            and (src / "0" / "pointModel.json").is_file(),
            "Select a completed original run",
        )
        cfg = read(src / "config.json")
        check(
            cfg.get("target") == q.symbol
            and cfg.get("connectionId") == q.connectionId
            and cfg.get("action") == "learn",
            "Model and account must match",
        )
        model = read(src / "0" / "pointModel.json").get("opportunity")
        check(model, "Train a daily model first")
        now = jobs.today()
        check(
            jobs.session(now.date()) == [555, 930] and now.hour * 60 + now.minute < 905,
            "Start watch on a regular trading day before 15:05 IST",
        )
        day = str(now.date())
        if state.get("day") != day:
            state.update(day=day, count=0, pnl=0, protected=False, last=0)
        check(
            all(
                v["date"] != day or (v["symbol"] == q.symbol and v["model"] == q.ref)
                for v in state.get("observations", [])
            ),
            "Use the same watch model for this session",
        )
        state.update(
            enabled=True,
            watchOnly=True,
            watchCap=min(q.calls, model["cap"]),
            connectionId=q.connectionId,
            roleId=q.roleId,
            symbol=q.symbol,
            model=q.ref,
            forecast=None,
            live=False,
            message="Watching only · no orders",
        )
        state.setdefault("observations", [])
    elif q.action == "configureDesk":
        check(
            q.symbol in jobs.SYMBOLS and q.rights and q.saved,
            "Select an index and confirm paper mode",
        )
        check(
            not state["position"] and not state["enabled"],
            "Stop entries and close the position before changing settings",
        )
        check(points.LIB.is_file(), "Build the Rust risk engine")
        active = jobs.options(folder)["active"].get(f"{q.connectionId}|{q.symbol}")
        check(active, "Activate an eligible single-index model in Candle AI first")
        model = folder / active
        cfg = read(model / "config.json")
        check(
            cfg["target"] == q.symbol
            and cfg["connectionId"] == q.connectionId
            and read(model / "result.json")["eligible"],
            "Ineligible model",
        )
        check(
            (model / "0" / "pointModel.json").exists(), "Train a new point model first"
        )
        state.update(
            watchOnly=False, pointStop=cfg.get("pointStop", 10), chain=[], forecast=None
        )
        day = str(jobs.today().date())
        if state.get("day") == day and state.get("count"):
            check(
                (state["capital"], state["lossPct"], state["calls"])
                == (q.capital, q.lossPct, q.calls),
                "Daily limits cannot change after an entry",
            )
        if state.get("day") != day:
            state.update(day=day, count=0, pnl=0, protected=False, last=0)
        state.update(
            connectionId=q.connectionId,
            roleId=q.roleId,
            symbol=q.symbol,
            model=active,
            capital=q.capital,
            calls=q.calls,
            lossPct=q.lossPct,
            enabled=True,
            message="Waiting for market data",
            fee=2 * sum(cfg[k] for k in ("fees", "tax", "brokerage", "slip")) / 10000,
        )
    elif q.action == "stopDesk":
        state.update(enabled=False, message="New entries stopped")
    elif q.action == "closePaper":
        check(state["position"], "No open position")
        state.update(
            enabled=False, closing=True, message="Waiting for a fresh bid to close"
        )
    else:
        raise ValueError("Unsupported operation")
    return journal.persist(folder.name, q.connectionId, state)


def quotes(folder, s, request):
    day = str(jobs.today().date())
    r = httpx.post(
        "http://127.0.0.1:8000/internal/candles",
        trust_env=False,
        timeout=30,
        headers={
            "Origin": os.getenv("WEB_ORIGIN", "http://127.0.0.1:5173"),
            "X-AVX": "1",
            "x-key": os.environ["RESEARCH_KEY"],
        },
        json=dict(
            user=int(folder.name),
            role=s["roleId"],
            id=s["connectionId"],
            interval="minute",
            symbol=s["symbol"],
            fromDate=day,
            to=day,
            quote=request,
        ),
    )
    check(r.is_success, "Feed unavailable. Check Kite session and permissions")
    return r.json()


def fresh(q):
    if not q or not q.get("timestamp"):
        return False
    stamp = dt.datetime.fromisoformat(q["timestamp"])
    if not stamp.tzinfo:
        stamp = stamp.replace(tzinfo=jobs.IST)
    return 0 <= (jobs.today() - stamp).total_seconds() <= 10


def depth(q, side, lot):
    levels = q.get("depth", {}).get(side, [])
    check(
        fresh(q) and levels and levels[0]["quantity"] >= lot and levels[0]["price"] > 0,
        "Waiting for fresh, liquid quotes",
    )
    return float(levels[0]["price"])


def series(folder, s, symbol, minute):
    day = jobs.today().date()
    key = (folder, s["connectionId"], symbol)
    if key not in CACHE or CACHE[key][0] != day:
        cfg = dict(
            s,
            start=str(day - dt.timedelta(days=130)),
            end=str(day - dt.timedelta(days=1)),
        )
        t, b, _ = jobs.download(folder.name, cfg, symbol, lambda *a: None)
        check(len(t) >= 60 * 375, "Insufficient warm-up history")
        CACHE[key] = (day, t, b)
    _, t, b = CACHE[key]
    raw = jobs.request(folder.name, s, symbol, day, day)
    rows = [
        (int(dt.datetime.fromisoformat(r[0]).timestamp() // 60), *r[1:5]) for r in raw
    ]
    rows = np.asarray([r for r in rows if r[0] < minute], float)
    start = minute - (minute + 330) % 1440 + 555
    check(
        len(rows) and np.array_equal(rows[:, 0], np.arange(start, minute)),
        "Missing completed minutes",
    )
    x = rows[:, 1:]
    check(
        np.isfinite(x).all()
        and x.min() > 0
        and np.all(x[:, 1] == x.max(1))
        and np.all(x[:, 2] == x.min(1)),
        "Bad OHLC",
    )
    return np.r_[t, rows[:, 0].astype(int)], np.vstack([b, x])


def market_features(folder, s, minute):
    t, b = series(folder, s, s["symbol"], minute)
    other = next(k for k in jobs.SYMBOLS if k != s["symbol"])
    peer = series(folder, s, other, minute)
    common, i, j = np.intersect1d(t, peer[0], return_indices=True)
    check(
        len(common) >= 60 * 375 and common[-1] == minute - 1, "Missing shared history"
    )
    return points.features(common, b[i], peer[1][j]), common, b[i]


def attach_context(folder, s, minute, candidate, data):
    if candidate.get("external"):
        from evidence import snapshots

        feed, _ = snapshots(folder, s["symbol"], [minute], candidate["external"])
        data.update(feed)


def observe(folder, s, minute):
    import opportunity as op
    from verification import outcomes, OUTCOMES

    local = (minute + 330) % 1440
    if local >= 920:
        s.update(enabled=False, message="Watch ended")
        return
    if local < 560 or s["last"] == minute:
        return
    meta = read(folder / s["model"] / "0" / "pointModel.json")
    candidate = meta["opportunity"]
    records = s["observations"]
    today = [v for v in records if v["date"] == s["day"]]
    data, t, b = market_features(folder, s, minute)
    for v in today:
        if v["outcome"] == "Pending" and minute >= v["startMinute"] + v["horizon"]:
            idx = np.searchsorted(t, v["startMinute"])
            check(
                idx > 0
                and idx + v["horizon"] <= len(t)
                and np.array_equal(
                    t[idx : idx + v["horizon"]],
                    v["startMinute"] + np.arange(v["horizon"]),
                ),
                "Missing watch entry",
            )
            code = outcomes(
                b,
                np.array([idx - 1]),
                1 if v["direction"] == "UP" else -1,
                v["target"],
                v["horizon"],
                v["stop"],
            )[0][0]
            v.update(outcome=OUTCOMES[code], entry=float(b[idx, 0]))
    s.update(last=minute, message="Observing only · no orders")
    if local >= 905 or len(today) >= s["watchCap"]:
        if all(v["outcome"] != "Pending" for v in today):
            s.update(enabled=False, message="Watch complete")
        return
    if int(jobs.today().timestamp() // 60) != minute:
        s.update(message="Stale watch input skipped")
        return
    width = 345 // s["watchCap"]
    slot, age = divmod(local - 560, width)
    if (
        slot >= s["watchCap"]
        or age > width - 10
        or any((v["minute"] + 330) % 1440 >= 560 + slot * width for v in today)
    ):
        return
    attach_context(folder, s, minute, candidate, data)
    p, _, _ = op.score(data, [-1], candidate, meta["context"]["book"])
    fallback = bool(p.max() < candidate["watchThreshold"])
    if fallback and age != width - 10:
        return
    records.append(
        dict(
            date=s["day"],
            minute=minute,
            startMinute=minute + 1,
            recorded=jobs.today().isoformat(),
            model=s["model"],
            symbol=s["symbol"],
            direction="UP" if p.argmax() == 0 else "DOWN",
            forecastPct=float(100 * p.max()),
            target=candidate["target"],
            horizon=candidate["horizon"],
            stop=meta["stop"],
            fallback=fallback,
            outcome="Pending",
        )
    )
    s["observations"] = records[-1000:]


def predict(folder, s, minute):
    model = folder / s["model"] / "0"
    meta = read(model / "pointModel.json")
    data, _, bars = market_features(folder, s, minute)
    values = [data[k][-1] for k in meta["features"]]
    started = time.perf_counter_ns()
    prob = points.score(values, meta["weights"])
    evidence = None
    if meta.get("schema") == 3:
        side, reason, evidence = points.cm.live(model, data, meta, prob, points.PRIMARY)
    else:
        side = points.choose(prob)
        reason = "Legacy directional signal" if side else "Legacy threshold or conflict"
    target, horizon = 10, 5
    confidence = 100 * max(prob[points.PRIMARY])
    if "opportunity" in meta:
        import opportunity

        candidate = meta["opportunity"]
        target, horizon = candidate["target"], candidate["horizon"]
        attach_context(folder, s, minute, candidate, data)
        pair, n, rates = opportunity.score(
            data, [-1], candidate, meta["context"]["book"]
        )
        confidence = float(100 * pair.max())
        side, reason = points.cm.decision(
            pair[0], (0.70, 0.20), int(n[0]), points.cm.MIN_MATCHES
        )
        if not candidate["approved"]:
            side, reason = 0, "Daily validation failed"
        elif s.get("count", 0) >= candidate["cap"]:
            side, reason = 0, "Validated daily cap reached"
        elif minute < s.get("nextOpportunity", 0):
            side, reason = 0, "Previous forecast still open"
        evidence.update(
            model="Daily opportunity",
            thresholdPct=70,
            upPct=float(rates[0, 0] * 100),
            downPct=float(rates[0, 1] * 100),
        )
    ms = (time.perf_counter_ns() - started) / 1e6
    return dict(
        signal={1: "LONG", -1: "SHORT", 0: "WAIT"}[side],
        minute=minute,
        reference=float(bars[-1, 3]),
        confidence=confidence,
        target=target,
        horizon=horizon,
        adaptive="opportunity" in meta,
        probabilities=[
            dict(side="CE" if d == 1 else "PE", points=p, minutes=h, chance=100 * v)
            for (d, p, h), v in zip(points.TASKS, prob)
        ],
        inferenceMs=ms,
        reason=reason,
        evidence=evidence,
        patterns=[k for k in data if ".CDL" in k and data[k][-1]],
    )


def enter(folder, s, minute):
    check(
        jobs.options(folder)["active"].get(f"{s['connectionId']}|{s['symbol']}")
        == s["model"],
        "Model changed. Stop and re-enable entries.",
    )
    signal = predict(folder, s, minute)
    s.pop("chain", None)
    s.update(last=minute, forecast=signal, message=signal["reason"])
    if signal.get("adaptive") and signal["signal"] != "WAIT":
        s["nextOpportunity"] = minute + signal["horizon"]
    if signal["signal"] == "WAIT":
        return
    chain = quotes(folder, s, "chain")
    check(
        fresh(chain["spot"]) and 0 <= jobs.today().timestamp() - minute * 60 < 60,
        "Signal or index quote stale",
    )
    side = {"LONG": "CE", "SHORT": "PE"}[signal["signal"]]
    index = float(chain["spot"]["last_price"])
    d = 1 if side == "CE" else -1
    check(
        index > 0 and abs(index - signal["reference"]) < 5,
        "WAIT · Price moved before simulated entry",
    )
    rows = chain["chain"]
    s["chain"] = [
        dict(
            symbol=r["symbol"],
            strike=r["strike"],
            side=r["side"],
            oi=r["quote"].get("oi"),
            volume=r["quote"].get("volume"),
        )
        for r in rows
        if fresh(r.get("quote"))
    ]
    for r in rows:
        if r["side"] != side or not r.get("quote"):
            continue
        qty = r["lot"]
        try:
            ask = depth(r["quote"], "sell", qty)
            bid = depth(r["quote"], "buy", qty)
        except ValueError:
            continue
        if not 0 <= ask - bid <= ask * 0.02 or ask * qty * (1 + s["fee"]) > s[
            "capital"
        ] + min(0, s["pnl"]):
            continue
        cost = ask * s["fee"]
        available = s["capital"] + min(0, s["pnl"])
        lots = min(
            int(available / ((ask + cost) * qty)),
            int(room(s) / ((min(ask, s["pointStop"]) + cost + ask - bid) * qty)),
            r["quote"]["depth"]["sell"][0]["quantity"] // qty,
            r["quote"]["depth"]["buy"][0]["quantity"] // qty,
        )
        if lots < 1:
            continue
        stamp = jobs.today()
        s.update(
            position=dict(
                id=uuid.uuid4().hex,
                openedAt=stamp.isoformat(timespec="milliseconds"),
                cursor=int(stamp.timestamp() * 1000),
                side=d,
                contract=r["symbol"],
                lots=lots,
                qty=qty * lots,
                entry=ask,
                indexEntry=index,
                best=index,
                stop=index - d * s["pointStop"],
                minute=minute,
                model=s["model"],
                forecast=signal,
                stopHistory=[],
            ),
            count=s["count"] + 1,
            message="Paper entry at offer",
        )
        return
    s["message"] = "WAIT · No liquid lot fits the capital and risk limits"


def room(s):
    return s["pnl"] - s["capital"] * (0.02 if s["protected"] else -s["lossPct"] / 100)


def advance(p, price, stamp, loss):
    d = p["side"]
    if not math.isfinite(price) or price <= 0 or p.get("trigger"):
        return
    if d * (price - p["stop"]) <= 0:
        p.update(
            trigger=(
                "Trail" if d * (p["stop"] - p["indexEntry"]) > 0 else "Initial stop"
            ),
            triggerAt=stamp,
            triggerIndex=price,
        )
    elif d * (price - p["best"]) > 0:
        p["best"] = price
        level = points.native().stop_level(p["indexEntry"], price, d, loss)
        if d * (level - p["stop"]) > 0:
            p["stop"] = level
            p["stopHistory"].append([stamp, level])


def manage(folder, s, minute):
    p = s["position"]
    snap = quotes(folder, s, p["contract"])
    now = jobs.today()
    for stamp, price in snap.get("ticks", []):
        if stamp > p["cursor"]:
            advance(p, price, stamp, s["pointStop"])
    if snap.get("ticks"):
        p["cursor"] = max(p["cursor"], snap["ticks"][-1][0])
    spot = snap.get("spot")
    if fresh(spot):
        p["index"] = float(spot["last_price"])
        advance(p, p["index"], int(now.timestamp() * 1000), s["pointStop"])
    bid = depth(snap.get("quote") or {}, "buy", p["qty"])
    net = (bid - p["entry"] * (1 + s["fee"])) * p["qty"]
    p.update(bid=bid, net=net)
    reason = (
        "Manual"
        if s.get("closing")
        else p.get("trigger")
        or (
            "Risk limit"
            if net <= -room(s)
            else (
                "Daily threshold"
                if net + s["pnl"] >= 0.05 * s["capital"]
                else (
                    "Session close"
                    if (minute + 330) % 1440 >= 920
                    else "Index stale" if not fresh(spot) else ""
                )
            )
        )
    )
    if not reason:
        s["message"] = "Monitoring paper position"
        return
    s["pnl"] += net
    s["protected"] |= s["pnl"] >= 0.02 * s["capital"]
    s["records"].append(
        dict(
            **p,
            exitMinute=minute,
            closedAt=now.isoformat(timespec="milliseconds"),
            reason=reason,
        )
    )
    s.update(position=None, closing=False, message="Paper exit · " + reason)


def step(folder, s):
    now = jobs.today()
    minute = int(now.timestamp() // 60)
    local = (minute + 330) % 1440
    if s["day"] != str(now.date()):
        s.update(
            enabled=False, message="Session ended. Re-enable paper trading for today."
        )
        if s["position"]:
            s["records"].append(dict(**s["position"], reason="Unpriced at session end"))
            s.update(
                position=None,
                closing=False,
                message="Previous paper position expired without a verified exit",
            )
        return
    if jobs.session(now.date()) != [555, 930] or not 555 <= local < 930:
        s["message"] = "Outside regular market hours"
        return
    if s["position"]:
        return manage(folder, s, minute)
    if s.get("watchOnly"):
        if not s["enabled"]:
            return
        return observe(folder, s, minute)
    if s["count"] >= s["calls"] or room(s) <= 0 or s["pnl"] >= s["capital"] * 0.05:
        s.update(enabled=False, message="Daily limit reached")
        return
    if local >= 905 or local < 560 or s["last"] == minute:
        return
    enter(folder, s, minute)


def loop(root, lock, stop):
    while not stop.wait(1.1):
        try:
            desks = journal.active()
        except Exception:
            logging.exception("Paper storage unavailable")
            stop.wait(10)
            continue
        for user, account, s in sorted(desks, key=lambda r: r[2]["position"] is None):
            if stop.is_set():
                return
            try:
                now = jobs.today()
                minute = int(now.timestamp() // 60)
                if (
                    s["day"] == str(now.date())
                    and not s["position"]
                    and (
                        s.get("last") == minute
                        or not 560
                        <= (minute + 330) % 1440
                        < (921 if s.get("watchOnly") else 905)
                    )
                ):
                    continue
                try:
                    step(root / str(user), s)
                except ValueError as exc:
                    s["message"] = str(exc)[:160]
                except Exception:
                    logging.exception("Paper feed error")
                    s["message"] = "Feed unavailable. Check session and logs"
                s["checked"] = jobs.today().isoformat(timespec="seconds")
                journal.persist(user, account, s)
            except Exception:
                logging.exception("Paper state update failed")
