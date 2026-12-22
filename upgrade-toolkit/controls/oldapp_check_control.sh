#!/bin/bash
# oldapp_check_control.sh CASE TMP: controls for bin/oldapp_check.py and the pipeline's oldapp_sample (VNV-1, FEEDBACK WK-5).
# Synthetic summaries only (role and page names are made up); the field case reads the committed Field Service example.
# Each case prints lines run-controls.sh greps, and exits with the tool's own exit code.
set -u
case_=$1; T=$2; mkdir -p "$T"
here=$(cd "$(dirname "$0")" && pwd); B=$(cd "$here/../bin" && pwd); TK=$(cd "$here/.." && pwd)
OC="python3 $B/oldapp_check.py"

# summary N_WALKED N_FAIL [LINE]: a run_journeys summary.json of N walked act-* journeys, N_FAIL of them failing with LINE,
# plus plan rows and not-run rows that must never count
summary() {
  python3 - "$@" << 'EOF'
import json, sys
n, f = int(sys.argv[1]), int(sys.argv[2])
line = sys.argv[3] if len(sys.argv) > 3 else 'FAIL open Shop.Order_View: actions completed grid1: no row to click in .mx-name-grid1: the list is empty'
js = {}
for i in range(n):
    bad = i < f
    js[f"act-Shop.Page{i}.actionButton1"] = {"role": "Clerk", "verdict": "FAIL" if bad else "PASS", "not_pass": [line] if bad else []}
js["act-Shop.Plan.actionButton9"] = {"role": "Clerk", "verdict": "INFO", "why": "todo: page-parameter"}
js["act-Shop.Down.actionButton1"] = {"role": "Clerk", "verdict": "INVALID", "app_down": True}
js["act-Shop.Cap.actionButton1"] = {"role": "Clerk", "verdict": "INVALID", "deferred": True}
js["act-Shop.Entry.actionButton1"] = {"role": "Clerk", "verdict": "INVALID", "blocked_by_entry": True}
print(json.dumps({"label": "oldapp", "journeys": js}))
EOF
}

case "$case_" in
  full-over-bar)   # the gate's own share from the coverage block: 6 of 10 actions
    python3 - > "$T/s.json" << 'EOF'
import json
js = {f"act-Shop.P{i}.b": {"verdict": "FAIL" if i < 6 else "PASS", "not_pass": ["FAIL open Shop.P: reached \".mx-name-actionButton2\" never appeared"] if i < 6 else []} for i in range(10)}
print(json.dumps({"journeys": js, "coverage": {"G": 10, "D": 6, "Y": 0, "Z": 0, "defects": {}}}))
EOF
    $OC judge "$T/s.json" --md "$T/o.md" --json "$T/o.json"; rc=$?
    grep -h '^NO: \|^## \|^- \*\*' "$T/o.md"; exit $rc ;;
  full-under-bar)
    python3 -c 'import json; print(json.dumps({"journeys": {}, "coverage": {"G": 10, "D": 2, "Y": 0, "Z": 0}}))' > "$T/s.json"
    $OC judge "$T/s.json" ;;
  full-cap-out)    # deferred and blocked actions leave the denominator, as at the gate: 3 of (10 - 4) = 50%
    python3 -c 'import json; print(json.dumps({"journeys": {}, "coverage": {"G": 10, "D": 3, "Y": 3, "Z": 1}}))' > "$T/s.json"
    $OC judge "$T/s.json" ;;
  sample-stop)     # 24 of 40: 60%: surely over the bar, stop
    summary 40 24 > "$T/s.json"; $OC judge "$T/s.json" --sample ;;
  sample-borderline)   # 15 of 40: 37%: above the bar but not surely, go on
    summary 40 15 > "$T/s.json"; $OC judge "$T/s.json" --sample ;;
  sample-too-few)
    summary 6 6 > "$T/s.json"; $OC judge "$T/s.json" --sample ;;
  setup-half)      # 30 PASS and 30 the runtime's session limit refused: the app failed nothing
    python3 - > "$T/s.json" << 'EOF'
