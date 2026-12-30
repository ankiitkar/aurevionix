from candle_book import BOOK, FRAMES, signals, lag
from engine import save
import numpy as np
import talib as ta
from sklearn.cluster import MiniBatchKMeans
from scipy.stats import binomtest
from sklearn.linear_model import LogisticRegression
import lightgbm as gb
from market import check


def aggregate(t, b, n):
    offset = (t + 330) % 1440 - 555
    ix = np.flatnonzero((offset >= 0) & (offset < 375) & (offset % n == n - 1))
    ix = ix[(ix >= n - 1) & (offset[ix] >= n - 1)]
    ix = ix[t[ix] - t[ix - n + 1] == n - 1]
    high = ta.MAX(b[:, 1], n)[ix] if n > 1 else b[ix, 1]
    low = ta.MIN(b[:, 2], n)[ix] if n > 1 else b[ix, 2]
    return t[ix] + 1, np.column_stack((b[ix - n + 1, 0], high, low, b[ix, 3]))


def describe(n, t, b, raw, a, x, cut, fee):
    day = (t + 329) // 1440
    o, h, l, c = b.T
    out = []
    events = {**a}
    for k, v in raw.items():
        for sign in (1, -1):
            if (v * sign > 0).any():
                events[k + ("+" if sign > 0 else "-")] = v * sign > 0
    prior = {i: lag(x["trend"], i) for i in range(1, 6)}
    preferred = {}
    for step in (1, 3, 6):
        j = np.arange(len(t) - step)
        dev = j[
            (day[j + step] < cut) & ((day[j] == day[j + step]) if n < 375 else True)
        ]
        j = j[(day[j] >= cut) & ((day[j] == day[j + step]) if n < 375 else True)]
        if not len(j):
            continue
        entry = o[j + 1]
        ret = (c[j + step] / entry - 1) * 1e4
        peak = ((ta.MAX(h, step) if step > 1 else h)[j + step] / entry - 1) * 1e4
        trough = ((ta.MIN(l, step) if step > 1 else l)[j + step] / entry - 1) * 1e4
        for k, v in events.items():
            indices = np.flatnonzero(v[j])
            if not len(indices):
                continue
            d = BOOK.get(k[:-1], {})
            side = {
                "Up": 1,
                "Down": -1,
                "Neutral": 0,
                "Signed": 1 if k.endswith("+") else -1,
            }.get(d.get("direction"), 0)
            if k in [
                "HammerSupport",
                "EngulfUp",
                "Morning",
                "PinUp",
                "Breakout",
                "TweezerBottom",
                "SweepLow",
            ]:
                side = 1
            if k in [
                "ShootingResistance",
                "EngulfDown",
                "Evening",
                "PinDown",
                "Breakdown",
                "TweezerTop",
                "SweepHigh",
            ]:
                side = -1
            if side:
                sample = dev[v[dev] != 0]
                if len(sample) >= 30 and len(np.unique(day[sample])) >= 15:
                    net = side * (c[sample + step] / o[sample + 1] - 1) * 1e4 - fee
                    score = net.mean() - 1.96 * net.std() / np.sqrt(len(net))
                    if score > preferred.get(k, (0, 0))[0]:
                        preferred[k] = (score, step)
            for label, ix in [("All", indices)] + (
                [
                    (name, indices[prior[d.get("bars", 1)][j[indices]] == q])
                    for q, name in enumerate(["Down", "Range", "Up"], -1)
                ]
                if step == 3
                else []
            ):
                if not len(ix):
                    continue
                f = j[ix]
                r = ret[ix]
                u = peak[ix]
                w = trough[ix]
                row = dict(
                    frame=n,
                    event=k,
                    bars=step,
                    context=label,
                    count=len(ix),
                    up=100 * np.mean(r > fee),
                    down=100 * np.mean(r < -fee),
                    flat=100 * np.mean(abs(r) <= fee),
                    mean=r.mean(),
                    maxUp=u.mean(),
                    maxDown=w.mean(),
                    body=x["body"][f].mean(),
                    upper=x["upper"][f].mean(),
                    lower=x["lower"][f].mean(),
                )
                if side:
                    ok = r * side > fee
                    confirm = c[f + 1] > h[f] if side > 0 else c[f + 1] < l[f]
                    fail = (
                        w * entry[ix] / 1e4 + entry[ix] < l[f]
                        if side > 0
                        else u * entry[ix] / 1e4 + entry[ix] > h[f]
                    )
                    row.update(
                        success=100 * ok.mean(),
                        failure=100 * (~ok).mean(),
                        confirmed=int(confirm.sum()),
                        falseConfirmed=int((confirm & ~ok).sum()),
                        invalidated=int(fail.sum()),
                        net=(side * r - fee).mean(),
                        mfe=(u if side > 0 else -w).mean(),
                        mae=(-w if side > 0 else u).mean(),
                        weakFailures=int((~ok & (abs(x["momentum"][f]) < 0.5)).sum()),
                        volatileFailures=int((~ok & a["Expansion"][f]).sum()),
                        conflicts=int((~ok & (x["higher"][f] * side < 0)).sum()),
                    )
                out.append(row)
    for row in out:
        row["preferredBars"] = preferred.get(row["event"], (None, None))[1]
    return out


