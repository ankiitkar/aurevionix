"""Read-only Kite market gateway. Session credentials live in memory."""

import csv, io, os, re, datetime as dt, hashlib, threading, time
from urllib.parse import urlencode
import httpx
from candle_book import SYMBOLS

TOKEN = {}
LOCK = threading.Lock()
LAST = 0.0
BASE = "https://api.kite.trade"


def login_url():
    key = os.getenv("KITE_API_KEY", "")
    if not key or not os.getenv("KITE_API_SECRET"):
        raise ValueError(
            "Set KITE_API_KEY and KITE_API_SECRET in backend/.env and restart"
        )
    return "https://kite.zerodha.com/connect/login?" + urlencode(
        {"v": 3, "api_key": key}
    )


def exchange(request):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,256}", request):
        raise ValueError("Invalid request token")
    key = os.environ["KITE_API_KEY"]
    checksum = hashlib.sha256(
        (key + request + os.environ["KITE_API_SECRET"]).encode()
    ).hexdigest()
    r = httpx.post(
        BASE + "/session/token",
        headers={"X-Kite-Version": "3"},
        data=dict(api_key=key, request_token=request, checksum=checksum),
        timeout=10,
        trust_env=False,
    )
    if not r.is_success:
        raise ValueError("Session exchange failed. Sign in again.")
    data = r.json()["data"]
    if os.getenv("KITE_USER_ID") and os.environ["KITE_USER_ID"] != data["user_id"]:
        raise ValueError("Unexpected broker account")
    TOKEN.update(key=key, access=data["access_token"], user=data["user_id"])


def get(path, params=None):
    global LAST
    if not TOKEN:
        raise ValueError("Connect Zerodha for this session")
    with LOCK:
        time.sleep(max(0, LAST + 0.5 - time.monotonic()))
        LAST = time.monotonic()
    r = httpx.get(
        BASE + path,
        params=params,
        headers={
            "X-Kite-Version": "3",
            "Authorization": "token " + TOKEN["key"] + ":" + TOKEN["access"],
        },
        trust_env=False,
        timeout=22,
    )
    if r.status_code in (401, 403):
        TOKEN.clear()
    if not r.is_success:
        raise ValueError(
            f"Kite HTTP {r.status_code}. Check account, session and market permissions"
        )
    return r


def history(symbol, start, end):
    idx = SYMBOLS.index(symbol)
    token = (256265, 265)[idx]
    return get(
        f"/instruments/historical/{token}/minute",
        {"from": start + " 09:15:00", "to": end + " 15:29:59"},
    ).json()["data"]["candles"]


def universe(symbol, day):
    idx = SYMBOLS.index(symbol)
    exchange, name = (("NFO", "NIFTY"), ("BFO", "SENSEX"))[idx]
    quote = get("/quote/ltp", {"i": symbol}).json()["data"][symbol]
    rows = [
        r
        for r in csv.DictReader(io.StringIO(get("/instruments/" + exchange).text))
        if r["name"] == name and r["expiry"] >= day
    ]
    future = min(
        (r for r in rows if r["instrument_type"] == "FUT"), key=lambda r: r["expiry"]
    )
    options = [r for r in rows if r["instrument_type"] in ("CE", "PE")]
    expiry = min(r["expiry"] for r in options)
    contracts = [
        dict(
            id=int(r["instrument_token"]),
            name=r["tradingsymbol"],
            expiry=expiry,
            expiry_ms=int(
                dt.datetime.fromisoformat(expiry + "T15:30:00+05:30").timestamp() * 1000
            ),
            strike=float(r["strike"]),
            lot=int(r["lot_size"]),
            tick=float(r["tick_size"]),
            side=1 if r["instrument_type"] == "CE" else -1,
        )
        for r in options
        if r["expiry"] == expiry
        and int(r["lot_size"]) > 0
        and float(r["tick_size"]) > 0
    ]
    if not 6 <= len(contracts) <= 2998:
        raise ValueError("Incomplete or oversized option universe")
    return dict(
        spot=int(quote["instrument_token"]),
        future=int(future["instrument_token"]),
        contracts=contracts,
    )


def ws_url():
    return "wss://ws.kite.trade/?" + urlencode(
        dict(api_key=TOKEN["key"], access_token=TOKEN["access"])
    )
