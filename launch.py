"""Local Windows deployment. Ctrl+C stops only services started by this launcher."""
import json
import os
from pathlib import Path
import secrets
import socket
import shutil
import subprocess as sp
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
LOCAL = ROOT / ".local"
LOCAL.mkdir(exist_ok=True)
BIN = ROOT / "node_modules/@embedded-postgres/windows-x64/native/bin"
DATA = LOCAL / "pg17"
KEYS = LOCAL / "keys.json"


def tool(name):
    path = BIN / (name + ".exe") if os.name == "nt" else shutil.which(name)
    if not path or not Path(path).is_file():
        raise RuntimeError(f"Cannot find PostgreSQL tool {name}. See README.md for setup.")
    return str(path)


def init():
    if not KEYS.exists():
        with KEYS.open("x") as out:
            json.dump({k: secrets.token_urlsafe(24) for k in ("DBPASS","OWNER_KEY","INGEST_KEY","ENGINE_KEY")}, out)
    keys = json.loads(KEYS.read_text())
    if not (DATA / "PG_VERSION").exists():
        pw = LOCAL / "init.pw"
        pw.write_text(keys["DBPASS"])
        try:
            sp.run([tool("initdb"), "-D", DATA, "-U", "pipeline", "--pwfile="+str(pw),
                    "-A", "scram-sha-256", "--encoding=UTF8", "--locale=C"],check=True)
        finally:
            pw.unlink(missing_ok=True)
    return keys


def wait(url, proc):
    for _ in range(120):
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError("Service did not start: " + url)


def run():
    for port in (55439,8101,8112):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",port))
    if os.name != "nt":
        os.umask(0o077)
    keys = init()
    env = {**os.environ, **keys}
    if "--test" in sys.argv:
        env["SPRING_SQL_INIT_SCHEMA_LOCATIONS"]="file:./test_schema.sql,classpath:schema.sql"
        env["SPRING_DATASOURCE_URL"]="jdbc:postgresql://127.0.0.1:55439/postgres?currentSchema=pipeline_test"
    ctl = [tool("pg_ctl"),"-D",DATA,"-w"]
    sp.run(ctl+["-l",LOCAL/"postgres.log","-o","-p 55439 -h 127.0.0.1","start"], check=True)
    children = []
    try:
        children.append(sp.Popen([sys.executable,"server.py"],env={**os.environ,"ENGINE_KEY":keys["ENGINE_KEY"]}))
        wait("http://127.0.0.1:8112/ready",children[-1])
        java = Path(os.environ.get("JAVA_HOME","")) / ("bin/java.exe" if os.name == "nt" else "bin/java")
        children.append(sp.Popen([str(java) if java.exists() else "java","-Xmx384m","-jar","target/pipelineiq-1.0.jar"],env=env))
        url = "http://127.0.0.1:8101/"
        wait(url,children[-1])
        if "--test" in sys.argv:
            sp.run([sys.executable,"integration.py"],check=True,env=env)
            return
        print("\nOpen",url,"\nOwner sign-in key (private):",keys["OWNER_KEY"],"\nPress Ctrl+C to stop.",flush=True)
        if "--headless" not in sys.argv:
            webbrowser.open(url)
        while all(p.poll() is None for p in children):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(children):
            if p.poll() is None:
                p.terminate()
                p.wait()
        sp.run(ctl+["-m","fast","stop"],check=True)


if __name__=="__main__":
    run()
