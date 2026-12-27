import os, uuid, secrets, threading, subprocess, sys, time, base64
from pathlib import Path
from datetime import date
from typing import Literal
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field, ConfigDict
from market import FIELDS
from engine import save, read
import psutil

ROOT = Path(os.getenv("AVX_DATA", "./store")).resolve()
KEY = os.environ["RESEARCH_KEY"]
if len(KEY) < 32:
    raise RuntimeError("Configure RESEARCH_KEY")
ID = r"^[0-9a-f]{32}$"
lock = threading.RLock()


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "list",
        "upload",
        "append",
        "finish",
        "train",
        "build",
        "test",
        "cancel",
        "sentiment",
        "report",
    ]
    ref: str | None = Field(None, pattern=ID)
    dataset: str | None = Field(None, pattern=ID)
    strategy: str | None = Field(None, pattern=ID)
    frames: list[int] = Field(default_factory=list, max_length=24)
    extend: str | None = Field(None, pattern=ID)
    pipeline: bool = False
    context: list[str] = Field(default_factory=list, max_length=8)
    modelId: str | None = Field(None, pattern=ID)
    sentiment: str | None = Field(None, pattern=ID)
    source: str = Field("", max_length=100)
    symbol: str = Field("", max_length=100)
    category: str = "candles"
    rights: bool = False
    minutes: int = Field(1440, ge=1, le=1440)
    chunk: str = Field("", max_length=1500000)
    offset: int = Field(0, ge=0)
    model: Literal[
        "auto", "ridge", "xgboost", "lightgbm", "gru", "pysr", "ensemble"
    ] = "ridge"
    start: date = date(2016, 1, 1)
    end: date = Field(default_factory=date.today)
    cpu: int = Field(2, ge=1, le=8)
    ram: int = Field(6, ge=2, le=12)
    gpu: int = Field(0, ge=0, le=90)
    capital: float = Field(100000, gt=0, le=1e12)
    trials: int = Field(30, ge=1, le=500)
    tuning: int = Field(1, ge=1, le=3)
    tax: float = Field(2, ge=0, le=500)
    fees: float = Field(1, ge=0, le=500)
    brokerage: float = Field(2, ge=0, le=500)
    slip: float = Field(2, ge=0, le=500)


def state(p, status, message, progress=0):
    save(p / "state.json", dict(status=status, message=message, progress=progress))


def underlying(symbol):
    value = symbol.upper()
    return {"NSE_INDEX|NIFTY 50": "NSE:NIFTY 50", "BSE_INDEX|SENSEX": "BSE:SENSEX"}.get(
        value, value
    )


def require(ok, msg="Invalid job or input"):
    if not ok:
        raise HTTPException(400, msg)


def item(p, full=False):
    cfg = read(p / "config.json")
    status = read(p / "state.json")
    result = read(p / "result.json") if status["status"] == "done" else {}
    if not full:
        for k in ("curve", "monthly", "yearly", "events"):
            result.pop(k, None)
    if (p / "began").exists():
        started = (p / "began").stat().st_mtime
        current = status["status"] == "running"
        elapsed = max(
            0,
            (time.time() if current else (p / "state.json").stat().st_mtime) - started,
        )
        status["elapsed"] = round(elapsed, 1)
        progress = status["progress"]
        if current and progress >= 5:
            stamp = (p / "state.json").stat().st_mtime
            eta = (stamp - started) * 100 / progress - elapsed
            if eta > 0:
                status["remaining"] = round(eta)
    return dict(id=p.name, **cfg, **status, result=result)


def work(p):
    cfg = read(p / "config.json")
    env = {
        **os.environ,
        **{
            k: str(cfg["cpu"])
            for k in (
                "OMP_NUM_THREADS",
                "POLARS_MAX_THREADS",
                "OPENBLAS_NUM_THREADS",
                "MKL_NUM_THREADS",
                "JULIA_NUM_THREADS",
            )
        },
    }
    with (p / "worker.log").open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("worker.py")), str(p)],
            env=env,
            stdout=log,
            stderr=log,
        )
        root = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                processes = root.children(recursive=True) + [root]
                used = sum(x.memory_info().rss for x in processes if x.is_running())
                if (p / "cancel").exists() or used > cfg["ram"] * 1024**3:
                    for child in processes:
                        try:
                            child.kill()
                        except psutil.Error:
                            pass
                    proc.wait()
                    state(
                        p,
                        "cancelled" if (p / "cancel").exists() else "failed",
                        "Cancelled or memory limit reached",
                    )
                    return
            except psutil.Error:
                pass
            time.sleep(0.3)
        if proc.returncode:
            state(p, "failed", "Worker stopped. Inspect local worker.log")


