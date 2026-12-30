"""Offline tests. No credentials or network required."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from live_orders import Live, Budget, Journal, Halt, clock, Kite
import httpx

class Fake:
    def __init__(self):
        self.orders=[]
        self.positions=[]
        self.cancelled=[]

    def get(self,path):
        return {
            "/user/profile":dict(user_id="TEST",exchanges=["NFO"],products=["MIS"]),
            "/orders":self.orders, "/portfolio/positions":{"net":self.positions},
            "/user/margins/equity":dict(net=50000, available=dict(live_balance=40000))
        }[path]

    def place(self,fields):
        oid=str(len(self.orders)+1)
        self.orders.append(dict(**fields,order_id=oid,status="OPEN"))
        return oid

    def cancel(self,oid):
        self.cancelled.append(oid)

    def fill(self,n,price,state="COMPLETE"):
        r=self.orders[-1]
        r.update(status=state,filled_quantity=n,average_price=price)
        qty=(self.positions[0]["quantity"] if self.positions else 0)+(n if r["transaction_type"]=="BUY" else -n)
        self.positions=[dict(quantity=qty,tradingsymbol="SAMPLECE",exchange="NFO",product="MIS")] if qty else []

class Tests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.j=Journal(Path(temp.name),"TEST")
        self.fake=Fake()
        self.c=dict(id=42, name="SAMPLECE", side=1, lot=50,tick=.05)
        self.data=dict(day="2099-01-01",symbol="NSE:NIFTY 50",start=clock()-400000,end=clock()+3600000,contracts=[self.c])
        self.budget=Budget(premium=12000,loss=500)
        self.live=self.create()
        self.live.prepare()

    def create(self):
        return Live(self.fake,self.j,self.data,self.budget,lambda _:None)

    def frame(self,spot=25000):
        t=clock()
        q=dict(at=t,exchange=t,ask=100,bid=99.95,aq=100,bq=100)
        return dict(live_tick=t,spot=dict(at=t,exchange=t,price=spot),watch=42,quote=q,
            candidates=[dict(contract=self.c,quote=q,index=spot,setup=True,prob=.74)])

    def buy(self):
        self.live.enter(self.frame())
        self.assertIsNone(self.live.s["position"])
        self.fake.fill(100,100)
        self.live.settle()

    def test_trail_after_off(self):
        self.buy()
        self.live.disarm("Off")
        self.live.manage(self.frame(25015))
        self.live.manage(self.frame(25009))
        self.assertEqual(self.fake.orders[-1]["transaction_type"],"SELL")
        self.fake.fill(100,103)
        self.live.settle()
        self.assertIsNone(self.j.last()["position"])
        self.assertAlmostEqual(self.j.last()["pnl"],235.64)
        self.assertEqual(self.j.last()["count"],1)

    def test_partial(self):
        self.live.enter(self.frame())
        self.fake.fill(50,100,"CANCELLED")
        self.live.settle()
        self.assertTrue(self.live.off.is_set())
        self.live.manage(self.frame(24989))
        self.assertEqual(self.fake.orders[-1]["quantity"],50)

    def test_timeout_restart(self):
        place=self.fake.place
        def lost(data):
            place(data)
            raise TimeoutError()
        self.fake.place=lost
        with self.assertRaises(TimeoutError):
            self.live.enter(self.frame())
        self.assertIsNone(self.j.last()["pending"]["id"])
        resumed=self.create()
        resumed.prepare()
        self.fake.fill(100,100)
        resumed.settle()
        self.assertTrue(resumed.off.is_set())
        self.assertEqual(resumed.s["position"]["qty"],100)
        self.assertEqual(len(self.fake.orders),1)

    def test_no_blind_retry(self):
        self.live.enter(self.frame())
        self.fake.orders=[]
        with self.assertRaises(Halt):
            self.live.settle()
        self.live.enter(self.frame())
        self.assertEqual(self.fake.orders,[])

    def test_mismatch(self):
        self.buy()
        self.fake.positions=[]
        with self.assertRaises(Halt):
            self.live.manage(self.frame(24980))
        self.assertEqual(len(self.fake.orders),1)

    def test_reject(self):
        self.live.enter(self.frame())
        self.fake.fill(0,0,"REJECTED")
        self.live.settle()
        self.assertTrue(self.live.off.is_set())
        self.assertIsNone(self.live.s["position"])

    def test_limits(self):
        self.buy()
        self.live.exit.set()
        self.live.manage(self.frame())
        self.fake.fill(100,90)
        self.live.settle()
        self.assertTrue(self.j.last()["blocked"])
        with self.assertRaises(Halt):
            self.create().prepare()

    def test_stale_and_off(self):
        f=self.frame()
        f["quote"]["at"]-=5000
        self.live.enter(f)
        self.live.disarm("test")
        self.live.enter(self.frame())
        self.assertFalse(self.fake.orders)

    def test_cancel(self):
        self.live.enter(self.frame())
        self.live.exit.set()
        self.live.settle()
        self.live.settle()
        self.assertEqual(self.fake.cancelled,["1"])

    def test_manual_flat_check(self):
        from live_orders import verify_flat
        self.buy()
        with self.assertRaises(Halt):
            verify_flat(self.fake,self.j)
        self.fake.positions=[]
        with patch("live_orders.time.sleep"):
            verify_flat(self.fake,self.j)
        self.assertTrue(self.j.last()["blocked"])
        self.assertIsNone(self.j.last()["position"])

    def test_live_limits_survive_restart(self):
        self.budget.entries=4
        with self.assertRaises(Halt):
            self.create()

    def test_pending_sell_not_cancelled_immediately(self):
        self.buy()
        self.live.exit.set()
        self.live.manage(self.frame())
        self.live.settle()
        self.assertEqual(self.fake.cancelled,[])

    def test_http(self):
        seen=[]
        def handle(req):
            seen.append((req.method,req.url.path,req.content))
            return httpx.Response(200,json={"status":"success","data":{"order_id":"123"}})
        api=Kite.__new__(Kite)
        with httpx.Client(base_url="https://api.kite.trade",transport=httpx.MockTransport(handle)) as api.client:
            self.assertEqual(api.place({"transaction_type":"BUY"}),"123")
            api.cancel("123")
        self.assertEqual(seen,[("POST","/orders/regular",b"transaction_type=BUY"),("DELETE","/orders/regular/123",b"")])

if __name__=="__main__":
    unittest.main()