import json
js = {f"act-A.P{i}.b": {"verdict": "PASS"} for i in range(30)}
js.update({f"act-B.P{i}.b": {"verdict": "INVALID", "why": "login refused: concurrent-session cap (the runtime's session limit)"} for i in range(30)})
print(json.dumps({"journeys": js}))
EOF
    $OC judge "$T/s.json" --sample ;;
  setup-all)       # nothing ran: no verdict on the app, no stop
    python3 -c 'import json; print(json.dumps({"journeys": {f"act-A.P{i}.b": {"verdict": "INVALID", "why": "runner did not run"} for i in range(60)}}))' > "$T/s.json"
    $OC judge "$T/s.json" --sample ;;
  setup-login)     # a role that could not log in: its paths were never walked; a real failure with a later "session ended" line counts
    python3 - > "$T/s.json" << 'EOF'
import json
js = {f"act-A.P{i}.b": {"verdict": "PASS"} for i in range(30)}
js.update({f"act-B.P{i}.b": {"verdict": "FAIL", "not_pass": ["login FAIL The username or password you entered is incorrect."]} for i in range(20)})
js["act-C.P1.b"] = {"verdict": "FAIL", "not_pass": ['FAIL open C.P1: reached ".mx-name-b" never appeared', "INVALID the session ended"]}
print(json.dumps({"journeys": js}))
EOF
    $OC judge "$T/s.json" --sample ;;
  entry-broken)    # 3 probes FAIL, 57 left out by the entry probe
    python3 - > "$T/s.json" << 'EOF'
import json
line = 'FAIL role home Shop.Inbox: reached ".mx-name-container2" never appeared'
js = {f"act-A.P{i}.b": {"role": "Approver", "verdict": "FAIL", "not_pass": [line]} for i in range(3)}
js.update({f"act-B.P{i}.b": {"role": "Approver", "verdict": "INVALID", "blocked_by_entry": {"step": "role home Shop.Inbox", "probes": [], "failure": line}} for i in range(57)})
print(json.dumps({"journeys": js}))
EOF
    $OC judge "$T/s.json" --sample --md "$T/o.md"; rc=$?; cat "$T/o.md"; exit $rc ;;
  field-pr)        # captured: 60 sampled paths of a real old-app walk (public Purchase Request app at 10.24)
    $OC judge "$here/fixtures/journeys/oldapp-sample-purchase-request.json" --sample --md "$T/o.md"; rc=$?; cat "$T/o.md"; exit $rc ;;
  rule-error)      # the exact chance that a set really at the bar is called over it (or under it) at any look: at most 2.5%
    python3 - "$B" << 'EOF'
import sys
from math import comb
sys.path.insert(0, sys.argv[1]); import oldapp_check as o
N, p = [15, 30, 45, 60], 0.3
def walk(over, fine):
    d, pn, PO, PF = {0: 1.0}, 0, 0.0, 0.0
    for i, n in enumerate(N):
        q = {}
        for k, w in d.items():
            for j in range(n - pn + 1):
                q[k + j] = q.get(k + j, 0) + w * comb(n - pn, j) * p ** j * (1 - p) ** (n - pn - j)
        pn = n
        PO += sum(w for k, w in q.items() if over(k, n, i)); PF += sum(w for k, w in q.items() if fine(k, n, i))
        d = {k: w for k, w in q.items() if not over(k, n, i) and not fine(k, n, i)}
    return PO, PF
def call(k, n, i, last=3):
    js = {f"j{x}": {"verdict": "FAIL" if x < k else "PASS", "not_pass": ["FAIL open A.B: x"] if x < k else []} for x in range(n)}
    plan = {"looks": [["x"] * 15] * 4, "late_share": 0.0}
    return o.judge({"journeys": js}, True, 0.3, plan, i)["verdict"]