def evidence(mask, y, day, cut, side, fee, tests):
    out = []
    for ix in (day < cut, day >= cut):
        take = ix & mask
        vals = y[take] * side - fee
        sessions = day[take]
        _, idx = np.unique(sessions, return_index=True)
        daily = (
            np.add.reduceat(vals, idx) / np.diff(np.r_[idx, len(vals)])
            if len(idx)
            else []
        )
        p = (
            binomtest(
                int((np.array(daily) > 0).sum()), len(idx), alternative="greater"
            ).pvalue
            if len(idx)
            else 1.0
        )
        out.append(
            dict(
                count=len(vals),
                days=len(idx),
                net=vals.mean() if len(vals) else None,
                p=min(1.0, tests * p),
            )
        )
    status = (
        "Research"
        if min(v["days"] for v in out) < 20
        else "Accepted"
        if all(v["net"] > 0 and v["p"] < 0.05 for v in out)
        else "Rejected"
    )
    return dict(status=status, development=out[0], test=out[1])


def build(t, b, cut, fee, rules, progress, centers=None, peer=None):
    frames = {n: aggregate(t, b, n) for n in FRAMES}
    times, base = frames[5]
    day = (times + 329) // 1440
    data = {}
    reports = []
    events = {}
    for i, n in enumerate(FRAMES):
        progress(i * 6, f"Recognizing {n if n < 375 else 'daily'} bars")
        stamp, ohlc = frames[n]
        raw, a, x = signals(ohlc)
        ht, hb = frames[FRAMES[min(7, i + 1)]]
        htix = np.searchsorted(ht, stamp, side="right") - 1
        x["higher"] = np.where(htix >= 5, np.sign(hb[htix, 3] - hb[htix - 5, 3]), 0)
        a["EngulfUp"] &= lag(x["higher"]) > 0
        a["EngulfDown"] &= lag(x["higher"]) < 0
        if centers is None:
            reports.extend(describe(n, stamp, ohlc, raw, a, x, cut, fee))
        last = np.searchsorted(stamp, times, side="right") - 1
        for k, v in x.items():
            data[f"{n}.{k}"] = np.where(last >= 0, v[last], np.nan)
        for k, v in raw.items():
            data[f"{n}.{k}"] = np.where(last >= 0, np.sign(v[last]), 0).astype(np.int8)
        for k, v in a.items():
            if n == 5:
                data[k] = v
        votes = np.zeros(len(times), dtype=np.int16)
        for k, d in BOOK.items():
            if d["direction"] == "Neutral":
                continue
            signal = data[f"{n}.{k}"]
            votes += (
                signal
                if d["direction"] == "Signed"
                else (signal != 0) * (1 if d["direction"] == "Up" else -1)
            )
        data[f"{n}.votes"] = votes
        if n == 5:
            events = {**raw, **a}
            data["pairCount"] = sum((v != 0).astype(int) for v in raw.values())
            for k, v in rules.items():
                data["manual:" + k] = np.logical_and.reduce(
                    [events[key] * sign > 0 for key, sign in v["conditions"]]
                )
    if peer is not None:
        pt, pb = aggregate(*peer, 5)
        check(np.array_equal(pt, times), "Paired index timestamps differ")
        data["peerMove"] = pb[:, 3] / pb[:, 0] - 1
        data["relativeMove"] = base[:, 3] / base[:, 0] - 1 - data["peerMove"]
    seq = np.column_stack(
        [
            lag(data["5." + k], j)
            for j in range(4)
            for k in ["body", "upper", "lower", "momentum"]
        ]
    )
    seq = np.nan_to_num(seq).clip(-6, 6)
    if centers is None:
        train = seq[day < np.unique(day)[int(0.5 * len(np.unique(day)))]]
        centers = (
            MiniBatchKMeans(12, random_state=41, n_init=3).fit(train).cluster_centers_
        )
    clusters = np.argmin(
        np.column_stack([np.sum((seq - center) ** 2, axis=1) for center in centers]),
        axis=1,
    )
    for i in range(len(centers)):
        data[f"sequence:{i}"] = clusters == i
    return times, base, day, data, reports, centers, events


