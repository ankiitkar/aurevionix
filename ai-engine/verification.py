"""Read-only holdout diagnostics. Never update the fitted model or its policy."""

import hashlib
import numpy as np
from engine import read
from market import check

OUTCOMES = ["Target first", "Stop first", "Timeout", "Both in same minute"]
REGIMES = ["Downtrend", "Sideways", "Uptrend"]


def outcomes(b, rows, side, target, horizon, stop):
    entry = b[rows + 1, 0]
    result = np.full(len(rows), 2, dtype=np.int8)
    elapsed = np.full(len(rows), horizon, dtype=np.int8)
    mfe = np.zeros(len(rows))
    mae = mfe.copy()
    for k in range(1, horizon + 1):
        high, low = b[rows + k, 1:3].T
        good, bad = (
            (high - entry, entry - low) if side == 1 else (entry - low, high - entry)
        )
        mfe = np.maximum(mfe, good)
        mae = np.maximum(mae, bad)
        first = (result == 2) & ((good >= target) | (bad >= stop))
        elapsed[first] = k
        result[first] = np.where(
            (good[first] >= target) & (bad[first] >= stop),
            3,
            np.where(good[first] >= target, 0, 1),
        )
    return result, elapsed, mfe, mae


def write(folder, t, b, rows, data, q, truth, stop, decisions, counts):
    from points import TASKS

    check(
        len(rows) > 0
        and q.shape == truth.shape == (len(rows), 24)
        and np.isfinite(q).all()
        and np.all((q >= 0) & (q <= 1)),
        "Bad audit inputs",
    )
    np.savez(
        folder / "audit-base.npz",
        minute=t[rows] + 1,
        entry=b[rows + 1, 0],
        reference=b[rows, 3],
        trend=data["15.trend"][rows].astype("i1"),
        matches=counts,
        decision=np.array([d[0] for d in decisions], dtype="i1"),
        reason=np.array([d[1] for d in decisions]),
    )
    for j, (side, target, horizon) in enumerate(TASKS):
        code, elapsed, mfe, mae = outcomes(b, rows, side, target, horizon, stop)
        check(np.array_equal(code == 0, truth[:, j]), "Outcome mismatch")
        np.savez(
            folder / f"audit-{j}.npz",
            prob=q[:, j],
            code=code,
            elapsed=elapsed,
            mfe=mfe,
            mae=mae,
        )


def page(folder, cmd):
    from points import TASKS

    j = cmd.auditTask
    check(
        (folder / f"audit-{j}.npz").is_file(),
        "No complete audit. Replay the saved model first.",
    )
    with np.load(folder / "audit-base.npz", allow_pickle=False) as base, np.load(
        folder / f"audit-{j}.npz", allow_pickle=False
    ) as task:
        x = {**base, **task}
    p = x["prob"]
    code = x["code"]
    bands = np.minimum((p * 20).astype(int), 19)
    regime = x["trend"] + 1
    mask = np.ones(len(p), bool)
    if cmd.auditRegime >= 0:
        mask &= regime == cmd.auditRegime
    if cmd.auditBand >= 0:
        mask &= bands == cmd.auditBand
    ix = np.flatnonzero(mask)
    if cmd.auditSort == "highest":
        ix = ix[np.argsort(-p[ix], kind="stable")]
    elif cmd.auditSort == "latest":
        ix = ix[::-1]

    def summary(indices):
        n = len(indices)
        totals = np.bincount(code[indices], minlength=4)
        return dict(
            samples=n,
            meanPct=float(100 * p[indices].mean()) if n else None,
            hitPct=float(100 * totals[0] / n) if n else None,
            target=int(totals[0]),
            stop=int(totals[1]),
            timeout=int(totals[2]),
            ambiguous=int(totals[3]),
            brier=(
                float(np.mean((p[indices] - (code[indices] == 0)) ** 2)) if n else None
            ),
        )

    records = [
        dict(
            minute=int(x["minute"][i]),
            reference=float(x["reference"][i]),
            entry=float(x["entry"][i]),
            probabilityPct=float(p[i] * 100),
            outcome=OUTCOMES[code[i]],
            minutes=int(x["elapsed"][i]),
            favorable=float(x["mfe"][i]),
            adverse=float(x["mae"][i]),
            regime=REGIMES[regime[i]],
            matches=int(x["matches"][i]),
            primaryDecision=["PE", "WAIT", "CE"][x["decision"][i] + 1],
            primaryReason=str(x["reason"][i]),
        )
        for i in ix[cmd.offset : cmd.offset + cmd.auditLimit]
    ]
    return dict(
        rows=records,
        total=len(ix),
        overview=summary(ix),
        bands=[
            dict(range=f"{k*5}–{k*5+5}%", **summary(ix[bands[ix] == k]))
            for k in np.unique(bands[ix])
        ],
        regimes=[
            dict(regime=REGIMES[k], **summary(ix[regime[ix] == k]))
            for k in np.unique(regime[ix])
        ],
    )