memo = {}
v = lambda k, n, i: memo.setdefault((k, n, i), call(k, n, i))
over, fine = walk(lambda k, n, i: v(k, n, i) == "CANNOT JUDGE", lambda k, n, i: i < 3 and v(k, n, i) == "CAN JUDGE")
print("over", "ok" if 0.005 < over <= 0.025 else "BAD", round(over, 4)); print("fine early", "ok" if 0 < fine <= 0.025 else "BAD", round(fine, 4))
print("limits", *[next(k for k in range(n + 1) if v(k, n, i) == "CANNOT JUDGE") for i, n in enumerate(N)])
fixed = walk(lambda k, n, i: o.tail_up(k, n, p) <= 0.025, lambda *a: False)[0]   # the fixed-sample bound read at every look
print("peeking", "worse" if fixed > 0.025 else "same", round(fixed, 4))
EOF
    ;;
  early-yes)       # look 2 of 4, 1 of 30 failing: clearly fine
    summary 30 1 > "$T/s.json"; python3 -c 'import json; print(json.dumps({"looks": [[f"a{i}{j}" for j in range(15)] for i in range(4)], "late_share": 0.0}))' > "$T/p.json"
    $OC judge "$T/s.json" --sample --plan "$T/p.json" --look 1 ;;
  early-unclear)   # look 1 of 4, 6 of 15 failing (40%): walk on. The same 6 of 15 with a third of the set still to delete also walk on
    summary 15 6 > "$T/s.json"; python3 -c 'import json; print(json.dumps({"looks": [[f"a{i}{j}" for j in range(15)] for i in range(4)], "late_share": 0.0}))' > "$T/p.json"
    $OC judge "$T/s.json" --sample --plan "$T/p.json" --look 0 ;;
  early-late)      # 10 of 15 failing stops, but not when 20% of the set (the paths that delete) has not been looked at
    summary 15 10 > "$T/s.json"
    for e in 0.0 0.2; do python3 -c 'import json, sys; print(json.dumps({"looks": [[f"a{i}{j}" for j in range(15)] for i in range(4)], "late_share": float(sys.argv[1])}))' $e > "$T/p.json"
      $OC judge "$T/s.json" --sample --plan "$T/p.json" --look 0 > "$T/o.txt"; echo "late share $e: rc $?"; done ;;
  field-pr-early)  # the same real walk, only its first look (15 of the 60 paths, cut by pick --plan on that app's own paths)
    python3 - "$here/fixtures/journeys" "$T" << 'EOF'
import json, sys
d, t = sys.argv[1:3]
js = json.load(open(d + "/oldapp-sample-purchase-request.json"))["journeys"]; p = json.load(open(d + "/oldapp-sample-purchase-request-looks.json"))
json.dump({"journeys": {j: js[j] for j in p["looks"][0]}}, open(t + "/s.json", "w"))
EOF
    $OC judge "$T/s.json" --sample --plan "$here/fixtures/journeys/oldapp-sample-purchase-request-looks.json" --look 0 --md "$T/o.md"; rc=$?; cat "$T/o.md"; exit $rc ;;
  open-tasks)      # the same failure on a path that needs an open task and on one that needs a row; then the whole set, told by --gen
    mkdir -p "$T/g/journeys/Clerk"
    echo '{"_path_needs": ["an open user task"]}' > "$T/g/journeys/Clerk/act-A.Task.b.journey.json"
    echo '{"_path_needs": ["a row in ListView l1 (System.WorkflowUserTask)"]}' > "$T/g/journeys/Clerk/act-A.List.b.journey.json"
    echo '{"_path_needs": ["a row in ListView l2 (Shop.Vendor)"]}' > "$T/g/journeys/Clerk/act-A.Row.b.journey.json"
    python3 - "$T" << 'EOF'
import json, sys
t = sys.argv[1]
js = {f"act-A.{n}.b": {"role": "Clerk", "verdict": "FAIL", "not_pass": ["FAIL open A.P: actions completed l1: no row to click in .mx-name-l1: the list is empty"]} for n in ("Task", "List", "Row")}
json.dump({"journeys": js}, open(t + "/s.json", "w"))
EOF
    $OC judge "$T/s.json" --gen "$T/g" --md "$T/o.md" --work /w --pg box --frozen f; grep -h '^- \*\*\|^| no-data' "$T/o.md" ;;
  plan)            # the looks: 15 each, the paths that delete only in the last one, their share of the set written down
    mkdir -p "$T/g/journeys/Clerk"; for i in $(seq 100); do d=false; [ $((i % 10)) != 0 ] || d=true
      echo "{\"_destructive\": $d}" > "$T/g/journeys/Clerk/act-Shop.P$i.b.journey.json"; done
    $OC pick "$T/g" --n 60 --plan "$T/p.json" > "$T/ids"
    python3 - "$T/p.json" "$T/ids" << 'EOF'