def worker(stop):
    while not stop.wait(0.5):
        with lock:
            files = sorted(
                ROOT.glob("*/*/state.json"), key=lambda x: x.parent.stat().st_ctime
            )
            p = next((f.parent for f in files if read(f)["status"] == "queued"), None)
            if not p:
                continue
            (p / "began").touch()
            state(p, "running", "Starting")
        try:
            work(p)
        except Exception as e:
            state(p, "failed", type(e).__name__)


@asynccontextmanager
async def life(app):
    ROOT.mkdir(exist_ok=True, parents=True)
    for f in ROOT.glob("*/*/state.json"):
        if read(f)["status"] == "running":
            state(f.parent, "failed", "Interrupted. Resubmit job.")
    stop = threading.Event()
    threads = [
        threading.Thread(target=worker, args=(stop,), daemon=True)
        for _ in range(max(1, min(2, int(os.getenv("AVX_WORKERS", "1")))))
    ]
    for t in threads:
        t.start()
    yield
    stop.set()
    for f in ROOT.glob("*/*/state.json"):
        if read(f)["status"] == "running":
            (f.parent / "cancel").touch()
    for t in threads:
        t.join(5)


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None)


@app.post("/research/{user}")
def command(user: int, q: Command, x_key: str = Header()):
    if not secrets.compare_digest(KEY, x_key):
        raise HTTPException(403)
    folder = ROOT / str(user)
    folder.mkdir(exist_ok=True, parents=True)
    with lock:
        a = q.action
        if a == "list":
            return dict(
                fields=FIELDS,
                jobs=[
                    item(f.parent)
                    for f in sorted(
                        folder.glob("*/state.json"),
                        key=lambda f: f.parent.name,
                        reverse=True,
                    )
                ],
            )
        if a in ("append", "finish", "report", "cancel"):
            require(q.ref)
            p = folder / q.ref
            require((p / "state.json").exists())
            status = read(p / "state.json")["status"]
            if a == "report":
                return item(p, True)
            if a == "cancel":
                require(status in ("uploading", "queued", "running"))
                if status == "running":
                    (p / "cancel").touch()
                else:
                    state(p, "cancelled", "Cancelled")
                return {}
            require(status == "uploading")
            if a == "append":
                with (p / "source.csv").open("ab") as f:
                    require(f.tell() == q.offset, "Upload offset mismatch")
                    f.write(base64.b64decode(q.chunk, validate=True))
                    return dict(offset=f.tell())
            state(p, "queued", "Waiting for validation")
            return dict(id=p.name)

        def parent(ref, kind):
            require(ref and (folder / ref / "state.json").exists())
            job = item(folder / ref)
            require(job["status"] == "done" and job["action"] == kind)
            return job

        if q.extend:
            previous = parent(q.extend, "import")
            require(
                a == "upload"
                and previous["category"] == q.category == "candles"
                and previous["minutes"] == q.minutes
                and previous["source"] == q.source
                and previous["symbol"] == q.symbol,
                "Select matching instrument, source and timeframe for append",
            )
        if a == "upload":
            require(
                q.rights
                and q.source.strip()
                and q.symbol.strip()
                and q.category in FIELDS,
                "Confirm data rights, source and symbol",
            )
        if a in ("train", "sentiment"):
            data = parent(q.dataset, "import")
            require(
                data["category"]
                in (["candles"] if a == "train" else ["news", "rbi", "calendar"])
            )
            require(q.start < q.end)
            if a == "train":
                q.symbol = data["symbol"]
                q.minutes = data["minutes"]
                require(
                    not q.frames
                    or (
                        q.minutes == 1
                        and all(
                            1 <= x <= 375 or x in [1440, 10080, 43200] for x in q.frames
                        )
                    ),
                    "Reimport one-minute data for multi-timeframe learning",
                )
                require(
                    q.dataset not in q.context, "Do not reuse primary series as context"
                )
                require(len(set(q.context)) == len(q.context))
            for ctx in q.context:
                require(len(ctx) == 32 and all(k in "0123456789abcdef" for k in ctx))
                chosen = parent(ctx, "import")
                if chosen["category"] == "chain":
                    require(
                        underlying(chosen["symbol"]) == underlying(data["symbol"]),
                        "Option chain must match instrument",
                    )
            if q.sentiment:
                parent(q.sentiment, "sentiment")
        if a == "train":
            require(
                sum(item(folder / k)["category"] == "chain" for k in q.context) <= 1,
                "Select one matching chain",
            )
        if a == "build":
            parent(q.modelId, "train")
        if a == "test":
            parent(q.strategy, "build")
        if a != "train":
            q.context = []
        p = folder / uuid.uuid4().hex
        p.mkdir()
        cfg = q.model_dump(mode="json", exclude={"chunk", "offset", "ref"})
        cfg.update(action="import" if a == "upload" else a, created=time.time())
        save(p / "config.json", cfg)
        state(p, "uploading" if a == "upload" else "queued", "Waiting")
        return dict(id=p.name)
