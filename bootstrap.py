"""Prepare a clean PipelineIQ checkout, then start it or run the test suite."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
PY = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def run(*args):
    print(">", *args, flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", help="Fetch and score the full Pegasus archive")
    parser.add_argument("--test", action="store_true", help="Include archive and run tests instead of starting the UI")
    parser.add_argument("--build-only", action="store_true", help="Skip startup after setup")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        sys.exit("Use Python 3.11 for the pinned environment.")
    tools = ["node", "npm", "mvn", "java", "javac"]
    if not WINDOWS:
        tools += ["initdb", "pg_ctl"]
        if os.geteuid() == 0:
            sys.exit("Run as an unprivileged user so PostgreSQL can initialize.")
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        sys.exit("Add these tools to PATH first: " + ", ".join(missing))
    if not PY.is_file():
        run(sys.executable, "-m", "venv", ".venv")
    run(PY, "-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt")
    run(shutil.which("npm"), "ci", "--ignore-scripts", "--no-audit", "--no-fund")
    run(shutil.which("npm"), "run", "build")
    run(shutil.which("mvn"), "-B", "-q", "package")
    if args.archive or args.test:
        run(PY, "fetch_traces.py")
        run(PY, "runtime_model.py")
    if args.test:
        run(PY, "-m", "unittest", "-v")
        run(PY, "launch.py", "--test")
    elif not args.build_only:
        os.chdir(ROOT)
        os.execv(str(PY), [str(PY), "launch.py"])


if __name__ == "__main__":
    main()
