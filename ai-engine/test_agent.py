import os

os.environ.setdefault("RESEARCH_KEY", "x" * 40)
import server
import agent
import numpy as np
import polars as pl
from engine import execute, save, read
from fastapi.testclient import TestClient


def test_direct_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    client = TestClient(server.app)

    def post(user, **q):
        return client.post(
            "/research/" + str(user), json=q, headers={"x-key": server.KEY}
        )

    def run(**q):
        r = post(1, **q)
        assert r.status_code == 200, r.text
        p = tmp_path / "1" / r.json()["id"]
        out = execute(p, read(p / "config.json"), lambda *args: None)
        save(p / "result.json", out)
        server.state(p, "done", "Complete", 100)
        return p, out

    data = tmp_path / "1" / ("a" * 32)
    data.mkdir(parents=True)
    save(
        data / "config.json",
        dict(action="import", category="candles", minutes=1, symbol="NSE:TEST"),
    )
    server.state(data, "done", "Complete", 100)
    save(data / "result.json", {})
    t = (20000 + np.arange(60)[:, None]) * 1440 + 225 + np.arange(375)
    t = t.flatten()
    price = 100 + np.sin(np.arange(len(t)) * 0.023) * 2
    pl.DataFrame(
        dict(
            ts=pl.from_epoch(t * 60, time_unit="s").dt.replace_time_zone("UTC"),
            open=price,
            high=price + 0.03,
            low=price - 0.03,
            close=price,
            volume=price * 10,
        )
    ).write_parquet(data / "data.parquet")
    model, meta = run(action="agent", dataset=data.name)
    assert len(meta["validation"]) == 6
    assert (
        post(2, action="replay", modelId=model.name, capital=10000).status_code == 400
    )
    assert (
        post(1, action="observe", modelId=model.name, symbol="NSE:TEST").json()[
            "signal"
        ]
        == "WAIT"
    )
    p, r = run(action="replay", modelId=model.name, period="3d", capital=10000)
    assert len(r["daily"]) == 3 and r["trades"] > 0
    assert abs(r["net"] - r["gross"] + r["costs"]) < 1e-6
    assert post(1, action="agentChart", ref=p.name, trade=0).json()["bars"]
    assert post(1, action="report", ref=p.name).json()["result"]["ledger"]
    t, b = agent.read_data(data)
    x, _ = agent.features(t, b)
    y, _ = agent.features(t[41:101], b[41:101])
    np.testing.assert_allclose(x[100], y[-1], atol=1e-8)


def test_wait():
    m = {"validation": [{"enabled": True}] * 6}
    assert agent.decide(m, [5] * 6, 620, 7)[0] == 0
    assert agent.decide(m, [-22] * 6, 620, 7)[0] == -1
    assert agent.decide(m, [22] * 6, 928, 7)[0] == 0
