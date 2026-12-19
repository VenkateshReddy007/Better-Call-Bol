"""Run Playwright with an isolated case server that is always shut down."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    with tempfile.TemporaryDirectory(prefix="better-call-bol-browser-") as data:
        origin = f"http://127.0.0.1:{port}"
        environ = {
            **os.environ, "BOLNA_MODE": "local", "PRESENTER_TOKEN": "",
            "DATABASE_PATH": str(Path(data) / "browser.sqlite3"), "ALLOWED_ORIGINS": origin,
            "BOL_BROWSER_PORT": port, "BOL_BROWSER_EXTERNAL": "1",
        }
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.api:create_app", "--factory",
             "--host", "127.0.0.1", "--port", port, "--no-access-log", "--log-level", "warning"],
            cwd=ROOT, env=environ,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("The browser test server exited during startup.")
                try:
                    with urlopen(f"{origin}/healthz", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError):
                    time.sleep(0.1)
            else:
                raise RuntimeError("The browser test server did not become ready.")
            npm = "npm.cmd" if os.name == "nt" else "npm"
            return subprocess.run([npm, "run", "test:browser"], cwd=ROOT / "frontend", env=environ).returncode
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