import json, re, sys
p = json.load(open(sys.argv[1])); ids = open(sys.argv[2]).read().strip().split(",")
print("sizes", *map(len, p["looks"]), "late share", p["late_share"], "same paths", sorted(ids) == sorted(j for x in p["looks"] for j in x))
print("deletes before the last look", sum(1 for x in p["looks"][:-1] for j in x if re.search(r"0\.b$", j)))
EOF
    ;;
  needs)           # FAIL NEED LOOK: look LOOK of 4, FAIL paths failing, the first NEED of them need a record another path may create
    for c in "12 12 0" "12 2 0" "12 6 0" "12 0 0" "30 20 3" "30 1 3"; do set -- $c
      python3 - "$@" "$T" << 'EOF'
import json, sys
f, need, look = map(int, sys.argv[1:4]); t = sys.argv[4]; n = 15 * (look + 1)
js = {f"act-A.P{i}.b": {"role": "Clerk", "verdict": "FAIL" if i < f else "PASS", "not_pass": ['FAIL open A.P: reached ".mx-name-b" never appeared'] if i < f else []} for i in range(n)}
json.dump({"journeys": js}, open(t + "/s.json", "w"))
json.dump({"looks": [["x"] * 15] * 4, "late_share": 0.0, "needs": [f"act-A.P{i}.b" for i in range(need)]}, open(t + "/p.json", "w"))
EOF
      o=$($OC judge "$T/s.json" --sample --plan "$T/p.json" --look "$3"); rc=$?; echo "$c: rc $rc $(echo "$o" | head -n 1)"; done ;;
  proposal-*)      # the real judge's report files in a proposal work folder: NEEDS DATA, LIKELY NOT or CAN JUDGE
    p=()
    case "$case_" in proposal-ln) summary 40 15 > "$T/oa-s.json" ;; proposal-ok) summary 40 2 > "$T/oa-s.json" ;;
      proposal-nd) summary 15 12 > "$T/oa-s.json"; p=(--plan "$T/oa-p.json")
        python3 -c 'import json; print(json.dumps({"looks": [["x"] * 15] * 4, "late_share": 0.0, "needs": [f"act-Shop.Page{i}.actionButton1" for i in range(12)]}))' > "$T/oa-p.json" ;; esac
    $OC judge "$T/oa-s.json" --sample ${p[@]+"${p[@]}"} --md "$T/oldapp-check.md" --json "$T/oldapp-check.json" ;;
  needs-entry)     # 57 paths behind a broken first step: all of them need a record (an empty task list), then none does
    for m in all none; do python3 - "$T" $m << 'EOF'
import json, sys
t, m = sys.argv[1:3]; line = 'FAIL role home Shop.Inbox: reached ".mx-name-container2" never appeared'
js = {f"act-A.P{i}.b": {"role": "Approver", "verdict": "FAIL", "not_pass": [line]} for i in range(3)}
js.update({f"act-B.P{i}.b": {"role": "Approver", "verdict": "INVALID", "blocked_by_entry": {"step": "role home Shop.Inbox", "probes": [], "failure": line}} for i in range(57)})
json.dump({"journeys": js}, open(t + "/s.json", "w")); json.dump({"looks": [["x"] * 60], "late_share": 0.0, "needs": list(js) if m == "all" else []}, open(t + "/p.json", "w"))
EOF
      o=$($OC judge "$T/s.json" --sample --plan "$T/p.json" --look 0 --md "$T/$m.md"); rc=$?; echo "$m: rc $rc $(echo "$o" | head -n 1)"; done ;;
  infra)           # 30 PASS, 20 paths whose browser or connection went away: never walked. A real failure with such a line after it counts
    python3 - > "$T/s.json" << 'EOF'
import json
js = {f"act-A.P{i}.b": {"verdict": "PASS"} for i in range(30)}
js.update({f"act-B.P{i}.b": {"verdict": "FAIL", "not_pass": ["FAIL open B.P: locator.click: Target page, context or browser has been closed"]} for i in range(10)})
js.update({f"act-C.P{i}.b": {"verdict": "FAIL", "not_pass": ["FAIL role home C.P: page.goto: net::ERR_CONNECTION_REFUSED at http://localhost:8080/"]} for i in range(10)})
js["act-E.P1.b"] = {"verdict": "FAIL", "not_pass": ["FAIL open E.P1: warning box: This page has been closed for new orders"]}   # the app's own words
js["act-D.P1.b"] = {"verdict": "FAIL", "not_pass": ['FAIL open D.P1: reached ".mx-name-b" never appeared', "FAIL x: Target page, context or browser has been closed"]}
print(json.dumps({"journeys": js}))
EOF
    $OC judge "$T/s.json" --sample ;;
  sample-dir)      # a run_journeys work dir (<work>/<label>/summary.json) is read too
    mkdir -p "$T/e2e/oldapp"; summary 20 18 > "$T/e2e/oldapp/summary.json"; $OC judge "$T/e2e" --sample ;;
  causes)          # one line per cause, the owner groups, the toolkit's own paths apart
    python3 - > "$T/s.json" << 'EOF'
