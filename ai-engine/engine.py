import json, os
import numpy as np
import polars as pl
import optuna
from market import FIELDS, TEXT, check, ingest, sentiment, connection
from models import fit, export
from evaluate import screen, simulate


def save(path, obj):
    import tempfile
    import time

    payload = json.dumps(obj, allow_nan=False, default=lambda x: x.item())
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as file:
            from pathlib import Path

            tmp = Path(file.name)
            file.write(payload)

        for attempt in range(12):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if attempt == 11:
                    raise
                time.sleep(min(0.025 * 2**attempt, 0.25))
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except PermissionError:
                pass


def read(path):
    return json.loads(path.read_text())


def frame(path, cfg, coverage=None):
    from horizons import multiscale, chain_features

    if coverage is None:
        coverage = {}
    src = path.parent / cfg["dataset"]
    check(read(src / "config.json")["category"] == "candles", "Select candles")
    c = connection(cfg)
    c.execute("SET TimeZone='UTC'")
    df = pl.from_arrow(
        c.sql(
            "select * from read_parquet(?) where ts>=?::timestamptz and ts<?::timestamptz order by ts",
            params=[
                str(src / "data.parquet"),
                cfg["start"] + "T00:00:00+05:30",
                cfg["end"] + "T00:00:00+05:30",
            ],
        ).to_arrow_table()
    )
    c.close()
    if cfg.get("frames") or cfg.get("regularOnly"):
        before = len(df)
        clock = pl.col("ts").dt.convert_time_zone("Asia/Kolkata")
        minute = clock.dt.hour().cast(pl.Int32) * 60 + clock.dt.minute()
        df = df.filter(minute.is_between(555, 929))
        coverage["excludedOutsideRegularSession"] = before - len(df)
    check(len(df) >= 400, "Need at least 400 bars in date range")
    close = pl.col("close")
    cols = [close.pct_change(n).alias(f"return_{n}") for n in (1, 3, 5, 10, 20, 60)]
    cols += [
        close.pct_change().rolling_std(20).alias("volatility_20"),
        ((pl.col("high") - pl.col("low")) / close).alias("range"),
        pl.col("volume").log1p().diff().alias("volumeChange"),
    ]
    if cfg.get("frames"):
        df, extra, counts = multiscale(
            df, read(src / "config.json")["minutes"], cfg["frames"]
        )
        cols.extend(extra)
        coverage["completedBars"] = counts
        coverage["chain"] = "Missing • no option chain used"
    if cfg.get("sentiment"):
        news = (
            pl.scan_parquet(path.parent / cfg["sentiment"] / "part*.parquet")
            .sort("ts")
            .collect()
        )
        df = df.join_asof(
            news.with_columns(pl.col("ts").cast(df.schema["ts"])),
            on="ts",
            strategy="backward",
            allow_exact_matches=False,
            tolerance="24h",
        )
        cols.extend(
            [
                pl.col("sentiment").is_not_null().cast(pl.Float64).alias("newsKnown"),
                pl.col("sentiment").fill_null(0).alias("newsScore"),
            ]
        )
    for ref in cfg.get("context", []):
        aux = path.parent / ref
        cat = read(aux / "config.json")["category"]
        if cat == "chain":
            df, extra, coverage["chain"] = chain_features(aux, cfg, df, ref)
            cols.extend(extra)
            continue
        if cat == "candles":
            base = read(aux / "config.json")["minutes"]
            srcframe = (
                pl.scan_parquet(aux / "data.parquet")
                .filter(pl.col("ts") <= df["ts"][-1])
                .select(
                    (pl.col("ts") + pl.duration(minutes=base)).alias("ts"),
                    pl.col("close").pct_change().alias("cross_" + ref[:8]),
                )
                .collect()
            )
            key = "cross_" + ref[:8]
            df = df.join_asof(
                srcframe.with_columns(pl.col("ts").cast(df.schema["ts"])),
                on="ts",
                strategy="backward",
                tolerance="24h" if base == 1440 else "15m",
            )
            check(
                df[key].null_count() < len(df),
                "Related instrument has no overlapping candles",
            )
            cols.extend(
                [
                    pl.col(key).is_not_null().cast(pl.Float32).alias(key + "_known"),
                    pl.col(key).fill_null(0),
                ]
            )
            continue
        numeric = [k for k in FIELDS[cat].split() if k not in TEXT]
        check(numeric and cat != "candles", "Choose numeric context observations")
        stream = (
            pl.scan_parquet(aux / "data.parquet")
            .filter(pl.col("ts") <= df["ts"][-1])
            .select("ts", *numeric)
        )
        if cat == "depth":
            stream = stream.with_columns(
                (
                    (pl.col("bid_size") - pl.col("ask_size"))
                    / (pl.col("bid_size") + pl.col("ask_size"))
                )
                .fill_nan(None)
                .alias("imbalance")
            )
            numeric.append("imbalance")
        if cat == "quotes":
            stream = stream.with_columns(
                (pl.col("ask") - pl.col("bid")).alias("spread")
            )
            numeric.append("spread")
        names = {k: cat + "_" + ref[:8] + "_" + k for k in numeric}
        other = (
            stream.rename(names)
            .collect(engine="streaming")
            .with_columns(pl.col("ts").cast(df.schema["ts"]))
        )
        check(
            other["ts"].is_sorted() and other["ts"].n_unique() == len(other),
            "Context requires one row per timestamp. Split contracts first.",
        )
        df = df.join_asof(
            other,
            on="ts",
            strategy="backward",
            allow_exact_matches=False,
            tolerance="24h",
        )
        for k in names.values():
            check(df[k].null_count() < len(df), "No overlapping context observations")
            cols.extend(
                [
                    pl.col(k).is_not_null().cast(pl.Float64).alias(k + "_known"),
                    pl.col(k).fill_null(0),
                ]
            )
    return df, cols


