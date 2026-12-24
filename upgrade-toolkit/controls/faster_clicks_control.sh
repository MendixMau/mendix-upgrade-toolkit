#!/usr/bin/env bash
# faster_clicks_control.sh CASE BIN TMP: the shorter pause between click test batches, the reuse of the old app's walk, sign-out on stop.
#   seats   the real batch loop of run_journeys.py with a stand-in `node` and a clock that only counts: 7 batches of no time at all
#   park    the walks that park a process take seats too: three walks of two legs, one after the other
#   nohup   under nohup a hangup stops neither run_journeys.py nor its runner
#   stop    the runner gets the stop and may finish before run_journeys.py goes
#   browser the real, patched engine in a real browser on a page that looks like a guest session: SIGTERM must send the logout
#   reuse   the old-app half of the pipeline's own step_journeys, app and walk stubbed, run again after one change each
set -u
case_=$1 B=$2 T=$3; here=$(cd "$(dirname "$0")" && pwd); P=$B/cloud/upgrade-pipeline.sh
rm -rf "$T"; mkdir -p "$T/gen/journeys/Admin" "$T/bin" "$T/w"
jset() { python3 - "$1" "${2:-noop}" <<'PY'
import json, sys
g, do = sys.argv[1:]
for i in range(7):
    json.dump({"id": f"j{i}", "title": f"j{i}", "persona": "Admin", "requirement": ["x"], "_why": "", "steps": [{"n": 1, "do": do}]}, open(f"{g}/journeys/Admin/j{i}.journey.json", "w"))
json.dump({"role_order": ["Admin"]}, open(f"{g}/plan.json", "w"))
PY
}
jset "$T/gen"; echo '{"Admin": {"user": "u", "pass": "p"}}' > "$T/users.json"
cat > "$T/bin/node" <<'PY'
#!/usr/bin/env python3
import json, os, signal, sys, time
if os.environ.get("SLOW"):
    def bye(*_):
        time.sleep(1); open(os.environ["SLOW"], "a").write("runner signed out\n"); sys.exit(143)
    signal.signal(signal.SIGTERM, bye); open(os.environ["SLOW"], "a").write(f"runner started, ignores {os.environ.get('UPG_IGNORED_SIGNALS', '')}\n"); time.sleep(30)
