"""Windows single-command bootstrap. Build static frontend assets before starting the local server."""

from pathlib import Path
import hashlib, subprocess, sys, shutil, socket, time, webbrowser, os

ROOT = Path(__file__).resolve().parent
AI = ROOT / "ai-engine"


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def listening():
    try:
        with socket.create_connection(("127.0.0.1", 5173), 0.2):
            return True
    except OSError:
        return False


def fingerprint(base, files):
    digest = hashlib.sha256()
    for path in sorted(set(files)):
        if path.is_file():
            digest.update(path.relative_to(base).as_posix().encode("utf-8") + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def prepare_frontend(ui):
    import json
    import tempfile

    modules = ui / "node_modules"
    dist = ui / "dist"
    package = ui / "package.json"
    npm_lock = ui / "package-lock.json"
    pnpm_lock = ui / "pnpm-lock.yaml"
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    pnpm = shutil.which("pnpm.cmd" if os.name == "nt" else "pnpm")
    if not package.is_file() or not (ui / "src" / "main.tsx").is_file():
        raise RuntimeError("Missing frontend source. Merge the update into the existing V2 project.")
    manifest = json.loads(package.read_text(encoding="utf-8-sig"))
    required = set(manifest.get("dependencies", {})) | set(manifest.get("devDependencies", {}))

    def installed():
        suffix = ".cmd" if os.name == "nt" else ""
        return all((modules / name / "package.json").is_file() for name in required) and all(
            (modules / ".bin" / (tool + suffix)).is_file() for tool in ("tsc", "vite")
        )

    def dependencies():
        return fingerprint(ui, [package, npm_lock if npm_lock.exists() else pnpm_lock, ui / ".npmrc"])

    cache = ui.parent / "__pycache__" / "avx-frontend-v1.json"
    try:
        previous = json.loads(cache.read_text(encoding="utf-8"))
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}
    deps = dependencies()
    if not installed() or previous.get("dependencies", deps) != deps:
        print("Installing frontend dependencies...", flush=True)
        if npm_lock.exists() and npm:
            run(npm, "ci", "--include=dev", "--no-audit", "--no-fund", cwd=ui)
        elif pnpm_lock.exists() and pnpm and not npm_lock.exists():
            run(pnpm, "install", "--frozen-lockfile", "--prod=false", cwd=ui)
        elif npm:
            run(npm, "install", "--include=dev", "--no-audit", "--no-fund", cwd=ui)
        else:
            raise RuntimeError("Install Node.js with npm, reopen PowerShell and run Start.cmd again.")
        if not installed():
            raise RuntimeError("Incomplete frontend dependencies. Check the installation output.")
        deps = dependencies()
        previous = {}

    def inputs():
        paths = [f for f in ui.iterdir() if f.is_file()]
        for folder in ("src", "public"):
            paths.extend((ui / folder).rglob("*"))
        paths.extend(modules / name / "package.json" for name in required)
        return fingerprint(ui, paths)

    source = inputs()
    if (previous.get("source") == source and (dist / "index.html").is_file()
            and previous.get("output") == fingerprint(dist, dist.rglob("*"))):
        print("Frontend is up to date.", flush=True)
        return
    if not (npm or pnpm):
        raise RuntimeError("Install Node.js with npm to build the frontend.")
    print("Building Aurevionix frontend...", flush=True)
    with tempfile.TemporaryDirectory(dir=ui, prefix=".avx-build-") as scratch:
        stage = Path(scratch) / "dist"
        args = [npm, "run", "build", "--"] if npm else [pnpm, "run", "build"]
        run(*args, "--outDir", str(stage), cwd=ui)
        if not (stage / "index.html").is_file() or not any((stage / "assets").glob("*.js")):
            raise RuntimeError("Frontend build did not produce the expected HTML and JavaScript.")
        if inputs() != source:
            raise RuntimeError("Frontend files changed during the build. Run Start.cmd again.")
        output = fingerprint(stage, stage.rglob("*"))
        backup = ui / (Path(scratch).name + "-old")
        if dist.exists():
            dist.rename(backup)
        try:
            stage.rename(dist)
        except OSError:
            if backup.exists():
                backup.rename(dist)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(dict(dependencies=deps, source=source, output=output)), encoding="utf-8")


def main():
    if listening():
        raise RuntimeError("Port 5173 is busy. Stop the old instance first.")
    if not shutil.which("cargo"):
        raise RuntimeError("Install Rust stable and MSVC build tools.")
    prepare_frontend(ROOT / "frontend")
    env = ROOT / "backend" / ".env"
    if not env.exists():
        shutil.copyfile(env.parent / ".env.example", env)
    py = AI / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        run(sys.executable, "-m", "venv", AI / ".venv")
    stamp = AI / ".venv" / "installed.sha256"
    req = AI / "requirements.txt"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text() != digest:
        run(py, "-m", "pip", "install", "-r", req)
        run(py, "-m", "pip", "check")
        stamp.write_text(digest)
    run("cargo", "build", "--locked", "--release", cwd=ROOT / "trading-engine")
    run(py, "-c", "import desk,points;points.native()", cwd=AI)
    p = subprocess.Popen([py, "local.py"], cwd=AI)
    try:
        while p.poll() is None:
            if listening():
                webbrowser.open("http://127.0.0.1:5173/")
                break
            time.sleep(0.4)
        if p.wait():
            raise RuntimeError("Aurevionix stopped. Review earlier logs.")
    finally:
        if p.poll() is None:
            p.terminate()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
