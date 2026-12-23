"""Loopback-only console for the AIRobot recording. No cloud credentials or shell input."""

import csv
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import webbrowser
import zipfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tools.plan import ROOT

HOME = ROOT / ".local" / "console"
SDK = HOME / "sdk"
EXE = SDK / "dotnet.exe"
APP = ROOT / "src/AIRobot/bin/Release/net10.0/AIRobot.dll"
PORT = 8727
ORIGIN = f"http://127.0.0.1:{PORT}"
STEPS = ("sdk", "restore", "build", "replay", "review")
FILES = {
    "gateway.yaml": HOME / "plan/gateway.yaml",
    "schema.kql": HOME / "plan/schema.kql",
    "eventstream.json": HOME / "plan/eventstream.json",
    "eventstreamProperties.json": HOME / "plan/eventstreamProperties.json",
    "definition.json": HOME / "plan/definition.json",
    "cloud.bicep": ROOT / "infra/azure/cloud.bicep",
    "forwarding.bicep": ROOT / "infra/azure/forwarding.bicep",
    "settings.json": ROOT / "infra/example.json",
    "activator.kql": ROOT / "fabric/eventhouse/activator.kql",
    "fleet.kql": ROOT / "fabric/eventhouse/fleet.kql",
    "windows.jsonl": HOME / "windows.jsonl",
    "incidents.jsonl": HOME / "incidents.jsonl",
    "review.json": HOME / "reviews/drill-01-201001010216.json",
}
LOCK = threading.RLock()
active = None
done = []
log = []
error = ""
trace = []
summary = {}


def message(text):
    with LOCK:
        log.append(datetime.now(UTC).astimezone().strftime("%H:%M:%S") + "  " + text[:500])
        del log[:-100]


def environment():
    env = os.environ.copy()
    if EXE.exists():
        env.update(DOTNET_ROOT=str(SDK), PATH=str(SDK) + os.pathsep + env["PATH"])
    env.update(
        AIROBOT_DEMO_DIR=str(HOME),
        AIROBOT_MODELS=str(ROOT / "models"),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_NOLOGO="1",
        PYTHONUTF8="1",
    )
    return env


def sdk_version():
    env = environment()
    exe = shutil.which("dotnet", path=env["PATH"])
    if not exe:
        return ""
    result = subprocess.run(
        [exe, "--version"], env=env, cwd=ROOT, capture_output=True, text=True, timeout=15, check=False
    )
    return result.stdout.strip() if result.returncode == 0 and result.stdout.startswith("10.") else ""


def install_sdk():
    if sdk_version():
        return
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("Install the .NET 10 SDK from dotnet.microsoft.com and restart the console.")
    url = "https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.405/dotnet-sdk-10.0.405-win-x64.zip"
    expected = "0f6f74b00a3a610520f722ae54ef00fdd5039df797eae23f42ed705a0d7d156759ca4aedbf888f5039d60d75e9a547e330e03e3f73a567a06c519fb09237c282"
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        archive = Path(tmp) / "sdk.zip"
        digest = hashlib.sha512()
        with urllib.request.urlopen(url, timeout=90) as response, archive.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
                if output.tell() % (32 * 1024 * 1024) == 0:
                    message(f"SDK download: {output.tell() // 1048576} MiB")
        if digest.hexdigest() != expected:
            raise RuntimeError("SDK checksum mismatch. Retry the download.")
        message("SDK verified. Extracting to .local/console/sdk")
        with zipfile.ZipFile(archive) as package:
            package.extractall(Path(tmp) / "sdk")
        (Path(tmp) / "sdk").rename(SDK)
    if not sdk_version():
        raise RuntimeError("The .NET 10 SDK did not start after extraction.")


def recording():
    with (ROOT / "data/drilling.csv").open(encoding="utf8") as f:
        rows = list(csv.reader(f))[1:]
    return [
        [minute[0][0][11:16], *[round(sum(float(row[j]) for row in minute) / 60, 4) for j in range(1, 5)]]
        for minute in (rows[i : i + 60] for i in range(0, len(rows), 60))
        if len(minute) == 60
    ]


def results():
    with (HOME / "windows.jsonl").open(encoding="utf8") as f:
        windows = [json.loads(line) for line in f]
    incidents = [json.loads(line) for line in (HOME / "incidents.jsonl").read_text("utf8").splitlines()]
    if (
        len(windows) != len(trace)
        or len(incidents) != 1
        or incidents[0]["incidentId"] != "drill-01-201001010216"
    ):
        raise RuntimeError("Replay differs from the reference recording. Check the log.")
    return {
        "scores": [w["score"] for w in windows],
        "high": sum(w["streak"] > 0 for w in windows),
        "incident": incidents[0],
        "threshold": windows[0]["threshold"],
        "streaks": [w["streak"] for w in windows],
    }


