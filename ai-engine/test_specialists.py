import json

import numpy as np

import context_model as cm
import points
import specialists
from test_candles import sample


def test_stack_time_isolation_and_reloaded_paper_parity(tmp_path):
    t, b = sample(100)
    data = points.features(t, b, b)
    rows = np.flatnonzero(((t + 330) % 1440 < 920) & (np.arange(len(t)) >= 375 * 30))
    y = points.labels(b, rows, 10)
    end, mid, cal = 365 * 40, 365 * 45, 365 * 50
    primary = points.PRIMARY

    def train(truth):
        return specialists.train(
            data, rows, t, b, truth, end, mid, cal, len(rows), primary
        )

    model, report = train(y)
    assert model and len(report) == 10
    assert model["expertThrough"] < model["screenThrough"] < model["masterThrough"]
    changed = y.copy()
    changed[cal:] = 1 - changed[cal:]
    assert train(changed)[0] == model
    book = cm.history(data, rows, y, end)
    meta = json.loads(
        json.dumps(
            dict(
                context=dict(
                    book=book,
                    name=specialists.NAME,
                    stack=model,
                    policy=specialists.POLICY,
                )
            )
        )
    )
    expected = specialists.infer(data, rows[cal:], model)[-1]
    _, counts, rates = cm.lookup(data, rows[-1:], book)
    if counts[0] >= book["minimum"]:
        expected = 0.8 * expected + 0.2 * rates[0, primary]
    q = np.zeros(24)
    cm.live(tmp_path, {k: v[rows[-1:]] for k, v in data.items()}, meta, q, primary)
    np.testing.assert_allclose(q[primary], expected, atol=1e-9)


def test_frequency_limits_and_inactive_days():
    t = np.array([229, 230, 234, 239, 1669])
    q = np.array([[0.7, 0.2], [0.8, 0.1], [0.1, 0.7], [0.9, 0.05], [0.5, 0.4]])
    truth = np.array([[1, 0], [1, 0], [1, 0], [1, 0], [0, 1]])
    result = specialists.frequency(
        t, np.arange(5), q, truth, [0, 1], np.full(5, 80), 80, 2
    )
    assert result == dict(
        sessions=2,
        signals=2,
        perDay=1,
        daysWithTwoOrMore=1,
        daysWithoutSignals=1,
        hits=1,
        hitPct=50,
    )
