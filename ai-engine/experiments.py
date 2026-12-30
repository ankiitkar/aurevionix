from datetime import date, timedelta
from zoneinfo import ZoneInfo
from calendar import monthrange
import numpy as np
import optuna
from evaluate import simulate, screen
from market import check
from engine import save, read

IST = ZoneInfo("Asia/Kolkata")


def stamp(t):
    return t.astimezone(IST).isoformat()


def example(bars, pred, trade):
    a, b, qty, entry, exit_price, gross, net, reason = trade
    ts, o, h, l, c = bars
    start = max(0, a - 10)
    return dict(
        entryIndex=a - start,
        exitIndex=b - start,
        entry=entry,
        exit=exit_price,
        reason=reason,
        signal=float(pred[a - 1]),
        exitSignal=float(pred[b - 1]),
        candles=[
            [stamp(ts[i]), o[i], h[i], l[i], c[i]]
            for i in range(start, min(len(ts), b + 6))
        ],
    )


def discover(path, cfg, folds, spec, progress):
    fixed = dict(normalized=True, slip=2, brokerage=2, tax=2, fees=1)
    forecasts = np.concatenate([p for _, p in folds])
    low, high = map(float, np.quantile(forecasts, [0.005, 0.995]))
    results = []

    def objective(t):
        progress(
            int(94 * t.number / cfg["trials"]),
            f"Validating candidate {t.number + 1} of {cfg['trials']}",
        )
        rules = dict(
            above=t.suggest_categorical("above", [True, False]),
            hold=t.suggest_int("hold", 1, 40),
        )
        for key in ("entry", "exit"):
            rules[key] = t.suggest_float(key, low, high)
        for k, a, b in [
            ("stop", 0.002, 0.05),
            ("target", 0.003, 0.1),
            ("allocation", 0.1, 1.0),
        ]:
            rules[k] = t.suggest_float(k, a, b)
        stats = [simulate(b, p, rules, fixed) for b, p in folds]
        if any(not v["trades"] for v in stats):
            return -1e9

        def total(k):
            return sum(v[k] for v in stats)

        count = total("trades")
        score = np.array([v["returnPct"] - v["drawdownPct"] for v in stats])
        rank = float(score.mean() - score.std())
        results.append(
            dict(
                candidate=t.number,
                rules=rules,
                score=rank,
                trades=count,
                winPct=100 * total("winCount") / count,
                lossPct=100 * total("lossCount") / count,
                returnPct=float(100 * (np.prod([1 + v["net"] for v in stats]) - 1)),
                drawdownPct=max(v["drawdownPct"] for v in stats),
                profitFactor=total("positive") / total("negative")
                if total("negative")
                else None,
                firstUnitCapital=stats[0]["firstUnitCapital"],
                folds=[
                    {k: v[k] for k in ("trades", "returnPct", "drawdownPct")}
                    for v in stats
                ],
            )
        )
        return rank - max(0, cfg["minWin"] - results[-1]["winPct"])

    study = optuna.create_study(
        direction="maximize", sampler=optuna.samplers.TPESampler(seed=42)
    )
    study.optimize(
        objective,
        n_trials=cfg["trials"],
        callbacks=[
            lambda st, t: save(
                path / "best.json",
                dict(score=st.best_value, rules=st.best_params, trial=t.number),
            )
        ],
    )
    results.sort(key=lambda r: -r["score"])
    progress(96, "Saving validation examples")
    for r in results:
        b, p = folds[0]
        rules = r["rules"]
        signals = p > rules["entry"] if rules["above"] else p < rules["entry"]
        r["oneBarScreen"] = screen(b[1], signals, 14)
        a = int(np.flatnonzero(signals[:-2])[0]) + 1
        sl = slice(a - 1, min(a + rules["hold"] + 2, len(p)))
        _, trades = simulate(tuple(x[sl] for x in b), p[sl], rules, fixed, True)
        trade = trades[0]
        save(
            path / f"example-{r['candidate']}.json",
            example(b, p, (a, trade[1] + a - 1, *trade[2:])),
        )
    result = dict(
        version=2,
        id=path.name,
        modelId=cfg["modelId"],
        symbol=spec.get("symbol"),
        candidates=results,
        evaluated=cfg["trials"],
        qualified=sum(
            r["winPct"] >= cfg["minWin"] and r["returnPct"] > 0 for r in results
        ),
        validationStart=stamp(folds[0][0][0][0]),
        validationEnd=stamp(folds[-1][0][0][-1]),
        costBpsPerSide=7,
    )
    save(path / "strategy.json", result)
    return result