def execute(step):
    global summary, version
    if step == "sdk":
        install_sdk()
        version = sdk_version()
        message(".NET SDK " + version)
        return
    env = environment()
    dotnet = shutil.which("dotnet", path=env["PATH"])
    commands = {
        "restore": [dotnet, "restore", "AIRobot.slnx", "--locked-mode", "--verbosity", "quiet"],
        "build": [dotnet, "build", "src/AIRobot", "-c", "Release", "--no-restore", "--verbosity", "quiet"],
        "replay": [dotnet, str(APP), "replay"],
        "review": [
            sys.executable,
            "-m",
            "maintenance.review",
            "data/samples/approve.json",
            "--events",
            str(HOME / "windows.jsonl"),
            "--out",
            str(HOME / "reviews"),
        ],
        "plan": [sys.executable, "tools/plan.py", "--out", str(HOME / "plan")],
    }
    proc = subprocess.run(
        commands[step],
        cwd=ROOT,
        env=env,
        timeout=600,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        check=False,
    )
    for line in (proc.stdout + "\n" + proc.stderr).splitlines()[-18:]:
        if line.strip():
            message(line.strip())
    if proc.returncode:
        raise RuntimeError(f"{step} failed (exit {proc.returncode}). Check the log before retrying.")
    if step == "replay":
        summary = results()


def worker(steps):
    global active, error
    try:
        for step in steps:
            with LOCK:
                active = step
            message("START  " + step)
            execute(step)
            with LOCK:
                if step in STEPS and step not in done:
                    done.append(step)
            message("DONE   " + step)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
    ) as exc:
        error = str(exc)
        message(error)
    finally:
        with LOCK:
            active = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, kind="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != ORIGIN[7:]:
            return self.send_error(403)
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(Path(__file__).with_name("console.html").read_bytes(), "text/html")
        if path == "/trace":
            return self.send(json.dumps(trace).encode())
        if path == "/status":
            with LOCK:
                return self.send(
                    json.dumps(
                        {
                            "active": active,
                            "done": done,
                            "log": log,
                            "error": error,
                            "version": version,
                            "python": platform.python_version(),
                            "summary": summary,
                            "files": [name for name, file in FILES.items() if file.is_file()],
                        }
                    ).encode()
                )
        if path == "/architecture.png":
            return self.send((ROOT / "docs/images/architecture.png").read_bytes(), "image/png")
        file = FILES.get(path.removeprefix("/"))
        if file and file.is_file():
            return self.send(file.read_bytes(), "text/plain")
        self.send_error(404)

    def do_POST(self):
        global active, error
        if (
            self.headers.get("Host") != ORIGIN[7:]
            or self.headers.get("Origin") != ORIGIN
            or self.headers.get("X-AIRobot") != "local"
        ):
            return self.send_error(403)
        with LOCK:
            if active:
                return self.send_error(409)
            if not self.path.startswith("/run/"):
                return self.send_error(404)
            key = self.path.removeprefix("/run/")
            if key == "plan":
                steps = ("plan",)
            elif key == "all":
                steps = STEPS[len(done) :]
                if not steps:
                    return self.send(b"{}")
            elif key in STEPS and STEPS.index(key) <= len(done):
                steps = (key,)
            else:
                return self.send_error(400)
            active = steps[0]
            error = ""
            threading.Thread(target=worker, args=(steps,), daemon=True).start()
        self.send(b"{}", status=202)


def previous_run():
    global summary
    if not version:
        return
    done.append("sdk")
    if not (ROOT / "src/AIRobot/obj/project.assets.json").exists():
        return
    done.append("restore")
    if not APP.exists() or any(
        f.stat().st_mtime > APP.stat().st_mtime
        for f in (ROOT / "src/AIRobot").glob("**/*.cs")
        if "obj" not in f.parts
    ):
        return
    done.append("build")
    try:
        summary = results()
        done.append("replay")
        if not (HOME / "reviews/drill-01-201001010216.json").is_file():
            return
        done.append("review")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        message("Waiting for the first replay.")


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    allow_reuse_port = False


if __name__ == "__main__":
    HOME.mkdir(exist_ok=True, parents=True)
    try:
        server = LocalServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if "--no-browser" in sys.argv:
            raise
        with urllib.request.urlopen(ORIGIN + "/status", timeout=2) as existing:
            if "summary" not in json.load(existing):
                raise
        webbrowser.open(ORIGIN)
        sys.exit(0)
    version = sdk_version()
    trace = recording()
    previous_run()
    message(f"Loaded {len(trace)} minutes from data/drilling.csv. Local files only.")
    print(ORIGIN, "  Ctrl+C to stop", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(ORIGIN)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
