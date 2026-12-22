#!/bin/bash
# regaccept_control.sh CASE: "Accept a regression" end to end (#392, field report CR1). The pipeline's own step_diff, gate.sh, run_journeys.py,
# diff.py, heal.py and decisions.py on a small run folder: a journey that fails on the new app the way a real one did (the 11.18 field run's
# message, names replaced) and a table that lost rows. A person answers, the diff step runs again.
set -u
here=$(cd "$(dirname "$0")" && pwd); B=$(cd "$here/.." && pwd)/bin; case_=$1
T=${TMPDIR:-/tmp}; T=${T%/}/regaccept-ctl.$$; trap 'rm -rf "$T"' EXIT; W=$T/run/work
mkdir -p "$W/state" "$W/logs" "$W/journeys/journeys" "$T/run/app"; echo '{}' > "$W/journeys/plan.json"
echo '{"actions": [{"id": "Shop.Home.image2"}, {"id": "Shop.Cart.btnPay"}]}' > "$W/actions.json"
python3 "$here/lib/mksnap.py" "$here/fixtures/snaps/before.json" --log "$here/fixtures/logs/old.log" > "$T/log.json"
# world MSG STEP ROWS: how Home.image2 fails now ("INVALID" = not walked), at which step, and how many of the 5000 orders are left
world() { python3 - "$W" "$@" "$here/fixtures/snaps/before.json" "$T/log.json" <<'PY'
import json, os, sys
w, msg, step, rows = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
def j(v, **k): return dict({"role": "User", "verdict": v, "effects": [{"n": 1, "changed": {}}]}, **k)
bad = j("INVALID", why="journey not walked (seed or earlier fault)") if msg == "INVALID" else j(
    "FAIL", checks=5, not_pass=[msg], windows=[{"n": n, "t0": "2026-12-22T11:29:31.405Z", "t1": "2026-12-22T11:29:34.797Z", "ok": n < step} for n in range(1, step + 1)])
new = {"act-Shop.Home.image2": bad, "act-Shop.Cart.btnPay": j("PASS")}
s = lambda js: {"roles": {}, "journey_set": {"sha256": "c0", "links": {k: [k[4:]] for k in new}}, "journeys": js}
for d, js in (("e2e-after/after", new), ("e2e-before-picked/before-picked", {k: j("PASS") for k in new})):
    os.makedirs(os.path.join(w, d), exist_ok=True); json.dump(s(js), open(os.path.join(w, d, "summary.json"), "w"))
for f, n in (("before.json", 5000), ("after.json", rows)):
    d = json.load(open(sys.argv[5])); d["db"]["entities"]["Shop.Order"] = n; d["log"] = json.load(open(sys.argv[6])).get("log"); json.dump(d, open(os.path.join(w, f), "w"))
PY
  python3 "$B/diff.py" "$W/before.json" "$W/after.json" --md "$W/heal-pre-diff.md" $([ ! -f "$W/allow.txt" ] || echo --allow "$W/allow.txt") > /dev/null 2>&1
  python3 "$B/heal.py" plan --work "$W" --round 1 > /dev/null; python3 "$B/heal.py" finalize --work "$W"; }
MSG="FAIL microflow 'image2' on Shop.Home (unknown): actions completed .mx-name-image2 is covered by .mx-text.mx-name-text3 — a click lands on that, not on the widget"
OTHER="FAIL microflow 'image2' on Shop.Home (unknown): no error dialog the page shows \"An error occurred\""
P=$B/cloud/upgrade-pipeline.sh
fns() { local f; for f in "$@"; do sed -n "/^$f() {/,/^}/p" "$P"; done; sed -n '/^nj_writes() /p;/^mda_old() {/p;/^mda_new() {/p;/^login_path() /p' "$P"; }
# the diff step as the pipeline runs it: the answers are applied first, a stop ends in NEEDS-JUDGMENT.md
diffstep() { dec apply > "$T/apply.out"; rm -f "$W/NEEDS-JUDGMENT.md"
  ( set +u; eval "$(fns nj_meta nj_add nj_file nj_flush gate_open_nj_meta reg_writes step_diff)"; say() { :; }; note() { :; }; brief_say() { :; }; cockpit_regen() { :; }; rerun_cmd() { echo rerun; }
    nj_brain_notes() { cat > /dev/null; }; nj_park() { nj_flush; }; xo() { local o=$1 a=(); shift; while [ $# -gt 0 ]; do a+=("$1"); [ "$1" != --only ] || { a+=(data,journeys); shift; }; shift; done; "${a[@]}" > "$o" 2>&1; }   # no app and no package here: two rungs
    WORK=$W RUN=$T/run SOURCE=10.24.0 TARGET=11.18.0 OLD_MDA="" DRY=0 ONLY="" APP=$T/run/app STEP=diff NJ_TMP=$T/nj NJ_CODE=0 NJ_META=""; : > "$NJ_TMP"; step_diff ) > "$T/step.out" 2>&1; }
dec() { python3 "$B/decisions.py" "$@" --work "$W"; }
asked() { dec pending | grep -oE '^(regression|stop):[^ ]*' | sort | tr '\n' ' '; }
item() { dec pending | grep -oE "^$1[^ ]*" | head -n 1; }
yes_() { local i; for i in $(dec pending | grep -oE '^regression:[^ ]*'); do dec add --item "$i" --choice "${2:-accept}" --by "$1" --source chat --reason "the new home page is on purpose"; done; }
show() { echo "rung journeys: $(grep -E '^\| [0-9]+ \| journeys ' "$W/gate-summary.md" | cut -d'|' -f4 | tr -d ' ')"; echo "rung data: $(grep -E '^\| [0-9]+ \| data ' "$W/gate-summary.md" | cut -d'|' -f4 | tr -d ' ')"
  [ -z "${DBG:-}" ] || cat "$W/journeys.out" "$W/data.out"
  grep -E '^  (FAIL|INVALID|ACCEPTED|decision)|^journeys: ' "$W/journeys.out"; grep -E '^- (FAIL|PASS\*) db\.' "$W/diff.md"; echo "heal open: $(python3 "$B/heal.py" writes --work "$W" 2> /dev/null | grep -c '^accept|')"; }
world "$MSG" 2 4990; diffstep
case $case_ in
  person) yes_ "Ana Jansen" > /dev/null; diffstep; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  old-wrong) yes_ "Ana Jansen" old-wrong > /dev/null; diffstep; show ;;
  agent) yes_ "agent (auto)" 2>&1 | cut -c1-90; i=$(item regression:overlay)
    printf '{"decisions":[{"item":"%s","choice":"accept","by":"agent (auto)","source":"page"}],"signoffs":[]}' "$i" > "$T/e.json"; dec import --json "$T/e.json" 2>&1 | cut -c1-130
    # a ledger row written around `add`, and the lines written around the ledger
    python3 - "$W" "$(dec pending | grep -oE '^regression:[^ ]*' | tr '\n' ' ')" <<'PY'
