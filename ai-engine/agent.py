import datetime as dt
import json
from functools import lru_cache
import numpy as np
import polars as pl
from market import check

H = (1, 3, 5, 15, 30, 60)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def features(t, b):
    o, h, l, c, v = b.T
    z = pl.Series(c)
    features = {}
    for n in H:
        top = pl.Series(h).rolling_max(n).to_numpy()
        bottom = pl.Series(l).rolling_min(n).to_numpy()
        features[f"move{n}"] = 1e4 * (c / np.roll(o, n - 1) - 1)
        features[f"range{n}"] = 1e4 * (top - bottom) / c
        features[f"location{n}"] = (c - bottom) / np.maximum(top - bottom, 1e-8)
        features[f"meanGap{n}"] = 1e4 * (c / z.rolling_mean(n).to_numpy() - 1)
    features["minute"] = (t + 330) % 1440
    features["upperWick"] = 1e4 * (h - np.maximum(c, o)) / c
    features["lowerWick"] = 1e4 * (np.minimum(c, o) - l) / c
    features["relativeVolume"] = v / np.maximum(
        1, pl.Series(v).rolling_mean(30).to_numpy()
    )
    return np.column_stack(list(features.values())), list(features)


def read_data(src):
    f = pl.read_parquet(
        src / "data.parquet", columns=["ts", "open", "high", "low", "close", "volume"]
    ).sort("ts")
    t = f["ts"].dt.epoch("s").to_numpy() // 60
    b = f.drop("ts").to_numpy().astype(float)
    check(
        np.all(np.diff(t) > 0) and np.isfinite(b).all() and np.all(b[:, :4] > 0),
        "Invalid candles",
    )
    return t, b


def valid(t):
    m = (t + 330) % 1440
    return (m >= 614) & (m < 929) & (t - np.roll(t, 59) == 59)


def stamp(t):
    return dt.datetime.fromtimestamp(int(t) * 60, IST).strftime("%Y-%m-%d %H:%M")


def fit_agent(p, cfg, progress):
    import lightgbm as gb

    t, b = read_data(p.parent / cfg["dataset"])
    days = (t + 330) // 1440
    dates = np.unique(days)
    check(len(dates) >= 50, "Use at least 50 sessions of one-minute candles")
    a, d, e = dates[[int(len(dates) * r) for r in (0.6, 0.7, 0.8)]]
    x, names = features(t, b)
    info = dict(
        version=1,
        features=names,
        horizons=H,
        holdout=int(e),
        validation=[],
        symbol=cfg["symbol"],
        dataset=cfg["dataset"],
    )
    for i, n in enumerate(H):
        progress(5 + i * 15, f"Learning {n} minute horizon")
        eligible = (
            valid(t)
            & (np.roll(t, -n - 1) == t + n + 1)
            & ((t + 330) % 1440 + n + 1 <= 929)
        )
        y = 1e4 * (np.roll(b[:, 0], -n - 1) / np.roll(b[:, 0], -1) - 1)
        scores = []
        for cutoff, end in [(a, d), (d, e), (e, None)]:
            rows = np.flatnonzero(eligible & (days < cutoff))
            check(len(rows) >= 1000, "Too few continuous minute candles")
            model = gb.train(
                dict(
                    objective="regression",
                    learning_rate=0.06,
                    num_leaves=12,
                    min_data_in_leaf=150,
                    verbosity=-1,
                    num_threads=cfg["cpu"],
                    seed=42,
                ),
                gb.Dataset(x[rows], label=y[rows]),
                num_boost_round=55,
            )
            if end is None:
                model.save_model(str(p / f"h{n}.txt"))
            else:
                r = eligible & (days >= cutoff) & (days < end)
                check(r.any(), "Missing validation sessions")
                pred = model.predict(x[r], num_threads=cfg["cpu"])
                scores.append(
                    [float(np.mean(abs(pred - y[r]))), float(np.mean(abs(y[r])))]
                )
        info["validation"].append(
            dict(minutes=n, folds=scores, enabled=all(u < v for u, v in scores))
        )
    (p / "manifest.json").write_text(json.dumps(info))
    return dict(
        **info,
        firstTest=stamp(t[days >= e][0]),
        lastTest=stamp(t[-1]),
        sessions=len(dates),
    )


@lru_cache(maxsize=2)
def load(p):
    import lightgbm as gb

    meta = json.loads((p / "manifest.json").read_text())
    return meta, [gb.Booster(model_file=str(p / f"h{n}.txt")) for n in H]


def predict(p, x):
    meta, models = load(p)
    check(meta["version"] == 1 and np.isfinite(x).all(), "Invalid model inputs")
    return np.column_stack([m.predict(x, num_threads=1) for m in models])


def regime(x):
    change, width = x[20:22]
    if abs(change) < width * 0.45 or not width:
        return "Range"
    return "Uptrend" if change > 0 else "Downtrend"


def decide(meta, row, minute, cost):
    active = [
        (n, float(y))
        for n, y, r in zip(H, row, meta["validation"])
        if r["enabled"] and minute + n + 1 <= 929
    ]
    if not active:
        return 0, 0, "No validated horizon available"
    n, y = max(active, key=lambda z: abs(z[1]))
    if abs(y) <= 2 * cost:
        return 0, 0, "Forecast does not cover estimated costs"
    if sum(np.sign(v) == np.sign(y) for _, v in active) < 2:
        return 0, 0, "Insufficient directional agreement"
    return (
        (1 if y > 0 else -1),
        n,
        f"{n} min forecast {y:+.2f} bps with directional confirmation",
    )


