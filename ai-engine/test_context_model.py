import numpy as np
import pytest
import context_model as cm
import points


def test_reference_is_past_only():
    x = {
        k: np.zeros(200)
        for k in (
            "15.trend",
            "5.trend",
            "1.volatility",
            "1.change.volatility",
            "1.change.momentum",
            "1.patternBalance",
        )
    }
    y = np.zeros((200, 24))
    y[:30, 0] = 1
    rows = np.arange(200)
    book = cm.history(x, rows, y, 100)
    y[100:] = 1
    x["1.volatility"][100:] = 100
    assert book == cm.history(x, rows, y, 100)
    ids, n, rates = cm.lookup(x, [90, 150], book)
    assert n.tolist() == [100, 0] and rates[0, 0] == 0.3
    assert cm.decision([0.92, 0.02], (0.6, 0.2), 0, 80)[0] == 0
    assert cm.decision([0.69, 0.65], (0.6, 0.2), 100, 80)[0] == 0


@pytest.mark.parametrize("family", cm.FAMILIES)
def test_storage(tmp_path, family):
    x = np.random.default_rng(3).normal(size=(500, 6)).astype("f")
    pair = cm.train_pair(family, x, (x[:, :2] > 0).astype(int), 1)
    cm.persist(tmp_path, family, pair)
    actual = cm.predict_pair(family, cm.restore(tmp_path, family), x, 1)
    np.testing.assert_allclose(actual, cm.predict_pair(family, pair, x, 1), atol=1e-6)


def test_repeat_trades():
    t = np.arange(225, 600)
    b = np.tile([100.0, 111.0, 99.0, 103.0], (375, 1))
    q = np.zeros((50, 24))
    q[:, points.PRIMARY[0]] = 0.75
    ledger = points.replay(
        np.arange(50), q, t, b, dict(calls=3), 10, (0.65, 0.2), np.full(50, 100)
    )
    assert len(ledger) == 3


def test_forward_frozen_ridge(tmp_path):
    from engine import save

    x = {
        k: np.zeros(200)
        for k in (
            "15.trend",
            "5.trend",
            "1.volatility",
            "1.change.volatility",
            "1.change.momentum",
            "1.patternBalance",
        )
    }
    rows = np.arange(200)
    y = np.zeros((200, 24))
    book = cm.history(x, rows, y, 100)
    save(
        tmp_path / "pointModel.json",
        dict(
            schema=3,
            context=dict(book=book, name="Ridge"),
            features=list(x),
            weights=np.zeros((24, 7)).tolist(),
        ),
    )
    result = cm.forward_review(tmp_path, x, rows[100:], y[100:], points.PRIMARY, 1)
    assert result[0]["minutes"] == 100
    assert result[0]["meanForecastPct"] == pytest.approx(40)
    assert result[1]["observedPct"] == 0


def test_early_session():
    from test_candles import sample

    t, b = sample(65)
    full = points.features(t, b, b)
    for cut in (64 * 375 + 3, 64 * 375 + 5, 64 * 375 + 17):
        prefix = points.features(t[:cut], b[:cut], b[:cut])
        for k in prefix:
            np.testing.assert_allclose(
                prefix[k][-1], full[k][cut - 1], equal_nan=True, err_msg=k
            )


def test_missing_peer_and_target_days():
    from candle_jobs import unmatched_sessions

    common = np.arange(3)*1440+225
    report = unmatched_sessions([(common[:2],), (common[1:],)])
    assert len(report)==2
    assert "BSE:SENSEX" in report[0] and "NSE:NIFTY 50" in report[1]
