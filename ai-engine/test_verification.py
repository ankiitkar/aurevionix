import hashlib
import numpy as np
import pytest
import points, verification as v, candle_jobs
from engine import save, read
from test_candles import sample
from types import SimpleNamespace


def test_outcomes():
    b = np.full((60, 4), 100.0)
    rows = np.arange(0, 50, 10)
    b[1, 1] = 110
    b[11, 2] = 90
    b[12, 1] = 115
    b[31, 1:3] = [110, 90]
    b[45, 1] = 110
    for d, expected in [(1, [0, 1, 2, 3, 0]), (-1, [1, 0, 2, 3, 1])]:
        codes, time, *_ = v.outcomes(b, rows, d, 10, 5, 10)
        assert codes.tolist() == expected and time[-1] == 5


def test_replay(tmp_path, monkeypatch):
    t, b = sample()
    old = tmp_path / ("1" * 32)
    base = old / "0"
    base.mkdir(parents=True)
    cfg = dict(cpu=1, calls=5, target=candle_jobs.SYMBOLS[0], verifyOnly=old.name)
    report = points.fit(base, t, b, b, cfg, lambda *a: None)
    save(
        old / "result.json",
        dict(
            indices=[
                dict(
                    points=report,
                    digest=hashlib.sha256(t.tobytes() + b.tobytes()).hexdigest(),
                )
            ],
            eligible=True,
        ),
    )
    monkeypatch.setattr(candle_jobs, "download", lambda *a: (t, b, []))
    save(old / "state.json", dict(status="done"))
    save(
        old / "config.json",
        dict(action="learn", target=cfg["target"], connectionId=1, cpu=1),
    )
    q = SimpleNamespace(
        action="learn",
        symbol="",
        ref=old.name,
        connectionId=1,
        roleId=1,
        cpu=1,
        ram=6,
        rights=True,
    )
    new = tmp_path / candle_jobs.settings(tmp_path, q)["id"]
    result = candle_jobs.research(new, read(new / "config.json"), lambda *a: None)
    assert not result["eligible"] and read(old / "result.json")["eligible"]
    cmd = SimpleNamespace(
        auditTask=2,
        auditBand=-1,
        auditRegime=-1,
        auditSort="highest",
        offset=0,
        auditLimit=25,
    )
    for j in range(24):
        cmd.auditTask = j
        a = v.page(base, cmd)
        z = v.page(new / "0", cmd)
        assert (
            a["total"]
            == sum(r["samples"] for r in a["bands"])
            == report["counts"]["samples"]
        )
        assert a["overview"]["hitPct"] == pytest.approx(
            report["report"][j]["observedPct"], abs=0.0001
        )
        assert a["rows"][0]["probabilityPct"] == pytest.approx(
            z["rows"][0]["probabilityPct"]
        )
        assert a["rows"][0]["probabilityPct"] >= a["rows"][-1]["probabilityPct"]
    cmd.auditRegime = 0
    cmd.auditBand = 19
    assert v.page(base, cmd)["total"] <= a["total"]
    b[0, 0] += 1
    with pytest.raises(ValueError, match="coverage changed"):
        v.rebuild(new, cfg, lambda *a: None)