def bounds(days, request, cut):
    period = request["period"]
    end = request.get("until") or days[-1]
    valid = [d for d in days if d <= end]
    check(valid, "End date precedes available candles")
    if period == "reserved":
        return cut, len(days)
    if period in ("1d", "3d"):
        n = int(period[:-1])
        sessions = sorted(set(valid))
        check(len(sessions) >= n, "Insufficient trading days")
        start = sessions[-n]
    elif period == "all":
        start = days[0]
    elif period == "custom":
        start = request["since"]
    elif period.endswith("d"):
        start = str(date.fromisoformat(end) - timedelta(days=int(period[:-1]) - 1))
    else:
        day = date.fromisoformat(end) + timedelta(days=1)
        y, m = divmod(day.year * 12 + day.month - 1 - int(period[:-1]), 12)
        start = str(date(y, m + 1, min(day.day, monthrange(y, m + 1)[1])))
    from bisect import bisect_left

    check(
        start >= days[0] or period == "all",
        "Requested range begins before available model history. Choose a shorter period.",
    )
    check(end <= days[-1], "Choose an end date within available model history")
    return bisect_left(days, start), len(valid)


def replay(path, request, strategy, model, spec, df, progress):
    frozen = read(strategy / "strategy.json")
    rules = next(
        (
            r["rules"]
            for r in frozen.get("candidates", [])
            if r["candidate"] == request["candidate"]
        ),
        frozen.get("rules"),
    )
    check(rules, "Select a valid candidate")
    cut = spec["folds"][-1]
    days = (
        df["ts"].dt.convert_time_zone("Asia/Kolkata").dt.strftime("%Y-%m-%d").to_list()
    )
    a, b = bounds(days, request, cut)
    check(b - a >= 3, "Select at least three candles within the available range")
    if a < cut:
        check(
            (model / "replay.npy").exists(),
            "Older model supports reserved dates only. Train once with this version for full replay.",
        )
        pred = np.load(model / "replay.npy", mmap_mode="r")[a:b]
    else:
        pred = np.load(model / "reserved.npy", mmap_mode="r")[a - cut : b - cut]
    v = df.slice(a, b - a)
    bars = (v["ts"], *[v[k].to_numpy() for k in ["open", "high", "low", "close"]])
    progress(20, "Replaying selected dates")
    result, trades = simulate(bars, pred, rules, request, True)
    save(
        path / "trades.json",
        [[stamp(bars[0][i]), stamp(bars[0][j]), *rest] for i, j, *rest in trades],
    )
    if trades:
        import polars as pl

        v.select("ts", "open", "high", "low", "close").with_columns(
            pl.Series("forecast", pred)
        ).write_parquet(path / "replay.parquet", row_group_size=2048)
        np.save(
            path / "positions.npy",
            np.array([[i, j, entry, price] for i, j, _, entry, price, *_ in trades]),
        )
        save(path / "example.json", example(bars, pred, trades[0]))
    result.update(
        model=model.name,
        symbol=spec.get("symbol"),
        strategy=strategy.name,
        candidate=request["candidate"],
        sample="Reserved dates"
        if a >= cut
        else "Includes training or validation dates",
        testStart=stamp(bars[0][0]),
        testEnd=stamp(bars[0][-1]),
        rules=rules,
        coverage=spec.get("coverage", {}),
    )
    result["breakdown"] = {}
    for i, j, qty, entry, price, gross, net, reason in trades:
        for key in (bars[0][i].astimezone(IST).strftime("%H:00 IST"), reason):
            group = result["breakdown"].setdefault(key, dict(trades=0, wins=0, net=0.0))
            group["trades"] += 1
            group["wins"] += int(net > 0)
            group["net"] += float(net)
    result["comparison"] = []
    for i, amount in enumerate(dict.fromkeys(request.get("compare", []))):
        progress(50 + i * 8, "Comparing capital amounts")
        stats = simulate(bars, pred, rules, dict(request, capital=amount))
        result["comparison"].append(
            dict(
                capital=amount,
                endingCapital=amount + stats["net"],
                **{k: stats[k] for k in ("trades", "net", "returnPct")},
            )
        )
    return result


def trade_chart(path, index):
    import polars as pl

    slots = np.load(path / "positions.npy", mmap_mode="r")
    if index >= len(slots):
        return None
    i, j, entry, price = slots[index]
    start = max(0, int(i) - 10)
    v = (
        pl.scan_parquet(path / "replay.parquet")
        .slice(start, int(j) + 6 - start)
        .collect()
    )
    bars = (v["ts"], *[v[k].to_numpy() for k in ["open", "high", "low", "close"]])
    return example(
        bars,
        v["forecast"],
        (int(i) - start, int(j) - start, 0, entry, price, 0, 0, "exit"),
    )