import json
lines = {
 "act-A.P1.b": "FAIL open A.P1: actions completed grid1: no row to click in .mx-name-grid1: the list is empty, a fixture gap",
 "act-A.P2.b": "FAIL microflow 'Delete' on A.P2 (delete): actions completed confirm: \"Delete\" answered by an error dialog: Error in use",
 "act-A.P3.b": "FAIL microflow 'Save' on A.P3 (commit): the run's own row: Name = U-1-1 got 0, expected 1",
 "act-A.P4.b": "FAIL open A.P4: pageerror TypeError: Cannot read properties of undefined",
 "act-A.P5.b": "FAIL open A.P5 > tab 'Lines': reached \".mx-name-actionButton3\" never appeared",
 "act-A.P6.b": "FAIL microflow 'Save' on A.P6 (commit): actions completed locator.fill: Timeout 30000ms exceeded.",
 "act-A.P7.b": "login FAIL The username or password you entered is incorrect.",
 "anon-home": "FAIL guest home: the anonymous process is not confirmed",
 "act-A.P8.b": "FAIL something nobody has seen before",
}
js = {j: {"verdict": "FAIL", "not_pass": [l]} for j, l in lines.items()}
for i in range(1, 40):
    js[f"act-A.Ok{i}.b"] = {"verdict": "PASS"}
