import numpy as np
from candle_study import *
from candle_book import SYMBOLS


def sample(n=120):
    t = ((np.arange(n) + 19000)[:, None] * 1440 + 225 + np.arange(375)).flatten()
    r = np.random.default_rng(112)
    o = 20000 + r.normal(0, 16, len(t)).cumsum()
    c = o + r.normal(0, 9, len(t))
    return t, np.column_stack((o, np.maximum(o, c) + 2, np.minimum(o, c) - 2, c))


def test_candles(tmp_path):
    t, b = sample()
    assert len(BOOK) == 61
    assert len(aggregate(t, b, 60)[0]) == 720
    assert len(aggregate(t[:-1], b[:-1], 375)[0]) == 119
    res = fit(
        tmp_path,
        t,
        b,
        (t, b),
        dict(
            cpu=1,
            slip=1,
            brokerage=1,
            tax=1,
            fees=1,
            rules={"test": dict(conditions=[["Inside", 1]], side=1)},
            calls=5,
            lossPct=1,
        ),
        lambda *a: None,
    )
    assert res["sessions"] == 120


def test_future_unchanged():
    t, b = sample(40)
    t2, b2 = t[: 375 * 32], b[: 375 * 32]
    cut = 19030
    centers = np.zeros((12, 16))

    def extract(tt, bb):
        return build(
            tt, bb, cut, 10, {}, lambda *a: None, centers=centers, peer=(tt, bb)
        )[3]

    x = extract(t, b)
    z = extract(t2, b2)
    for k in z:
        np.testing.assert_allclose(x[k][: len(z[k])], z[k], equal_nan=True, err_msg=k)


def test_integrated(tmp_path, monkeypatch):
    import os, datetime as dt

    os.environ.setdefault("RESEARCH_KEY", "z" * 40)
    import server, candle_jobs
    from fastapi.testclient import TestClient
    from engine import execute, read, save

    monkeypatch.setattr(server, "ROOT", tmp_path)
    client = TestClient(server.app)

    def send(a, user=1, **kw):
        return client.post(
            "/research/" + str(user),
            headers={"x-key": server.KEY},
            json=dict(action=a, **kw),
        )

    assert len(send("knowledge").json()["library"]) == 61
    assert (
        send(
            "manual",
            saved=True,
            rule=dict(name="Test", conditions=[["HammerSupport", 1]], side=1),
        ).status_code
        == 200
    )
    assert (
        send(
            "manual",
            saved=True,
            rule=dict(name="Unsafe", conditions=[["bad", 1]], side=1),
        ).status_code
        == 400
    )
    t, b = sample()
    monkeypatch.setattr(candle_jobs, "download", lambda *a: (t, b, []))
    job = send(
        "learn",
        start="2021-01-01",
        end="2022-12-01",
        rights=True,
        roleId=1,
        connectionId=1,
    )
    p = tmp_path / "1" / job.json()["id"]
    cfg = read(p / "config.json")
    result = execute(p, cfg, lambda *a: None)
    save(p / "result.json", result)
    server.state(p, "done", "Complete", 100)
    assert len(result["indices"]) == 2
    assert send("evidence", ref=p.name, section="portfolio").status_code == 200
    assert send("activate", ref=p.name, connectionId=1, roleId=1).status_code == 400
    assert send("evidence", ref=p.name).status_code == 200
    assert send("evidence", user=2, ref=p.name).status_code == 400
    assert send("evidence", ref=p.name, trade=2).status_code == 400
    assert not list(p.rglob("*.csv"))


def test_calendar():
    from candle_jobs import session
    from datetime import date

    assert session(date(2026, 1, 26), {}) is None
    assert session(date(2026, 1, 27), {}) == [555, 930]
    assert session(date(2026, 1, 27), {"2026-01-27": None}) is None


def test_risk_limits():
    n = 10
    prob = np.tile([0.0, 0.0, 1.0], (n, 1))

    def test(r):
        return metrics(
            np.full(n, 2),
            prob,
            np.array(r),
            1,
            np.zeros(n),
            dict(calls=5, lossPct=1),
            [-400, 0, 400],
        )

    assert test([1] * n)["trades"] == 5
    assert test([-150] * n)["trades"] == 1
    assert test([550] * n)["trades"] == 1
    assert test([250] + [-100] * 9)["daily"][0]["protected"]


def test_account_replay(tmp_path):
    from candle_jobs import account_replay, read, save

    for i in range(2):
        p = tmp_path / str(i)
        p.mkdir()
        save(
            p / "decisions.json",
            [
                dict(
                    minute=300 + j * 15,
                    signal="LONG",
                    movement=25 + i,
                    actual=5 - i,
                    confidence=70,
                )
                for j in range(10)
            ],
        )
    score = account_replay(
        tmp_path,
        dict(calls=5, lossPct=1, tax=1, fees=1, slip=1, brokerage=1),
        "decisions",
    )
    assert score["trades"] == 5
    assert score["netPct"] < 0
    assert {x["symbol"] for x in read(tmp_path / "portfolio.json")} == {"BSE:SENSEX"}


def test_session_validation(monkeypatch):
    import datetime as dt, candle_jobs, pytest

    def rows(d):
        start = dt.datetime(2026, 1, d, 9, 15, tzinfo=candle_jobs.IST)
        return [
            [(start + dt.timedelta(minutes=i)).isoformat(), 10, 11, 9, 10, 0]
            for i in range(375)
        ]

    data = rows(27) + rows(28)[:-1]
    monkeypatch.setattr(candle_jobs, "request", lambda *args: data)
    monkeypatch.setattr(
        candle_jobs, "today", lambda: dt.datetime(2026, 1, 29, tzinfo=candle_jobs.IST)
    )

    def get():
        return candle_jobs.download(
            1, dict(start="2026-01-27", end="2026-01-28"), SYMBOLS[0], lambda *a: None
        )

    t, b, excluded = get()
    assert len(t) == 375 and excluded == ["2026-01-28"]
    data.append(data[-1])
    with pytest.raises(ValueError):
        get()


def test_schedule_once(tmp_path, monkeypatch):
    import datetime as dt, threading, candle_jobs
    from engine import save, read

    now = dt.datetime(2026, 1, 27, 15, 51, tzinfo=candle_jobs.IST)
    monkeypatch.setattr(candle_jobs, "today", lambda: now)
    folder = tmp_path / "42"
    folder.mkdir()
    save(
        folder / "learning.json",
        dict(
            active={},
            rules={},
            schedules={
                "1": dict(last="2026-01-26", start="2024-01-01", connectionId=1)
            },
        ),
    )

    class Stop:
        def __init__(self):
            self.n = 0

        def wait(self, timeout):
            self.n += 1
            return self.n > 2

    candle_jobs.schedule(tmp_path, threading.Lock(), Stop())
    jobs = list(folder.glob("*/config.json"))
    assert len(jobs) == 1
    assert read(jobs[0])["end"] == "2026-01-27"


def test_hammer_confirmation(monkeypatch):
    import candle_book

    v = np.zeros(42, dtype=int)
    v[-2] = 100
    monkeypatch.setattr(candle_book.ta, "CDLHAMMER", lambda *args: v)
    c = np.arange(150.0, 108.0, -1)
    bars = np.column_stack((c + 0.1, c + 0.5, c - 0.5, c))
    bars[-2] = [111, 111.3, 110.4, 111.2]
    bars[-1] = [111.2, 113, 111, 112]
    assert candle_book.signals(bars)[1]["HammerSupport"][-1]
    bars[-1, 2] = 108
    assert not candle_book.signals(bars)[1]["HammerSupport"][-1]
