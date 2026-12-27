"""Regular Indian cash sessions. Inputs are candle open times, features observed at bar close."""

import numpy as np
import polars as pl
from market import connection, check


def multiscale(df, base, requested):
    check(
        base == 1,
        "Multi-timeframe training needs real 1-minute candles. Import them first.",
    )
    clock = df["ts"].dt.convert_time_zone("Asia/Kolkata")
    check((clock.dt.second() == 0).all(), "Expected minute-aligned bars")
    timestamp = clock.dt.epoch("s").to_numpy()
    local = timestamp // 60 + 330
    day = local // 1440
    minute = local % 1440 - 555
    check(
        ((minute >= 0) & (minute < 375)).all(),
        "Use regular 09:15–15:30 IST bars only. Special sessions need a separate calendar.",
    )
    check((np.diff(timestamp) >= 60).all(), "Overlapping minute bars")
    o, h, l, c, v = [
        df[k].to_numpy() for k in ["open", "high", "low", "close", "volume"]
    ]
    output = {}
    counts = {}
    for width in sorted(set([1, 3, 5, 15, *requested])):
        if width == 1:
            counts["1m"] = len(c)
            continue
        if width in (10080, 43200):
            days = local.astype("datetime64[m]").astype("datetime64[D]")
            bucket = (
                (day + 3) // 7
                if width == 10080
                else days.astype("datetime64[M]").astype(int)
            )
            starts = np.flatnonzero(np.r_[True, bucket[1:] != bucket[:-1]])
            ends = np.r_[starts[1:], len(c)]
            mask = (
                (starts > 0)
                & (ends < len(c))
                & (minute[starts] == 0)
                & (minute[ends - 1] == 374)
                & ((ends - starts) % 375 == 0)
            )
            endTime = timestamp[np.minimum(ends, len(c) - 1)]
        else:
            span = min(width, 375)
            bucket = day * 1000 + minute // span
            starts = np.flatnonzero(np.r_[True, bucket[1:] != bucket[:-1]])
            ends = np.r_[starts[1:], len(c)]
            mask = (ends - starts == span) & (minute[starts] % span == 0)
            endTime = timestamp[ends - 1] + 60
        label = {1440: "day", 10080: "week", 43200: "month"}.get(width, f"{width}m")
        counts[label] = int(mask.sum())
        if not mask.any():
            continue
        idx = np.searchsorted(endTime[mask], timestamp + 60, side="right") - 1
        valid = idx >= 0
        if width < 1440:
            valid &= day[starts[mask][idx]] == day
        if width >= 10080:
            valid &= bucket[starts[mask][idx]] == bucket - 1
        values = {
            "body": c[ends - 1] / o[starts] - 1,
            "range": (np.maximum.reduceat(h, starts) - np.minimum.reduceat(l, starts))
            / o[starts],
            "logVolume": np.log1p(np.add.reduceat(v, starts)),
        }
        output[label + "_available"] = valid.astype("float32")
        for name, value in values.items():
            output[label + "_" + name] = np.where(valid, value[mask][idx], 0).astype(
                "float32"
            )
    check(
        all(counts.get(t, 0) > 0 for t in ["3m", "5m", "15m"]),
        "Insufficient complete 3, 5 or 15 minute candles",
    )
    return df.hstack(pl.DataFrame(output)), [pl.col(k) for k in output], counts


def chain_features(path, cfg, df, ref):
    con = connection(cfg)
    try:
        con.execute("SET TimeZone='UTC'")
        con.read_parquet(str(path / "data.parquet")).create_view("chain")
        columns = [row[0] for row in con.execute("describe chain").fetchall()]
        extra = ""
        if "volume" in columns:
            extra += ",sum(volume) filter(side='CE') call_volume,sum(volume) filter(side='PE') put_volume,arg_max(strike,volume) filter(side='CE') top_call_volume_strike,arg_max(strike,volume) filter(side='PE') top_put_volume_strike"
        for k in ["iv", "delta", "gamma", "theta", "vega", "rho"]:
            if k in columns:
                extra += f",avg({k}) mean_{k}"
        if "bid" in columns:
            extra += ",avg(ask-bid) spread"
        if "buy_volume" in columns:
            extra += ",sum(buy_volume-sell_volume)/nullif(sum(buy_volume+sell_volume),0) signed_flow,arg_max(strike,buy_volume) filter(side='CE') top_call_buy_strike,arg_max(strike,buy_volume) filter(side='PE') top_put_buy_strike"
        sql = f"""with totals as (select ts,expiry,
        sum(oi) filter(side='CE') call_oi,sum(oi) filter(side='PE') put_oi,
        arg_max(strike,oi) filter(side='CE') top_call_oi_strike,
        arg_max(strike,oi) filter(side='PE') top_put_oi_strike,
        avg(premium) filter(side='CE') call_price,avg(premium) filter(side='PE') put_price,count(*) contracts {extra}
        from chain where ts>=? and ts<=? group by ts,expiry
        having count(distinct side)=2),
        changes as (select *,call_oi-lag(call_oi) over w call_change,put_oi-lag(put_oi) over w put_change,put_oi/nullif(call_oi,0) pcr
        from totals window w as(partition by expiry order by ts))
        select * exclude(expiry) from changes qualify row_number() over(partition by ts order by expiry)=1 order by ts"""
        series = pl.from_arrow(
            con.sql(sql, params=[df["ts"][0], df["ts"][-1]]).to_arrow_table()
        )
    finally:
        con.close()
    check(len(series) > 0, "No matching two-sided option chain timestamps")
    features = [k for k in series.columns if k != "ts"]
    names = {k: "chain_" + ref[:8] + "_" + k for k in features}
    series = series.rename(names).with_columns(pl.col("ts").cast(df.schema["ts"]))
    df = df.join_asof(
        series, on="ts", strategy="backward", allow_exact_matches=False, tolerance="15m"
    )
    used = int(df[names["contracts"]].is_not_null().sum())
    check(used, "Chain snapshots must precede decision rows by at most 15 minutes")
    expr = []
    for k in names.values():
        expr.extend(
            [
                pl.col(k).is_not_null().cast(pl.Float32).alias(k + "_known"),
                pl.col(k).fill_null(0).cast(pl.Float32),
            ]
        )
    return (
        df,
        expr,
        dict(
            rows=used,
            coveragePct=round(used / len(df) * 100, 2),
            features=features,
            aggressorVolume="buy_volume" in columns,
        ),
    )
