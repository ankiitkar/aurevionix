"""Temporal stacking for the primary up/down event. All splits use complete sessions."""

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

POLICY = (0.65, 0.20)
NAME = "Specialist stack"
NAMES = [
    "Bullish reversal",
    "Bearish reversal",
    "Bullish continuation",
    "Bearish continuation",
    "Range breakout",
    "Failed breakout",
    "Volatility expansion",
    "Momentum acceleration",
    "Trending regime",
    "Sweep rejection (price proxy)",
]
BASE = [
    "1.momentum",
    "5.momentum",
    "15.momentum",
    "30.momentum",
    "1.volatility",
    "5.volatility",
    "15.volatility",
    "1.change.momentum",
    "5.change.momentum",
    "1.change.volatility",
    "5.change.volatility",
    "1.support",
    "1.resistance",
    "1.body",
    "1.upper",
    "1.lower",
    "1.patternBalance",
    "5.patternBalance",
    "15.patternBalance",
    "index.1",
    "index.3",
    "index.5",
    "index.10",
    "index.20",
    "peer.5",
    "peer.10",
    "SweepHigh",
    "SweepLow",
    "BOS",
    "CHoCH",
    "Breakout",
    "Breakdown",
    "clock",
    "5.trend",
    "15.trend",
]


def matrix(data, rows):
    return np.column_stack([data[k][rows] for k in BASE]).astype(float)


def targets(data, rows, b, y, primary):
    trend = data["5.trend"][rows]
    entry = b[rows + 1, 0]
    later = b[rows + 5, 3]
    high = np.maximum.reduce([b[rows + k, 1] for k in range(1, 6)])
    low = np.minimum.reduce([b[rows + k, 2] for k in range(1, 6)])
    close = b[rows, 3]
    top = close * (1 + data["1.resistance"][rows])
    bottom = close * (1 - data["1.support"][rows])
    up, down = y[:, primary].T
    avg = close * data["1.volatility"][rows] / 10000
    breakout = (later > top) | (later < bottom)
    fail = ((high > top) | (low < bottom)) & ~breakout
    sweep = ((high > top) & (later < entry) & (later < top)) | (
        (low < bottom) & (later > entry) & (later > bottom)
    )
    futureRange = sum(b[rows + k, 1] - b[rows + k, 2] for k in range(1, 6)) / 5
    allrows = np.ones(len(rows), bool)
    labels = np.column_stack(
        [
            up,
            down,
            up,
            down,
            breakout,
            fail,
            futureRange > 1.3 * avg,
            np.abs(later - entry) > np.abs(close - b[rows - 5, 3]),
            np.abs(later - entry) > 1.5 * avg,
            sweep,
        ]
    )
    masks = [trend < 0, trend > 0, trend > 0, trend < 0] + [allrows] * 6
    return labels, masks


def fit_binary(x, y):
    centre = x.mean(0)
    spread = x.std(0)
    spread[spread < 1e-9] = 1
    m = LogisticRegression(C=0.2, max_iter=400).fit((x - centre) / spread, y)
    w = m.coef_[0] / spread
    return np.r_[w, m.intercept_[0] - centre @ w].tolist()


def predict(x, weights):
    w = np.asarray(weights)
    return expit(x @ w[..., :-1].T + w[..., -1])


def design(x, heads):
    votes = predict(x, [h["weights"] for h in heads])
    trend = x[:, BASE.index("5.trend")]
    for i, h in enumerate(heads):
        if h["gate"]:
            votes[:, i] *= trend == h["gate"]
    regime = x[:, BASE.index("15.trend"), None]
    return np.column_stack(
        [
            votes,
            votes * regime,
            votes * (x[:, BASE.index("1.change.volatility"), None] > 0),
            trend,
            regime,
            x[:, [0, 1, 4, 5, 11, 12, 24]],
        ]
    )


def infer(data, rows, model):
    def chunk(r):
        x = np.column_stack([data[k][r] for k in model["keys"]]).astype(float)
        raw = predict(design(x, model["heads"]), model["master"])
        scale = np.asarray(model["calibration"])
        return expit(raw * scale[:, 0] + scale[:, 1])

    return np.vstack([chunk(rows[k : k + 8192]) for k in range(0, len(rows), 8192)])


