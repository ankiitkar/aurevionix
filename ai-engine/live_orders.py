"""Single-account Kite execution. One owner thread, durable intent before every POST."""
import datetime as dt
import json
import math
import os
import queue
import re
import secrets
import sqlite3
import threading
import time
from decimal import Decimal, ROUND_HALF_UP

import httpx
from pydantic import BaseModel, ConfigDict, Field

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
FINAL = {"COMPLETE", "CANCELLED", "REJECTED"}


def clock():
    return int(time.time() * 1000)


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    premium: float = Field(gt=0, le=1e8)
    loss: float = Field(gt=0, le=1e8)
    entries: int = Field(default=3, ge=1, le=100000, strict=True)


class Halt(Exception):
    pass


class Kite:
    def __init__(self, token):
        self.client = httpx.Client(base_url="https://api.kite.trade", trust_env=False,
            timeout=3, headers={"X-Kite-Version": "3",
            "Authorization": "token " + token["key"] + ":" + token["access"]})

    def request(self, method, path, **kw):
        response = self.client.request(method, path, **kw)
        if response.status_code != 200:
            raise Halt(f"Kite HTTP {response.status_code} on {path}. Check Kite orders and positions.")
        data = response.json()
        if data.get("status") != "success":
            raise Halt("Unexpected Kite response. Check the order book.")
        return data["data"]

    def get(self, path):
        return self.request("GET", path)

    def place(self, fields):
        return str(self.request("POST", "/orders/regular", data=fields)["order_id"])

    def cancel(self, oid):
        if not re.fullmatch("[0-9]+", oid):
            raise Halt("Invalid broker order ID")
        self.request("DELETE", "/orders/regular/" + oid)

    def close(self):
        self.client.close()


class Journal:
    def __init__(self, root, account):
        root.mkdir(parents=True, exist_ok=True)
        self.file = root / "real-orders.sqlite3"
        self.account = account
        with self.open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS live(id INTEGER PRIMARY KEY, account TEXT, day TEXT, ms INTEGER, event TEXT, state TEXT)")

    def open(self):
        return sqlite3.connect(self.file, timeout=3)

    def last(self):
        with self.open() as db:
            row = db.execute("SELECT state FROM live WHERE account=? ORDER BY id DESC LIMIT 1", (self.account,)).fetchone()
        return json.loads(row[0]) if row else {}

    def write(self, state, event):
        with self.open() as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("INSERT INTO live(account,day,ms,event,state) VALUES(?,?,?,?,?)",
                (self.account, state["day"], clock(), event, json.dumps(state, allow_nan=False)))

    def log(self):
        with self.open() as db:
            rows = db.execute("SELECT day,ms,event,state FROM live WHERE account=? AND event!='trail' ORDER BY id DESC LIMIT 200", (self.account,)).fetchall()
        return [dict(day=d, at=t, event=e, **json.loads(v)["report"]) for d,t,e,v in rows]


def require(condition, msg):
    if not condition:
        raise Halt(msg)


def fresh(q, now):
    return q and 0 <= now-q["at"] <= 1000 and -500 <= now-q["exchange"] <= 2500


def round_price(price, tick):
    step = Decimal(str(tick))
    return float((Decimal(str(price))/step).to_integral_value(rounding=ROUND_HALF_UP)*step)


