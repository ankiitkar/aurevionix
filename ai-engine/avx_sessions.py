"""Map paper runs to immutable ranges in the day's append-only Rust journal."""
import json


def load_sessions(folder, rows):
    path = folder / "sessions.json"
    if path.exists():
        sessions = json.loads(path.read_text(encoding="utf-8"))
        if not sessions or sessions[0]["offset"] != 0 or sessions[-1]["offset"] > len(rows):
            raise ValueError("Session history and trade journal disagree. Check backups.")
        return sessions
    if not rows:
        return []
    limits = folder / "limits.json"
    settings = json.loads(limits.read_text(encoding="utf-8")) if limits.exists() else {}
    return [dict(offset=0, settings=settings, legacy=True)]


def segments(sessions, rows):
    for i, item in enumerate(sessions):
        start = item["offset"]
        end = sessions[i + 1]["offset"] if i + 1 < len(sessions) else len(rows)
        yield i + 1, item["settings"], rows[start:end]


def plan(folder, rows, cfg, fresh):
    sessions = load_sessions(folder, rows)
    state = rows[-1]["state"] if rows else dict(count=0, pnl=0, position=None)
    if fresh and state["position"]:
        raise ValueError("Finish the existing paper position before starting another session.")
    if sessions and not fresh and sessions[-1]["settings"] != cfg:
        raise ValueError("Restore last session settings or select New paper session.")
    for _, settings, block in segments(sessions, rows):
        if not settings:
            raise ValueError("Missing original risk settings. Restore the limits file.")
        floor = -settings["capital"] * settings["limit"] / 100
        if any(r["event"]["kind"] == "exit" and (
            r["event"].get("why") == "daily limit" or r["state"]["pnl"] <= floor
        ) for r in block):
            raise ValueError("Daily loss stop reached. Recording only until next trading day.")
    if not state["position"] and state["pnl"] <= -cfg["capital"] * cfg["limit"] / 100:
        raise ValueError("Today's P&L has reached the proposed daily loss stop.")
    if fresh or not sessions:
        sessions.append(dict(offset=len(rows), settings=cfg))
    offset = sessions[-1]["offset"]
    base = rows[offset - 1]["state"]["count"] if offset else 0
    cap = base + cfg["cap"]
    if cap > 4294967295:
        raise ValueError("Session maximum exceeds the Rust counter range.")
    return sessions, cap
