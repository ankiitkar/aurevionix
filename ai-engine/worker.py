from pathlib import Path
import sys, traceback
import os

os.environ.pop("KITE_API_SECRET", None)
from engine import execute, save, read

p = Path(sys.argv[1])


def status(progress, message, state="running"):
    save(p / "state.json", dict(status=state, message=message, progress=progress))


try:
    cfg = read(p / "config.json")
    result = execute(p, cfg, status)
    save(p / "result.json", result)
    status(100, "Complete", "done")
except Exception as error:
    traceback.print_exc()
    status(
        0,
        (
            str(error)[:180]
            if type(error) == ValueError
            else type(error).__name__ + " — see worker.log"
        ),
        "failed",
    )
