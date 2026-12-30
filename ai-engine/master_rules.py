"""Deterministic, causal research hypotheses. Positive/negative signals use next-open fills."""

import json
from pathlib import Path
import numpy as np
import talib as ta
from candle_book import signals, lag, BOOK

CAT = json.loads(Path(__file__).with_name("master.json").read_text(encoding="utf8"))


def vote(up, down):
    return np.asarray(up, dtype=np.int8) - np.asarray(down, dtype=np.int8)


def direction(x):
    return vote(x > 0, x < 0)


def cross(x, y):
    d = x - y
    return vote((d > 0) & (lag(d) <= 0), (d < 0) & (lag(d) >= 0))


def supertrend(h, l, c, atr, m):
    hi = (h + l) / 2 + m * atr
    lo = (h + l) / 2 - m * atr
    state = np.zeros(len(c), dtype=np.int8)
    for i in range(15, len(c)):
        if c[i - 1] <= hi[i - 1]:
            hi[i] = min(hi[i], hi[i - 1])
        if c[i - 1] >= lo[i - 1]:
            lo[i] = max(lo[i], lo[i - 1])
        state[i] = 1 if c[i] > hi[i - 1] else -1 if c[i] < lo[i - 1] else state[i - 1]
    return state


def rules(time, b, peer, n):
    o, h, l, c = map(np.ascontiguousarray, b.T)
    raw, a, x = signals(b)
    out = {}

    def group(g, *items):
        for i, v in enumerate(items, 1):
            if v is not None:
                out[f"{g}.{i}"] = np.asarray(v, dtype=np.int8)

    def pat(k):
        return direction(raw["CDL" + k])

    day = (time + 329) // 1440
    dates, ix, inv = np.unique(day, return_index=True, return_inverse=True)
    minutes = (time + 330) % 1440 - 555
    high = np.maximum.reduceat(h, ix)
    low = np.minimum.reduceat(l, ix)
    close = c[np.r_[ix[1:] - 1, len(c) - 1]]
    H, L, C, O = [lag(v)[inv] for v in (high, low, close, o[ix])]
    opening = o[ix][inv]
    sma = ta.SMA
    ema = ta.EMA
    mx = ta.MAX
    mn = ta.MIN

    def upper(v, k):
        return lag(mx(v, k))

    def lower(v, k):
        return lag(mn(v, k))

    def breakout(top, bot):
        return vote((c > top) & (lag(c) <= top), (c < bot) & (lag(c) >= bot))

    def reject(top, bot):
        return vote((l <= bot) & (c > bot), (h >= top) & (c < top))

    def agree(v, w):
        return np.where(v * w > 0, v, 0)

    def gate(v, test):
        return np.where(test, v, 0)

    def prev_period(k):
        _, j, q = np.unique(k, return_index=True, return_inverse=True)
        return lag(np.maximum.reduceat(h, j))[q], lag(np.minimum.reduceat(l, j))[q]

    wh, wl = prev_period((day + 3) // 7)
    atr = ta.ATR(h, l, c, 14)
    u, d = upper(h, 20), lower(l, 20)
    tr = x["trend"]
    body = direction(c - o)
    e, f, s, z = [ema(c, k) for k in (9, 21, 50, 200)]
    ma = sma(c, 20)
    std = ta.STDDEV(c, 20)
    ret = ta.ROC(c, 1)
    mom = ta.ROC(c, 10)
    adx = ta.ADX(h, l, c)
    rsi = ta.RSI(c)
    trend = direction(f - s)
    votes = sum(
        pat(k[3:]).astype(int) for k, v in BOOK.items() if v["direction"] != "Neutral"
    )
    group(
        1,
        gate(pat("HAMMER"), lag(tr) < 0),
        a["HammerSupport"],
        pat("INVERTEDHAMMER"),
        pat("HANGINGMAN"),
        pat("SHOOTINGSTAR"),
        -a["ShootingResistance"].astype(int),
        pat("ENGULFING") > 0,
        -(pat("ENGULFING") < 0).astype(int),
        pat("MORNINGSTAR"),
        pat("EVENINGSTAR"),
        -lag(tr) * (pat("DOJI") != 0),
        pat("DRAGONFLYDOJI"),
        -abs(pat("GRAVESTONEDOJI")),
        pat("3WHITESOLDIERS"),
        pat("3BLACKCROWS"),
        pat("HARAMI") > 0,
        -(pat("HARAMI") < 0).astype(int),
        pat("PIERCING"),
        pat("DARKCLOUDCOVER"),
        pat("MARUBOZU"),
        -a["TweezerTop"].astype(int),
        a["TweezerBottom"],
        gate(breakout(lag(h), lag(l)), lag(a["Inside"])),
        gate(body, a["Outside"] & (body * lag(tr) < 0)),
        a["PinUp"],
        -a["PinDown"].astype(int),
        pat("RISEFALL3METHODS") > 0,
        -(pat("RISEFALL3METHODS") < 0).astype(int),
        pat("ABANDONEDBABY"),
        gate(direction(votes), abs(votes) >= 2),
    )
    for k, v in raw.items():
        out[k] = (
            direction(v) if BOOK[k]["direction"] != "Neutral" else -lag(tr) * (v != 0)
        )
    golden = cross(sma(c, 50), sma(c, 200))
    ribbon = vote((e > f) & (f > s), (e < f) & (f < s))
    pull = agree(trend, reject(f, f))
    group(
        2,
        *[
            cross(ema(c, i), ema(c, j))
            for i, j in [(5, 13), (9, 21), (12, 26), (20, 50), (50, 200)]
        ],
        cross(sma(c, 10), sma(c, 30)),
        gate(ribbon, ribbon != lag(ribbon)),
        gate(ribbon, ribbon * (s - z) > 0),
        pull,
        reject(s, s),
        direction(f - lag(f, 5)),
        vote(c < ma - std, c > ma + std),
        golden > 0,
        -(golden < 0).astype(int),
        *[
            cross(c, v)
            for v in [
                ta.WMA(2 * ta.WMA(c, 10) - ta.WMA(c, 20), 4),
                ta.KAMA(c, 20),
                ta.DEMA(c, 20),
                ta.TEMA(c, 20),
                ema(2 * c - lag(c, 9), 20),
                ta.WMA(c, 20),
            ]
        ],
    )
    mac, signal, hist = ta.MACD(c)

    def div(v):
        return vote(
            (l < lower(l, 14)) & (v > lower(v, 14)),
            (h > upper(h, 14)) & (v < upper(v, 14)),
        )

    def extremes(v, lo, hi):
        return vote(v < lo, v > hi)

    k, j = ta.STOCH(h, l, c)
    sk, sd = ta.STOCHRSI(c)
    delta = c - lag(c)
    smooth = lambda v: ema(ema(v, 25), 13)
    relative = mom - ta.ROC(peer, 10)
    bo = breakout(u, d)
    exhaustion = gate(-lag(tr), a["Exhaustion"])
    group(
        3,
        extremes(rsi, 30, 70),
        div(rsi),
        vote(rsi > 60, rsi < 40),
        vote(
            (mn(rsi, 10) < 30) & (rsi > upper(rsi, 4)) & (rsi > 30),
            (mx(rsi, 10) > 70) & (rsi < lower(rsi, 4)) & (rsi < 70),
        ),
        cross(mac, signal),
        direction(hist - lag(hist)),
        div(mac),
        cross(mac, 0),
        cross(k, j),
        cross(sk, sd),
        direction(mom),
        extremes(ta.CCI(h, l, c), -100, 100),
        extremes(ta.WILLR(h, l, c), -80, -20),
        direction(smooth(delta) / np.maximum(smooth(abs(delta)), 1e-9)),
        direction(relative),
        breakout(upper(c, 10), lower(c, 10)),
        exhaustion,
        agree(direction(mom), body),
        extremes(ta.ULTOSC(h, l, c), 30, 70),
        extremes(ta.CMO(c), -50, 50),
    )
    st = supertrend(h, l, c, atr, 3)
    midpoint = lambda m: (mx(h, m) + mn(l, m)) / 2
    cloud1 = lag((midpoint(9) + midpoint(26)) / 2, 26)
    cloud2 = lag(midpoint(52), 26)
    line = lag(ta.TSF(c, 20))
    hh = vote(a["HH"] & a["HL"], a["LH"] & a["LL"])
    ch = breakout(f + 2 * atr, f - 2 * atr)
    group(
        4,
        st,
        agree(st, supertrend(h, l, c, atr, 2)),
        gate(trend, adx > 25),
        cross(ta.PLUS_DI(h, l, c), ta.MINUS_DI(h, l, c)),
        direction(c - ta.SAR(h, l)),
        vote(c > np.maximum(cloud1, cloud2), c < np.minimum(cloud1, cloud2)),
        direction(ta.AROONOSC(h, l)),
        bo,
        ch,
        breakout(upper(h, 55), lower(l, 55)),
        cross(c, line),
        reject(line, line),
        hh > 0,
        -(hh < 0).astype(int),
        None,
        pull,
        agree(trend, hh),
        gate(-trend, (adx > 30) & (adx < lag(adx))),
        direction(ta.KAMA(c) - lag(ta.KAMA(c), 3)),
        vote(c > lower(l, 22) + 3 * atr, c < upper(h, 22) - 3 * atr),
    )

    def orb(m):
        if m % n:
            return None
        count = m // n
        return gate(
            breakout(
                mx(h, count)[np.minimum(ix + count - 1, len(c)-1)][inv] if count > 1 else h[ix][inv],
                mn(l, count)[np.minimum(ix + count - 1, len(c)-1)][inv] if count > 1 else l[ix][inv],
            ),
            minutes > m,
        )

    width = h - l
    squeeze = (u - d) < 4 * atr
    atrbo = breakout(lag(c) + atr, lag(c) - atr)
    group(
        5,
        orb(45),
        orb(5),
        orb(15),
        orb(30),
        orb(60),
        breakout(H, L) > 0,
        -(breakout(H, L) < 0).astype(int),
        breakout(wh, wl) > 0,
        -(breakout(wh, wl) < 0).astype(int),
        bo > 0,
        -(bo < 0).astype(int),
        breakout(upper(h, 12), lower(l, 12)),
        a["Retest"] & lag(a["Breakout"]),
        -(a["Retest"] & lag(a["Breakdown"])).astype(int),
        -a["SweepHigh"].astype(int),
        a["SweepLow"],
        gate(bo, a["Expansion"]),
        gate(bo, squeeze),
        gate(bo, (u == lag(u, 3)) & (d == lag(d, 3))),
        *[gate(breakout(lag(h), lag(l)), lag(width <= mn(width, m))) for m in [4, 7]],
        atrbo,
        bo,
        agree(bo, direction(mom)),
    )
    bb = reject(ma + 2 * std, ma - 2 * std)
    gap = direction(opening - C)
    group(
        6,
        bb,
        extremes(c, ma - 2 * std, ma + 2 * std),
        extremes(rsi, 25, 75),
        out["2.12"],
        None,
        extremes(c, ma - 1.5 * std, ma + 1.5 * std),
        extremes(c, ta.LINEARREG(c) - 2 * std, ta.LINEARREG(c) + 2 * std),
        gate(-gap, minutes == n),
        a["Support"] & (body > 0),
        -(a["Resistance"] & (body < 0)).astype(int),
        -((h >= u) & (c < u)).astype(int),
        (l <= d) & (c > d),
        reject(f + 2 * atr, f - 2 * atr),
        extremes(ret, -2 * ta.STDDEV(ret), 2 * ta.STDDEV(ret)),
        extremes(
            c, sma(c, 50) - 2 * ta.STDDEV(c, 50), sma(c, 50) + 2 * ta.STDDEV(c, 50)
        ),
        extremes(k, 15, 85),
        extremes(c, f - 3 * atr, f + 3 * atr),
        direction((opening + C) / 2 - c),
    )
    rv = ta.STDDEV(ret, 20)
    vol = sma(rv, 30)
    wide = rv > vol

    def hot(v):
        return gate(body, v > sma(v, 30))

    park = sma(np.log(h / l) ** 2, 20) / (4 * np.log(2))
    gk = sma(0.5 * np.log(h / l) ** 2 - (2 * np.log(2) - 1) * np.log(c / o) ** 2, 20)
    yz = (
        ta.VAR(np.log(o / lag(c)), 20) * 20 / 19
        + 0.14 * ta.VAR(np.log(c / o), 20) * 20 / 19
        + 0.86 * sma(np.log(h / o) * np.log(h / c) + np.log(l / o) * np.log(l / c), 20)
    )
    group(
        7,
        gate(body, std < 0.6 * sma(std, 20)),
        hot(std),
        gate(body, atr < 0.75 * sma(atr, 30)),
        gate(body, 2 * std < 1.5 * atr),
        hot(atr),
        gate(body, atr < sma(atr, 30)),
        hot(rv),
        hot(ta.SUM(ret**2, 20)),
        np.where(wide, tr, -tr),
        gate(bo, wide),
        gate(-body, wide),
        gate(tr, rv > lag(rv)),
        gate(body, a["Expansion"]),
        gate(body, a["Contraction"]),
        None,
        hot(park),
        hot(gk),
        hot(yz),
        None,
        None,
    )
    sweep = vote(a["SweepLow"], a["SweepHigh"])
    zone = vote(a["Support"], a["Resistance"])
    fvg = vote(l > lag(h, 2), h < lag(l, 2))
    group(
        8,
        zone,
        reject(f, f),
        gate(zone, a["Rejection"]),
        gate(bo, a["BOS"]),
        gate(bo, a["CHoCH"]),
        gate(hh, a["Reversal"]),
        sweep,
        agree(sweep, body),
        gate(sweep, a["Expansion"]),
        fvg,
        gate(bo, body != lag(body)),
        gate(-lag(bo), a["FalseBreak"]),
        gate(lag(bo), a["Retest"]),
        agree(sweep, trend),
        vote(a["TweezerBottom"], a["TweezerTop"]),
        -out["1.21"] - out["1.22"],
        bo > 0,
        -(bo < 0).astype(int),
        gate(-lag(bo), a["FalseBreak"]),
        gate(lag(bo), a["Retest"]),
        direction((d + u) / 2 - c),
        gate(body, x["body"] > 0.8),
        exhaustion,
        out["4.18"],
        vote(a["AccumulationHypothesis"], a["DistributionHypothesis"]),
        gate(sweep, adx < 20),
        gate(body, a["Rejection"]),
        pull,
    )
    out["8.15"] = out["1.21"]
    out["8.16"] = out["1.22"]
    mid = (H + L + C) / 3
    span = H - L
    wood = (H + L + 2 * opening) / 4
    dem = (H + L + np.where(C > O, H, np.where(C < O, L, C))) / 2
    top = 2 * mid - (H + L) / 2
    bottom = (H + L) / 2
    fib = reject(d + 0.618 * (u - d), d + 0.382 * (u - d))
    group(
        10,
        fib,
        breakout(u + 0.272 * (u - d), d - 0.272 * (u - d)),
        breakout(C + 0.618 * span, C - 0.618 * span),
        agree(zone, fib),
        breakout(2 * mid - L, 2 * mid - H),
        breakout(mid + 0.382 * span, mid - 0.382 * span),
        reject(C + 1.1 * span / 4, C - 1.1 * span / 4),
        breakout(2 * wood - L, 2 * wood - H),
        breakout(dem - L, dem - H),
        direction(c - mid),
        gate(
            breakout(np.maximum(top, bottom), np.minimum(top, bottom)),
            abs(top - bottom) < 0.1 * span,
        ),
        gate(
            reject(np.maximum(top, bottom), np.minimum(top, bottom)),
            abs(top - bottom) > 0.2 * span,
        ),
        reject(mid, mid),
        reject(2 * mid - L, 2 * mid - H),
        agree(trend, fib),
    )
    spread = np.log(c / peer)
    corr = ta.CORREL(ret, ta.ROC(peer, 1), 30)
    group(
        11,
        None,
        None,
        None,
        gate(direction(relative), corr > 0.8),
        direction(sma(spread, 20) - spread),
        out["6.6"],
        direction(ta.LINEARREG_SLOPE(c)),
        None,
        None,
        cross(c, ta.LINEARREG(c, 30)),
        None,
        gate(body, ta.CORREL(ret, lag(ret), 30) > 0.1),
        gate(
            direction(ta.ROC(peer, 1)), ta.CORREL(ret, lag(ta.ROC(peer, 1)), 30) > 0.2
        ),
        direction(mom),
        -direction(mom),
        gate(tr, ~wide),
    )
    group(
        13,
        trend > 0,
        -(trend < 0).astype(int),
        gate(-tr, adx < 20),
        gate(tr, wide),
        gate(-tr, rv < vol),
        gate(tr, adx > 25),
        gate(-body, adx < 20),
        gate(tr, cross(e, f) != 0),
        gate(tr, abs(mom) > rv * 3),
        gate(-tr, abs(mom) < rv),
        gate(trend, adx > 35),
        gate(tr, wide & lag(wide)),
        np.where(adx > 25, trend, -tr),
    )
    group(
        14,
        gate(body, minutes == n),
        gate(direction(c - opening), minutes == 60),
        gate(bo, minutes <= 120),
        gate(sweep, minutes <= 120),
        gate(-body, (minutes >= 150) & (minutes <= 225) & squeeze),
        gate(bo, minutes >= 240),
        gate(sweep, minutes >= 240),
        gate(tr, minutes >= 315),
        gate(-tr, minutes >= 330),
        gate(body, (day + 3) % 7 == 0),
        None,
        gate(gap, minutes == n),
        gate(body, (gap > 0) & (minutes <= 60)),
        gate(body, (gap < 0) & (minutes <= 60)),
        gate(-gap, minutes == 2 * n),
    )
    out["18.18"] = agree(direction(relative), trend)
    group(
        19,
        agree(direction(votes), direction(rsi - 50)),
        agree(direction(votes), zone),
        agree(direction(votes), hh),
        agree(trend, direction(mom)),
        gate(trend, wide),
        gate(direction(mom), wide),
        None,
        agree(bo, trend),
        agree(bb, body),
        np.where(wide, bo, bb),
    )
    out.update(shapes(h, l, c, atr))
    out.update(extensions(c, h, l, peer, day, n, trend, atr))
    return out, tr


def agree_vote(a, b):
    return np.where(a * b > 0, a, 0)


def shapes(h, l, c, atr):
    def high(i):
        return lag(ta.MAX(h, 6), i * 6 + 1)

    def low(i):
        return lag(ta.MIN(l, 6), i * 6 + 1)

    a, b, d = [high(i) for i in range(3)]
    x, y, z = [low(i) for i in range(3)]
    eq = lambda v, w: abs(v - w) < 0.4 * atr
    hh = (a > b) & (b > d)
    ll = (x < y) & (y < z)
    hl = (x > y) & (y > z)
    lh = (a < b) & (b < d)
    up = c > a
    down = c < x
    flat = eq(a, b) & eq(b, d)
    floor = eq(x, y) & eq(y, z)
    rise = lag(c, 19) > lag(c, 30) + 3 * atr
    fall = lag(c, 19) < lag(c, 30) - 3 * atr
    rev = vote(up, down)
    return {
        "9." + str(i): np.array(v, dtype=np.int8)
        for i, v in enumerate(
            [
                vote(False, eq(a, b) & down),
                eq(x, y) & up,
                vote(False, flat & down),
                floor & up,
                vote(False, eq(a, d) & (b > a + atr) & down),
                eq(x, z) & (y < x - atr) & up,
                flat & hl & up,
                vote(False, floor & lh & down),
                rev * lh * hl,
                rise & lh & ll & up,
                vote(False, fall & hh & hl & down),
                rise & lh & hl & up,
                vote(False, fall & lh & hl & down),
                vote(False, hh & hl & (a - x < d - z) & down),
                lh & ll & (a - x < d - z) & up,
                None,
                None,
                rev * flat * floor,
                (y < x) & (y < z) & up,
                vote(False, (b > a) & (b > d) & down),
                rev * hh * ll,
            ],
            1,
        )
        if v is not None
    }


def extensions(c, h, l, peer, day, n, trend, atr):
    result = {}

    def lagged_max(i):
        return lag(ta.MAX(h, 5), 5 * i)

    def lagged_min(i):
        return lag(ta.MIN(l, 5), 5 * i)

    h0, h1, h2, h3, h4 = map(lagged_max, range(5))
    l0, l1, l2, l3, l4 = map(lagged_min, range(5))
    result["9.16"] = (
        (c > h1) & (h0 < h1) & (abs(h1 - h4) < atr) & (l2 < l3) & (l2 < l1) & (l0 > l2)
    )
    result["9.17"] = -(
        (c < l1) & (l0 > l1) & (abs(l1 - l4) < atr) & (h2 > h3) & (h2 > h1) & (h0 < h2)
    ).astype(int)
    diamond = (
        (h2 > h3)
        & (h3 > h4)
        & (l2 < l3)
        & (l3 < l4)
        & (h2 > h1)
        & (h1 > h0)
        & (l2 < l1)
        & (l1 < l0)
    )
    result["9.22"] = vote(False, diamond & (lag(trend, 25) > 0) & (c < l1))
    result["9.23"] = diamond & (lag(trend, 25) < 0) & (c > h1)

    def between(r, a, b):
        return (r >= a) & (r <= b)

    for sign, points in [(1, [l4, h3, l2, h1, l0]), (-1, [-h4, -l3, -h2, -l1, -h0])]:
        X, A, B, C, D = points
        xa = np.maximum(A - X, 1e-9)
        ab = np.maximum(A - B, 1e-9)
        valid = (A > X) & (A > B) & (C > B) & (C > D) & (sign * c > D)
        for i, (lo, hi, end) in enumerate(
            [
                (0.56, 0.68, 0.786),
                (0.72, 0.85, 1.27),
                (0.38, 0.5, 0.886),
                (0.38, 0.62, 1.618),
            ],
            24,
        ):
            k = f"9.{i}"
            result[k] = result.get(k, 0) + sign * (
                valid
                & between(ab / xa, lo, hi)
                & between((C - B) / ab, 0.382, 0.886)
                & (abs((A - D) / xa - end) < 0.06)
            )
        result["9.28"] = result.get("9.28", 0) + sign * (
            valid
            & between((C - D) / ab, 0.9, 1.1)
            & between((C - B) / ab, 0.382, 0.886)
        )
        result["9.29"] = result.get("9.29", 0) + sign * (
            valid
            & (B < X)
            & (C < A)
            & (C > X)
            & (D < 2 * B - X)
            & (A - C > X - B)
            & (sign * c > 2 * B - X)
        )
    r = ta.ROC(c, 1)
    pr = ta.ROC(peer, 1)
    var = ta.VAR(r, 40)
    weights = np.linalg.pinv(np.vander(np.arange(16.0), 3)).T @ np.array(
        [256.0, 16.0, 1.0]
    )
    result["11.8"] = direction(
        ta.SUM(c, 16) * 0 + np.convolve(c, weights[::-1], "full")[: len(c)] - c
    )
    kal = c.copy()
    for i in range(1, len(c)):
        kal[i] = kal[i - 1] + 0.2 * (c[i] - kal[i - 1])
    result["11.11"] = direction(kal - c)
    hurst = np.log(
        np.maximum(ta.STDDEV(ta.ROC(c, 8), 60), 1e-9)
        / np.maximum(ta.STDDEV(r, 60), 1e-9)
    ) / np.log(8)
    result["11.17"] = np.where(hurst > 0.55, trend, np.where(hurst < 0.45, -trend, 0))
    spread = np.log(c / peer)
    phi = ta.CORREL(spread, lag(spread), 40)
    result["11.18"] = direction(ta.SMA(spread, 40) - spread) * between(phi, 0, 0.98)
    result["11.19"] = direction(ta.CORREL(r, lag(r), 40) * r)
    period = 375 // n
    result["11.20"] = direction(ta.CORREL(r, lag(r, period), 150) * lag(r, period - 1))
    vol = np.zeros(len(c))
    logvol = np.zeros(len(c))
    for i in range(41, len(c)):
        vol[i] = 0.05 * var[i - 1] + 0.10 * r[i] ** 2 + 0.85 * vol[i - 1]
        z = r[i] / np.sqrt(max(1e-10, vol[i - 1]))
        logvol[i] = (
            0.1 * np.log(max(var[i - 1], 1e-10))
            + 0.9 * logvol[i - 1]
            + 0.1 * (abs(z) - 0.798)
            - 0.05 * z
        )
    result["7.15"] = trend * (vol > var)
    result["11.21"] = direction(r) * (vol > lag(vol))
    result["11.22"] = direction(r) * (logvol > lag(logvol))
    result["11.24"] = vote(
        ta.SUM((r > 0).astype(float), 40) > 25, ta.SUM((r < 0).astype(float), 40) > 25
    )
    result["11.26"] = direction(r + direction(ta.CORREL(r, pr, 50)) * pr)
    result["11.27"] = np.where(var > ta.SMA(var, 100), trend, -trend)
    result["11.28"] = direction(ta.CORREL(r, lag(pr), 50) * pr)
    result["11.29"] = direction(ta.SMA(r, 5) - ta.SMA(r, 40)) * (
        abs(ta.SMA(r, 5) - ta.SMA(r, 40)) > np.sqrt(var)
    )
    result["11.30"] = -direction(r) * (abs(r) > 3 * np.sqrt(lag(var)))
    minute = np.arange(len(day)) % period
    result["14.18"] = np.zeros(len(day), dtype=int)
    result["14.19"] = np.zeros(len(day), dtype=int)
    for j in range(period - 1):
        rows = np.flatnonzero(minute == j)
        past = np.r_[np.nan, r[rows[:-1] + 1]]
        result["14.18"][rows] = direction(ta.SMA((past > 0).astype(float), 20) - 0.5)
        result["14.19"][rows] = direction(ta.SMA(past, 20))
    result["14.20"] = np.where(minute < 60 // n, trend, -direction(r))
    result["19.12"] = agree_vote(result["11.8"], direction(ta.RSI(c) - 50))
    result["19.17"] = agree_vote(result["11.19"], result["11.27"])
    return result
