import talib as ta
from talib import abstract
import numpy as np

SYMBOLS = ("NSE:NIFTY 50", "BSE:SENSEX")
FRAMES = (1, 3, 5, 10, 15, 30, 60, 375)
DEFINITIONS = """2CROWS 3 D Gap up then two falling bodies returning into first body
3BLACKCROWS 3 D Three lower closes with short lower shadows and opens inside prior bodies
3INSIDE 3 R Harami then close beyond first open
3LINESTRIKE 4 C Three aligned closes then opposing body spanning the run
3OUTSIDE 3 R Engulfing then extension past second close
3STARSINSOUTH 3 U Three narrowing bearish bars with rising lows
3WHITESOLDIERS 3 U Three higher closes near highs with overlapping opens
ABANDONEDBABY 3 R Isolated doji with full gaps and opposing penetration
ADVANCEBLOCK 3 D Three rising closes with weakening bodies or longer upper wicks
BELTHOLD 1 R Long body opening near its extreme
BREAKAWAY 5 R Gap and extension then reversal into initial gap
CLOSINGMARUBOZU 1 R Long body closing near extreme
CONCEALBABYSWALL 4 U Two shaved falling bars then gapped bar and engulfing range
COUNTERATTACK 2 R Opposing long bodies with nearly equal closes
DARKCLOUDCOVER 2 D Open above prior high and close below bullish midpoint
DOJI 1 N Body near zero versus recent range
DOJISTAR 2 R Long body then doji beyond body gap
DRAGONFLYDOJI 1 U Doji near high with prominent lower shadow
ENGULFING 2 R Opposite body contains prior body including boundary variants
EVENINGDOJISTAR 3 D Rising body then gapped doji and bearish penetration
EVENINGSTAR 3 D Rising body then small elevated body and falling penetration
GAPSIDESIDEWHITE 3 C Gap then similar adjacent rising bodies
GRAVESTONEDOJI 1 D Doji near low with prominent upper shadow
HAMMER 1 U Short body near prior low with long lower and tiny upper shadow
HANGINGMAN 1 D Short body near prior high with long lower shadow
HARAMI 2 R Short body inside preceding long body
HARAMICROSS 2 R Doji within preceding long body
HIGHWAVE 1 N Short body with very long shadows
HIKKAKE 3 R Inside bar then false directional range break with optional later confirmation
HIKKAKEMOD 4 R Nested contraction then false break with optional later confirmation
HOMINGPIGEON 2 U Small bearish body contained by larger bearish body
IDENTICAL3CROWS 3 D Falling closes and opens near preceding closes
INNECK 2 B Gap down then rebound slightly into preceding bearish close
INVERTEDHAMMER 1 U Down gap then small body with extended upper wick
KICKING 2 R Opposite marubozu with full gap
KICKINGBYLENGTH 2 R Gapped opposite marubozu with direction of longer body
LADDERBOTTOM 5 U Three declines then upper rejection and upward recovery
LONGLEGGEDDOJI 1 N Tiny body and extended shadow
LONGLINE 1 N Long body with short shadows
MARUBOZU 1 N Long body with both shadows very short
MATCHINGLOW 2 U Two falling bodies with equal closes
MATHOLD 5 A Rising impulse and shallow pullback before new high close
MORNINGDOJISTAR 3 U Falling body then gapped doji and rising penetration
MORNINGSTAR 3 U Falling body then small depressed body and rising penetration
ONNECK 2 B Gap down then recovery near prior low
PIERCING 2 U Gap below low then recovery beyond bearish midpoint
RICKSHAWMAN 1 N Centered doji with long shadows
RISEFALL3METHODS 5 C Three contained countertrend bodies between impulse and extension
SEPARATINGLINES 2 C Opposing bodies with equal opens and strong second body
SHOOTINGSTAR 1 D Up gap and small body with extended upper shadow
SHORTLINE 1 N Short body and short shadows
SPINNINGTOP 1 N Both wicks exceed small body
STALLEDPATTERN 3 D Two strong rises then small elevated rising body
STICKSANDWICH 3 U Similar bearish closes separated by rising body
TAKURI 1 U Doji with very long lower wick and tiny upper wick
TASUKIGAP 3 C Opposing bar partially retraces gap
THRUSTING 2 B Recovery into bearish body below midpoint
TRISTAR 3 R Three doji with isolated middle body
UNIQUE3RIVER 3 U Lower low inside-body decline then small recovery
UPSIDEGAP2CROWS 3 D Gapped bearish pair above initial long bullish body
XSIDEGAP3METHODS 3 C Same-direction gap filled by opposing body"""


