"""Forecast point barriers from information available at the last minute close."""

import context_model as cm
import opportunity
import evidence
import ctypes as ct
import sys
from functools import lru_cache
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from scipy.special import expit
from candle_study import aggregate
from candle_book import signals, FRAMES
from engine import save, read
from market import check

TASKS = [(d, t, h) for d in (1, -1) for t in (10, 15, 20) for h in (1, 3, 5, 10)]
PRIMARY = [TASKS.index((d, 10, 5)) for d in (1, -1)]
LIB = (
    Path(__file__).resolve().parents[1]
    / "trading-engine"
    / "target"
    / "release"
    / {"win32": "avx_points.dll", "darwin": "libavx_points.dylib"}.get(
        sys.platform, "libavx_points.so"
    )
)


@lru_cache
def native():
    dll = ct.CDLL(str(LIB))
    dll.stop_level.argtypes = [ct.c_double, ct.c_double, ct.c_int, ct.c_double]
    dll.stop_level.restype = ct.c_double
    ptr = np.ctypeslib.ndpointer(np.float64, flags="C_CONTIGUOUS")
    dll.forecast.argtypes = [ct.c_size_t, ptr, ptr, ptr]
    dll.forecast.restype = None
    return dll


def score(x, w):
    x = np.ascontiguousarray(x, dtype=float)
    w = np.ascontiguousarray(w, dtype=float)
    check(
        x.ndim == 1 and w.shape == (24, len(x) + 1) and np.isfinite(x).all(),
        "Invalid point model input",
    )
    out = np.empty(24)
    native().forecast(len(x), x, w, out)
    check(np.isfinite(out).all(), "Invalid probabilities")
    return out


def features(t, b, peer):
    close = b[:, 3]
    data = {}
    for n in FRAMES:
        stamp, bars = aggregate(t, b, n)
        raw, actions, ctx = signals(bars)
        idx = np.searchsorted(stamp, t + 1, side="right") - 1
        for key, values in ctx.items():
            data[f"{n}.{key}"] = np.where(idx >= 0, values[idx], np.nan).astype("f")
        for key, values in raw.items():
            data[f"{n}.{key}"] = np.where(idx >= 0, np.sign(values[idx]), 0).astype("b")
        if n == 1:
            for key, v in actions.items():
                data[key] = v.astype("b")
    for h in (1, 3, 5, 10, 20):
        for name, c in (("index", close), ("peer", peer[:, 3])):
            data[f"{name}.{h}"] = np.r_[
                np.full(h, np.nan), 1e4 * (c[h:] / c[:-h] - 1)
            ].astype("f")
    data["range"] = (b[:, 1] - b[:, 2]).astype("f")
    data["clock"] = ((t + 330) % 1440).astype("f")
    cm.enrich(data, t, b, peer)
    return data


def labels(b, rows, stop):
    # Decision after rows, entry at the next open. Both boundaries in a minute count as failure.
    entry = b[rows + 1, 0]
    result = np.zeros((len(rows), 24), dtype="f")
    for d in (1, -1):
        bad = np.full(len(rows), 11)
        good = {p: bad.copy() for p in (10, 15, 20)}
        for k in range(1, 11):
            high, low = b[rows + k, 1:3].T
            fav, adv = (
                (high - entry, entry - low) if d == 1 else (entry - low, high - entry)
            )
            bad = np.where((bad == 11) & (adv >= stop), k, bad)
            for p in good:
                good[p] = np.where((good[p] == 11) & (fav >= p), k, good[p])
                if k in (1, 3, 5, 10):
                    result[:, TASKS.index((d, p, k))] = (good[p] <= k) & (good[p] < bad)
    return result


def choose(q):
    up, down = q[PRIMARY]
    return (
        (1 if up > down else -1)
        if max(up, down) >= 0.65 and abs(up - down) >= 0.2
        else 0
    )