def train(path, cfg, progress):
    coverage = {}
    progress(1, "Aligning completed candles and context")
    df, cols = frame(path, cfg, coverage)
    progress(4, "Materializing model matrix")
    if coverage.get("completedBars"):
        coverage["chainUsage"] = (
            "A match requires an older two-sided snapshot within 15 minutes."
        )
    f = df.select(cols).slice(60).cast(pl.Float32)
    x = f.to_numpy().astype("float32")
    check(np.isfinite(x).all(), "Nonfinite features")
    o = df["open"].to_numpy()[60:]
    y = ((o[2:] / o[1:-1] - 1) * 100).astype("float32")
    n = len(x)
    cut = int(0.8 * n)
    splits = np.linspace(n // 2, cut, 4, dtype=int)
    for key in f.columns:
        if key.startswith("chain_") and key.endswith("_contracts_known"):
            known = x[:, f.columns.index(key)]
            coverage["chain"]["trainingPct"] = float(100 * known[: cut - 2].mean())
            coverage["chain"]["testPct"] = float(100 * known[cut:].mean())
            check(
                known[: cut - 2].any(),
                "No option history in training window. Select earlier chain data.",
            )
    gate = None
    if cfg["model"] == "ensemble":
        progress(3, "Checking equal-weight blend on independent inner window")
        a = int(0.4 * n)
        b = int(0.5 * n) - 2
        predictions = [
            fit(x[: a - 2], y[: a - 2], x[a:b], dict(cfg, model=m), v)
            for m, v in [("ridge", 10), ("lightgbm", 16)]
        ]
        errors = [
            float(np.mean(abs(y[a:b] - prediction)))
            for prediction in [*predictions, np.mean(predictions, axis=0)]
        ]
        check(
            errors[2] < min(errors[:2]),
            "Ensemble rejected. Inner validation MAE did not beat both components.",
        )
        gate = dict(ridge=errors[0], lightgbm=errors[1], blend=errors[2])
    from sklearn.feature_selection import f_regression

    weights = f_regression(x[: n // 2 - 2], y[: n // 2 - 2])[0]
    relevance = {
        f.columns[k]: float(weights[k])
        for k in np.argsort(-weights)[:12]
        if weights[k] > 0
    }
    grid = {
        "ensemble": [1],
        "ridge": [1, 10, 100],
        "xgboost": [2, 4, 6],
        "lightgbm": [8, 16, 32],
        "gru": [2, 4, 8],
        "pysr": [3, 6, 9],
    }
    models = (
        ["ridge", "lightgbm", "xgboost"] if cfg["model"] == "auto" else [cfg["model"]]
    )
    candidates = [(m, value) for m in models for value in grid[m][: cfg["tuning"]]]
    values = list(range(len(candidates)))

    def objective(t):
        m, p = candidates[t.suggest_categorical("value", values)]
        scores = []
        for i, (a, b) in enumerate(zip(splits, splits[1:])):
            progress(
                5 + int(75 * (t.number + i / 3) / len(values)),
                f"{m} · trial {t.number + 1}/{len(values)} · fold {i + 1}/3",
            )
            forecast = fit(x[: a - 2], y[: a - 2], x[a:b], dict(cfg, model=m), p)
            check(np.isfinite(forecast).all(), "Invalid predictions")
            np.save(path / f"fold{t.number}-{i}.npy", forecast)
            scores.append(float(np.mean(abs(y[a : b - 2] - forecast[:-2]))))
        t.set_user_attr("mae", scores)
        return np.mean(scores)

    study = optuna.create_study(
        sampler=optuna.samplers.GridSampler({"value": values}, seed=42)
    )
    study.optimize(objective, n_trials=len(values))
    best = study.best_trial
    winner, parameter = candidates[best.params["value"]]
    cfg = dict(cfg, model=winner)
    leaderboard = [
        dict(
            model=candidates[t.params["value"]][0],
            parameter=candidates[t.params["value"]][1],
            mae=t.value,
        )
        for t in sorted(study.trials, key=lambda t: t.value)
    ]
    for i in range(3):
        (path / f"fold{best.number}-{i}.npy").replace(path / f"val{i}.npy")
    progress(83, "Fitting frozen model")
    all_predictions = fit(x[: cut - 2], y[: cut - 2], x, cfg, parameter, path)
    np.save(path / "replay.npy", all_predictions)
    pred = all_predictions[cut:]
    check(np.isfinite(pred).all(), "Invalid forecast")
    np.save(path / "reserved.npy", pred)
    spec = dict(
        coverage=coverage,
        symbol=read(path.parent / cfg["dataset"] / "config.json")["symbol"],
        sampleCount=n,
        featureCount=len(f.columns),
        ensembleMAE=gate,
        context=cfg.get("context", []),
        initialTrainingFScores=relevance,
        version=1,
        modelId=path.name,
        features=f.columns,
        dtype="float32",
        lookback=61,
        aggregationMinutes=cfg.get("frames", []),
        session="09:15-15:30 Asia/Kolkata" if cfg.get("frames") else "source",
        requiresPreviousCalendarPeriods=bool(cfg.get("frames")),
        output="next open to following open return in percent",
        input="ordered features",
        model=cfg["model"],
        dataset=cfg["dataset"],
        folds=splits.tolist(),
        testStart=str(df["ts"][60 + cut]),
        parameter=parameter,
        validationRanking=leaderboard,
        validationMAE=best.user_attrs["mae"],
    )
    if cfg["model"] in ("ridge", "lightgbm", "xgboost"):
        try:
            spec["onnxMaxError"] = export(path, x[cut : cut + 512], pred[:512])
        except Exception as e:
            spec["onnxUnavailable"] = type(e).__name__
    save(path / "schema.json", spec)
    return spec


def run_strategy(path, cfg, progress):
    request = cfg
    testing = cfg["action"] == "test"
    strategy = path.parent / cfg["strategy"] if testing else path
    if testing:
        cfg = read(strategy / "config.json")
    model = path.parent / cfg["modelId"]
    mc = read(model / "config.json")
    spec = read(model / "schema.json")
    df, _ = frame(
        path,
        {
            **mc,
            "regularOnly": bool(mc.get("frames")),
            "frames": [],
            "context": [],
            "sentiment": None,
        },
    )
    df = df.slice(60)

    def bars(a, b):
        v = df.slice(int(a), int(b - a))
        return (v["ts"], *[v[k].to_numpy() for k in ["open", "high", "low", "close"]])

    splits = spec["folds"]
    if testing:
        from experiments import replay

        return replay(path, request, strategy, model, spec, df, progress)
    folds = [
        (bars(a, b), np.load(model / f"val{i}.npy"))
        for i, (a, b) in enumerate(zip(splits, splits[1:]))
    ]

    from experiments import discover

    return discover(path, cfg, folds, spec, progress)


def execute(path, cfg, progress):
    action = cfg["action"]
    if action == "learn":
        from candle_jobs import research

        return research(path, cfg, progress)
    if action in ("agent", "replay"):
        from agent import fit_agent, replay

        return (fit_agent if action == "agent" else replay)(path, cfg, progress)
    if action == "import":
        return ingest(path, cfg, progress)
    if action == "sentiment":
        return sentiment(path, cfg, progress)
    result = (train if action == "train" else run_strategy)(path, cfg, progress)
    if os.getenv("MLFLOW_TRACKING_URI"):
        import mlflow

        with mlflow.start_run(run_name=path.name) as run:
            mlflow.log_params(cfg)
            mlflow.log_metrics(
                {k: v for k, v in result.items() if type(v) in (int, float)}
            )
            mlflow.log_dict(result, "report.json")
            result["mlflow"] = run.info.run_id
    return result