def sample(ix):
    return ix[np.linspace(0, len(ix) - 1, min(len(ix), 60000), dtype=int)]


def train(data, rows, t, b, y, end, mid, cal, test, primary):
    days = (t[rows[:test]] + 330) // 1440
    dates = np.unique(days[:end])
    if len(dates) < 10:
        return None, []
    cut, gate = np.searchsorted(
        days, dates[[int(len(dates) * 0.6), int(len(dates) * 0.75)]]
    )
    labels, masks = targets(data, rows[:test], b, y[:test], primary)
    heads = []
    report = []
    for j, name in enumerate(NAMES):
        ix = np.flatnonzero(masks[j][:cut])
        val = np.flatnonzero(masks[j][cut:gate]) + cut
        hold = np.flatnonzero(masks[j][cal:test]) + cal
        info = dict(
            expert=name,
            fitRows=len(ix),
            screenRows=len(val),
            testRows=len(hold),
            status="Insufficient data",
        )
        report.append(info)
        draw = sample(ix) if len(ix) else ix
        if (
            len(val) < 100
            or min(np.bincount(labels[draw, j].astype(int), minlength=2)) < 30
        ):
            continue
        w = fit_binary(matrix(data, rows[draw]), labels[draw, j])
        base = float(labels[ix, j].mean())

        def errors(indices):
            truth = labels[indices, j].astype(float)
            p = predict(matrix(data, rows[indices]), w)
            return float(np.mean((p - truth) ** 2)), float(np.mean((base - truth) ** 2))

        err, ref = errors(val)
        info.update(status="Excluded", screenBrier=err, referenceBrier=ref)
        if err < ref:
            heads.append(
                dict(name=name, weights=w, gate=[-1, 1, 1, -1, 0, 0, 0, 0, 0, 0][j])
            )
            info["status"] = "Used in stack"
        if len(hold):
            info["testBrier"], info["testReferenceBrier"] = errors(hold)
    if len(heads) < 2:
        return None, report
    ix = sample(np.arange(gate, end))
    x = design(matrix(data, rows[ix]), heads)
    if any(np.ptp(y[ix, k]) == 0 or np.ptp(y[end:mid, k]) == 0 for k in primary):
        return None, report
    master = [fit_binary(x, y[ix, k]) for k in primary]
    raw = predict(design(matrix(data, rows[end:mid]), heads), master)
    scale = [fit_binary(raw[:, [j]], y[end:mid, k]) for j, k in enumerate(primary)]
    return (
        dict(
            version=1,
            keys=BASE,
            heads=heads,
            master=master,
            calibration=scale,
            expertThrough=int(days[cut - 1]),
            screenThrough=int(days[gate - 1]),
            masterThrough=int(days[end - 1]),
        ),
        report,
    )


def frequency(t, rows, q, truth, primary, counts, minimum, limit):
    minute = t[rows] + 1
    days = (minute + 330) // 1440
    p = q[:, primary]
    clock = (minute + 330) % 1440
    idx = np.flatnonzero(
        (p.max(1) >= POLICY[0])
        & (np.abs(p[:, 0] - p[:, 1]) >= POLICY[1])
        & (counts >= minimum)
        & (clock >= 560)
        & (clock < 905)
    )
    daily = dict.fromkeys(np.unique(days), 0)
    until = -1
    hits = 0
    for i in idx:
        if minute[i] < until or daily[days[i]] >= limit:
            continue
        daily[days[i]] += 1
        until = minute[i] + 5
        hits += int(truth[i, primary[p[i].argmax()]])
    n = sum(daily.values())
    return dict(
        sessions=len(daily),
        signals=n,
        perDay=n / len(daily),
        daysWithTwoOrMore=sum(v >= 2 for v in daily.values()),
        daysWithoutSignals=sum(v == 0 for v in daily.values()),
        hits=hits,
        hitPct=100 * hits / n if n else None,
    )
