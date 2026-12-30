"""Optional point-in-time snapshots and nonlinear daily forecasts."""

import hashlib
import numpy as np
import polars as pl

FILES = {"NSE:NIFTY 50": "nifty50", "BSE:SENSEX": "sensex"}
FIELDS = {
    "vix",
    "futures_basis",
    "futures_oi",
    "call_oi",
    "put_oi",
    "call_volume",
    "put_volume",
    "bid_size",
    "ask_size",
    "spread",
    "advances",
    "declines",
    "call_premium",
    "put_premium",
    "iv",
    "sentiment",
}


def snapshots(folder, symbol, minutes, required=None):
    live = required is not None
    if not symbol or (live and not required):
        return {}, {}
    file = folder / "context" / (FILES[symbol] + (".live.csv" if live else ".csv"))
    if not file.exists() and not live:
        return {}, {}
    buf = file.read_bytes()
    df = pl.read_csv(buf, infer_schema=False)
    fields = sorted(set(df.columns) - {"available_at"})
    if not fields or not set(fields) <= FIELDS or "available_at" not in df.columns:
        raise ValueError("Invalid context columns. See DAILY-EVIDENCE.md")
    if live and fields != required:
        raise ValueError("Live context columns differ from trained model")
    stamps = (
        df["available_at"]
        .str.to_datetime(format="%Y-%m-%dT%H:%M:%S%:z", time_zone="UTC")
        .dt.epoch("s")
        .to_numpy()
    )
    if not len(stamps) or not np.isfinite(stamps).all() or np.any(np.diff(stamps) <= 0):
        raise ValueError("Context availability times must be unique and increasing")
    at = np.asarray(minutes) * 60
    idx = np.searchsorted(stamps, at, side="right") - 1
    missing = (idx < 0) | (at - stamps[idx] >= 60)
    if missing.any():
        raise ValueError(
            f"Missing or stale context at {int(missing.sum())} decisions. Supply snapshots less than 60 seconds old."
        )
    out = {}
    for k in fields:
        v = df[k].cast(pl.Float64).to_numpy()[idx]
        if not np.isfinite(v).all() or (
            k not in ("futures_basis", "sentiment") and (v < 0).any()
        ):
            raise ValueError("Invalid context values for " + k)
        out["feed." + k] = v
    for a, b, k in [
        ("bid_size", "ask_size", "depth"),
        ("advances", "declines", "breadth"),
        ("call_oi", "put_oi", "chain"),
        ("call_volume", "put_volume", "activity"),
    ]:
        if a in fields and b in fields:
            x, z = out["feed." + a], out["feed." + b]
            out["feed." + k] = (x - z) / np.maximum(x + z, 1)
    return out, dict(fields=fields, sha256=hashlib.sha256(buf).hexdigest())


def fit_trees(x, y, cpu):
    import lightgbm as lgb

    pair = []
    for values in y.T:
        train = lgb.Dataset(x, label=values)
        booster = lgb.train(
            dict(
                objective="binary",
                verbosity=-1,
                num_threads=cpu,
                num_leaves=9,
                min_data_in_leaf=max(80, len(values) // 200),
                learning_rate=0.06,
                lambda_l2=8,
                feature_fraction=0.8,
                seed=122,
                deterministic=True,
                force_col_wise=True,
            ),
            train,
            num_boost_round=45,
        )
        pair.append(booster.model_to_string())
    return pair


def predict_trees(x, trees):
    import lightgbm as lgb

    return np.column_stack(
        [lgb.Booster(model_str=s).predict(x, num_threads=1) for s in trees]
    )


def breakdown(data, rows, details, window, median):
    groups = {}
    for item in details:
        i = item.pop("_index")
        r = rows[i]
        sign = 1 if item["side"] == "CALL" else -1
        confidence = item["forecastPct"]
        tags = dict(
            side=item["side"],
            trend="Aligned" if data["15.trend"][r] * sign > 0 else "Opposed or flat",
            volatility="High" if data["1.volatility"][r] > median else "Low",
            momentum=(
                "Aligned" if data["5.momentum"][r] * sign > 0 else "Opposed or flat"
            ),
            confidence=f"{int(confidence//10)*10}% band",
            source=item["source"],
        )
        for feature, value in tags.items():
            groups.setdefault((item["policy"], feature, value), []).append(item)
    for (policy, feature, value), items in groups.items():
        total = len(items)
        counts = [
            sum(v["outcome"] == name for v in items)
            for name in ("Target first", "Stop first", "Timeout", "Ambiguous")
        ]
        yield dict(
            window=window,
            policy=policy,
            factor=feature,
            group=value,
            samples=total,
            hitPct=100 * counts[0] / total,
            forecastPct=sum(v["forecastPct"] for v in items) / total,
            correct=counts[0],
            stopped=counts[1],
            timeout=counts[2],
            ambiguous=counts[3],
        )