class Live:
    def __init__(self, api, journal, payload, budget, watch):
        self.api, self.journal, self.watch = api, journal, watch
        self.symbol = payload["symbol"]
        self.exchange = {"NSE:NIFTY 50":"NFO", "BSE:SENSEX":"BFO"}[self.symbol]
        self.start, self.end = payload["start"], payload["end"]
        self.contracts = {i["id"]: i for i in payload["contracts"]}
        self.frames = queue.Queue(256)
        self.off, self.exit, self.done = (threading.Event() for _ in range(3))
        self.message = "Checking broker"
        self.next_check = self.retry = 0
        self.last_feed = clock()
        self.snapshot = {}
        day = payload["day"]
        state = journal.last()
        if state and state["day"] != day:
            require(not state["pending"] and not state["position"], "Unresolved previous day. Reconcile in Kite before continuing.")
            state = {}
        limits = budget.model_dump()
        self.s = state or dict(day=day, symbol=self.symbol, budget=limits, count=0,
            pending=None, position=None, pnl=0, last=0, blocked=False, report={})
        require(self.s["symbol"] == self.symbol and self.s["budget"] == limits,
                "Use the saved live index and daily limits. See the real journal.")
        self.publish()

    def publish(self):
        self.snapshot = json.loads(json.dumps(self.s))

    def record(self, event, **report):
        if event != "trail":
            self.s["report"] = report
        self.journal.write(self.s, event)
        self.publish()

    def status(self):
        return dict(state=self.snapshot, active=True, enabled=not self.off.is_set() and not self.done.is_set(),
                    message=self.message, exiting=self.exit.is_set())

    def disarm(self, reason):
        self.off.set()
        self.message = reason

    def push(self, frame):
        if self.done.is_set():
            return
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            self.disarm("Live backlog. Check positions in Kite.")

    def check_positions(self, expected):
        positions = self.api.get("/portfolio/positions")["net"]
        active = [p for p in positions if p["exchange"] in ("NFO","BFO") and int(p["quantity"])]
        ok = not active if not expected else (
            len(active)==1 and active[0]["exchange"]==self.exchange
            and active[0]["tradingsymbol"]==expected["contract"]["name"]
            and active[0]["product"]=="MIS" and int(active[0]["quantity"])==expected["qty"])
        require(ok, "Broker position mismatch. Manage in Kite and reconcile. No automatic order sent.")

    def check_orders(self, orders, ignore=None):
        for o in orders:
            if o["exchange"] in ("NFO","BFO") and o["status"] not in FINAL:
                require(ignore and o["order_id"] == ignore, "Other open derivatives order. Check Kite.")

    def funds(self):
        funds = self.api.get("/user/margins/equity")
        return min(float(funds["net"]), float(funds["available"]["live_balance"]))

    def prepare(self):
        profile = self.api.get("/user/profile")
        require(profile["user_id"]==self.journal.account and self.exchange in profile["exchanges"]
                and "MIS" in profile["products"], "Kite account, exchange or MIS permission mismatch")
        if self.s["pending"] or self.s["position"]:
            self.disarm("Recovery only. No fresh entries.")
            item = self.s["pending"] or self.s["position"]
            require(self.contracts.get(item["contract"]["id"]) == item["contract"], "Contract changed. Check Kite.")
            self.watch(item["contract"]["id"])
        else:
            self.check_orders(self.api.get("/orders"))
            self.check_positions(None)
            require(self.funds()>0, "No available live balance")
            require(not self.s["blocked"] and self.s["count"] < self.s["budget"]["entries"],
                    "Real daily limit reached")
            self.message = "Real entries armed · waiting for a fresh setup"
        if self.s["pending"]:
            self.message = "Reconciling earlier real order. Check Kite."
        self.record("Session", limits=self.s["budget"], symbol=self.symbol)

    def submit(self, side, c, qty, price, index, reason, signal_ms, evidence=None):
        require(not self.s["pending"], "Unresolved order")
        require(qty>0 and qty % c["lot"]==0 and price>0 and math.isfinite(price), "Invalid order size or price")
        tag = "AVX"+secrets.token_hex(8)
        fields = dict(exchange=self.exchange, tradingsymbol=c["name"], product="MIS",
            transaction_type=side, order_type="LIMIT", validity="DAY",
            quantity=qty, price=price, tag=tag)
        order = dict(contract=c, fields=fields, index=index, at=clock(), reason=reason,
                     id=None, signal_ms=signal_ms, evidence=evidence)
        self.s["pending"] = order
        try:
            self.record("Intent", **order)
        except Exception:
            self.s["pending"] = None
            raise
        if (side=="BUY" and (self.off.is_set() or clock()-signal_ms>1500 or clock()>=self.end-1200000)):
            self.s["pending"]=None
            self.record("Skipped before dispatch", **order)
            return
        start=clock()
        order["id"]=self.api.place(fields)
        order["ack_ms"]=clock()-start
        order["dispatch_ms"]=start-signal_ms
        self.record("Acknowledged", **order)
        self.message="Awaiting broker fill"
        self.next_check=clock()+350

    def settle(self):
        p=self.s["pending"]
        rows=self.api.get("/orders")
        f=p["fields"]
        matched=[r for r in rows if r.get("tag")==f["tag"] or (p["id"] and r["order_id"]==p["id"])]
        require(len(matched)==1, "Unknown order result. Check Kite by tag. No resubmission.")
        r=matched[0]
        oid=str(r["order_id"])
        require((not p["id"] or oid==p["id"]) and all(r.get(k)==f[k] for k in
            ("exchange","tradingsymbol","product","transaction_type","quantity","order_type","tag"))
            and abs(float(r["price"])-f["price"])<0.0001, "Broker order mismatch. Check Kite.")
        p["id"]=oid
        if r["status"] not in FINAL:
            if (clock()-p["at"]>2000 or
                ((self.off.is_set() or self.exit.is_set()) and f["transaction_type"]=="BUY")) and not p.get("cancel"):
                p["cancel"]=True
                self.record("Cancel requested", **p)
                self.api.cancel(oid)
            if clock()-p["at"]>8000:
                self.disarm("Order unresolved. Check and cancel in Kite if necessary.")
            return
        n=int(r["filled_quantity"])
        price=float(r["average_price"] or 0)
        require(0<=n<=f["quantity"] and (not n or price>0) and n%p["contract"]["lot"]==0,
                "Unexpected fill. Check Kite.")
        buy=f["transaction_type"]=="BUY"
        pos=self.s["position"]
        charge=0.0
        if n:
            charge=20+price*n*0.0012
            if buy:
                pos=dict(contract=p["contract"], qty=n, entry=price, index=p["index"],
                         best=0, trigger=None, entered=r.get("exchange_update_timestamp"), attempts=0)
                self.s["count"]+=1
            else:
                require(pos and n<=pos["qty"], "Unexpected sale. Inspect Kite.")
                self.s["pnl"]+=(price-pos["entry"])*n
                pos["qty"]-=n
                if not pos["qty"]:
                    pos=None
            self.s["pnl"]-=charge
        self.s.update(position=pos,pending=None,last=clock())
        if self.s["pnl"]<=-self.s["budget"]["loss"]:
            self.s["blocked"]=True
        if r["status"]=="REJECTED" or n!=f["quantity"]:
            self.disarm("Rejected or partial order. Check Kite. Fresh entries disabled.")
        if self.s["blocked"] or self.s["count"]>=self.s["budget"]["entries"]:
            self.disarm("Real daily limit reached. Existing exits remain active.")
        self.record(r["status"], **p, filled=n, average=price, charge_estimate=charge,
                    broker_time=r.get("exchange_update_timestamp"), rejection=r.get("status_message"),
                    net_day_estimate=self.s["pnl"])
        self.retry=0
        self.watch(pos["contract"]["id"] if pos else 0)
        self.check_positions(pos)
        if not self.off.is_set():
            self.message="Managing real position" if pos else "Flat · cooldown"

    def enter(self, frame):
        now=clock()
        s=self.s
        if (self.off.is_set() or s["blocked"] or s["position"] or s["pending"]
            or s["count"]>=s["budget"]["entries"] or now-s["last"]<300000
            or not self.start+300000<=now<self.end-1200000):
            return
        candidates=frame.get("candidates")
        if not isinstance(candidates,list) or len(candidates)!=1:
            return
        v=candidates[0]
        c,q=v["contract"],v["quote"]
        if not v["setup"] or self.contracts.get(c["id"])!=c or not fresh(q,now):
            return
        if v.get("model") != "experimental rules" and v.get("prob") is None:
            self.disarm("Missing model probability")
            return
        if v.get("prob") is not None and not (0.70<=v["prob"]<=1):
            return
        if not 0<q["bid"]<=q["ask"] or q["ask"]-q["bid"]>0.012*q["ask"]:
            return
        price=round_price(q["ask"]+c["tick"],c["tick"])
        lot=c["lot"]
        self.retry=now+3000
        funds=min(self.funds(),s["budget"]["premium"])
        qty=min(int((funds-40)/(price*1.0012)),q["aq"],q["bq"])//lot*lot
        if qty<=0:
            self.message="Insufficient real budget or displayed quantity"
            return
        self.check_orders(self.api.get("/orders"))
        self.check_positions(None)
        if not fresh(q,clock()) or not fresh(frame["spot"],clock()) or self.off.is_set() or self.done.is_set():
            self.message="Skipped stale candidate after broker checks"
            return
        self.watch(c["id"])
        self.submit("BUY",c,qty,price,v["index"],"setup",frame["live_tick"],v)
        if not self.s["pending"]:
            self.watch(0)

    def manage(self, frame):
        p=self.s["position"]
        c=p["contract"]
        now=clock()
        gain=(frame["spot"]["price"]-p["index"])*c["side"]
        best=max(gain,p["best"])
        reason=p["trigger"]
        if self.exit.is_set():
            reason="manual"
        elif now>=self.end-600000:
            reason="session"
        elif gain<= (best-5 if best>=10 else -10):
            reason="trail" if best>=10 else "stop"
        elif best<10 and now-self.s["last"]>=600000:
            reason="timeout"
        q=frame.get("quote")
        valid=frame["watch"]==c["id"] and fresh(q,now) and q["bid"]>0
        if valid:
            mark=(q["bid"]-p["entry"])*p["qty"]-20-q["bid"]*p["qty"]*0.0012
            if self.s["pnl"]+mark<=-self.s["budget"]["loss"]:
                reason="daily loss"
                self.s["blocked"]=True
                self.disarm("Daily loss stop triggered")
        if reason!=p["trigger"] or best>p["best"]:
            p.update(trigger=reason,best=best)
            self.record("trail")
        if not valid and now-self.s["last"]>5000:
            self.disarm("Missing fresh option depth. Check the open position in Kite.")
        if not reason:
            return
        if not valid:
            self.disarm("Exit waiting for fresh depth. Check position in Kite immediately.")
            return
        if now < self.retry:
            return
        if p["attempts"]>=3:
            self.disarm("Exit attempts exhausted. Check and manage in Kite immediately.")
            return
        self.retry=now+800
        self.check_orders(self.api.get("/orders"))
        self.check_positions(p)
        if not fresh(q,clock()):
            self.disarm("Stale exit quote. Check Kite immediately.")
            return
        price=round_price(max(c["tick"],q["bid"]-c["tick"]),c["tick"])
        p["attempts"]+=1
        self.submit("SELL",c,p["qty"],price,p["index"],reason,frame["live_tick"])

    def work(self):
        next_audit=0
        try:
            while not self.done.is_set():
                try:
                    now=clock()
                    if self.s["pending"]:
                        if now>=self.next_check:
                            self.next_check=now+650
                            self.settle()
                        else:
                            self.done.wait(.05)
                        continue
                    if self.s["position"] and now>=next_audit:
                        next_audit=now+5000
                        self.check_positions(self.s["position"])
                    if now-self.last_feed>5000 and not self.off.is_set():
                        self.disarm("Live feed stale. Inspect Kite positions immediately.")
                    try:
                        f=self.frames.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if not fresh(f["spot"],clock()) or not 0<=clock()-f["live_tick"]<=1000:
                        continue
                    self.last_feed=clock()
                    if self.s["position"]:
                        self.manage(f)
                    elif clock()>=self.retry:
                        self.enter(f)
                except Exception as e:
                    self.disarm(str(e) if isinstance(e,Halt) else "Broker or storage error · "+type(e).__name__+". Inspect Kite.")
                    self.done.wait(2)
        finally:
            self.off.set()
            self.api.close()


def verify_flat(api, journal):
    """Record a manual intervention only after two clean position/order snapshots."""
    state = journal.last()
    require(state and (state["pending"] or state["position"]), "No incident to resolve")
    require(api.get("/user/profile")["user_id"] == journal.account, "Kite user mismatch")
    for attempt in range(2):
        orders = api.get("/orders")
        require(not any(r["exchange"] in ("BFO", "NFO") and r["status"] not in FINAL for r in orders),
                "Open derivatives order remains in Kite.")
        require(not any(p["exchange"] in ("BFO", "NFO") and int(p["quantity"])
                        for p in api.get("/portfolio/positions")["net"]), "Position remains in Kite.")
        if attempt == 0:
            time.sleep(1)
    state.update(pending=None, position=None, blocked=True,
                 report={"note":"Manually reconciled. Journal P&L excludes external fills."})
    journal.write(state, "Verified flat · external reconciliation")
