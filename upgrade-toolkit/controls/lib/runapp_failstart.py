#!/usr/bin/env python3
"""runapp_failstart.py: drive runapp.start() to a failed start without Docker or a runtime, for the controls (TCL-9).

  runapp_failstart.py <bin dir> <work dir> notstarted|noadmin|raise|started

Docker is the fake `docker` first on PATH (it appends `rm ...` calls to $STOP_LOG); the M2EE admin API is stubbed:
  notstarted  the runtime answers start with result 1 (an after-startup failure)
  noadmin     the admin API never answers
  raise       an admin call throws after the API came up
  started     start answers 0
Prints runapp's own lines and then `rc <n>` (or `raised`).
"""
import json, os, sys, zipfile
from pathlib import Path

sys.path.insert(0, sys.argv[1])
work, mode = Path(sys.argv[2]), sys.argv[3]
os.environ["WORKDIR"] = str(work)
import runapp  # noqa: E402  (reads WORKDIR at import)

work.mkdir(parents=True, exist_ok=True)
mda = work / "app.mda"
with zipfile.ZipFile(mda, "w") as z:
    z.writestr("model/metadata.json", json.dumps({"Constants": []}))
runapp.find_runtime = lambda rtv, tools=None: work
runapp.ensure_pg = lambda: None
runapp.check_ports = lambda off, own=None: False
runapp.time.sleep = lambda s: None


def admin(port, action, params=None):
    if mode == "noadmin" or (mode == "raise" and action == "update_configuration"):
        raise ConnectionError(f"admin {action}: connection refused")
    if action == "start":
        return {"result": 0 if mode == "started" else 1, "message": "after-startup failed"}
    return {"result": 0}


runapp.admin = admin
try:
    print("rc", runapp.start("old", str(mda), "10.24.16", "fx_run"))
except ConnectionError:
    print("raised")