print(json.dumps({"journeys": js}))
EOF
    $OC judge "$T/s.json" --sample --md "$T/o.md"; rc=$?
    grep -h '^| [a-z-]* | [0-9]* |\|^- \*\*\|^- 1 x \|^Not the owner' "$T/o.md"; exit $rc ;;
  unreadable)
    $OC judge "$T/nothing-here.json" ;;
  pick)            # only act-* journeys, the same pick twice, each role with its own share (a big role is not cut to the size of a small one)
    for r in Clerk:80 Admin:20; do n=${r#*:}; r=${r%:*}; mkdir -p "$T/g/journeys/$r"; : > "$T/g/journeys/$r/login-$r.journey.json"
      for i in $(seq "$n"); do : > "$T/g/journeys/$r/act-Shop.$r$i.actionButton1.journey.json"; done; done
    a=$($OC pick "$T/g" --n 40); b=$($OC pick "$T/g" --n 40)
    [ "$a" = "$b" ] && echo "same pick twice"; echo "picked $(echo "$a" | tr ',' '\n' | wc -l | tr -d ' ')"
    [ "$(echo "$a" | tr ',' '\n' | grep -c '^act-Shop\.Clerk')" -ge 26 ] && echo "own share"
    echo "$a" | grep -q 'login-' && echo "LOGIN PICKED"; $OC pick "$T/empty" --n 5 | sed 's/^$/empty pick/' ;;
  field-fsm)       # the committed Field Service rung 1 example (9.24 to 10.24): 231 of 454 actions on the gate summary
    $OC judge "$TK/examples/fsm/rung1-9.24-to-10.24/steps/test/e2e-summary" --md "$T/o.md"; rc=$?
    grep -h '^| [a-z-]* | [0-9]* |' "$T/o.md"; exit $rc ;;
  pipe-*)          # the pipeline's oldapp_sample with every tool stubbed except oldapp_check.py
    W=$T/w; FB=$T/bin; mkdir -p "$W/state" "$FB"; ln -sf "$B/oldapp_check.py" "$B/run_journeys.py" "$B/journeys_progress.py" "$FB/"
    echo old > "$W/old.mda"; echo data > "$W/dump"; : > "$W/text"; printf 'before\t8\t320\n' > "$W/state/journeys-pace.tsv"
    : > "$W/original.mpr"; echo '{}' > "$W/users.json"; : > "$W/calls.txt"
    printf '#!/bin/bash\n[ ! -e "$(dirname "$0")/gen-fails" ] || exit 1\necho "gen $*" >> %s/calls.txt\n[ ! -e "$(dirname "$5")/kill-early" ] || { kill -TERM "$MAIN"; sleep 1; }\nfor r in Clerk Manager; do mkdir -p "$5/journeys/$r"; for i in $(seq 1 20); do cat %s/text > "$5/journeys/$r/act-Shop.$r$i.b.journey.json" 2>/dev/null; done; done\n' "$W" "$W" > "$FB/gen_journeys.py"
    printf '#!/bin/bash\necho "inventory" >> %s/calls.txt\necho "{}" > "$3"\n' "$W" > "$FB/action_inventory.py"
    fail=0; case "$case_" in pipe-stop|pipe-park|pipe-bar) fail=30 ;; pipe-entry) fail=3 ;; pipe-pass|pipe-reuse|pipe-changed|pipe-standin|pipe-fault-*|pipe-kill-*) fail=2 ;; pipe-reuse-stop|pipe-needs) fail=30 ;; esac
    [ "$case_" != pipe-needs ] || echo '{"_path_needs": ["a row in ListView l1"]}' > "$W/text"
    runs="oldapp_sample '$W/old.mda' Clerk,Manager; echo 'went on'"
    case "$case_" in
      pipe-reuse) runs="$runs; echo '== again'; $runs" ;;
      pipe-standin)   # UPG_STANDIN=1: the same stand-in as the journeys step, part of what the stored result depends on
        runs="export UPG_STANDIN=1; $runs; echo '== again'; $runs; echo '== recorded answer'; mkdir '$W/apimock-recorded'; echo '{}' > '$W/apimock-recorded/a.json'; $runs; echo '== off'; unset UPG_STANDIN; $runs" ;;
      pipe-fault-app) runs="NJ_CODE=11; echo 'always-on row' > '$T/nj'; app_up() { die4 'the old app did not start'; }; $runs; echo \"queued \$NJ_CODE \$(cat '$T/nj')\"" ;;
      pipe-fault-gen) : > "$FB/gen-fails"; runs="NJ_CODE=11; echo 'always-on row' > '$T/nj'; $runs; echo \"queued \$NJ_CODE \$(cat '$T/nj')\"" ;;
      pipe-kill-*)    # the run is killed during the walk (or before the app start); the line of the run's own cleanup stops what APPS_UP names
        printf '#!/usr/bin/env python3\nimport sys\nopen("%s/calls.txt", "a").write("runapp " + " ".join(sys.argv[1:]) + "\\n")\n' "$W" > "$FB/runapp.py"
        stop=$(sed -n '/^cleanup() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh" | grep 'APPS_UP\[@\]'); [ -n "$stop" ] || { echo "no cleanup line"; exit 2; }
        echo "$stop" > "$T/stop.sh"; : > "$W/kill-${case_#pipe-kill-}"
        runs="RUNENV=(A=1); runenv() { :; }; trap '. $T/stop.sh' EXIT; export MAIN=\$\$; $runs" ;;
      pipe-route) runs=". '$T/route.sh'" ;;
      pipe-reuse-stop) runs="( $runs ) || true; echo '== again'; $runs" ;;
      pipe-changed)   # one input at a time, the last rerun with nothing changed
        runs="$runs; for x in old.mda:1 text:2 dump:3 users.json:4 env-values.json:5 none:6; do echo \"== \${x%:*}\"; [ \$x = none:6 ] || echo '{}' >> '$W/'\${x%:*}; $runs; done" ;;
    esac
    # the stub walker: the --only ids, FAIL for the first $fail of them, written where run_journeys.py writes its summary
    # pipe-route: a database is a file with its rows, NAME.state says up or dropped (or, with REALPG=<socket dir>, a real Postgres); on the
    # owner's own database the paths pass
    cat > "$T/route.sh" << 'EOF'
if [ -n "${REALPG:-}" ]; then
  docker() { shift 2; [ "$1" != -i ] || shift; PGHOST=$REALPG "$@"; }
