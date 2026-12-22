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
  sample-stop)     # 24 of 40: 60%, lower bound about 45%: stop
    summary 40 24 > "$T/s.json"; $OC judge "$T/s.json" --sample ;;
  sample-borderline)   # 15 of 40: 37%, lower bound about 24%: above the bar but not surely, go on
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
    W=$T/w; FB=$T/bin; mkdir -p "$W/state" "$FB"; ln -sf "$B/oldapp_check.py" "$B/run_journeys.py" "$FB/"
    : > "$W/original.mpr"; echo '{}' > "$W/users.json"; : > "$W/calls.txt"
    printf '#!/bin/bash\necho "gen $*" >> %s/calls.txt\nfor r in Clerk Manager; do mkdir -p "$5/journeys/$r"; for i in $(seq 1 20); do : > "$5/journeys/$r/act-Shop.$r$i.b.journey.json"; done; done\n' "$W" > "$FB/gen_journeys.py"
    printf '#!/bin/bash\necho "inventory" >> %s/calls.txt\necho "{}" > "$3"\n' "$W" > "$FB/action_inventory.py"
    fail=0; case "$case_" in pipe-stop|pipe-park|pipe-bar) fail=30 ;; pipe-entry) fail=3 ;; pipe-pass) fail=2 ;; esac
    # the stub walker: the --only ids, FAIL for the first $fail of them, written where run_journeys.py writes its summary
    cat > "$FB/walk.py" << EOF
import json, sys
a = sys.argv; ids = a[a.index("--only") + 1].split(","); work = a[a.index("--work") + 1]; label = a[a.index("--label") + 1]
import os; os.makedirs(f"{work}/{label}", exist_ok=True)
js = {j: {"verdict": "FAIL" if i < $fail else "PASS", "not_pass": ["FAIL open Shop.P: actions completed grid1: no row to click in .mx-name-grid1: the list is empty"] if i < $fail else []} for i, j in enumerate(ids)}
if "$case_" == "pipe-entry":
    js.update({j: {"role": "Clerk", "verdict": "INVALID", "blocked_by_entry": {"step": "role home Shop.Inbox", "failure": "FAIL role home Shop.Inbox: reached b never appeared"}} for j in ids[3:]})
json.dump({"journeys": js}, open(f"{work}/{label}/summary.json", "w"))
open("$W/calls.txt", "a").write(f"walk {len(ids)}\n")
sys.exit(1 if $fail else 0)
EOF
    [ "$case_" != pipe-accepted ] || echo "go: owner chose it # [item:stop:basewalk] by someone via page: ok" > "$W/oldapp-accept.txt"
    fn=$(sed -n '/^oldapp_sample() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")
    [ -n "$fn" ] || { echo "oldapp_sample not found in upgrade-pipeline.sh"; exit 2; }
    park=$(sed -n '/^interview_auto() {/,/^}/p;/^nj_park() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")   # the real ones
    im=; bar=; [ "$case_" != pipe-park ] || im=auto; [ "$case_" != pipe-bar ] || bar=processes
    env -u UPG_OLDAPP_SAMPLE JOURNEY_BAR="$bar" UPG_INTERVIEW_MODE="$im" ${OFF:+UPG_OLDAPP_SAMPLE=0} bash -c "
      set -u; DRY=0; WORK='$W'; B='$FB'; LOG='$T/log'; X=x; X_FROZEN=x_frozen; SOURCE=9.24.1; APP_PORT=1; ADMIN_PORT=2; M2EE_PASS=p; STEP=basewalk
      say() { printf '%s\n' \"\$*\"; }; note() { echo \"NOTE: \$*\"; }; die4() { echo \"DIE: \$*\"; exit 4; }
      must() { \"\$@\" || die4 \"failed: \$*\"; }
      xo() { local o=\$1; shift; if [ \"\$2\" = '$FB/run_journeys.py' ]; then shift 2; python3 '$FB/walk.py' \"\$@\" > \"\$o\" 2>&1; else \"\$@\" > \"\$o\" 2>&1; fi; }
      python3() { case \"\$1\" in '$FB/gen_journeys.py'|'$FB/action_inventory.py') local s=\$1; shift; bash \"\$s\" \"\$@\" ;; '$FB/smoke_users.py') echo smoke-users >> '$W/calls.txt' ;; *) command python3 \"\$@\" ;; esac; }
      scope_run() { SC=(); }; fixtures_start() { :; }; fresh_name() { echo \"\$1\"; }; copy_db() { :; }; fixture_db() { :; }
      app_up() { echo \"app_up \$1\" >> '$W/calls.txt'; }; app_down() { :; }; smoke_entity_args() { :; }; fixture_users_db() { :; }
      mark_used() { :; }; drop_copy() { echo \"drop \$1\" >> '$W/calls.txt'; }; login_path() { echo /login.html; }; psql_str() { echo psql; }
      NJ_META=''; nj_meta() { echo \"NJ_META \$1 | \$2 | rec \$3\"; }; nj_writes() { echo \"NJ_WRITES \$*\"; }
      NJ_CODE=0; NJ_TMP='$T/nj'; : > '$T/nj'
      nj_file() { NJ_CODE=\$1; echo \"NJ_FILE \$1 \$2\" | tee -a '$T/nj'; head -n 3 \"\$3\"; }; nj_flush() { echo 'NJ_FLUSH'; exit 11; }
      $park
      $fn
      oldapp_sample old.mda Clerk,Manager; echo 'went on'"
    rc=$?; sed 's/^/calls: /' "$W/calls.txt"; exit $rc ;;
  *) echo "unknown case $case_"; exit 2 ;;
esac
