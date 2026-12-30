import json
import numpy as np
import opportunity as op
import points
import context_model as cm
from test_candles import sample


def test_watch_fallback_never_qualifies():
    m = np.arange(230, 575)
    p = np.tile([0.55, 0.32], (len(m), 1))
    n = np.full(len(m), 81)
    assert not len(op.select(m, p, n, 5, 3))
    for quota in (1, 2, 3):
        ids = op.select(m, p, n, 5, 3, quota, 0.8)
        assert len(ids) == quota
        assert np.all(np.diff(ids) >= 10)
        changed = p.copy()
        changed[ids[0] + 1 :] = [0.99, 0.01]
        assert op.select(m, changed, n, 5, 3, quota, 0.8)[0] == ids[0]


def test_cap_time_and_misses():
    m = np.array([229, 230, 231, 235, 240, 245, 250, 575, 1670])
    p = np.tile([0.72, 0.2], (len(m), 1))
    n = np.full(len(m), 80)
    n[1] = 79
    p[-1] = [0.54, 0.44]
    ids = op.select(m, p, n, 5, 3)
    assert ids.tolist() == [2, 4, 5]
    s = op.summary(m, p, np.zeros_like(p), ids, np.array([0, 1]))
    assert s["zeroDays"] == 1 and s["perDay"] == 1.5 and s["hitPct"] == 0
    empty = op.summary(m, p, np.zeros_like(p), ids[:0], np.array([0, 1]))
    assert empty["hitPct"] is None and empty["zeroDays"] == 2


def test_frozen_selection_and_replay():
    t, b = sample(58)
    data = points.features(t, b, b)
    rows = np.flatnonzero(((t + 330) % 1440 < 920) & (np.arange(len(t)) >= 375 * 35))
    y = points.labels(b, rows, 10)
    end, mid, cal = 365 * 12, 365 * 16, 365 * 20
    book = cm.history(data, rows, y, end)
    model = op.train(data, rows, t, y, book, end, mid, cal, 3)
    changed = y.copy()
    changed[cal:] = 1 - changed[cal:]
    assert model == op.train(data, rows, t, changed, book, end, mid, cal, 3)
    reports, audit, p, chosen = op.evaluate(
        data, rows[cal:], t, b, y[cal:], json.loads(json.dumps(model)), book, 1, 10
    )
    assert [v["signals"] for v in reports[1:]] == [3, 6, 9]
    assert len(audit) == len(chosen) + 18
    for report in reports:
        assert report["correct"] == sum(
            a["outcome"] == "Target first"
            for a in audit
            if a["policy"] == report["policy"]
        )
    np.testing.assert_allclose(p[-1], op.score(data, rows[-1:], model, book)[0][0])


def test_watch_only_no_orders_and_next_full_minute(tmp_path, monkeypatch):
    import paper
    import datetime as dt
    from types import SimpleNamespace
    from engine import save

    now = dt.datetime(2026, 12, 29, 9, 20, 12, tzinfo=paper.jobs.IST)
    m = int(now.timestamp() // 60)
    monkeypatch.setattr(paper.jobs, "today", lambda: now)
    monkeypatch.setattr(paper.jobs, "session", lambda d: [555, 930])
    monkeypatch.setattr(paper.journal, "load", lambda *a: None)
    monkeypatch.setattr(paper.journal, "persist", lambda u, a, s: s)
    q = SimpleNamespace(
        action="watchDesk",
        rights=True,
        ref="run",
        symbol=paper.jobs.SYMBOLS[0],
        connectionId=3,
        roleId=1,
        calls=3,
    )
    src = tmp_path / q.ref
    (src / "0").mkdir(parents=True)
    save(src / "state.json", dict(status="done"))
    save(src / "config.json", dict(action="learn", target=q.symbol, connectionId=3))
    save(
        src / "0" / "pointModel.json",
        dict(
            opportunity=dict(
                cap=3, watchThreshold=0.43, target=10, horizon=5, approved=False
            ),
            context=dict(book={}),
            stop=10,
        ),
    )
    s = paper.command(tmp_path, q)

    def forbidden(*a):
        raise AssertionError("Order path invoked")

    monkeypatch.setattr(paper, "enter", forbidden)
    monkeypatch.setattr(paper, "quotes", forbidden)
    monkeypatch.setattr(op, "score", lambda *a: (np.array([[0.48, 0.37]]), None, None))

    def feed(folder, state, minute):
        t = np.arange(m - 1, minute)
        b = np.full((len(t), 4), 100.0)
        b[t == m, 2] = 80
        b[t == m + 1, 1] = 112
        return {}, t, b

    monkeypatch.setattr(paper, "market_features", feed)
    paper.step(tmp_path, s)
    assert s["observations"][0]["outcome"] == "Pending"
    now += dt.timedelta(minutes=6)
    paper.step(tmp_path, s)
    assert len(s["observations"]) == 1
    assert s["observations"][0]["outcome"] == "Target first"
    assert not s["position"] and s["count"] == 0
