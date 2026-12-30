import pytest
from execution import simulate
from engine import read, save
from test_candles import sample

def test_limit_and_wait(tmp_path):
    t, b = sample(2)
    save(tmp_path / "decisions.json", [dict(minute=int(t[i]), signal=s) for i,s in [(15,"WAIT"),(30,"LONG"),(45,"SHORT"),(390,"SHORT")]])
    result = simulate(tmp_path,t,b,dict(calls=1,lossPct=1,tax=1,fees=1,slip=1,brokerage=1))
    assert result["trades"] == 2
    assert [x["side"] for x in read(tmp_path/"execution.json")] == ["LONG","SHORT"]

@pytest.mark.parametrize("symbol",["BSE:SENSEX","NSE:NIFTY 50"])
def test_single(tmp_path,monkeypatch,symbol):
    import candle_jobs
    t,b = sample()
    monkeypatch.setattr(candle_jobs, "download", lambda *args:(t,b,[]))
    cfg=dict(target=symbol, start="2022-01-01", end="2022-06-30",rules={},lessons={},cpu=1,calls=5,lossPct=1,tax=1,fees=1,slip=1,brokerage=1)
    result=candle_jobs.research(tmp_path,cfg,lambda *args:None)
    assert [r["symbol"] for r in result["indices"]]==[symbol]
    assert (tmp_path/"0"/"execution.json").exists()
