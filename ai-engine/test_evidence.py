import numpy as np
import pytest
import evidence
import points


def test_feed(tmp_path):
    d = tmp_path / "context"
    d.mkdir()
    f = d / "nifty50.csv"
    header = "available_at,call_oi,put_oi\n"
    a = "1970-01-01T05:31:00+05:30,30,10\n"
    b = "1970-01-01T05:31:01+05:30,10,30\n"

    def load(m):
        return evidence.snapshots(tmp_path, "NSE:NIFTY 50", np.array(m))[0]

    f.write_text(header + a + b)
    assert load([1, 2])["feed.chain"].tolist() == [0.5, -0.5]
    for bad in ([0], [3]):
        with pytest.raises(ValueError):
            load(bad)
    f.write_text(header + a + a)
    with pytest.raises(ValueError):
        load([1])
    with pytest.raises(FileNotFoundError):
        evidence.snapshots(tmp_path, "NSE:NIFTY 50", [1], ["vix"])


def test_both_sides():
    b = np.full((12, 4), 100.0)
    b[1, 1] = 111
    b[2, 2] = 89
    assert points.labels(b, np.array([0]), 15)[0, points.PRIMARY].tolist() == [1, 1]


def test_delay_and_legacy(monkeypatch):
    import opportunity as op

    monkeypatch.setattr(
        op, "score", lambda *args: (np.array([[0.8, 0.1]]), np.array([100]), None)
    )
    b = np.full((13, 4), 100.0)
    b[1, 1] = 112
    b[2, 2] = 89
    t = np.arange(229, 242)
    r = np.array([0])
    y = points.labels(b, r, 10)
    data = {k: np.ones(len(t)) for k in ["1.volatility", "15.trend", "5.momentum"]}
    model = dict(cap=1, horizon=5, target=10, tasks=points.PRIMARY, watchThreshold=0.5)
    for version, expected in [(1, 1), (2, 0)]:
        model["version"] = version
        groups = []
        reports, details, *_ = op.evaluate(
            data, r, t, b, y, model, dict(median=1), 1, 10, groups
        )
        assert reports[0]["correct"] == 1 and reports[1]["correct"] == expected
        assert ("source" in details[0]) == (version == 2)
        assert groups[0]["correct"] == 1


def test_boosted_round_trip():
    import json

    rng = np.random.default_rng(37)
    x = rng.normal(size=(900, 5))
    y = np.column_stack([x[:, 0] > 0, x[:, 1] > 0]).astype(float)
    trees = evidence.fit_trees(x, y, 1)
    p = evidence.predict_trees(x, trees)
    np.testing.assert_allclose(
        evidence.predict_trees(x[-1:], json.loads(json.dumps(trees))), p[-1:]
    )
    assert (p.argmax(1) == y.argmax(1))[y.sum(1) == 1].mean() > 0.9


def test_external_scoring_parity_and_stale_guard(tmp_path):
    import context_model as cm
    import opportunity as op
    import paper
    import json
    from test_candles import sample
    from threadpoolctl import threadpool_limits

    t, b = sample(58)
    r = np.flatnonzero(((t + 330) % 1440 < 920) & (np.arange(len(t)) >= 375 * 35))
    data = points.features(t, b, b)
    y = points.labels(b, r, 10)
    key = "feed.vix"
    # Deliberately encode a label in a synthetic test input to force the external branch. Never used in production.
    data[key] = np.zeros(len(t))
    data[key][r] = (y[:, points.PRIMARY[0]] * 10) + 10
    end, mid, cal = 365 * 12, 365 * 16, 365 * 20
    book = cm.history(data, r, y, end)
    with threadpool_limits(limits=1):
        model = op.train(data, r, t, y, book, end, mid, cal, 3)
    assert "trees" in model
    model["external"] = ["vix"]
    frozen = json.loads(json.dumps(model))
    expected = op.score(data, r[-1:], model, book)[0]
    folder = tmp_path / "context"
    folder.mkdir()
    file = folder / "nifty50.live.csv"
    file.write_text(
        "available_at,vix\n1970-01-01T00:01:00+00:00," + str(data[key][r[-1]]) + "\n"
    )
    live = {k: v[r[-1:]] for k, v in data.items() if k != key}
    state = dict(symbol="NSE:NIFTY 50")
    paper.attach_context(tmp_path, state, 1, frozen, live)
    np.testing.assert_allclose(op.score(live, [-1], frozen, book)[0], expected)
    with pytest.raises(ValueError):
        paper.attach_context(tmp_path, state, 2, frozen, live)
