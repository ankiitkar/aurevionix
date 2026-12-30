import numpy as np
import polars as pl


def screen(o, signal, bps):
    # Overlapping signals are excluded by the one-bar horizon.
    returns = (o[2:] / o[1:-1] - 1 - bps / 10000) * signal[:-2]
    return dict(
        signals=int(signal[:-2].sum()),
        returnPct=float(100 * (np.prod(1 + returns) - 1)),
    )


def simulate(bars, pred, s, cfg, detail=False):
    ts, o, h, l, c = bars
    normalized = cfg.get("normalized", False)
    capital = cash = 1.0 if normalized else cfg["capital"]
    minimum = None
    qty = 0
    trades = []
    equity = np.empty(len(c))
    slip = cfg["slip"] / 10000
    fee = (cfg["tax"] + cfg["fees"] + cfg["brokerage"]) / 10000
    direction = 1 if s["above"] else -1
    for i in range(len(c)):
        if (
            i
            and not qty
            and i < len(c) - 1
            and direction * (pred[i - 1] - s["entry"]) > 0
        ):
            entry = o[i] * (1 + slip)
            budget = cash if cfg.get("reinvest", True) else min(cash, capital)
            required = entry * (1 + fee) / s["allocation"]
            if minimum is None:
                minimum = float(np.ceil(required * 100) / 100)
            qty = budget / required if normalized else int(budget / required)
            if qty:
                start = i
                cash -= qty * entry * (1 + fee)
                stop = entry * (1 - s["stop"])
                target = entry * (1 + s["target"])
        if qty:
            reason = ""
            if i > start and (
                i - start >= s["hold"] or direction * (pred[i - 1] - s["exit"]) < 0
            ):
                price = o[i]
                reason = "time/signal"
            elif l[i] <= stop:
                price = min(stop, o[i])
                reason = "stop"
            elif h[i] >= target:
                price = target
                reason = "target"
            elif i == len(c) - 1:
                price = c[i]
                reason = "end"
            if reason:
                fill = price * (1 - slip)
                cash += qty * fill * (1 - fee)
                gross = qty * (fill - entry)
                trades.append(
                    (
                        start,
                        i,
                        qty,
                        entry,
                        fill,
                        gross,
                        gross - qty * (fill + entry) * fee,
                        reason,
                    )
                )
                qty = 0
        equity[i] = cash + qty * c[i]
    net = np.array([t[6] for t in trades])
    wins = net[net > 0]
    loss = -net[net < 0]
    peak = np.maximum.accumulate(np.r_[capital, equity])[1:]
    draw = float(np.max(1 - equity / peak) * 100)
    result = dict(
        trades=len(net),
        firstUnitCapital=minimum,
        winCount=len(wins),
        lossCount=len(loss),
        positive=float(wins.sum()),
        negative=float(loss.sum()),
        net=float(cash - capital),
        returnPct=float(100 * (cash / capital - 1)),
        drawdownPct=draw,
    )
    if not detail:
        return result
    for k in ("winCount", "lossCount", "positive", "negative"):
        result.pop(k)
    daily = (
        pl.DataFrame({"ts": ts, "value": equity})
        .with_columns(pl.col("ts").dt.convert_time_zone("Asia/Kolkata").dt.date())
        .group_by("ts", maintain_order=True)
        .last()
    )
    values = daily["value"].to_numpy()
    r = values / np.r_[capital, values[:-1]] - 1

    def ratio(x, y):
        return float(x / y) if y else None

    def periods(k):
        out = {}
        for day, v in zip(daily["ts"], values):
            out[str(day)[:k]] = float(v)
        last = capital
        for key, v in out.items():
            out[key] = 100 * (v / last - 1)
            last = v
        return out

    result.update(
        capital=capital,
        endingCapital=float(cash),
        charges=float(sum(t[5] - t[6] for t in trades)),
        grossProfit=float(sum(max(t[5], 0) for t in trades)),
        grossLoss=float(sum(min(t[5], 0) for t in trades)),
        wins=len(wins),
        losses=len(loss),
        flat=int((net == 0).sum()),
        winPct=ratio(100 * len(wins), len(net)),
        lossPct=ratio(100 * len(loss), len(net)),
        gross=float(sum(t[5] for t in trades)),
        profitFactor=ratio(wins.sum(), loss.sum()),
        avgProfit=float(wins.mean()) if wins.size else None,
        avgLoss=-float(loss.mean()) if loss.size else None,
        rewardPerRisk=ratio(wins.mean(), loss.mean())
        if wins.size and loss.size
        else None,
        sharpe=ratio(r.mean() * np.sqrt(252), r.std()),
        sortino=ratio(r.mean() * np.sqrt(252), np.sqrt(np.mean(np.minimum(r, 0) ** 2))),
        monthly=periods(7),
        yearly=periods(4),
        curve=[[str(day), float(v)] for day, v in zip(daily["ts"], values)],
    )
    return result, trades