def replay(rows, prob, t, b, cfg, stop, policy, counts, selected=None):
    ledger = []
    blocked = -1
    day = None
    for j, q, matches in zip(rows, prob, counts):
        d = (
            selected.get(j, 0)
            if selected is not None
            else cm.decision(q[PRIMARY], policy, matches, cm.MIN_MATCHES)[0]
        )
        if not d or j < blocked:
            continue
        m = int(t[j] + 1)
        if not 560 <= (m + 330) % 1440 < 905 or abs(b[j + 1, 0] - b[j, 3]) >= 5:
            continue
        if day != (m + 330) // 1440:
            day = (m + 330) // 1440
            count = 0
        if count >= cfg["calls"]:
            continue
        count += 1
        start = j + 1
        entry = best = b[start, 0]
        level = entry - d * stop
        for k in range(start, min(start + 375, len(t))):
            o, h, l, c = b[k]
            exit_price = c
            reason = "Close"
            if (int(t[k]) + 330) % 1440 >= 920:
                exit_price = o
                break
            adverse = l if d > 0 else h
            if d * (adverse - level) <= 0:
                exit_price = o if d * (o - level) < 0 else level
                reason = "Initial" if d * (level - entry) < 0 else "Trail"
                break
            best = max(best, h) if d > 0 else min(best, l)
            level = native().stop_level(entry, best, d, stop)
            # Assume an intrabar reversal when the new stop is also touched.
            if d * (adverse - level) <= 0:
                exit_price = level
                reason = "Same-bar trail"
                break
        blocked = k
        ledger.append(
            dict(
                minute=m,
                exitMinute=int(t[k]),
                side="CE" if d > 0 else "PE",
                entry=entry,
                exit=exit_price,
                reason=reason,
                points=d * (exit_price - entry),
            )
        )
    return ledger


