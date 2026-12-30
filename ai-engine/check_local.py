"""Offline API smoke test. Uses a temporary store and never connects to a broker."""

import os, tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as td:
    os.environ["AVX_DATA"] = td
    import local
    from fastapi.testclient import TestClient
    from unittest.mock import patch

    client = TestClient(local.app, base_url=local.ORIGIN)
    assert client.get("/").status_code == 200
    assert client.post("/api/v1/status", json={}).status_code == 403
    client.headers.update({"origin": local.ORIGIN, "x-avx": "1"})

    def post(name, **kw):
        return client.post("/api/v1/" + name, json=kw)

    assert not post("status").json()["data"]["running"]
    assert post("order").status_code == 400
    book = post("research", action="knowledge").json()["data"]
    assert len(book["library"]) == 61 and len(book["catalog"]) == 494
    assert (
        post(
            "research",
            action="learn",
            rights=True,
            start="2020-01-01",
            end="2025-12-01",
            symbol="NSE:NIFTY 50",
        ).status_code
        == 400
    )
    with patch.dict(local.kite_feed.TOKEN, {"user": "local-test"}):
        job = post(
            "research",
            action="learn",
            rights=True,
            start="2020-01-01",
            end="2025-12-01",
            symbol="NSE:NIFTY 50",
        ).json()["data"]["id"]
        assert post("research", action="cancel", ref=job).status_code == 200
        assert (
            post("research", action="list").json()["data"]["jobs"][0]["status"]
            == "cancelled"
        )
    assert client.post("/internal/history", json={}).status_code == 403
    print("Offline checks passed")
