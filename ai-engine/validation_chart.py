from datetime import datetime, timezone
from pathlib import Path
import re
import numpy as np
import polars as pl
from engine import read
from experiments import IST, example
from evaluate import simulate


def linked(root: Path, ref: str):
    if not re.fullmatch("[a-f0-9]{32}", ref):
        raise ValueError("Invalid artifact reference")
    return root / ref


def recover_chart(build, job, candidate):
    root = build.parent
    model = linked(root, job["modelId"])
    cfg = read(model / "config.json")
    spec = read(model / "schema.json")
    source = linked(root, cfg["dataset"])
    if spec["dataset"] != cfg["dataset"]:
        raise ValueError("Dataset mismatch")
    ts = pl.col("ts")
    first = (
        datetime.fromisoformat(cfg["start"])
        .replace(tzinfo=IST)
        .astimezone(timezone.utc)
    )
    last = (
        datetime.fromisoformat(cfg["end"]).replace(tzinfo=IST).astimezone(timezone.utc)
    )
    frame = (
        pl.scan_parquet(source / "data.parquet")
        .select("ts", "open", "high", "low", "close")
        .filter((ts >= first) & (ts < last))
    )
    if cfg.get("frames") or cfg.get("regularOnly"):
        clock = ts.dt.convert_time_zone("Asia/Kolkata")
        minute = clock.dt.hour().cast(pl.Int32) * 60 + clock.dt.minute()
        frame = frame.filter(minute.is_between(555, 929))
    if frame.select(pl.len()).collect().item() != spec["sampleCount"] + 60:
        raise ValueError("Candle count mismatch")
    rules = candidate["rules"]
    costs = (
        job
        if candidate.get("legacy")
        else dict(normalized=True, slip=2, tax=2, fees=1, brokerage=2)
    )
    folds = spec["folds"]
    for index, (a, b) in enumerate(zip(folds, folds[1:])):
        pred = np.load(model / f"val{index}.npy", mmap_mode="r")
        if len(pred) != b - a:
            raise ValueError("Forecast count mismatch")
        data = frame.slice(60 + a, b - a).collect()
        opens = data["open"].to_numpy()
        direction = 1 if rules["above"] else -1
        signals = direction * (pred[:-2] - rules["entry"]) > 0
        if not costs.get("normalized"):
            required = (
                opens[1:-1]
                * (1 + costs["slip"] / 10000)
                * (1 + (costs["tax"] + costs["fees"] + costs["brokerage"]) / 10000)
            )
            signals &= required <= costs["capital"] * rules["allocation"]
        if not signals.any():
            continue
        entry = int(np.flatnonzero(signals)[0]) + 1
        start = max(0, entry - 16)
        end = min(len(data), entry + rules["hold"] + 10)
        data = data.slice(start, end - start)
        bars = (
            data["ts"],
            *[data[k].to_numpy() for k in ("open", "high", "low", "close")],
        )
        forecasts = pred[start:end]
        _, trades = simulate(bars, forecasts, rules, costs, True)
        if trades:
            return example(bars, forecasts, trades[0])
    return None
