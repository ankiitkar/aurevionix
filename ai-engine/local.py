"""Loopback UI and research orchestration. Explicitly armed real execution and paper trading."""

import os, secrets, logging, time
from pathlib import Path
from dotenv import dotenv_values

for k, v in dotenv_values(
    Path(__file__).resolve().parents[1] / "backend" / ".env"
).items():
    if v and k in {
        "KITE_API_KEY",
        "KITE_API_SECRET",
        "KITE_USER_ID",
        "AVX_REAL_ORDERS",
        "AVX_LIVE_PIN",
        "DATABASE_URL",
        "REDIS_URL",
        "AVX_DATA",
    }:
        os.environ.setdefault(k, v)
os.environ["RESEARCH_KEY"] = secrets.token_hex(32)
os.environ["AVX_V2"] = "1"
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import server, desk, kite_feed
from engine import read, save
from pydantic import ValidationError

app = server.app
ORIGIN = "http://127.0.0.1:5173"
pending = 0


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.headers.get("host") != "127.0.0.1:5173":
        return JSONResponse({}, 403)
    if request.url.path.startswith("/api/") and (
        request.headers.get("origin") != ORIGIN or request.headers.get("x-avx") != "1"
    ):
        return JSONResponse({}, 403)
    response = await call_next(request)
    response.headers.update(
        {
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


@app.post("/api/v1/{action}")
def route(action: str, data: dict):
    global pending
    try:
        result = {}
        if action == "research":
            if data.get("action") not in {
                "list",
                "knowledge",
                "learn",
                "cancel",
                "evidence",
                "activate",
                "scheduleOff",
                "manual",
                "teach",
            }:
                raise ValueError("Unsupported research action")
            if data["action"] == "learn" and not kite_feed.TOKEN:
                raise ValueError("Connect Zerodha first")
            result = server.command(
                1, server.Command(**dict(data, roleId=1, connectionId=1)), server.KEY
            )
        elif action == "login":
            if desk.process and desk.process.poll() is None:
                raise ValueError("Stop stream first")
            result = {"url": kite_feed.login_url()}
            pending = time.monotonic() + 180
        elif action == "connect":
            if time.monotonic() > pending:
                raise ValueError("Start Zerodha login here again")
            pending = 0
            kite_feed.exchange(data["request_token"])
        elif action == "status":
            result = desk.status()
        elif action == "start":
            desk.start(desk.Settings(**data))
        elif action in ("stop", "flatten", "paper_off", "real_off", "real_exit", "verify_flat"):
            desk.control(action)
        elif action == "model":
            import datetime

            if desk.in_session() or (desk.process and desk.process.poll() is None):
                raise ValueError("Switch models outside trading only")
            base = desk.root(data["symbol"])
            path = base / "active.json"
            if data["day"] == "rules":
                path.unlink(missing_ok=True)
            else:
                date = datetime.date.fromisoformat(data["day"])
                if not read(base / str(date) / "candidate.json")["approved"]:
                    raise ValueError("Model not approved")
                save(path, dict(day=str(date)))
        else:
            raise ValueError("Unknown action")
        return {"data": result}
    except ValidationError as e:
        msg = "Check " + str(e.errors()[0]["loc"])
    except ValueError as e:
        msg = str(e)[:180]
    except HTTPException as e:
        msg = str(e.detail)[:180]
    except Exception as e:
        msg = "Request failed · " + type(e).__name__
        logging.error(msg)
    return JSONResponse({"errorMessage": msg}, 400)


@app.post("/internal/history")
def history(data: dict, request: Request):
    if not secrets.compare_digest(request.headers.get("x-key", ""), server.KEY):
        raise HTTPException(403)
    try:
        return dict(candles=kite_feed.history(**data))
    except ValueError:
        raise HTTPException(400)


app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "frontend" / "dist", html=True
    ),
)
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=5173, access_log=False)