def catalog():
    out = {}
    for line in DEFINITIONS.splitlines():
        name, n, k, rule = line.split(" ", 3)
        code = "CDL" + name
        fn = abstract.Function(code)
        direction = dict(U="Up", D="Down", A="Up", B="Down", N="Neutral").get(
            k, "Signed"
        )
        trend = dict(
            U="Down",
            D="Up",
            A="Up",
            B="Down",
            C="With signal",
            R="Against signal",
            N="Any",
        )[k]
        out[code] = dict(
            name=fn.info["display_name"],
            bars=int(n),
            lookback=fn.lookback,
            trend=trend,
            direction=direction,
            kind="Continuation"
            if k in "ABC"
            else "Context"
            if k == "N"
            else "Reversal",
            rule=rule,
            parameters=dict(fn.parameters),
            formula="https://github.com/TA-Lib/ta-lib/blob/main/src/ta_func/ta_"
            + code
            + ".c",
        )
    if set(out) != set(ta.get_function_groups()["Pattern Recognition"]):
        raise ValueError("Unexpected TA-Lib pattern set")
    for code, d in out.items():
        d["related"] = [
            k
            for k, v in out.items()
            if k != code and v["kind"] == d["kind"] and v["direction"] == d["direction"]
        ]
    return out


BOOK = catalog()


def lag(x, n=1):
    y = np.roll(x, n)
    y[:n] = 0 if x.dtype.kind in "biu" else np.nan
    return y


def signals(b):
    o, h, l, c = map(np.ascontiguousarray, b[:, :4].T)
    r = np.maximum(h - l, 1e-9)
    body = abs(c - o) / r
    u = (h - np.maximum(o, c)) / r
    w = (np.minimum(o, c) - l) / r
    atr = ta.SMA(r, 14)
    s = lag(ta.MIN(l, 20))
    z = lag(ta.MAX(h, 20))
    near = abs(l - s) <= 0.25 * atr
    top = abs(h - z) <= 0.25 * atr
    mom = (c - lag(c, 5)) / np.maximum(atr, 1e-9)
    trend = (mom > 1).astype(int) - (mom < -1)
    bull = c > z
    bear = c < s
    hh = h > lag(h)
    ll = l < lag(l)
    high = lag(h)
    low = lag(l)
    expand = r > 1.5 * lag(atr)
    tight = r < 0.6 * lag(atr)
    up = lag(trend) > 0
    down = lag(trend) < 0
    a = dict(
        Support=near,
        Resistance=top,
        HH=hh,
        HL=l > low,
        LH=h < high,
        LL=ll,
        Inside=(h < high) & (l > low),
        Outside=hh & ll,
        PinUp=(w > 0.6) & (body < 0.3),
        PinDown=(u > 0.6) & (body < 0.3),
        TweezerTop=(abs(h - high) < 0.1 * atr) & (c < o) & lag(c > o),
        TweezerBottom=(abs(l - low) < 0.1 * atr) & (c > o) & lag(c < o),
        Breakout=bull,
        Breakdown=bear,
        BOS=(up & bull) | (down & bear),
        CHoCH=(up & bear) | (down & bull),
        SweepHigh=(h > z) & (c < z),
        SweepLow=(l < s) & (c > s),
        FalseBreak=(lag(bull) & (c < lag(z))) | (lag(bear) & (c > lag(s))),
        Retest=(lag(bull) & (l <= lag(z)) & (c > lag(z)))
        | (lag(bear) & (h >= lag(s)) & (c < lag(s))),
        Gap=(o > high) | (o < low),
        GapFill=((o > high) & (l <= high)) | ((o < low) & (h >= low)),
        Exhaustion=(abs(lag(mom)) > 2) & (body < 0.2),
        Rejection=(w > 0.55) | (u > 0.55),
        Expansion=expand,
        Contraction=tight,
        Reversal=trend * lag(trend) < 0,
        Continuation=(trend == lag(trend)) & (trend != 0),
        AccumulationHypothesis=near & tight & (c > o),
        DistributionHypothesis=top & tight & (c < o),
    )
    raw = {k: getattr(ta, k)(o, h, l, c) for k in BOOK}
    setup = dict(
        HammerSupport=(raw["CDLHAMMER"] != 0) & down & near,
        ShootingResistance=(raw["CDLSHOOTINGSTAR"] != 0) & up & top,
        EngulfUp=(raw["CDLENGULFING"] > 0) & near,
        EngulfDown=(raw["CDLENGULFING"] < 0) & top,
        Morning=(raw["CDLMORNINGSTAR"] > 0) & (lag(trend, 3) < 0),
        Evening=(raw["CDLEVENINGSTAR"] < 0) & (lag(trend, 3) > 0),
    )
    for k, v in setup.items():
        long = k in ("HammerSupport", "EngulfUp", "Morning")
        a[k] = lag(v) & (
            ((c > high) & (l >= low)) if long else ((c < low) & (h <= high))
        )
    a.update(
        InsideBreak=lag(a["Inside"]) & ((c > high) | (c < low)),
        DojiResistance=(raw["CDLDOJI"] != 0) & top,
        SweepReversal=(a["SweepLow"] & (c > o)) | (a["SweepHigh"] & (c < o)),
    )
    return (
        raw,
        a,
        dict(
            body=body,
            upper=u,
            lower=w,
            momentum=mom,
            volatility=atr / c * 10000,
            trend=trend,
            support=(c - s) / c,
            resistance=(z - c) / c,
        ),
    )