import json, sys
json.dump([{"item": i, "choice": "accept", "by": "agent (auto)", "at": "2026-12-22T12:00:00Z", "source": "chat"} for i in sys.argv[2].split()], open(sys.argv[1] + "/decisions.json", "w"))
PY
    diffstep; grep -c REFUSED "$T/apply.out" | sed 's/^/refused by apply: /'; ls "$W" | grep -cE '^(allow|regression-decisions)\.txt$' | sed 's/^/files written: /'
    python3 -I -c "import sys; sys.path.insert(0, '$B'); import json, regaccept; print(regaccept.journey_line(json.load(open('$W/e2e-after/after/summary.json'))['journeys'], 'act-Shop.Home.image2', 'accepted') + ' # by agent (auto) via chat: fine')" > "$W/regression-decisions.txt"
    diffstep; show; yes_ "agent (auto)" fix | sed 's/^/fix by an agent: /' ;;
  other-message) yes_ "Ana Jansen" > /dev/null; diffstep; world "$OTHER" 2 4990; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  other-step) yes_ "Ana Jansen" > /dev/null; diffstep; world "$MSG" 3 4990; diffstep; show ;;
  invalid) yes_ "Ana Jansen" > /dev/null; diffstep; world INVALID 1 4990; diffstep; show ;;
  bigger-loss) yes_ "Ana Jansen" > /dev/null; diffstep; world "$MSG" 2 12; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  wide) printf 'journey:act-Shop.Home.* accepted # [item:regression:overlay] by Ana Jansen via page: ok\n' > "$W/regression-decisions.txt"; diffstep; show ;;
  withdrawn) yes_ "Ana Jansen" > /dev/null; diffstep; echo "accepted first: $(grep -c '^  ACCEPTED' "$W/journeys.out")"
    # the person takes the answer back: the ledger rows and their lines go
    rm -f "$W/decisions.json" "$W/regression-decisions.txt" "$W/allow.txt"; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  list) yes_ "Ana Jansen" > /dev/null; diffstep; sed -n '/^Accepted regressions/,/^$/p' "$W/gate-summary.md"
    ( set +u; eval "$(fns write_summary)"; say() { :; }; record_grade() { :; }; DRY=0 WORK=$W SOURCE=10.24.0 TARGET=11.18.0; write_summary ); echo "in SUMMARY.md: $(sed -n '/^Accepted regressions/,/^$/p' "$W/SUMMARY.md" | grep -c '^- ')" ;;
  stop-accept) # the answer at the stop that names every regression counts; the unchanged question of the final check is not asked under a new number
    echo "asked: $(asked)"; i=$(dec pending | grep -E '^stop:.*Some checks may be real' | cut -d' ' -f1); g=$(dec pending | grep -E '^stop:.*final check has open' | cut -d' ' -f1)
    dec add --item "$i" --choice accept --by "agent (auto)" --source chat 2>&1 | cut -c1-90; dec add --item "$i" --choice accept --by "Ana Jansen" --source chat --reason "on purpose"; dec add --item "$g" --choice accept --by "Ana Jansen" --source chat
    diffstep; show; echo "asked again: $(asked)" ;;
  stop-same) g=$(dec pending | grep -E '^stop:.*final check has open' | cut -d' ' -f1); dec add --item "$g" --choice accept --by "Ana Jansen" --source chat; diffstep; echo "after the same stop: $(asked)"
    world "$OTHER" 2 12; diffstep; echo "after another failure: $(asked)" ;;
  *) echo "unknown case $case_"; exit 2 ;;
esac