def monitor(p, bars, cost):
    now = int(dt.datetime.now(IST).timestamp() / 60)
    rows = [r for r in bars if r[0] < now][-60:]
    if (
        len(rows) < 60
        or [r[0] for r in rows] != list(range(now - 60, now))
        or not 615 <= (now + 330) % 1440 < 930
    ):
        return dict(
            signal="WAIT",
            reason="Need 60 consecutive closed bars in today's regular session",
        )
    t = np.array([r[0] for r in rows])
    b = np.array([r[1:] for r in rows], float)
    x, _ = features(t, b)
    row = predict(p, x[-1:])[0]
    side, n, reason = decide(load(p)[0], row, (now + 329) % 1440, cost)
    return dict(
        signal={0: "WAIT", 1: "LONG", -1: "SHORT"}[side],
        reason=reason,
        regime=regime(x[-1]),
        horizon=n,
        asOf=stamp(now - 1),
        forecast=dict(zip(map(str, H), row.tolist())),
    )


def replay(p, cfg, progress):
    src = p.parent / cfg["modelId"]
    meta, _ = load(src)
    t, b = read_data(p.parent / meta["dataset"])
    days = (t + 330) // 1440
    dates = np.unique(days[days >= meta["holdout"]])
    count = {"reserved": len(dates), "1d": 1, "3d": 3, "7d": 7, "15d": 15, "1m": 21}[
        cfg["period"]
    ]
    check(count <= len(dates), "Insufficient reserved sessions")
    t, b, days = (a[days >= dates[-count]] for a in (t, b, days))
    x, _ = features(t, b)
    progress(15, "Forecasting reserved sessions")
    usable = valid(t)
    pred = np.zeros((len(t), len(H)))
    if usable.any():
        pred[usable] = predict(src, x[usable])
    start = cash = peak = cfg["capital"]
    dd = 0
    cost = sum(cfg[k] for k in ("fees", "tax", "slip", "brokerage"))
    ledger = []
    daily = []
    skipped = {}
    gross = charges = 0

    def skip(msg):
        skipped[msg] = skipped.get(msg, 0) + 1

    for k, day in enumerate(dates[-count:]):
        progress(20 + int(78 * k / count), f"Replay session {k + 1}/{count}")
        lo, hi = np.searchsorted(days, [day, day + 1])
        opening = cash
        i = lo
        while i < hi - 1:
            if not usable[i]:
                i += 1
                continue
            if cash <= opening * 0.99 or cash <= start * 0.9:
                skip("Loss limit")
                break
            side, n, why = decide(meta, pred[i], (t[i] + 330) % 1440, cost)
            if not side:
                skip(why)
                i += 1
                continue
            end = i + n + 1
            check(
                end < hi and t[end] - t[i] == n + 1,
                "Gap during potential trade. Repair dataset before replay.",
            )
            entry = b[i + 1, 0]
            distance = max(
                entry * 0.001, np.mean(b[i - 13 : i + 1, 1] - b[i - 13 : i + 1, 2]) * 2
            )
            qty = int(
                min(
                    cash / (entry * (1 + cost / 1e4)),
                    cash * 0.005 / (distance + 2 * cost * entry / 1e4),
                )
            )
            if qty < 1:
                skip("Insufficient capital for one unit")
                i += 1
                continue
            stop = entry - side * distance
            target = entry + side * 2 * distance
            price = b[end, 0]
            reason = "Horizon"
            for j in range(i + 1, end):
                o, h, l = b[j, :3]
                if l <= stop if side > 0 else h >= stop:
                    price = min(o, stop) if side > 0 else max(o, stop)
                    reason = "Stop"
                    end = j
                    break
                if h >= target if side > 0 else l <= target:
                    price = target
                    reason = "Target"
                    end = j
                    break
            g = qty * side * (price - entry)
            fee = qty * (price + entry) * cost / 1e4
            gross += g
            charges += fee
            cash += g - fee
            peak = max(peak, cash)
            dd = max(dd, 100 * (peak - cash) / peak)
            ledger.append(
                dict(
                    entry=stamp(t[i + 1]),
                    exit=stamp(t[end]),
                    direction="LONG" if side > 0 else "SHORT",
                    qty=qty,
                    price=entry,
                    close=price,
                    net=g - fee,
                    reason=reason,
                    why=why,
                    regime=regime(x[i]),
                    signal=float(pred[i, H.index(n)]) / 100,
                    stop=stop,
                    target=target,
                    index=int(i + 1),
                    last=int(end),
                )
            )
            i = end
        daily.append(dict(date=stamp(t[lo])[:10], net=cash - opening, equity=cash))
    from engine import save

    save(p / "trades.json", ledger)
    np.save(p / "bars.npy", np.column_stack((t, b)))
    wins = [r["net"] for r in ledger if r["net"] > 0]
    losses = [-r["net"] for r in ledger if r["net"] < 0]
    return dict(
        profitableDays=sum(int(d["net"] > 0) for d in daily),
        losingDays=sum(int(d["net"] < 0) for d in daily),
        flatDays=sum(int(d["net"] == 0) for d in daily),
        worstDay=min(d["net"] for d in daily),
        trades=len(ledger),
        wins=len(wins),
        losses=len(losses),
        winPct=100 * len(wins) / len(ledger) if ledger else None,
        gross=gross,
        costs=charges,
        net=cash - start,
        returnPct=100 * (cash / start - 1),
        drawdownPct=dd,
        profitFactor=sum(wins) / sum(losses) if losses else None,
        daily=daily,
        skipped=skipped,
    )
