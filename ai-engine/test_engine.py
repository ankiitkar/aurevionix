import os, datetime as dt, base64

os.environ.setdefault("RESEARCH_KEY", "t" * 48)
import server
from fastapi.testclient import TestClient
import pytest
import numpy as np
from engine import execute, read, save
from evaluate import simulate
from models import fit


@pytest.mark.parametrize(
    "with_export", [True, False], ids=["onnx", "without_converter"]
)
def test_research(tmp_path, monkeypatch, with_export):
    if not with_export:

        def unavailable(*args):
            raise ImportError("No converter")

        monkeypatch.setattr("engine.export", unavailable)
    monkeypatch.setattr(server, "ROOT", tmp_path)
    client = TestClient(server.app)
    headers = {"x-key": server.KEY}

    def request(action, **kw):
        r = client.post("/research/1", json=dict(action=action, **kw), headers=headers)
        assert r.status_code == 200, r.text
        return r.json()

    def run(ref):
        p = tmp_path / "1" / ref
        res = execute(p, read(p / "config.json"), lambda *a: None)
        save(p / "result.json", res)
        server.state(p, "done", "done")
        return res

    data = request("upload", source="Unit fixture", symbol="TEST", rights=True)["id"]
    rows = ["timestamp,open,high,low,close,volume"]
    for i in range(900):
        price = 100 + 4 * np.sin(i / 6)
        rows.append(
            f"{dt.date(2018, 1, 1) + dt.timedelta(days=i)}T00:00:00Z,{price},{price + 0.1},{price - 0.1},{price},100"
        )
    request(
        "append", ref=data, chunk=base64.b64encode("\n".join(rows).encode()).decode()
    )
    request("finish", ref=data)
    assert run(data)["rows"] == 900
    assert (
        client.post(
            "/research/2", json={"action": "report", "ref": data}, headers=headers
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/research/1", json={"action": "list"}, headers={"x-key": "bad"}
        ).status_code
        == 403
    )
    model = request("train", dataset=data)["id"]
    metrics = run(model)
    if with_export:
        assert metrics["onnxMaxError"] < 0.0001
    else:
        assert metrics["onnxUnavailable"] == "ImportError"
    strategy = request("build", modelId=model)["id"]
    built = run(strategy)
    assert len(built["candidates"]) > 1
    choice = next(r for r in built["candidates"] if r["winPct"] >= 50)
    rejected = next(r for r in built["candidates"] if r["winPct"] < 50)
    assert (
        client.post(
            "/research/1",
            json=dict(
                action="test",
                strategy=strategy,
                candidate=rejected["candidate"],
                capital=50000,
            ),
            headers=headers,
        ).status_code
        == 400
    )
    assert len(choice["folds"]) == 3
    assert "capital" not in read(tmp_path / "1" / strategy / "config.json")
    args = dict(strategy=strategy, candidate=choice["candidate"])
    assert request("example", **args)["example"]["candles"]
    request("bookmark", saved=True, **args)
    assert request("report", ref=strategy)["result"]["saved"] == [choice["candidate"]]
    assert (
        client.post(
            "/research/2", json=dict(action="example", **args), headers=headers
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/research/1", json=dict(action="test", **args), headers=headers
        ).status_code
        == 400
    )
    report = run(request("test", **args, capital=50000, compare=[10000, 25000])["id"])
    assert len(report["comparison"]) == 2
    assert report["trades"] and report["curve"]
    assert (
        abs(
            sum(t[6] for t in read(next(tmp_path.glob("1/*/trades.json"))))
            - report["net"]
        )
        < 0.001
    )


def test_tie():
    a = np.array([100, 100, 100])
    cfg = dict(slip=0, fees=0, tax=0, brokerage=0, capital=100)
    s = dict(above=True, entry=0, exit=0, allocation=1, hold=1, stop=0.1, target=0.1)
    assert simulate((None, a, a + 20, a - 20, a), [1] * 3, s, cfg)[
        "net"
    ] == pytest.approx(-10)


@pytest.mark.parametrize("name,param", [("lightgbm", 8), ("xgboost", 2), ("gru", 1)])
def test_models(name, param):
    if name == "gru":
        pytest.importorskip("torch")
    x = np.random.default_rng(1).normal(size=(400, 4)).astype("float32")
    assert np.isfinite(
        fit(x, x[:, 0], x[:20], dict(model=name, cpu=1, gpu=0), param)
    ).all()


def test_background(tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(server, "ROOT", tmp_path)
    with TestClient(server.app) as c:

        def post(action, **kw):
            r = c.post(
                "/research/7",
                json=dict(action=action, **kw),
                headers={"x-key": server.KEY},
            )
            assert r.status_code == 200, r.text
            return r.json()

        for line, expected in [("1,2,1,1,0", "done"), ("5,2,1,1,0", "failed")]:
            ref = post("upload", source="fixture", symbol="TEST", rights=True)["id"]
            payload = (
                "timestamp,open,high,low,close,volume\n2020-01-01T00:00:00Z," + line
            )
            post("append", ref=ref, chunk=base64.b64encode(payload.encode()).decode())
            post("finish", ref=ref)
            for i in range(160):
                report = post("report", ref=ref)
                if report["status"] in ("failed", "done"):
                    break
                time.sleep(0.25)
            assert report["status"] == expected, report


def test_context(tmp_path):
    from engine import frame
    import polars as pl
    from datetime import datetime, timedelta, timezone

    bars = tmp_path / "bars"
    aux = tmp_path / "macro"
    bars.mkdir()
    aux.mkdir()
    times = [
        datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)
        for i in range(401)
    ]
    save(bars / "config.json", dict(category="candles"))
    save(aux / "config.json", dict(category="india_vix"))
    pl.DataFrame(
        {
            "ts": times,
            "close": np.ones(401),
            "volume": np.ones(401),
            "high": np.ones(401),
            "low": np.ones(401),
        }
    ).write_parquet(bars / "data.parquet")
    pl.DataFrame({"ts": times, "price": np.arange(401)}).write_parquet(
        aux / "data.parquet"
    )
    df, cols = frame(
        tmp_path / "job",
        dict(
            dataset="bars",
            context=["macro"],
            start="2019-01-01",
            end="2022-01-01",
            cpu=1,
            ram=2,
        ),
    )
    assert df.select(cols)["india_vix_macro_price"][200] == 199