def metrics(y, probs, returns, fee, days, cfg, means):
    predicted = probs.argmax(1)
    direction = predicted - 1
    direction[(probs @ means) * direction <= fee] = 0
    trades = []
    daily = []
    equity = peak = 1.0
    dd = 0
    for d in np.unique(days):
        start = equity
        count = 0
        locked = False
        for j in np.flatnonzero(days == d):
            if (
                count >= cfg["calls"]
                or equity <= start * (1 - cfg["lossPct"] / 100)
                or equity >= start * 1.05
            ):
                break
            if not direction[j] or probs[j, predicted[j]] < 0.55:
                continue
            budget = equity - start * 1.02 if locked else equity
            if budget <= 0:
                break
            size = min(equity, budget)
            pnl = size * (direction[j] * returns[j] - fee) / 10000
            equity += pnl
            trades.append(pnl)
            count += 1
            locked |= equity >= start * 1.02
            peak = max(peak, equity)
            dd = max(dd, 1 - equity / peak)
        daily.append(
            dict(
                day=int(d),
                netPct=100 * (equity / start - 1),
                trades=count,
                protected=bool(locked),
                breach=bool(locked and equity < start * 1.02),
            )
        )
    values = np.array(trades)
    return dict(
        count=len(y),
        accuracy=100 * np.mean(predicted == y),
        baseline=100 * np.mean(y == 1),
        brier=np.mean(((probs - np.eye(3)[y]) ** 2).sum(1)),
        trades=len(values),
        winPct=100 * np.mean(values > 0) if len(values) else None,
        netPct=100 * (equity - 1),
        expectancyPct=100 * values.mean() if len(values) else None,
        drawdownPct=100 * dd,
        profitFactor=values[values > 0].sum() / -values[values < 0].sum()
        if (values < 0).any()
        else None,
        daily=daily,
    )


