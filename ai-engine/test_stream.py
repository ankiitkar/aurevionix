import datetime as dt, json, os, struct, time, subprocess, threading
import numpy as np
import pytest
from websockets.sync.server import serve
import desk, afterclose, kite_feed
from engine import read, save


def tick(token, price, volume, side):
    data = bytearray(32 if not token else 184)
    fields = {0: token, 4: int(price * 100), 28 if not token else 60: int(time.time())}
    if token:
        fields.update(
            {
                16: volume,
                48: 10000,
                64: 500 if side == 1 else 100,
                68: 9990,
                124: 100 if side == 1 else 500,
                128: 10010,
            }
        )
    for k, v in fields.items():
        struct.pack_into(">I", data, k, v)
    return struct.pack(">H", len(data)) + data


@pytest.mark.parametrize("direction", [1, -1])
def test_stream(tmp_path, direction):
    contracts = [
        dict(
            id=2 + j,
            name=str(j),
            side=d,
            strike=k,
            lot=25,
            expiry="2030-01-01",
            tick=0.05,
        )
        for j, (d, k) in enumerate(
            (d, k) for k in (24950, 25050, 25100) for d in (1, -1)
        )
    ]

    def feed(ws):
        assert json.loads(ws.recv())["a"] == "subscribe"
        assert json.loads(ws.recv())["a"] == "mode"
        start = time.monotonic()
        for i in range(280):
            elapsed = time.monotonic() - start
            move = (
                0 if elapsed < 20 else 5 if elapsed < 22 else 16 if elapsed < 23 else 10
            )
            packet = (
                struct.pack(">H", 8)
                + tick(0, 25000 + direction * move, 0, 0)
                + tick(1, 25050, 100 + i, direction)
            )
            for c in contracts:
                packet += tick(c["id"], 100, 100 + i, c["side"] * direction)
            try:
                ws.send(packet)
            except Exception:
                break
            time.sleep(0.1)

    with serve(feed, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        now = int(time.time() * 1000)
        cfg = dict(
            url="ws://127.0.0.1:" + str(server.socket.getsockname()[1]),
            spot=0,
            future=1,
            contracts=contracts,
            start=now - 600000,
            end=now + 2000000,
            capital=50000,
            risk=25,
            limit=1,
            cap=1,
            fees=20,
            bps=12,
            armed=True,
            weights=[],
            version="test",
            day="2025-01-01",
            symbol="NSE:NIFTY 50",
        )
        p = subprocess.Popen(
            [desk.BIN],
            cwd=tmp_path,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        desk.send(p, cfg)
        desk.send(
            p,
            dict(
                at=now, trend=0, votes=direction, candles=0, vol=1, momentum=direction
            ),
        )
        try:
            time.sleep(25)
            desk.send(p, {"stop": True})
            out, _ = p.communicate(timeout=5)
            assert p.returncode == 0
            rows = desk.events(tmp_path)
            assert rows[0]["event"]["kind"] == "entry", out[-600:]
            assert rows[-1]["event"]["why"] == "trail"
            assert rows[-1]["event"]["position"]["contract"]["side"] == direction
            assert rows[-1]["event"]["net"] < 0
            ticks, digest, n = afterclose.convert(tmp_path, 0)
            assert n > 100 and len(ticks) == n
        finally:
            if p.poll() is None:
                p.kill()


def test_labels():
    ticks = np.column_stack((np.arange(1, 301) * 1000, 25000 + np.arange(1, 301)))
    assert [
        v["y"]
        for v in afterclose.labels(
            [
                dict(
                    at=0,
                    index=25000,
                    contract=dict(side=d),
                    x=[],
                    setup=True,
                    prob=None,
                )
                for d in (1, -1)
            ],
            ticks,
        )
    ] == [1, 0]
    assert afterclose.labels([dict(at=0, contract=dict(side=1))], ticks[:20]) == []


def test_approval_insufficient(tmp_path):
    assert not afterclose.train(tmp_path)["approved"]


def test_archive(tmp_path):
    d = tmp_path / "2025-01-02"
    d.mkdir()
    save(d / "features.json", {"rows": []})
    save(d / "candidate.json", {})
    for k in ["wire.parquet", "ledger.jsonl", "samples.jsonl"]:
        (d / k).touch()
    afterclose.process(tmp_path, dt.datetime(2025, 1, 8, 17))
    assert (d / "ledger.jsonl").exists() and not (d / "wire.parquet").exists()


def test_after_close_only(tmp_path):
    d = tmp_path / "2025-01-02"
    d.mkdir()
    save(d / "universe.json", {"spot": 0})
    with (d / "wire.bin").open("wb") as f:
        ts = int(time.time() * 1000)
        payload = b"\x00\x01" + tick(0, 25000, 0, 0)
        f.write(struct.pack("<qI", ts, len(payload)) + payload)
    afterclose.process(tmp_path, dt.datetime(2025, 1, 2, 11))
    assert not (d / "candidate.json").exists()
    afterclose.process(tmp_path, dt.datetime(2025, 1, 2, 16))
    assert read(d / "features.json")["packets"] == 1
    assert (d / "wire.parquet").exists() and not (d / "wire.bin").exists()
    assert not read(d / "candidate.json")["approved"]


def test_frozen_fit(tmp_path):
    for i in range(40):
        path = tmp_path / str(dt.date(2025, 1, 1) + dt.timedelta(days=i))
        path.mkdir()
        rows = [
            dict(
                x=[(i + j) % 4, j % 5], y=j % 2, setup=True, t=i * 86400000 + j * 60000
            )
            for j in range(45)
        ]
        save(path / "features.json", dict(rows=rows))
    before = afterclose.train(tmp_path)
    for row in rows:
        row["y"] = 1 - row["y"]
    save(path / "features.json", dict(rows=rows))
    assert afterclose.train(tmp_path)["weights"] == before["weights"]
    assert not before["approved"]


def test_context(tmp_path, monkeypatch):
    from test_candles import sample

    t, b = sample(65)
    monkeypatch.setattr(desk.paper, "series", lambda *a: (t, b))
    result = desk.context("NSE:NIFTY 50", int(t[-1] + 1), "")
    assert np.isfinite(result["vol"])
    assert -1 <= result["votes"] <= 1
    json.dumps(result, allow_nan=False)


def test_bad_archive_stays(tmp_path):
    d = tmp_path / "2025-01-02"
    d.mkdir()
    save(d / "universe.json", {"spot": 0})
    (d / "wire.bin").write_bytes(b"unfinished")
    with pytest.raises(ValueError):
        afterclose.process(tmp_path, dt.datetime(2025, 1, 2, 16))
    assert (d / "wire.bin").exists()


def test_contract_filter(monkeypatch):
    class Response:
        def json(self):
            return {"data": {"NSE:NIFTY 50": {"instrument_token": 256265}}}

        text = (
            "instrument_token,tradingsymbol,name,expiry,strike,tick_size,lot_size,instrument_type\n1,NIFTYFUT,NIFTY,2025-02-01,0,0.05,50,FUT\n"
            + "".join(
                f"{i+2},ABC{i},NIFTY,2025-01-23,25000,0.05,50,{side}\n"
                for i, side in enumerate(["CE", "PE"] * 3)
            )
        )

    monkeypatch.setattr(kite_feed, "get", lambda *args: Response())
    u = kite_feed.universe("NSE:NIFTY 50", "2025-01-01")
    assert len(u["contracts"]) == 6 and u["future"] == 1
    with pytest.raises(ValueError):
        kite_feed.universe("NSE:BANK", "2025-01-01")
