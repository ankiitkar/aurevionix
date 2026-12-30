import datetime as dt
from types import SimpleNamespace
import pytest
import numpy as np
import paper as p
import points
from test_candles import sample


def test_prediction(tmp_path, monkeypatch):
    t, b = sample()
    d = tmp_path / "run" / "0"
    d.mkdir(parents=True)
    report = points.fit(d, t, b, b, dict(cpu=1, calls=5), lambda *a: None)
    assert len(report["report"]) == 24 and len(report["folds"]) == 3
    monkeypatch.setattr(p, "series", lambda *a: (t[:-10], b[:-10]))
    res = p.predict(tmp_path, dict(model="run", symbol=p.jobs.SYMBOLS[0]), int(t[-10]))
    assert res["signal"] in ("LONG", "SHORT", "WAIT")
    assert len(res["probabilities"]) == 24


def test_first_touch_and_reversal():
    b = np.full((12, 4), 100.0)
    b[1, 1] = 111
    b[2, 2] = 88
    labels = points.labels(b, np.array([0]), 10)[0]
    assert labels[points.PRIMARY].tolist() == [1, 0]
    assert labels[points.TASKS.index((1, 15, 5))] == 0
    b[1, 2] = 89
    assert not points.labels(b, np.array([0]), 10).any()


def test_prefix():
    t, b = sample(65)
    a = points.features(t, b, b)
    x = points.features(t[:-51], b[:-51], b[:-51])
    for k in x:
        np.testing.assert_allclose(x[k][-1], a[k][-52], equal_nan=True)


@pytest.mark.parametrize("direction,side,d", [("LONG", "CE", 1), ("SHORT", "PE", -1)])
def test_paper(tmp_path, monkeypatch, direction, side, d):
    now = dt.datetime(2026, 1, 5, 9, 20, tzinfo=p.jobs.IST)
    monkeypatch.setattr(p.jobs, "today", lambda: now)
    monkeypatch.setattr(p.jobs, "session", lambda day: [555, 930])
    monkeypatch.setattr(p.journal, "load", lambda *a: None)
    monkeypatch.setattr(p.journal, "persist", lambda u, i, s: s)
    q = SimpleNamespace(
        connectionId=7,
        roleId=1,
        action="configureDesk",
        symbol=p.jobs.SYMBOLS[0],
        rights=True,
        saved=True,
        capital=50000,
        lossPct=1,
        calls=1,
    )
    with pytest.raises(ValueError, match="Activate"):
        p.command(tmp_path, q)
    model = tmp_path / "run"
    (model / "0").mkdir(parents=True)
    from engine import save

    save(tmp_path / "learning.json", dict(active={"7|" + q.symbol: "run"}))
    save(
        model / "config.json",
        dict(target=q.symbol, connectionId=7, fees=1, slip=1, tax=2, brokerage=1),
    )
    save(model / "result.json", dict(eligible=True))
    save(model / "0" / "pointModel.json", {})
    s = p.command(tmp_path, q)
    assert not s["live"]
    quote = dict(
        timestamp=now.isoformat(),
        depth=dict(
            buy=[dict(price=99, quantity=100)], sell=[dict(price=100, quantity=100)]
        ),
    )
    spot = dict(timestamp=now.isoformat(), last_price=25000)
    monkeypatch.setattr(
        p, "predict", lambda *a: dict(signal=direction, reason="test", reference=25000)
    )
    monkeypatch.setattr(
        p,
        "quotes",
        lambda *a: dict(
            spot=spot,
            quote=quote,
            chain=[dict(symbol="option", side=side, lot=10, strike=1, quote=quote)],
        ),
    )
    p.step(tmp_path, s)
    assert s["count"] == 1 and s["position"]["qty"] == 40
    quote["depth"]["buy"][0]["price"] = 113
    s["enabled"] = False
    for move, level in [(9, -10), (10, 5), (20, 15), (30, 25), (27, 25)]:
        spot["last_price"] = 25000 + d * move
        p.step(tmp_path, s)
        assert s["position"]["stop"] == 25000 + d * level
    spot["last_price"] = 25000 + d * 25
    p.step(tmp_path, s)
    assert s["pnl"] == pytest.approx(516)
    assert not s["position"] and s["records"][0]["reason"] == "Trail"
    assert not p.fresh(dict(timestamp=(now - dt.timedelta(seconds=11)).isoformat()))
