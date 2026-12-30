"""Causal first-touch research. Forced daily samples are diagnostics only."""

import numpy as np
import evidence
import context_model as cm
import specialists as sp

PROFILES = [(10, 5), (10, 10), (15, 10), (20, 10), (10, 3), (15, 5), (20, 5)]
MIN_PROB = 0.70


def inputs(data, r, keys):
    x = np.column_stack([data[k][r] for k in keys]).astype(float)
    flags = np.column_stack([data["15.trend"][r], data["1.change.volatility"][r] > 0])
    return np.column_stack(
        [x, x[:, :12] * flags[:, 0, None], x[:, :12] * flags[:, 1, None]]
    )


def fit_head(x, y):
    if len(y) < 100 or min(y.sum(), len(y) - y.sum()) < 25:
        return [0.0] * x.shape[1] + [
            float(np.log((y.sum() + 1) / (len(y) - y.sum() + 1)))
        ]
    return sp.fit_binary(x, y)


def raw(x, heads):
    # One probability for a decisive move, then direction conditional on a move.
    move, up = sp.predict(x, heads).T
    return move[:, None] * np.column_stack([up, 1 - up])


def calibrated(p, rates, n, coef):
    smooth = (rates * n[:, None] + 80 * p) / (n[:, None] + 80)
    return np.column_stack(
        [
            sp.predict(np.column_stack([p[:, j], smooth[:, j]]), coef[j])
            for j in range(2)
        ]
    )


def score(data, r, model, book):
    _, n, rates = cm.lookup(data, r, book)
    x = inputs(data, r, model["keys"])
    if not np.isfinite(x).all():
        raise ValueError("Incomplete opportunity features")
    if "trees" in model:
        p = evidence.predict_trees(x, model["trees"])
    elif model.get("independent"):
        p = sp.predict(x, model["heads"])
    else:
        p = raw(x, model["heads"])
    return (
        calibrated(p, rates[:, model["tasks"]], n, model["calibration"]),
        n,
        rates[:, model["tasks"]],
    )


def qualify(p, n):
    return (
        (p.max(1) >= MIN_PROB)
        & (np.abs(p[:, 0] - p[:, 1]) >= 0.2)
        & (n >= cm.MIN_MATCHES)
    )


def select(minutes, p, n, horizon, cap, quota=0, threshold=None):
    clock = (minutes + 330) % 1440
    day = (minutes + 330) // 1440
    ok = (clock >= 560) & (clock < 905)
    selected = []
    if quota:
        # Research only. First candidate over a frozen threshold in each slot.
        # Stop looking ten minutes before a new slot to avoid overlapping labels.
        width = 345 // quota
        slot = (clock - 560) // width
        age = (clock - 560) % width
        eligible = (
            ok
            & (slot < quota)
            & (age <= width - 10)
            & ((p.max(1) >= threshold) | (age == width - 10))
        )
        ids = np.flatnonzero(eligible)
        groups = day[ids] * 3 + slot[ids]
        return ids[np.r_[True, np.diff(groups) != 0]] if len(ids) else ids
    last = -1
    until = -1
    for i in np.flatnonzero(ok & qualify(p, n)):
        if day[i] != last:
            last = day[i]
            used = 0
        if minutes[i] >= until and used < cap:
            selected.append(i)
            used += 1
            until = minutes[i] + horizon
    return np.asarray(selected, dtype=int)


