"""Install the pinned dependencies, build the UI and serve the local demo."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--existing", action="store_true", help="Use the installed dependencies and built UI.")
    args = parser.parse_args()
    venv_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python = venv_python if venv_python.is_file() else Path(sys.executable)
    if not args.existing:
        if not venv_python.is_file():
            run([python, "-m", "venv", ".venv"])
        python = venv_python
        run([python, "-m", "pip", "install", "-r", "requirements.txt"])
        npm = "npm.cmd" if os.name == "nt" else "npm"
        run([npm, "ci", "--no-audit", "--no-fund"], ROOT / "frontend")
        run([npm, "run", "build"], ROOT / "frontend")
    run([python, "-m", "uvicorn", "backend.app.api:create_app", "--factory",
         "--host", "127.0.0.1", "--port", str(args.port)])


if __name__ == "__main__":
    main()
