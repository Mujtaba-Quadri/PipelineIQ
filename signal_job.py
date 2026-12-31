"""Submit a signal from a local scheduler or run a command and time it."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

import httpx


def emit(job, status, ms, event_id, note):
    token=os.environ.get("INGEST_KEY")
    if not token:
        token=json.loads(Path(__file__).with_name(".local").joinpath("keys.json").read_text())["INGEST_KEY"]
    payload=dict(job=job,status=status,durationMs=ms,eventId=event_id,note=note)
    response=httpx.post("http://127.0.0.1:8101/api/events",json=payload,
                        headers={"Authorization":"Bearer "+token},timeout=90,trust_env=False)
    if response.status_code==404:
        raise SystemExit("Register the monitor name in the dashboard first.")
    response.raise_for_status()
    print(response.json())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("job")
    p.add_argument("--event-id",default=str(uuid.uuid4()))
    p.add_argument("--status",choices=["running","success","failure"])
    p.add_argument("--ms",type=int,default=0)
    p.add_argument("--note",default="")
    p.add_argument("--run",nargs=argparse.REMAINDER)
    args=p.parse_args()
    if args.run:
        emit(args.job,"running",0,args.event_id+"-start",args.note)
        start=time.monotonic()
        try:
            rc=subprocess.run(args.run).returncode
        except OSError:
            emit(args.job,"failure",0,args.event_id,"Could not launch command")
            raise
        emit(args.job,"failure" if rc else "success",round((time.monotonic()-start)*1000),
             args.event_id,args.note or f"Exit {rc}")
        return rc
    if not args.status:
        p.error("Provide --status or --run")
    emit(args.job,args.status,args.ms,args.event_id,args.note)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
