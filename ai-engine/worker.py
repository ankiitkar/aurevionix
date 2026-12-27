from pathlib import Path
import sys, traceback
from engine import execute, save, read

p = Path(sys.argv[1])


def status(progress, message, state="running"):
    save(p / "state.json", dict(status=state, message=message, progress=progress))


try:
    cfg = read(p / "config.json")
    result = execute(p, cfg, status)
    if (
        cfg.get("pipeline")
        and cfg["action"] in ("train", "build")
        and not (p / "cancel").exists()
    ):
        import uuid, time

        child = p.parent / uuid.uuid4().hex
        child.mkdir()
        build = cfg["action"] == "train"
        nextcfg = dict(cfg, action="build" if build else "test", created=time.time())
        nextcfg["modelId" if build else "strategy"] = p.name
        save(child / "config.json", nextcfg)
        result["nextJob"] = child.name
    save(p / "result.json", result)
    status(100, "Complete", "done")
    if "nextJob" in result:
        save(child / "state.json", dict(status="queued", message="Waiting", progress=0))
except Exception as error:
    traceback.print_exc()
    status(
        0,
        str(error)[:180]
        if type(error) == ValueError
        else type(error).__name__ + " — see worker.log",
        "failed",
    )