def fit(folder, t, b, peer, cfg, progress):
    from threadpoolctl import threadpool_limits

    stop = cfg.get("pointStop", 10)
    days = (t + 330) // 1440
    dates = np.unique(days)
    bounds = dates[[int(len(dates) * f) for f in (0.5, 0.6, 0.7, 0.8)]]
    progress(0, "Building closed-minute features")
    data = features(t, b, peer)
    valid = (np.roll(t, -10) == t + 10) & (days == np.roll(days, -10))
    for v in data.values():
        valid &= np.isfinite(v)
    rows = np.flatnonzero(valid)
    check(len(rows) > 1000, "Insufficient shared point history")
    names = list(data)
    y = labels(b, rows, stop)
    feed, source = evidence.snapshots(
        folder.parent.parent, cfg.get("target"), t[rows] + 1
    )
    enriched = data.copy()
    for key, v in feed.items():
        enriched[key] = np.full(len(t), np.nan)
        enriched[key][rows] = v
    diagnostics = []
    comparison = []

    # Accumulate sufficient statistics in chunks. No full minute-by-feature matrix.
    def matrix(ix):
        return np.column_stack(
            [v[rows[ix]] for v in data.values()] + [np.ones(len(ix))]
        )

    previousReview = []
    if cfg.get("previous"):
        previous = folder.parent.parent / cfg["previous"]
        previousModel = previous / "0"
        if (previousModel / "pointModel.json").exists():
            previousDay = read(previous / "result.json")["indices"][0]["last"]
            fresh = days[rows] > previousDay
            oldStop = read(previousModel / "pointModel.json")["stop"]
            previousReview = cm.forward_review(
                previousModel,
                data,
                rows[fresh],
                labels(b, rows[fresh], oldStop),
                PRIMARY,
                cfg["cpu"],
            )
    split = np.searchsorted(days[rows], bounds)
    g = np.zeros((len(names) + 1,) * 2)
    xy = np.zeros((len(names) + 1, 24))
    prev = 0
    folds = []
    comparisons = []
    import specialists

    expertReports = []
    opportunities = []
    dailyTests = []
    qualified = []
    dailyPass = True
    with threadpool_limits(limits=cfg["cpu"]):
        for i, (end, cal, test) in enumerate(
            zip(split, split[1:], list(split[2:]) + [len(rows)])
        ):
            progress(20 + i * 25, "Point validation fold " + str(i + 1))
            check(prev < end < cal < test, "Invalid walk-forward split")
            for lo in range(prev, end, 4096):
                ix = np.arange(lo, min(lo + 4096, end))
                x = matrix(ix)
                g += x.T @ x
                xy += x.T @ y[ix]
            prev = end
            reg = np.maximum(np.diag(g) - g[-1] ** 2 / end, 1.0) * 0.02
            reg[-1] = 0
            w = np.linalg.solve(g + np.diag(reg), xy)

            def project(a, z):
                return np.vstack(
                    [
                        matrix(np.arange(k, min(k + 4096, z))) @ w
                        for k in range(a, z, 4096)
                    ]
                )

            middleDay = (days[rows[end]] + days[rows[cal]]) // 2
            mid = np.searchsorted(days[rows], middleDay)
            check(end < mid < cal, "Insufficient calibration days")
            pred = project(end, mid)
            for j in range(24):
                label = y[end:mid, j]
                if label.min() == label.max():
                    w[:, j] = 0
                    w[-1, j] = np.log(
                        (label.sum() + 1) / (len(label) - label.sum() + 1)
                    )
                else:
                    lr = LogisticRegression(C=10).fit(pred[:, j, None], label)
                    w[:, j] *= lr.coef_[0, 0]
                    w[-1, j] += lr.intercept_[0]
            allq = expit(project(end, test))
            progress(32 + i * 25, f"Training specialists and Master AI · window {i+1}")
            stack, details = specialists.train(
                data, rows, t, b, y, end, mid, cal, test, PRIMARY
            )
            expertReports.extend(dict(fold=i + 1, **r) for r in details)
            context, ids, counts, rates, ranking = cm.compare(
                data,
                rows,
                y,
                end,
                mid,
                cal,
                test,
                PRIMARY,
                allq,
                cfg["cpu"],
                folder if i == 2 else None,
                stack,
            )
            comparisons.extend(
                dict(
                    fold=i + 1, model=k, selectionBrier=v, selected=k == context["name"]
                )
                for k, v in ranking.items()
            )
            policy = specialists.POLICY
            context["policy"] = policy
            q = allq[cal - end :]
            counts = counts[cal - end :]
            rates = rates[cal - end :]
            ids = ids[cal - end :]
            decisions = [
                cm.decision(v[PRIMARY], policy, n, cm.MIN_MATCHES)
                for v, n in zip(q, counts)
            ]
            truth = y[cal:test]
            opportunities.append(
                dict(
                    fold=i + 1,
                    **specialists.frequency(
                        t,
                        rows[cal:test],
                        q,
                        truth,
                        PRIMARY,
                        counts,
                        cm.MIN_MATCHES,
                        cfg["calls"],
                    ),
                )
            )
            progress(
                39 + i * 25, "Validating daily opportunities · window " + str(i + 1)
            )
            cap = min(3, cfg["calls"])
            candidate, old = opportunity.train(
                enriched,
                rows,
                t,
                y,
                context["book"],
                end,
                mid,
                cal,
                cap,
                cfg["cpu"],
                stop,
                True,
            )
            if "trees" in candidate and feed:
                candidate["external"] = source["fields"]
            testRows = rows[cal:test]
            reports, details, pair, chosen = opportunity.evaluate(
                enriched,
                testRows,
                t,
                b,
                truth,
                candidate,
                context["book"],
                i + 1,
                stop,
                diagnostics,
            )
            for variant in (old, candidate):
                pp, nn, _ = opportunity.score(
                    enriched, testRows, variant, context["book"]
                )
                targets = variant["tasks"]
                actual = truth[:, targets]
                selected = opportunity.select(
                    t[testRows] + 1, pp, nn, variant["horizon"], cap
                )
                stats = opportunity.summary(
                    t[testRows] + 1, pp, actual, selected, np.unique(days[testRows])
                )
                error = float(np.mean((pp - actual) ** 2))
                baseline = float(np.mean((actual - y[:end, targets].mean(0)) ** 2))
                comparison.append(
                    dict(
                        window=i + 1,
                        model=variant.get("family", "Previous two-stage"),
                        target=variant["target"],
                        minutes=variant["horizon"],
                        signals=stats["signals"],
                        hitPct=stats["hitPct"],
                        coveragePct=100 * (1 - stats["zeroDays"] / stats["sessions"]),
                        brier=error,
                        baselineBrier=baseline,
                        external=variant.get("external", []),
                    )
                )
            sideMap = {
                int(testRows[k]): 1 if pair[k, 0] > pair[k, 1] else -1 for k in chosen
            }
            trials = replay(testRows, q, t, b, cfg, stop, policy, counts, sideMap)
            dailyGain = dict.fromkeys(np.unique(days[testRows]), 0.0)
            for trade in trials:
                dailyGain[(trade["minute"] + 330) // 1440] += trade["points"]
            gain = np.asarray(list(dailyGain.values()))
            bound = (
                float(gain.mean() - 1.96 * gain.std(ddof=1) / np.sqrt(len(gain)))
                if len(gain) > 1
                else 0.0
            )
            row = reports[0]
            row.update(
                replays=len(trials),
                grossPoints=float(gain.sum()),
                lowerDailyPoints=bound,
                developmentPassed=candidate["developmentPassed"],
            )
            row["passed"] = bool(
                candidate["developmentPassed"]
                and error < baseline
                and row["zeroDays"] == 0
                and (row["lower95Pct"] or 0) >= 70
                and len(trials) >= 30
                and bound > 0
            )
            dailyPass = dailyPass and row["passed"]
            dailyTests.extend(reports)
            qualified.extend(dict(window=i + 1, **d) for d in details)
            base = y[:end].mean(0)
            loss = np.mean((q - truth) ** 2, 0)
            ref = np.mean((base - truth) ** 2, 0)
            ledger = replay(rows[cal:test], q, t, b, cfg, stop, policy, counts)
            pnl = np.array([r["points"] for r in ledger])
            sessions = np.unique(days[rows[cal:test]])
            daily = dict.fromkeys(sessions, 0.0)
            for r in ledger:
                daily[(r["minute"] + 330) // 1440] += r["points"]
            vals = np.array(list(daily.values()))
            lower = vals.mean() - 1.96 * vals.std(ddof=1) / np.sqrt(len(vals))
            folds.append(
                dict(
                    start=int(sessions[0]),
                    end=int(sessions[-1]),
                    model=context["name"],
                    thresholdPct=100 * policy[0],
                    leadPct=100 * policy[1],
                    trades=len(pnl),
                    grossPoints=float(pnl.sum()),
                    winPct=float(100 * np.mean(pnl > 0)) if len(pnl) else None,
                    lowerDailyPoints=float(lower),
                    brier=float(loss[PRIMARY].mean()),
                    baselineBrier=float(ref[PRIMARY].mean()),
                )
            )
    report = [
        dict(
            side="CE" if d > 0 else "PE",
            target=p,
            horizon=h,
            samples=len(q),
            observedPct=100 * truth[:, j].mean(),
            meanForecastPct=100 * q[:, j].mean(),
            brier=loss[j],
            baselineBrier=ref[j],
        )
        for j, (d, p, h) in enumerate(TASKS)
    ]
    auditRows = qualified
    qualified = [v for v in auditRows if v["policy"] == "Qualified"]
    dailyPass = bool(dailyPass and len(qualified) >= 300)
    candidate["approved"] = dailyPass
    save(folder / "dailySignals.json", auditRows[::-1])
    save(
        folder / "pointModel.json",
        dict(
            schema=3,
            opportunity=candidate,
            context=context,
            features=names,
            weights=w.T.tolist(),
            tasks=TASKS,
            stop=stop,
        ),
    )
    stored = read(folder / "pointModel.json")
    check(
        np.allclose(
            opportunity.score(
                enriched, testRows[:10], stored["opportunity"], context["book"]
            )[0],
            pair[:10],
            atol=1e-7,
        ),
        "Opportunity model reload failed",
    )
    probe = score(matrix([cal])[0, :-1], stored["weights"])
    cm.live(
        folder,
        {k: v[rows[cal] : rows[cal] + 1] for k, v in data.items()},
        stored,
        probe,
        PRIMARY,
    )
    check(np.allclose(probe, q[0], atol=1e-6), "Saved point forecast mismatch")
    save(folder / "pointTrades.json", ledger)
    from verification import write

    progress(98, "Verifying all 24 final holdout forecasts")
    write(folder, t, b, rows[cal:test], data, q, truth, stop, decisions, counts)
    audit = []
    for j, prob, outcome, (side, reason), count, rate, group in zip(
        rows[cal:test][-500:],
        q[-500:],
        truth[-500:],
        decisions[-500:],
        counts[-500:],
        rates[-500:],
        ids[-500:],
    ):
        up, down = prob[PRIMARY]

        audit.append(
            dict(
                minute=int(t[j] + 1),
                reference=float(b[j, 3]),
                upPct=100 * up,
                downPct=100 * down,
                decision={1: "CE", -1: "PE", 0: "WAIT"}[side],
                reason=reason,
                matches=count,
                bucket=group,
                historicalUpPct=100 * rate[0] if count else None,
                historicalDownPct=100 * rate[1] if count else None,
                reachedUp=bool(outcome[PRIMARY[0]]),
                reachedDown=bool(outcome[PRIMARY[1]]),
            )
        )
    save(folder / "pointForecasts.json", audit)

    return dict(
        folds=folds,
        report=report,
        comparisons=comparisons,
        expertReports=expertReports,
        opportunities=opportunities,
        verification=True,
        previousReview=previousReview,
        minimumMatches=cm.MIN_MATCHES,
        counts=dict(
            samples=len(q),
            ce=sum(1 for v, _ in decisions if v == 1),
            pe=sum(1 for v, _ in decisions if v == -1),
            wait=sum(1 for v, _ in decisions if not v),
            maxUpPct=float(q[:, PRIMARY[0]].max() * 100),
            maxDownPct=float(q[:, PRIMARY[1]].max() * 100),
        ),
        stop=stop,
        dailyTests=dailyTests,
        diagnostics=diagnostics,
        dailyComparison=comparison,
        contextSource=source,
        dailyPassed=dailyPass,
        latestQualified=qualified[-100:][::-1],
        passed=dailyPass,
        benchmarkPassed=all(
            r["trades"] >= 30
            and r["lowerDailyPoints"] > 0
            and r["brier"] < r["baselineBrier"]
            for r in folds
        ),
    )