def fit(p, t, b, peer, cfg, progress):
    dates = np.unique((t + 330) // 1440)
    check(
        len(dates) >= 100,
        "Select at least 100 complete sessions for chronological validation",
    )
    a, bound, cal, cut = dates[[int(len(dates) * x) for x in (0.5, 0.6, 0.7, 0.8)]]
    fee = 2 * sum(cfg[k] for k in ("tax", "fees", "slip", "brokerage"))
    rules = cfg["rules"]
    times, base, day, data, report, centers, events = build(
        t, b, cut, fee, rules, progress, peer=peer
    )
    names = list(data)

    rows = np.flatnonzero((day == np.roll(day, -3)) & (np.arange(len(day)) % 3 == 0))
    rows = rows[rows < len(day) - 3]
    days = day[rows]

    r = 1e4 * (base[rows + 3, 3] / base[rows + 1, 0] - 1)
    y = np.where(r > fee, 2, np.where(r < -fee, 0, 1))
    progress(55, "Testing learned sequences and manual rules")
    studies = {}
    for k in names:
        if k.startswith(("manual:", "sequence:")):
            mask = data[k][rows].astype(bool)
            sample = r[mask & (days < a)]
            side = (
                rules[k[7:]]["side"]
                if k.startswith("manual:")
                else (1 if len(sample) and sample.mean() > 0 else -1)
            )
            subset = (days < a) | (days >= cut)
            studies[k] = dict(
                side=side,
                **evidence(
                    mask[subset],
                    r[subset],
                    days[subset],
                    cut,
                    side,
                    fee,
                    12 + len(rules),
                ),
            )
    excluded = []
    for k, study in studies.items():
        if (
            study["development"]["days"] < 20
            or study["development"]["p"] >= 0.05
            or study["development"]["net"] <= 0
        ):
            excluded.append(k)
    names = [k for k in names if k not in excluded]
    x = np.column_stack([data[k][rows] for k in names]).astype("float32")
    folds = []
    for i, (lo, hi) in enumerate([(a, bound), (bound, cal), (cal, cut)]):
        progress(60 + i * 10, "Walk-forward fit " + str(i + 1))
        train = days < lo
        val = (days >= lo) & (days < hi)
        check(
            len(np.unique(y[train])) == 3 and len(np.unique(y[val])) == 3,
            "Need all three movement classes. Check history and costs.",
        )
        majority = int(np.bincount(y[train]).argmax())
        model = gb.train(
            dict(
                objective="multiclass",
                num_class=3,
                num_leaves=9,
                min_data_in_leaf=70,
                num_threads=cfg["cpu"],
                learning_rate=0.07,
                verbosity=-1,
                seed=42,
            ),
            gb.Dataset(x[train], label=y[train]),
            num_boost_round=40,
        )

        def raw(v):
            return model.predict(v, raw_score=True, num_threads=cfg["cpu"])

        folds.append(
            dict(
                trainAccuracy=100 * np.mean(raw(x[train]).argmax(1) == y[train]),
                accuracy=100 * np.mean(raw(x[val]).argmax(1) == y[val]),
                baseline=100 * np.mean(y[val] == majority),
            )
        )
    classifier = LogisticRegression(max_iter=500).fit(raw(x[val]), y[val])
    test = days >= cut
    prob = classifier.predict_proba(raw(x[test]))
    means = [float(r[train & (y == k)].mean()) for k in range(3)]
    score = metrics(y[test], prob, r[test], fee, days[test], cfg, means)
    score["baseline"] = 100 * np.mean(y[test] == majority)
    progress(92, "Verifying model and held-out predictions")
    model.save_model(str(p / "model.txt"))
    meta = dict(
        schema=1,
        frames=FRAMES,
        horizonMinutes=15,
        intervalMinutes=5,
        sequenceSeed=41,
        features=names,
        centers=centers.tolist(),
        rules=rules,
        coef=classifier.coef_.tolist(),
        intercept=classifier.intercept_.tolist(),
        means=means,
        fee=fee,
        cut=int(cut),
    )
    save(p / "model.json", meta)
    check(np.allclose(prob, infer(p, meta, x[test])), "Model reload mismatch")
    predictions = []
    for j, q in zip(rows[test], prob):
        predictions.append(
            dict(
                **explain(j, q, data, events, meta, times),
                actual=float((base[j + 3, 3] / base[j + 1, 0] - 1) * 1e4),
            )
        )
    regimes = {}
    trend = data["5.trend"][rows[test]]
    for k, label in [(-1, "Down"), (0, "Range"), (1, "Up")]:
        mask = trend == k
        if mask.any():
            regimes[label] = dict(
                samples=int(mask.sum()),
                accuracy=100 * np.mean(prob[mask].argmax(1) == y[test][mask]),
            )
    save(p / "patterns.json", report)
    save(p / "studies.json", studies)
    save(p / "decisions.json", predictions)
    save(p / "daily.json", score.pop("daily"))
    return dict(
        score=score,
        folds=folds,
        regimes=regimes,
        firstTest=int(cut),
        last=int(dates[-1]),
        sessions=len(dates),
        unverifiedFeatures=[
            k
            for k, study in studies.items()
            if k in names and study["status"] != "Accepted"
        ],
        overfit=bool(folds[-1]["trainAccuracy"] - folds[-1]["accuracy"] > 10),
    )


def infer(p, meta, x):
    logits = (
        gb.Booster(model_file=str(p / "model.txt")).predict(
            x, raw_score=True, num_threads=1
        )
        @ np.array(meta["coef"]).T
        + meta["intercept"]
    )
    exp = np.exp(logits - logits.max(1, keepdims=True))
    return exp / exp.sum(1, keepdims=True)


def explain(j, q, data, events, meta, times):
    side = int(q.argmax()) - 1
    move = float(q @ meta["means"])
    threshold = meta["fee"]
    reason = (
        "Sideways forecast"
        if not side
        else "Confidence below 55%"
        if max(q) < 0.55
        else "Estimated move below costs"
        if move * side <= threshold
        else "Directional probability and cost filters passed"
    )
    patterns = [k for k, v in events.items() if v[j]]
    votes = {str(n): int(data[str(n) + ".votes"][j]) for n in FRAMES}
    return dict(
        minute=int(times[j]),
        signal=("LONG" if side > 0 else "SHORT")
        if reason.startswith("Directional")
        else "WAIT",
        direction=["Down", "Sideways", "Up"][side + 1],
        confidence=100 * max(q),
        movement=move,
        reason=reason,
        patterns=patterns,
        supporting=[k for k, v in votes.items() if v * side > 0],
        conflicting=[k for k, v in votes.items() if v * side < 0],
        risk=-meta["means"][0 if side >= 0 else 2] * (1 if side >= 0 else -1),
        reward=meta["means"][2] if side >= 0 else -meta["means"][0],
    )
