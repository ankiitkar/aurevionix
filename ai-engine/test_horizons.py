from datetime import datetime, timezone, timedelta
import numpy as np
import polars as pl
import pytest
from horizons import multiscale, chain_features
from engine import execute


def sample(n=375):
    t = datetime(2024, 1, 1, 3, 45, tzinfo=timezone.utc)
    return pl.DataFrame(
        dict(
            ts=[t + timedelta(minutes=i) for i in range(n)],
            open=np.full(n, 100),
            close=np.arange(n) + 101,
            high=np.arange(n) + 102,
            low=np.full(n, 95),
            volume=np.ones(n),
        )
    )


def test_close_only():
    d = sample()
    f, _, counts = multiscale(d, 1, [30, 60, 1440])
    assert counts["3m"] == 125 and counts["day"] == 1
    assert f["3m_available"][:3].to_list() == [0, 0, 1]
    assert f["3m_body"][3] == pytest.approx(0.03)
    _, _, counts = multiscale(d.slice(1), 1, [1440])
    assert counts["day"] == 0 and counts["3m"] == 124
    with pytest.raises(ValueError):
        multiscale(d, 5, [1])


def test_chain(tmp_path):
    (tmp_path / "source.csv").write_text(
        "timestamp,strike,expiry,side,premium,oi,volume,buy_volume,sell_volume\n"
        + "2024-01-01T09:15:00+05:30,100,2024-01-04,CE,5,80,20,14,6\n2024-01-01T09:15:00+05:30,100,2024-01-04,PE,4,40,10,2,8"
    )
    cfg = dict(cpu=1, ram=2, category="chain", action="import")
    execute(tmp_path, cfg, lambda *a: None)
    df, cols, info = chain_features(tmp_path, cfg, sample(), "abc")
    assert df["chain_abc_pcr"][0] is None and df["chain_abc_pcr"][1] == 0.5
    assert df["chain_abc_pcr"][16] is None
    assert info["rows"] == 15


def test_incremental(tmp_path):
    cfg = dict(cpu=1, ram=2, category="candles", action="import", minutes=1)
    for i in range(2):
        p = tmp_path / str(i)
        p.mkdir()
        (p / "source.csv").write_text(
            f"timestamp,open,high,low,close,volume\n2024-01-01T09:1{5 + i}:00+0530,1,2,1,1,0"
        )
        if i:
            cfg["extend"] = "0"
        assert execute(p, cfg, lambda *a: None)["rows"] == i + 1


def test_separate_jobs(tmp_path):
    import subprocess, sys, os
    from engine import read, save

    root = tmp_path / "primary"
    root.mkdir()
    save(root / "config.json", dict(category="candles", symbol="TEST", minutes=1))
    d = pl.concat(
        [
            sample().with_columns((pl.col("ts") + pl.duration(days=k)).alias("ts"))
            for k in range(7)
        ]
    )
    prices = 100 + np.sin(np.arange(len(d)) * 0.25)
    d.with_columns(
        pl.Series("open", prices),
        pl.Series("close", prices + 0.01),
        pl.Series("high", prices + 0.2),
        pl.Series("low", prices - 0.2),
    ).write_parquet(root / "data.parquet")
    p = tmp_path / "model"
    p.mkdir()
    cfg = dict(
        action="train",
        dataset="primary",
        model="auto",
        tuning=1,
        frames=[1, 3, 5, 15, 60, 1440],
        cpu=1,
        ram=3,
        start="2024-01-01",
        end="2024-01-08",
        capital=50000,
        trials=20,
        slip=1,
        tax=1,
        fees=1,
        brokerage=1,
    )
    save(p / "config.json", cfg)
    for action in ["train", "build", "test"]:
        assert read(p / "config.json")["action"] == action
        subprocess.run(
            [sys.executable, "worker.py", str(p)],
            check=True,
            env={**os.environ, "MLFLOW_TRACKING_URI": ""},
        )
        state = read(p / "state.json")
        assert state["status"] == "done", state
        result = read(p / "result.json")
        if action == "train":
            assert len(result["validationRanking"]) == 3
            assert result["coverage"]["completedBars"]["3m"] == 875
        assert "nextJob" not in result
        if action == "train":
            p = tmp_path / "build"
            p.mkdir()
            save(
                p / "config.json", dict(cfg, action="build", modelId="model", minWin=50)
            )
        elif action == "build":
            p = tmp_path / "test"
            p.mkdir()
            save(
                p / "config.json",
                dict(
                    cfg,
                    action="test",
                    strategy="build",
                    candidate=result["candidates"][0]["candidate"],
                    period="1d",
                ),
            )
    assert len(result["curve"]) == 1
    from experiments import trade_chart

    assert trade_chart(p, 0)["candles"] == read(p / "example.json")["candles"]
    assert result["trades"] > 0


def test_clock(tmp_path):
    import os, time

    os.environ.setdefault("RESEARCH_KEY", "f" * 64)
    from server import item, state
    from engine import save

    save(tmp_path / "config.json", dict(action="train"))
    clock = tmp_path / "began"
    clock.touch()
    ts = time.time() - 9
    os.utime(clock, (ts, ts))
    state(tmp_path, "running", "testing", 50)
    assert item(tmp_path)["elapsed"] >= 9 and item(tmp_path)["remaining"] > 5


def test_windows():
    from experiments import bounds

    days = [str((datetime(2024, 1, 1) + timedelta(days=i)).date()) for i in range(91)]
    assert bounds(days, dict(period="1m"), 72) == (60, 91)
    assert bounds(days, dict(period="15d"), 72) == (76, 91)
    assert bounds(
        days, dict(period="custom", since="2024-01-04", until="2024-01-05"), 72
    ) == (3, 5)
    assert bounds(days, dict(period="reserved"), 72) == (72, 91)
    assert bounds(["2024-01-05"] * 4 + ["2024-01-08"] * 3, dict(period="1d"), 5) == (
        4,
        7,
    )
    with pytest.raises(ValueError):
        bounds(days, dict(period="60m"), 72)


def test_sizing():
    from evaluate import simulate

    prices = np.array([100, 100, 110, 110, 121], dtype=float)
    cfg = dict(capital=1000, tax=0, fees=0, brokerage=0, slip=0)
    rules = dict(
        allocation=1, above=True, entry=0, exit=-1, hold=1, stop=0.2, target=0.3
    )

    def run(**values):
        return simulate(
            (None, prices, prices, prices, prices),
            np.ones(5),
            rules,
            dict(cfg, **values),
        )

    assert run(capital=99)["trades"] == 0
    assert run(normalized=True)["returnPct"] == pytest.approx(21)
    assert run()["net"] == pytest.approx(210)
    assert run(reinvest=False)["net"] == pytest.approx(199)