def rebuild(p, cfg, progress):
    import points, context_model as cm
    from candle_jobs import download, SYMBOLS
    from scipy.special import expit

    old = p.parent / cfg["verifyOnly"]
    result = read(old / "result.json")
    index = result["indices"][0]
    folder = old / "0"
    meta = read(folder / "pointModel.json")
    check(
        meta["schema"] == 3 and meta["tasks"] == list(map(list, points.TASKS)),
        "Unsupported point model version",
    )
    series = [
        download(p.parent.name, cfg, s, lambda z, m: progress(int(i * 30 + z * 30), m))
        for i, s in enumerate(SYMBOLS)
    ]
    t = np.intersect1d(series[0][0], series[1][0])
    i = SYMBOLS.index(cfg["target"])
    b, peer = [series[k][1][np.searchsorted(series[k][0], t)] for k in (i, 1 - i)]
    check(
        hashlib.sha256(t.tobytes() + b.tobytes()).hexdigest() == index["digest"],
        "Historical prices or session coverage changed. Train a fresh version.",
    )
    progress(65, "Reconstructing closed-candle inputs")
    data = points.features(t, b, peer)
    days = (t + 330) // 1440
    report = index["points"]
    valid = (
        (days >= report["folds"][-1]["start"])
        & (np.roll(t, -10) == t + 10)
        & (days == np.roll(days, -10))
    )
    for key in meta["features"]:
        valid &= np.isfinite(data[key])
    rows = np.flatnonzero(valid)
    check(len(rows) == report["counts"]["samples"], "Holdout row count changed")
    progress(75, "Replaying frozen model")
    weights = np.asarray(meta["weights"])
    q = np.vstack(
        [
            expit(
                cm.compact(data, meta["features"], rows[k : k + 2048]).astype(float)
                @ weights[:, :-1].T
                + weights[:, -1]
            )
            for k in range(0, len(rows), 2048)
        ]
    )
    c = meta["context"]
    _, counts, rates = cm.lookup(data, rows, c["book"])
    primary = points.PRIMARY
    import specialists

    if c["name"] == specialists.NAME:
        q[:, primary] = specialists.infer(data, rows, c["stack"])
    elif c["name"] != "Ridge":
        models = cm.restore(folder, c["name"])
        scale = np.asarray(c["scale"])
        for k in range(0, len(rows), 8192):
            raw = cm.predict_pair(
                c["name"],
                models,
                cm.compact(data, c["keys"], rows[k : k + 8192]),
                cfg["cpu"],
            )
            q[k : k + 8192, primary] = expit(raw * scale[:, 0] + scale[:, 1])
    ok = counts >= c["book"]["minimum"]
    q[np.ix_(ok, primary)] = (
        0.8 * q[np.ix_(ok, primary)] + 0.2 * rates[np.ix_(ok, primary)]
    )
    truth = points.labels(b, rows, meta["stop"])
    decisions = [
        cm.decision(v[primary], c["policy"], n, c["book"]["minimum"])
        for v, n in zip(q, counts)
    ]
    progress(87, "Checking original forecasts and realized outcomes")
    for j, r in enumerate(report["report"]):
        check(
            np.allclose(
                [100 * q[:, j].mean(), np.mean((q[:, j] - truth[:, j]) ** 2)],
                [r["meanForecastPct"], r["brier"]],
                rtol=0,
                atol=1e-6,
            ),
            "Replayed scores differ from original run. Train a fresh version.",
        )
    peaks = [report["counts"][k] for k in ("maxUpPct", "maxDownPct")]
    check(
        np.allclose(100 * q[:, primary].max(0), peaks, rtol=0, atol=1e-6),
        "Peak probability mismatch",
    )
    for a, v, m in zip(read(folder / "pointForecasts.json"), q[-500:], t[rows[-500:]]):
        check(
            a["minute"] == m + 1
            and np.allclose(
                v[primary] * 100, [a["upPct"], a["downPct"]], atol=1e-6, rtol=0
            ),
            "Saved audit differs from replay",
        )
    if "opportunity" in meta:
        import opportunity

        if meta["opportunity"].get("external"):
            import evidence

            feed, source = evidence.snapshots(
                folder.parent.parent, cfg["target"], t[rows] + 1
            )
            check(
                source == report["contextSource"],
                "Context file changed. Restore the original snapshots.",
            )
            data = data.copy()
            for key, v in feed.items():
                data[key] = np.full(len(t), np.nan)
                data[key][rows] = v
        _, audit, _, _ = opportunity.evaluate(
            data, rows, t, b, truth, meta["opportunity"], c["book"], 3, meta["stop"]
        )
        saved = [v for v in read(folder / "dailySignals.json") if v["window"] == 3]
        check(len(saved) == len(audit), "Daily signal count changed")
        for original, rebuilt in zip(saved, reversed(audit)):
            check(
                all(original[k] == v for k, v in rebuilt.items() if k != "forecastPct")
                and abs(original["forecastPct"] - rebuilt["forecastPct"]) < 1e-6,
                "Daily forecast or outcome changed",
            )
    dest = p / "0"
    dest.mkdir(exist_ok=True)
    write(dest, t, b, rows, data, q, truth, meta["stop"], decisions, counts)
    report.update(verification=True, sourceRun=old.name)
    result["eligible"] = False
    return result
