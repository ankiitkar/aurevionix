import os

os.environ.setdefault("RESEARCH_KEY", "t" * 48)
import server
from fastapi.testclient import TestClient
from engine import save
import numpy as np
import polars as pl
from datetime import datetime, timedelta, timezone


def test_legacy_chart(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    data, model, build = [tmp_path / "1" / (x * 32) for x in "abc"]
    for p in [data, model, build]:
        p.mkdir(parents=True)
    ts = [
        datetime(2026, 1, 1, 3, 45, tzinfo=timezone.utc) + timedelta(minutes=i)
        for i in range(160)
    ]
    pl.DataFrame(
        dict(
            ts=ts,
            open=np.full(160, 100.0),
            high=np.full(160, 101.0),
            low=np.full(160, 99.0),
            close=np.full(160, 100.0),
        )
    ).write_parquet(data / "data.parquet")
    save(
        model / "config.json",
        dict(dataset=data.name, start="2026-01-01", end="2026-01-02", frames=[1, 3]),
    )
    save(
        model / "schema.json",
        dict(dataset=data.name, sampleCount=100, folds=[50, 60, 70, 80]),
    )
    np.save(model / "val0.npy", np.ones(10))
    save(
        build / "config.json",
        dict(
            action="build",
            modelId=model.name,
            capital=50000,
            fees=1,
            slip=2,
            tax=2,
            brokerage=2,
        ),
    )
    save(
        build / "result.json",
        dict(
            rules=dict(
                above=True,
                entry=0,
                exit=-1,
                hold=3,
                allocation=0.5,
                stop=0.03,
                target=0.05,
            )
        ),
    )
    server.state(build, "done", "done")
    client = TestClient(server.app)

    def fetch(user=1):
        return client.post(
            f"/research/{user}",
            json=dict(action="example", strategy=build.name, candidate=0),
            headers={"x-key": server.KEY},
        )

    assert fetch(2).status_code == 400
    first = fetch().json()["example"]
    assert first["candles"][first["entryIndex"]][0] == "2026-01-01T11:06:00+05:30"
    assert first["exitIndex"] == first["entryIndex"] + 3
    (model / "val0.npy").unlink()
    assert fetch().json()["example"] == first
    (build / "example-0.json").unlink()
    assert fetch().json()["chartMessage"]