else
  D=$WORK/dbs; mkdir -p "$D"
  up() { [ "$(cat "$D/$1.state" 2> /dev/null)" = up ]; }
  docker() {
    shift 2; local c=$1 s n; shift; n=${*: -1}
    case $c in
      createdb) ! up "$n" || return 1; : > "$D/$n.c"; if [ "$3" = -T ]; then up "$4" || return 1; cat "$D/$4" > "$D/$n"; else : > "$D/$n"; fi; echo up > "$D/$n.state" ;;
      dropdb) up "$n" || return 1; echo dropped > "$D/$n.state" ;;
      sh) sha256sum < "$D/$n" ;;   # the dump of oldapp_inputs
      psql) s=$n
        case $s in "SELECT 1 FROM"*) s=${s#*\'}; ! up "${s%\'*}" || echo 1 ;;
          "SELECT "*desc*) s=${s##*datname=\'}; s=${s%\'*}; ! up "$s" || cat "$D/$s.c" ;;
          "COMMENT ON DATABASE"*) n=$(echo "$s" | cut -d' ' -f4); s=${s#*\'}; echo "${s%\'*}" > "$D/$n.c" ;; esac ;;
    esac; }
fi
rows() { if [ -n "${REALPG:-}" ]; then docker exec pg psql -U mendix -d "$1" -tAqc "${2:-select v from t}"; elif [ -n "${2:-}" ]; then echo "$3" > "$D/$1"; else cat "$D/$1"; fi; }
RUNP=/runs/a; OLD_MDA=$WORK/old.mda; SEED_FROM=; APP=/x; printf '#!/bin/bash\n' > "$B/diskcheck.sh"; chmod +x "$B/diskcheck.sh"; : > "$B/startcheck.py"
x() { case "$1" in docker) "$@" ;; esac; }
mda_old() { echo "$OLD_MDA"; }; ports_gate() { :; }; pg_up() { :; }; baseline_twin() { :; }; todo_mutant_control() { :; }
app_up() { echo "app_up $1 on $4" >> "$WORK/calls.txt"; if rows "$4" | grep -q own; then echo 0; else echo 30; fi > "$WORK/fail"; }
drop_copy() { docker exec pg dropdb -U mendix "$1"; }
for f in db_exists fresh_name copy_db db_stamp seed_copy run_db_fresh frozen_stamp frozen_owner step_baseline; do
  eval "$(awk -v n="$f" 'index($0, n "() {") == 1 {p=1} p{print} p&&(/^}/ || (index($0, n "() {") == 1 && /}$/)){exit}' "$PIPE")"; done
go() { ( oldapp_sample "$OLD_MDA" Clerk,Manager; echo 'went on' ) > "$WORK/go.txt" || true; { grep -E '^(NOTE: old-app sample|NJ_FLUSH|went on|DIE)' "$WORK/go.txt" || true; } | sed "s/^/$1: /"; }
for d in x x_frozen own_data; do docker exec pg createdb -U mendix $d; rows $d "create table t(v text); insert into t values ('seed')" seed; done
for d in x x_frozen; do docker exec pg psql -U mendix -qc "COMMENT ON DATABASE $d IS 'upgrade-toolkit run /runs/a'"; done
rows own_data "update t set v='own'" own
go first; cmd=$(grep -oE 'docker exec pg dropdb -U mendix [a-z_]+' "$WORK/go.txt" | head -n 1); echo "printed: $cmd"
SEED_FROM=own_data; step_baseline > /dev/null; go kept-database
eval "$cmd"; step_baseline > /dev/null; go after-drop
echo "-- a row" > "$WORK/test-setup.sql"; go test-setup
echo "own database still there: $(rows own_data)"
EOF
    cat > "$FB/walk.py" << EOF
import json, sys
a = sys.argv; ids = a[a.index("--only") + 1].split(","); work = a[a.index("--work") + 1]; label = a[a.index("--label") + 1]
import os; os.makedirs(f"{work}/{label}", exist_ok=True)
base = sum(int(x.split()[1]) for x in open("$W/calls.txt") if x.startswith("walk ")) if "$case_" in ("pipe-stop", "pipe-entry", "pipe-pass") else 0   # the looks count on
import os
fail = int(open("$W/fail").read()) if os.path.exists("$W/fail") else $fail
js = {j: {"verdict": "FAIL" if base + i < fail else "PASS", "not_pass": ["FAIL open Shop.P: actions completed grid1: no row to click in .mx-name-grid1: the list is empty"] if base + i < fail else []} for i, j in enumerate(ids)}
if "$case_" == "pipe-entry":
    js.update({j: {"role": "Clerk", "verdict": "INVALID", "blocked_by_entry": {"step": "role home Shop.Inbox", "failure": "FAIL role home Shop.Inbox: reached b never appeared"}} for i, j in enumerate(ids) if base + i >= 3})
json.dump({"journeys": js}, open(f"{work}/{label}/summary.json", "w"))
open("$W/calls.txt", "a").write(f"walk {len(ids)}\n")
if os.path.exists("$W/kill-walk"):
    import time; os.kill(int(os.environ["MAIN"]), 15); time.sleep(1)
sys.exit(1 if fail else 0)
EOF
    [ "$case_" != pipe-accepted ] || echo "go: owner chose it # [item:stop:basewalk] by someone via page: ok" > "$W/oldapp-accept.txt"
    fn=$(sed -n '/^oldapp_sample() {/,/^}/p;/^oldapp_walk() {/,/^}/p;/^oldapp_judge() {/,/^}/p;/^oldapp_inputs() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")
    [ -n "$fn" ] || { echo "oldapp_sample not found in upgrade-pipeline.sh"; exit 2; }
    park=$(sed -n '/^interview_auto() {/,/^}/p;/^nj_park() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")   # the real ones
    im=; bar=; [ "$case_" != pipe-park ] || im=auto; [ "$case_" != pipe-bar ] || bar=processes
    env -u UPG_OLDAPP_SAMPLE JOURNEY_BAR="$bar" UPG_INTERVIEW_MODE="$im" ${OFF:+UPG_OLDAPP_SAMPLE=0} bash -c "
      set -Eeuo pipefail; DRY=0; PGC=pg; PIPE='$B/cloud/upgrade-pipeline.sh'; docker() { cat '$W/dump'; }; nats_on() { false; }; WORK='$W'; B='$FB'; LOG='$T/log'; X=x; X_FROZEN=x_frozen; SOURCE=9.24.1; APP_PORT=1; ADMIN_PORT=2; M2EE_PASS=p; STEP=basewalk
      say() { printf '%s\n' \"\$*\"; }; note() { echo \"NOTE: \$*\"; }; die4() { echo \"DIE: \$*\"; exit 4; }
      must() { \"\$@\" || die4 \"failed: \$*\"; }
      xo() { local o=\$1; shift; if [ \"\$2\" = '$FB/run_journeys.py' ]; then shift 2; python3 '$FB/walk.py' \"\$@\" > \"\$o\" 2>&1; else \"\$@\" > \"\$o\" 2>&1; fi; }
      python3() { case \"\$1\" in '$FB/gen_journeys.py'|'$FB/action_inventory.py') local s=\$1; shift; bash \"\$s\" \"\$@\" ;; '$FB/smoke_users.py') echo smoke-users >> '$W/calls.txt' ;; *) command python3 \"\$@\" ;; esac; }
      scope_run() { SC=(); }; fixtures_start() { :; }; fresh_name() { echo \"\$1\"; }; copy_db() { :; }; fixture_db() { :; }
      app_up() { echo \"app_up \$1\" >> '$W/calls.txt'; }; app_down() { :; }; smoke_entity_args() { :; }; fixture_users_db() { :; }
      mark_used() { :; }; drop_copy() { echo \"drop \$1\" >> '$W/calls.txt'; }; login_path() { echo /login.html; }; psql_str() { echo psql; }
      NJ_META=''; nj_meta() { echo \"NJ_META \$1 | \$2 | rec \$3\"; shift 3 2> /dev/null || return 0; printf 'OPTION %s\n' \"\$@\"; }; heal_standin_start() { echo standin-start >> '$W/calls.txt'; }; heal_standin_stop() { echo standin-stop >> '$W/calls.txt'; }; nj_writes() { echo \"NJ_WRITES \$*\"; }
      NJ_CODE=0; NJ_TMP='$T/nj'; : > '$T/nj'
      nj_file() { NJ_CODE=\$1; echo \"NJ_FILE \$1 \$2\" | tee -a '$T/nj'; head -n 3 \"\$3\"; }; nj_flush() { echo 'NJ_FLUSH'; exit 11; }
      $park
      $fn
      $runs"
    rc=$?; case "$case_" in pipe-kill-*) sleep 4; echo "killed: exit $rc" ;; esac; sed 's/^/calls: /' "$W/calls.txt"; exit $rc ;;
  *) echo "unknown case $case_"; exit 2 ;;
esac