def summary(minutes, p, truth, ix, days):
    dates = (minutes[ix] + 330) // 1440
    k = np.searchsorted(days, dates)
    picks = p[ix].argmax(1)
    hits = truth[ix, picks]
    count = np.bincount(k, minlength=len(days))
    wins = np.bincount(k, weights=hits, minlength=len(days))
    total = len(ix)
    lower = None
    if total and np.count_nonzero(count) >= 10:
        # Resample contiguous blocks of five trading sessions.
        rng = np.random.default_rng(2026)
        starts = rng.integers(len(days), size=(1500, (len(days) + 4) // 5))
        samples = ((starts[:, :, None] + np.arange(5)) % len(days)).reshape(1500, -1)[
            :, : len(days)
        ]
        denom = count[samples].sum(1)
        lower = float(
            np.quantile(wins[samples].sum(1) / np.maximum(denom, 1), 0.05) * 100
        )
    return dict(
        sessions=len(days),
        signals=total,
        zeroDays=int((count == 0).sum()),
        oneDayCount=int((count == 1).sum()),
        twoDayCount=int((count == 2).sum()),
        threeDayCount=int((count == 3).sum()),
        perDay=total / len(days),
        correct=int(hits.sum()),
        hitPct=float(100 * hits.mean()) if total else None,
        lower95Pct=lower,
        meanForecastPct=float(100 * p[ix].max(1).mean()) if total else None,
        callCount=int((picks == 0).sum()),
        putCount=int((picks == 1).sum()),
    )


def train(data, rows, t, y, book, end, mid, cal, cap, cpu=1, stop=10, compare=False):
    from points import TASKS

    keys = sp.BASE + [k for k in data if k.startswith("master.")]
    ix = sp.sample(np.arange(end))
    x = inputs(data, rows[ix], keys)
    r = rows[end:cal]
    z = inputs(data, r, keys)
    _, n, rates = cm.lookup(data, r, book)
    cut = mid - end
    minutes = t[rows[mid:cal]] + 1
    days = np.unique((minutes + 330) // 1440)
    candidates = []
    previous = []
    extra = [k for k in data if k.startswith("feed.")]
    expanded = (
        keys
        + [
            "range",
            "30.volatility",
            "60.trend",
            "60.momentum",
            "3.momentum",
            "10.trend",
        ]
        + extra
    )
    xt = inputs(data, rows[ix], expanded)
    zt = inputs(data, r, expanded)
    for target, h in PROFILES:
        tasks = [TASKS.index((d, target, h)) for d in (1, -1)]
        truth = y[ix][:, tasks]
        decisive = truth.sum(1) == 1
        heads = [
            fit_head(x, decisive.astype(float)),
            fit_head(x[decisive], truth[decisive, 0].astype(float)),
        ]
        trees = evidence.fit_trees(xt, truth, cpu)
        linear = [fit_head(x, col.astype(float)) for col in truth.T]
        for name, columns, payload, pair in [
            ("Legacy", keys, dict(heads=heads), raw(z, heads)),
            (
                "Independent logistic",
                keys,
                dict(heads=linear, independent=True),
                sp.predict(z, linear),
            ),
            (
                "Boosted trees",
                expanded,
                dict(trees=trees),
                evidence.predict_trees(zt, trees),
            ),
        ]:
            smooth = (rates[:, tasks] * n[:, None] + 80 * pair) / (n[:, None] + 80)
            coef = [
                fit_head(
                    np.column_stack([pair[:cut, j], smooth[:cut, j]]),
                    y[end:mid, k].astype(float),
                )
                for j, k in enumerate(tasks)
            ]
            p = calibrated(pair[cut:], rates[cut:][:, tasks], n[cut:], coef)
            dev = y[mid:cal][:, tasks]
            selected = select(minutes, p, n[cut:], h, cap)
            stats = summary(minutes, p, dev, selected, days)
            # The fallback score chooses a research candidate only, never relaxes the gate.
            reference = calibrated(pair[:cut], rates[:cut, tasks], n[:cut], coef)
            threshold = float(np.quantile(reference.max(1), 0.985))
            watch = select(minutes, p, n[cut:], h, cap, 1, threshold)
            observed = (
                float(dev[watch, p[watch].argmax(1)].mean()) if len(watch) else 0.0
            )
            reliable = (stats["lower95Pct"] or 0) >= 70
            rank = (
                reliable,
                (1 - stats["zeroDays"] / len(days)) if reliable else 0,
                stats["lower95Pct"] or 0,
                observed,
            )
            model = dict(
                version=2,
                keys=columns,
                tasks=tasks,
                **payload,
                calibration=coef,
                target=target,
                horizon=h,
                watchThreshold=threshold,
                cap=cap,
                developmentPassed=reliable,
            )
            if name == "Legacy":
                previous.append((rank, model))
                continue
            err = float(np.mean((p - dev) ** 2))
            base = float(np.mean((dev - truth.mean(0)) ** 2))
            model.update(
                family=name,
                devBrier=err,
                devBaseline=base,
                developmentPassed=bool(
                    reliable and err < base and stats["zeroDays"] == 0
                ),
            )
            candidates.append(
                (
                    (
                        model["developmentPassed"],
                        err < base,
                        rank[1],
                        rank[2],
                        base - err,
                        observed,
                    ),
                    model,
                )
            )
    chosen = max(candidates, key=lambda v: v[0])[1]
    if compare:
        return chosen, max(previous, key=lambda v: v[0])[1]
    return chosen


def evaluate(data, rows, t, b, y, model, book, fold, stop, groups=None):
    from verification import outcomes

    p, n, _ = score(data, rows, model, book)
    minutes = t[rows] + 1
    days = np.unique((minutes + 330) // 1440)
    h = model["horizon"]
    truth = y[:, model["tasks"]]
    delay = int(model.get("version", 1) >= 2)
    reports = []
    for quota in range(model["cap"] + 1):
        ix = select(minutes, p, n, h, model["cap"], quota, model["watchThreshold"])
        actual = truth
        if quota and delay:
            actual = np.zeros_like(truth)
            for j, d in enumerate((1, -1)):
                actual[ix, j] = (
                    outcomes(b, rows[ix] + 1, d, model["target"], h, stop)[0] == 0
                )
        reports.append(
            dict(
                window=fold,
                policy=f"Watch {quota}/day" if quota else "Qualified",
                target=model["target"],
                minutes=h,
                **summary(minutes, p, actual, ix, days),
            )
        )
        if not quota:
            chosen = ix
    details = []
    for quota, report in enumerate(reports):
        audit = select(minutes, p, n, h, model["cap"], quota, model["watchThreshold"])
        for j, d in enumerate((1, -1)):
            mask = audit[p[audit].argmax(1) == j]
            codes, elapsed, *_ = outcomes(
                b, rows[mask] + delay * int(quota > 0), d, model["target"], h, stop
            )
            for i, code, duration in zip(mask, codes, elapsed):
                details.append(
                    dict(
                        policy=report["policy"],
                        target=model["target"],
                        horizon=h,
                        minute=int(minutes[i]),
                        matches=int(n[i]),
                        side="CALL" if j == 0 else "PUT",
                        forecastPct=float(100 * p[i, j]),
                        entry=float(b[rows[i] + 1 + delay * int(quota > 0), 0]),
                        entryMinute=int(minutes[i]) + delay * int(quota > 0),
                        _index=i,
                        source=(
                            "Qualified"
                            if not quota
                            else (
                                "Scheduled"
                                if p[i].max() < model["watchThreshold"]
                                else "Threshold"
                            )
                        ),
                        outcome=["Target first", "Stop first", "Timeout", "Ambiguous"][
                            code
                        ],
                        elapsedMinutes=int(duration),
                    )
                )
    details.sort(key=lambda v: v["minute"])
    diagnostics = list(evidence.breakdown(data, rows, details, fold, book["median"]))
    if not delay:
        for item in details:
            item.pop("source")
            item.pop("entryMinute")
    if groups is not None:
        groups.extend(diagnostics)
    return reports, details, p, chosen
