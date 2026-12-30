import numpy as np
from master import run, summary
from master_rules import rules, CAT
from candle_study import aggregate
from test_candles import sample
from engine import read


def test_prefix():
    assert len(CAT) == 494
    t, b = aggregate(*sample(20), 5)
    full, _ = rules(t, b, b[:, 3], 5)
    partial, _ = rules(t[:-75], b[:-75], b[:-75, 3], 5)
    for k, v in full.items():
        np.testing.assert_array_equal(v[:-75], partial[k], err_msg=k)
        assert np.isin(v, [-1, 0, 1]).all(), k


def test_master(tmp_path):
    t, b = sample(110)
    s = run(
        tmp_path,
        t,
        b,
        b,
        dict(
            brokerage=1,
            tax=1,
            slip=1,
            fees=1,
            lessons={
                "volume": dict(when=[["15.1", 1]], side=1),
                "trend": dict(when=[["2.2", 1]], side=1),
            },
        ),
        lambda n: None,
    )
    assert s["tested"] > 300 and s["verified"] == 0
    assert len(read(tmp_path / "registry.json")) == 494
    assert all(x["signal"] == "WAIT" for x in read(tmp_path / "master.json"))
    assert any(
        x["id"] == "User volume" and x["status"].startswith("Blocked")
        for x in read(tmp_path / "screen.json")
    )
    assert summary(np.array([10.0, -20.0, 5.0]), np.arange(3))["drawdownPct"] == 0.2


def test_approval_and_frozen_selection(tmp_path, monkeypatch):
    import master, master_models

    t, b = sample(300)
    b[:, 0] = 20000
    b[:, 3] = 20010
    b[:, 1] = 20011
    b[:, 2] = 19999

    def stream(t, b, peer, n):
        up = np.ones(len(t), dtype=np.int8)
        return {
            k: up
            for k in (
                "2.2",
                "2.8",
                "3.6",
                "4.1",
                "7.5",
                "8.7",
                "1.30",
                "3.1",
                "5.10",
                "6.6",
            )
        }, up

    monkeypatch.setattr(master, "rules", stream)
    monkeypatch.setattr(master_models, "learn", lambda *a: {})
    cfg = dict(brokerage=0, tax=0, slip=0, fees=0, calls=2)
    result = run(tmp_path, t, b, b, cfg, lambda n: None)
    assert result["verified"] == 2
    assert result["trades"] == 60
    screen = read(tmp_path / "screen.json")
    b[-375 * 30 :, 3] = 19999
    after = run(tmp_path, t, b, b, cfg, lambda n: None)
    assert after["netPct"] < 0
    assert screen == read(tmp_path / "screen.json")


def test_teacher(tmp_path):
    import os

    os.environ.setdefault("RESEARCH_KEY", "a" * 40)
    from server import Command
    from candle_jobs import settings, options
    import pytest

    q = Command(
        action="teach",
        saved=True,
        rule=dict(name="Lesson", conditions=[["3.1", 1]], side=1),
    )
    settings(tmp_path, q)
    assert options(tmp_path)["lessons"]["Lesson"]["side"] == 1
    q.saved = False
    settings(tmp_path, q)
    assert not options(tmp_path)["lessons"]
    q.rule.conditions = [("unknown", 1)]
    with pytest.raises(ValueError):
        settings(tmp_path, q)