os.makedirs("artifacts", exist_ok=True)
js = [json.load(open(f)) for f in sys.argv[2:] if f.endswith(".journey.json")]
json.dump({"results": [{"rung": "ui", "name": "login", "verdict": "PASS", "detail": ""}], "walks": [{"journey": j["id"], "steps": [{"n": 1, "checks": [{"verdict": "PASS", "name": "c", "detail": ""}]} for _ in j["steps"]]} for j in js]}, open("artifacts/journey-findings.json", "w"))
PY
chmod +x "$T/bin/node"
cat > "$T/srv.py" <<'PY'
import http.server, sys
PAGE = b"""<html><body><div class="mx-page">home</div><script>window.mx={session:{isGuest:()=>true,sessionData:{csrftoken:'t'}},ui:{}};</script></body></html>"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, b): self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.send(PAGE)
    def do_POST(self):
        b = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        if '"logout"' in b: open(sys.argv[1], "a").write("logout, token " + str(self.headers.get("X-Csrf-Token")) + "\n")
        self.send(b"{}")
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); print(s.server_port, flush=True); s.serve_forever()
PY
serve() { : > "$T/port"; python3 "$T/srv.py" "$T/xas" > "$T/port" & SRV=$!; trap 'kill $SRV 2> /dev/null' EXIT; for _ in $(seq 100); do [ -s "$T/port" ] && break; sleep 0.1; done; PORT=$(cat "$T/port"); }
rj=(--label t --work "$T/w" --admin-port 1 --admin-pass x --users "$T/users.json" --no-actions fixture --chunk 1)
case "$case_" in
  seats) serve
    [ -z "${GUEST:-}" ] || python3 -c "import json,sys; p=sys.argv[1]; d=json.load(open(p)); d['anonymous_role']='Guest'; json.dump(d, open(p,'w'))" "$T/gen/plan.json"
    PATH="$T/bin:$PATH" python3 - "$B" "$T/gen" --port "$PORT" "${rj[@]}" --pause "${PAUSE:-10}" <<'PY' 2> /dev/null | grep '^waits'
import sys, time
sys.path.insert(0, sys.argv[1]); sys.argv = ["run_journeys.py"] + sys.argv[2:]
import run_journeys as R
now, real, waits = [0.0], time.time, []
start = real()
zz = time.sleep
def sleep(s):   # waiting for the runner process itself is not a pause
    if s < 1: return zz(s)
    waits.append(round(s)); now[0] += s
R.time.sleep = sleep; R.time.time = lambda: start + now[0]   # batches take no time: the worst case for the seats
try: R.main()
except SystemExit: pass
print("waits", *waits)
PY
    ;;
  park) PATH="$T/bin:$PATH" python3 - "$B" "$T" <<'PY'
import argparse, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1]); T = Path(sys.argv[2])
import run_journeys as R
now, real, waits = [0.0], time.time, []
start = real()
R.time.sleep = lambda s: (waits.append(round(s)), now.__setitem__(0, now[0] + s)); R.time.time = lambda: start + now[0]
R.park_specs = lambda g: [{"process": "P", "after": "j1", "n": 3, "legs": ["j0", "j1"]}]
(T / "eng").mkdir(); ended = []
a = argparse.Namespace(gen_dir=str(T / "gen"), login_path="/", port=1, admin_port=1, admin_pass="x", pause=10)
print(R.park(a, T / "gen/journeys", {"Admin": {"user": "u", "pass": "p"}}, T / "eng", {}, T / "w", "r", ended, 1)["walks"])
print("waits", *waits, "seats", len(ended))
PY
    ;;
  nohup) serve
    (trap '' HUP; SLOW=$T/slow PATH="$T/bin:$PATH" exec python3 "$B/run_journeys.py" "$T/gen" --port "$PORT" "${rj[@]}" > "$T/out" 2>&1) & p=$!
    for _ in $(seq 100); do [ -s "$T/slow" ] && break; sleep 0.1; done; kill -HUP $p; sleep 1; kill -0 $p 2> /dev/null && echo "still running"
    cat "$T/slow"; kill -TERM $p; wait $p; echo "exit $?" ;;
  stop) serve
    SLOW=$T/slow PATH="$T/bin:$PATH" python3 "$B/run_journeys.py" "$T/gen" --port "$PORT" "${rj[@]}" --pause 10 > "$T/out" 2>&1 & p=$!
    for _ in $(seq 100); do [ -s "$T/slow" ] && break; sleep 0.1; done; kill -TERM $p; wait $p; echo "exit $?"; cat "$T/slow"; grep 'signed out first' "$T/out" ;;
  browser) serve
    python3 - "$T/gen" <<'PY'
import glob, json, os, sys
g = sys.argv[1]
for f in glob.glob(f"{g}/journeys/Admin/*"): os.unlink(f)
json.dump({"id": "slow", "title": "slow", "persona": "Admin", "requirement": ["x"], "steps": [{"n": 1, "name": "waits", "do": [], "ui": {"ready": ".mx-name-never"}}]}, open(f"{g}/journeys/Admin/slow.journey.json", "w"))
json.dump({"role_order": ["Admin"], "anonymous_role": "Admin"}, open(f"{g}/plan.json", "w"))
PY
    echo '{}' > "$T/users.json"
    python3 "$B/run_journeys.py" "$T/gen" --port "$PORT" "${rj[@]}" --login-path / > "$T/out" 2>&1 & p=$!
    for _ in $(seq 300); do grep -q 'journey: \|▶\|slow' "$T/w/t/.live.out" 2> /dev/null && break; kill -0 $p 2> /dev/null || break; sleep 0.1; done; sleep 1
    before=$(cat "$T/xas" 2> /dev/null | wc -l | tr -d ' '); kill -TERM $p; wait $p; echo "exit $?, logouts before the stop: $before"; cat "$T/xas" 2> /dev/null; cat "$T/w/t/.live.out" 2> /dev/null | grep '^stopped'
    pgrep -f "$T/eng|$T/w/engine" > /dev/null && echo "a runner is still there" || echo "no runner left" ;;
  reuse)
    W=$T/run; mkdir -p "$W/journeys" "$W/e2e-before-picked"; cp -R "$T/gen/." "$W/journeys/"
    for f in users.json actions.json env-values.json test-setup.sql old.mda; do echo "{}" > "$W/$f"; done
    eval "$(sed -n '/^journey_pause() {/,/^}/p;/^oldapp_inputs() {/,/^}/p' "$P")"
    eval "old_half() { local rc=0 db; $(sed -n '/^step_journeys() {/,/^}/p' "$P" | sed -n '/^  fixtures_start$/,/^  \[ "\$rc" = 0 \] || note "before-picked/p')
    }"
    docker() { cat "$T/frozen"; }; nats_on() { false; }; login_path() { echo /login.html; }; smoke_entity_args() { echo "${ENTITY:-}"; }; fixtures_start() { :; }; fresh_name() { echo x; }
    for f in copy_db fixture_db fixture_users_db app_down mark_used drop_copy_if must; do eval "$f() { :; }"; done
    app_up() { echo "OLD APP STARTED"; }; psql_str() { :; }; say() { :; }; note() { echo "NOTE $*"; }; die4() { echo "DIE $*"; exit 4; }; quoted() { :; }
    journeys_resume() { return "$6"; }
    walk() { mkdir -p "$W/e2e-before-picked/before-picked/shots-Admin"; echo pic > "$W/e2e-before-picked/before-picked/shots-Admin/a.png"; echo "${SUMMARY:-{\"journeys\": {\"j0\": {\"verdict\": \"PASS\"\}\}, \"roles\": {\"Admin\": {\"login\": \"PASS\"\}\}\}}" | tr -d '\\' > "$W/e2e-before-picked/before-picked/summary.json"; }
    xo() { shift; echo "walked: $(printf '%s\n' "$@" | sed -n '/^--pause$/{n;s/^/pause /;p;}')"; walk; return "${XRC:-0}"; }
    WORK=$W; PGC=pg X=x X_FROZEN=x_frozen SOURCE=10.24.0 DRY=0 APP_PORT=1 ADMIN_PORT=1 M2EE_PASS=x LOG=$T/log roles=Admin old=$W/old.mda; act=(); echo data > "$T/frozen"
    go() { echo "== $1"; old_half; }
    go first; go again; cat "$W/e2e-before-picked/reused.txt" | sed 's/[0-9-]* [0-9:]*/<when>/;s/^/marker: /'
    # the heal step wrote its reruns into the walk: the untouched copy comes back
    echo '{"journeys": {}, "healed": ["j0"]}' > "$W/e2e-before-picked/before-picked/summary.json"; rm "$W/e2e-before-picked/before-picked/shots-Admin/a.png"
    go healed; grep -c healed "$W/e2e-before-picked/before-picked/summary.json" | sed 's/^/healed rows left: /'; ls "$W/e2e-before-picked/before-picked/shots-Admin"
    echo more >> "$T/frozen"; go database; go settled
    echo x >> "$W/old.mda"; go app
    echo x >> "$W/users.json"; go users
    jset "$W/journeys" other; go paths
    echo '[{"name": "TcConnector", "cid": 1}]' > "$W/localedits.json"; go teamcenter; rm "$W/localedits.json"; go no-teamcenter
    sed -i.b 's/"day": "[^"]*"/"day": "2020-01-01"/' "$W/journeys-old-walk/walk.json"; go yesterday; ls "$W/e2e-before-picked" | grep -c reused | sed 's/^/marker files: /'
    # killed while the walk was being stored: what is there is a part of it
    echo z >> "$W/old.mda"; (cp() { case "${!#}" in */journeys-old-walk/*) mkdir -p "${!#}"; echo '{}' > "${!#}/summary.json"; exit 9 ;; *) command cp "$@" ;; esac; }; go killed); go after-kill
    echo z >> "$W/old.mda"; XRC=1; go failing; XRC=0; go failing-again
    export DEMO_SPEED=slow; go browser; unset DEMO_SPEED; go browser-back
    # every setting the walk reads, also one nobody listed by name, and a file edited in place
    for v in SETTLE_STUCK_MS SETTLE_LAZY_OFF WIDGETRENDER_TIMEOUT_MS UPG_EFFECT_IGNORE UPG_SOMETHING_NEW XMX; do export $v=7; go "set-$v"; unset $v; go back > /dev/null; done
    echo a > "$T/login.html"; export UPG_LOGIN_OVERRIDE=$T/login.html; go override; go override-same; echo b > "$T/login.html"; go override-edited; unset UPG_LOGIN_OVERRIDE; go back > /dev/null
    # the test broker is on: its token decides whether a user with a stored token gets in
    nats_on() { true; }; go broker > /dev/null; go broker-same; export UPG_NATS_WS_TOKEN=t; go broker-token; unset UPG_NATS_WS_TOKEN; nats_on() { false; }; go back > /dev/null
    ENTITY="--entity M.User"; go entity; ENTITY=""; go back > /dev/null
    export UPG_INTERVIEW_MODE=auto UPG_RUNTIME_LOG_CMD="docker logs x"; go other-launch; unset UPG_INTERVIEW_MODE UPG_RUNTIME_LOG_CMD
    UPG_JOURNEYS_REUSE_OLD=0; go off; unset UPG_JOURNEYS_REUSE_OLD
    UPG_JOURNEYS_BUDGET_MIN=5; go budget; unset UPG_JOURNEYS_BUDGET_MIN
    echo y >> "$W/old.mda"; SUMMARY='{"partial": true, "journeys": {"j0": {}}}'; go unfinished; go unfinished-again
    SUMMARY='{"journeys": {"j0": {}}, "roles": {"Admin": {"login": "INVALID"}}}'; go refused; go refused-again ;;
esac
