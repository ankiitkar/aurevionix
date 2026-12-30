"""Historical research only. Freeze all choices before the final decile."""

from pathlib import Path
import hashlib
import numpy as np
from scipy.special import bdtrc
from master_rules import CAT, rules, agree_vote
from candle_study import aggregate
from engine import save


def summary(vals, days):
    if not len(vals):
        return dict(
            trades=0,
            days=0,
            netPct=0,
            winPct=None,
            expectancy=None,
            profitFactor=None,
            drawdownPct=0,
            p=1.0,
        )
    _, idx = np.unique(days, return_index=True)
    totals = np.add.reduceat(vals, idx)
    wins = int((totals > 0).sum())
    p = float(bdtrc(wins - 1, len(idx), 0.5)) if wins else 1.0
    eq = np.r_[0, vals.cumsum()]
    loss = -vals[vals < 0].sum()
    return dict(
        trades=len(vals),
        days=len(idx),
        netPct=eq[-1] / 100,
        winPct=100 * (vals > 0).mean(),
        expectancy=vals.mean(),
        profitFactor=vals[vals > 0].sum() / loss if loss else None,
        drawdownPct=max(np.maximum.accumulate(eq) - eq) / 100,
        p=p,
    )


def run(folder, t, b, peer, cfg, progress):
    dates = np.unique((t + 330) // 1440)
    split = dates[(len(dates) * np.arange(5, 10) // 10).astype(int)]
    fee = 2 * sum(cfg[k] for k in ("brokerage", "tax", "fees", "slip"))
    candidates = {}
    variants = []
    frames = {}
    tested = set()
    for n in (15, 5):
        progress(n)
        stamp, bars = aggregate(t, b, n)
        _, other = aggregate(t, peer, n)
        signals, trend = rules(stamp, bars, other[:, 3], n)
        if n == 15:
            ht, httrend = stamp, trend
        else:
            j = np.searchsorted(ht, stamp, side="right") - 1
            signals["4.15"] = agree_vote(trend, np.where(j >= 0, httrend[j], 0))
            signals["19.11"] = agree_vote(signals["2.2"], signals["4.15"])
        day = (stamp + 329) // 1440
        from master_models import learn

        signals.update(learn(bars, day, signals, fee, cfg.get("cpu", 1)))
        if "12.2" in signals:
            signals["11.9"] = signals["12.2"]
        for key in ("2.8", "3.6", "4.1", "7.5", "8.7"):
            for otherkey in ("1.30", "3.1", "5.10", "6.6"):
                signals["Pair " + key + " + " + otherkey] = agree_vote(
                    signals[key], signals[otherkey]
                )
        for name, r in cfg.get("lessons", {}).items():
            parts = [signals.get(k) for k, sign in r["when"]]
            if all(v is not None for v in parts):
                signals["User " + name] = r["side"] * np.logical_and.reduce(
                    [v == sign for v, (_, sign) in zip(parts, r["when"])]
                )
        day = (stamp + 329) // 1440
        frames[n] = (stamp, day, bars, trend)
        for key, v in signals.items():
            tested.add(key)
            for horizon in (1, 3):
                ix = np.flatnonzero(
                    (v[:-horizon] != 0) & (day[:-horizon] == day[horizon:])
                )
                if horizon > 1 and len(ix):
                    ix = ix[((stamp[ix] + 330) % 1440 - 555) // n % horizon == 1]
                vals = (bars[ix + horizon, 3] / bars[ix + 1, 0] - 1) * 1e4 * v[ix] - fee
                dates_i = day[ix]
                boundaries = np.searchsorted(dates_i, split)
                dev = summary(vals[: boundaries[0]], dates_i[: boundaries[0]])
                score = (
                    dev["expectancy"]
                    - 2 * vals[: boundaries[0]].std() / np.sqrt(dev["trades"])
                    if dev["days"] >= 20
                    else -1e9
                )
                folds = [
                    summary(vals[l:r], dates_i[l:r])
                    for l, r in zip(boundaries, boundaries[1:])
                ]
                row = dict(
                    id=key,
                    frame=n,
                    bars=horizon,
                    devPct=dev["netPct"],
                    **{f"fold{i + 1}Pct": a["netPct"] for i, a in enumerate(folds[:3])},
                    **folds[-1],
                )
                variants.append(row)
                if key not in candidates or candidates[key][0] < score:
                    candidates[key] = (
                        score,
                        row,
                        folds,
                        ix,
                        v[ix],
                        vals,
                        dates_i,
                        trend[ix],
                    )
    selected = []
    signals_by_time = {}
    seen = set()
    regimes = []
    for key, (score, row, folds, ix, side, vals, ds, tr) in candidates.items():
        row["adjustedP"] = min(1.0, row["p"] * len(variants) * 2)
        row["status"] = (
            "Insufficient"
            if min(x["days"] for x in folds) < 10 or row["days"] < 20 or score == -1e9
            else "Rejected"
            if score <= 0
            or row["adjustedP"] >= 0.05
            or min(x["netPct"] for x in folds) <= 0
            else "Verified"
        )
        selected.append(row)
        for z, label in enumerate(("Down", "Range", "Up"), -1):
            mask = (ds >= split[-2]) & (ds < split[-1]) & (tr == z)
            regimes.append(dict(id=key, regime=label, **summary(vals[mask], ds[mask])))
        if row["status"] != "Verified":
            continue
        stamps = frames[row["frame"]][0][ix]
        fingerprint = (
            stamps[ds < split[-1]].tobytes(),
            side[ds < split[-1]].astype(np.int8).tobytes(),
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        for minute, s in zip(stamps[ds >= split[-1]], side[ds >= split[-1]]):
            signals_by_time.setdefault(int(minute), []).append(
                (key, int(s), row["frame"] * row["bars"])
            )
    ts, day, base, _ = frames[5]
    decisions = []
    profit = []
    sessions = []
    until = 0
    lastday = None
    for j in np.flatnonzero(day >= split[-1]):
        if lastday != day[j]:
            lastday = day[j]
            count = 0
            balance = 0
            locked = False
        m = int(ts[j])
        votes = signals_by_time.get(m, [])
        groups = {}
        for key, s, horizon in votes:
            groups.setdefault(horizon, []).append((key, s))
        best = max(groups, key=lambda k: len(groups[k]), default=15)
        same = groups.get(best, [])
        direction = sum(s for _, s in same)
        reason = (
            "No verified signal"
            if not same
            else "Conflicting votes"
            if abs(direction) != len(same)
            else "Overlapping position"
            if m < until
            else "Session ending"
            if j + best // 5 >= len(day) or day[j + best // 5] != day[j]
            else "Verified rule agreement"
        )
        if (
            count >= cfg.get("calls", 5)
            or balance <= -100 * cfg.get("lossPct", 1)
            or balance >= 500
            or (locked and balance <= 200)
        ):
            reason = "Daily risk limit"
        signal = "WAIT"
        net = None
        if reason == "Verified rule agreement":
            signal = "LONG" if direction > 0 else "SHORT"
            until = m + best
            net = (base[j + best // 5, 3] / base[j + 1, 0] - 1) * 1e4 * np.sign(
                direction
            ) - fee
            if locked:
                net *= min(1.0, (balance - 200) / 10000)
            balance += net
            locked |= balance >= 200
            count += 1
            profit.append(net)
            sessions.append(day[j])
        if votes or day[j] == dates[-1]:
            decisions.append(
                dict(
                    minute=m,
                    signal=signal,
                    reason=reason,
                    horizon=best,
                    contributors=[k for k, s in same],
                    net=net,
                )
            )
    for name in cfg.get("lessons", {}):
        if "User " + name not in tested:
            selected.append(
                dict(id="User " + name, status="Blocked · unavailable dependency")
            )
    report = [
        dict(
            id=k,
            name=v["name"],
            category=v["category"],
            state="Tested" if k in tested else dependency(k),
        )
        for k, v in CAT.items()
    ]
    for name, data in dict(
        registry=report,
        screen=selected,
        variants=variants,
        contexts=regimes,
        master=decisions,
    ).items():
        save(folder / (name + ".json"), data)
    return dict(
        tested=len(tested),
        verified=len(seen),
        variants=len(variants),
        split=split.tolist(),
        digest=hashlib.sha256(
            Path(__file__).with_name("master_rules.py").read_bytes()
        ).hexdigest(),
        **summary(np.asarray(profit), np.asarray(sessions)),
    )


def dependency(k):
    g = int(k.split(".")[0])
    if g == 15 or k == "6.5":
        return "Requires traded volume"
    if g == 16:
        return "Requires historical derivatives and margin model"
    if g == 17:
        return "Requires ticks or order book"
    if g == 18 or k in ("7.19", "19.7", "19.15", "19.16", "14.17"):
        return "Requires external data"
    if g == 12:
        return "Model method · no standalone rule"
    if g == 20:
        return "Risk policy · no standalone rule"
    return "Not implemented"
