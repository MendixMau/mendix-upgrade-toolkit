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
asked() { dec pending | grep -oE '^(regression|stop|data):[^ ]*' | sort | tr '\n' ' '; }
item() { dec pending | grep -oE "^$1[^ ]*" | head -n 1; }
yes_() { local i; for i in $(dec pending | grep -oE '^regression:[^ ]*'); do dec add --item "$i" --choice "${2:-accept}" --by "$1" --source chat --reason "the new home page is on purpose"; done; }
accept_() { if [ "$1" = withdrawn ]; then dec pending | grep -oE '^regression:[^ ]*' > "$T/ids"; yes_ "Ana Jansen" > /dev/null; else dec add --item stop:diff:2 --choice accept --by "Ana Jansen" --source chat --reason "on purpose" > /dev/null; fi; }
show_ids() { dec pending | sed -n '/^regression:/,/^    fix/p' | grep -E '^regression:|^      - '; }
# click ID CHOICE NAME AT: the page's export with one answer
click() { python3 -c 'import json, sys; i, c, b, at = sys.argv[1:5]; print(json.dumps({"decisions": [dict({"item": i, "choice": c, "by": b, "source": "page"}, **({"at": at} if at else {}))], "signoffs": []}))' "$@" > "$T/e.json"; }
# many WORD: the journey fails 8 checks and the last one says WORD, through run_journeys.py's own summary fields
many() { python3 - "$W" "$B" "$1" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[2])
import regaccept
p = sys.argv[1] + "/e2e-after/after/summary.json"; d = json.load(open(p)); s = d["journeys"]["act-Shop.Home.image2"]
msgs = [f"FAIL text row {n} of Shop.Home is missing" for n in range(7)] + [f"FAIL text {sys.argv[3]}"]
s.update(regaccept.stored(msgs, s["role"]))
if sys.argv[3] == "old-run":   # a summary from before the hash of all: 6 messages, nothing says there were more
    s.pop("not_pass_n"); s.pop("not_pass_fp")
json.dump(d, open(p, "w"))
PY
  python3 "$B/heal.py" plan --work "$W" --round 1 > /dev/null; python3 "$B/heal.py" finalize --work "$W"; }
show() { echo "rung journeys: $(grep -E '^\| [0-9]+ \| journeys ' "$W/gate-summary.md" | cut -d'|' -f4 | tr -d ' ')"; echo "rung data: $(grep -E '^\| [0-9]+ \| data ' "$W/gate-summary.md" | cut -d'|' -f4 | tr -d ' ')"
  [ -z "${DBG:-}" ] || cat "$W/journeys.out" "$W/data.out"
  grep -E '^  (FAIL|INVALID|ACCEPTED|decision)|^journeys: ' "$W/journeys.out"; grep -E '^- (FAIL|PASS\*) db\.' "$W/diff.md"; echo "heal open: $(python3 "$B/heal.py" writes --work "$W" 2> /dev/null | grep -c '^accept|')"; }
# likely NAME=MD5...: values of that Administration.Account attribute that no known change explains (heal's likely-real)
likely() { python3 - "$W/after.json" "$@" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for x in sys.argv[2:]:
    n, m = x.split("="); d["db"]["attributes"]["Administration.Account." + n]["md5"] = m
json.dump(d, open(sys.argv[1], "w"))
PY
  python3 "$B/diff.py" "$W/before.json" "$W/after.json" --md "$W/heal-pre-diff.md" $([ ! -f "$W/allow.txt" ] || echo --allow "$W/allow.txt") > /dev/null 2>&1
  python3 "$B/heal.py" plan --work "$W" --round 1 > /dev/null; python3 "$B/heal.py" finalize --work "$W"; }
FN=data:db.attr.Administration.Account.FullName; EM=data:db.attr.Administration.Account.Email
rows() { grep -E '^- (FAIL|PASS\*) db\.attr' "$W/diff.md"; }
yesd() { dec add --item "$1" --choice "${3:-accept}" --by "$2" --source chat --reason "the names were cleaned on purpose" 2>&1; }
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
    diffstep; show; yes_ "agent (auto)" fix | sed 's/^/fix by an agent: /'; echo "still asked: $(asked)" ;;
  other-message) yes_ "Ana Jansen" > /dev/null; diffstep; world "$OTHER" 2 4990; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  other-step) yes_ "Ana Jansen" > /dev/null; diffstep; world "$MSG" 3 4990; diffstep; show ;;
  invalid) yes_ "Ana Jansen" > /dev/null; diffstep; world INVALID 1 4990; diffstep; show ;;
  bigger-loss) yes_ "Ana Jansen" > /dev/null; diffstep; world "$MSG" 2 12; diffstep; show; echo "asked again: $(asked | grep -c regression:)" ;;
  wide) printf 'journey:act-Shop.Home.* accepted # [item:regression:overlay] by Ana Jansen via page: ok\n' > "$W/regression-decisions.txt"; diffstep; show ;;
  withdrawn|withdrawn-stop) # the person takes the accept back with "fix", through decisions.py only (the ledger stays as it is)
    accept_ "$case_"; diffstep; echo "accepted first: $(grep -c '^  ACCEPTED' "$W/journeys.out")"
    [ "$case_" = withdrawn ] && ids=$(cat "$T/ids") || ids=stop:diff:2
    for i in $ids; do dec add --item "$i" --choice fix --by "agent (auto)" --source chat 2>&1 | cut -c1-60; dec add --item "$i" --choice fix --by "Ben de Wit" --source chat; done
    diffstep; grep 'taken back' "$T/apply.out"; show; diffstep; show | sed 's/^/again: /'; ls "$W" | grep -cE '^(allow|regression-decisions)\.txt$' | sed 's/^/accept files left: /' ;;
  withdrawn-both) # accepted on the card and at the stop: one "fix" on the cards takes both back
    accept_ withdrawn; accept_ withdrawn-stop; diffstep; echo "accepted first: $(grep -c '^  ACCEPTED' "$W/journeys.out")"
    for i in $(cat "$T/ids"); do dec add --item "$i" --choice fix --by "Ben de Wit" --source chat > /dev/null; done; diffstep; diffstep; show ;;
  old-click) # an older "fix" in the page's export never undoes a newer accept
    accept_ withdrawn; diffstep; printf '{"decisions":[{"item":"%s","choice":"fix","by":"Ben de Wit","at":"2026-01-02T00:00:00Z","source":"page"}],"signoffs":[]}' "$(grep overlay "$T/ids")" > "$T/e.json"
    dec import --json "$T/e.json" 2>&1 | cut -c1-120; diffstep; show ;;
  import-confirmed) # Ana accepts in chat and on the page, Ben says "fix" later: importing the same export again never brings the accept back
    dec pending | grep -oE '^regression:[^ ]*' > "$T/ids"; ov=$(grep overlay "$T/ids"); click "$ov" accept "Ana Jansen" "$(date -u +%Y-%m-%dT%H:%M:%S.250Z)"
    yes_ "Ana Jansen" > /dev/null; diffstep; dec import --json "$T/e.json" 2>&1 | tail -n 1; echo "accepted first: $(grep -c '^  ACCEPTED' "$W/journeys.out")"; sleep 1.1
    dec add --item "$ov" --choice fix --by "Ben de Wit" --source chat --reason "the header must be clickable" > /dev/null; grep -c 'header must be clickable' "$W/decisions.json" | sed 's/^/reason kept: /'
    dec add --item "$ov" --choice accept --by "Ana Jansen" --source chat 2>&1 | grep -o 'run the diff step first'; dec import --json "$T/e.json" 2>&1 | tail -n 1; diffstep; show | sed 's/^/after fix: /'
    dec import --json "$T/e.json" 2>&1 | cut -c1-200; diffstep; show ;;
  import-older|import-no-time|import-newer|import-agent-fix) # Ben's "fix" on the open card, then an export with an accept that was never imported
    dec pending | grep -oE '^regression:[^ ]*' > "$T/ids"; ov=$(grep overlay "$T/ids"); who="Ben de Wit"; [ "$case_" != import-agent-fix ] || who="agent (auto)"
    dec add --item "$ov" --choice fix --by "$who" --source chat > /dev/null
    case $case_ in import-older) at=2026-01-02T00:00:00Z ;; import-no-time) at= ;; import-newer) at=2099-01-02T00:00:00.500Z ;; import-agent-fix) at=2026-01-02T00:00:00Z ;; esac
    click "$ov" accept "Ana Jansen" "$at"; dec import --json "$T/e.json" 2>&1 | cut -c1-200; diffstep; show ;;
  stop-then-card-fix) # accepted at the stop, then "fix" on one open card: that one stays a regression, the rest is accepted
    dec pending | grep -oE '^regression:[^ ]*' > "$T/ids"; accept_ withdrawn-stop; dec add --item "$(grep overlay "$T/ids")" --choice fix --by "Ben de Wit" --source chat > /dev/null; diffstep; show ;;
  card-after-stop) dec pending | grep -oE '^regression:[^ ]*' > "$T/ids"; accept_ withdrawn-stop; diffstep; dec add --item "$(grep overlay "$T/ids")" --choice fix --by "Ben de Wit" --source chat ;;
  import-same) # the same accept from chat and from the page: importing the page's click keeps it, with the time of the click
    accept_ withdrawn; diffstep; ov=$(grep overlay "$T/ids"); click "$ov" accept "Ana Jansen" 2099-01-02T00:00:00Z; dec import --json "$T/e.json" | tail -n 1; grep -c '"at": "2099-01-02T00:00:00Z"' "$W/decisions.json" | sed 's/^/click time kept: /'
    diffstep; show ;;
  hand-line) accept_ withdrawn; diffstep; echo 'db.entity.Shop.* # cleaned by hand' >> "$W/allow.txt"
    for i in $(cat "$T/ids"); do dec add --item "$i" --choice fix --by "Ben de Wit" --source chat > /dev/null; done; diffstep; grep 'still accepts' "$T/apply.out" ;;
  agent-fix) # an agent's "fix" and "repair" do not close the question for the person, also not when the loss grows
    for i in $(dec pending | grep -oE '^regression:[^ ]*') stop:diff:2; do dec add --item "$i" --choice fix --by "agent (auto)" --source chat > /dev/null; done; dec add --item stop:diff:1 --choice repair --by "agent (auto)" --source chat > /dev/null
    diffstep; echo "same failure: $(asked)"; world "$MSG" 2 12; diffstep; echo "grown loss: $(asked)" ;;
  person-fix) yes_ "Ana Jansen" fix > /dev/null; diffstep; echo "cards asked again: $(asked | grep -o regression: | wc -l | tr -d ' ')" ;;
  seventh) # 8 failing checks, the first 6 the same: another 8th is another failure
    many "one"; diffstep; show_ids; yes_ "Ana Jansen" > /dev/null; diffstep; show | grep -E 'rung journeys|ACCEPTED|FAIL '; many "two"; diffstep; show | grep -E 'rung journeys|ACCEPTED|FAIL ' ;;
  six-old-run) many "old-run"; diffstep; show_ids; dec pending | sed -n '/^regression:module-Shop /,/chat:/p' | grep -E '^    (fix|accept|old)' ; grep -o 'run the user paths again first' "$W/NEEDS-JUDGMENT.md" | sed 's/^/stop: /'; yes_ "Ana Jansen" > /dev/null 2>&1; diffstep; show ;;
  contract) # 8 lost REST operations; accepting them does not accept 8 others with the same first 6
    for v in a b; do python3 - "$here/fixtures/snaps/before.json" "$T" $v <<'PY'
import copy, json, sys
b = json.load(open(sys.argv[1])); ops = {f"/rest/shop/v1/r{i}": {"get": {"responses": ["200"], "params": []}} for i in range(9)}
b["http"] = {"/rest-doc/shop/swagger.json": {"status": 200, "contract": ops}}; a = copy.deepcopy(b)
gone = [f"/rest/shop/v1/r{i}" for i in ([0, 1, 2, 3, 4, 5, 6, 7] if sys.argv[3] == "a" else [0, 1, 2, 3, 4, 5, 6, 8])]
for p in gone: del a["http"]["/rest-doc/shop/swagger.json"]["contract"][p]
json.dump(b, open(sys.argv[2] + "/cb.json", "w")); json.dump(a, open(f"{sys.argv[2]}/after-{sys.argv[3]}.json", "w"))
PY
    done
    python3 "$B/diff.py" "$T/cb.json" "$T/after-a.json" --md "$T/ca.md" > /dev/null 2>&1
    python3 - "$B" "$T" <<'PY'
import re, sys
sys.path.insert(0, sys.argv[1])
import regaccept
m = re.search(r"^- FAIL (http\S+): (.*)$", open(sys.argv[2] + "/ca.md").read(), re.M)
open(sys.argv[2] + "/ca-allow.txt", "w").write(regaccept.data_line(*m.groups()) + " # [item:x] by Ana Jansen via chat: these are retired\n")
PY
    for v in a b; do python3 "$B/diff.py" "$T/cb.json" "$T/after-$v.json" --allow "$T/ca-allow.txt" --md "$T/o.md" > /dev/null 2>&1; echo "$v: $(grep -E '^- (FAIL|PASS\*) http' "$T/o.md")"; done ;;
  names) printf 'db.entity.Shop.Order rows 5000 -> 4990 # the table was cleaned\n' > "$W/allow.txt"; diffstep; show; sed -n '/^Accepted regressions/,/^$/p' "$W/gate-summary.md" ;;
  close-number) # an accept of 40 rows left does not close the row that says 4 (heal runs before the new final check)
    world "$MSG" 2 40; yes_ "Ana Jansen" > /dev/null; diffstep; world "$MSG" 2 4; echo "open: $(python3 "$B/heal.py" writes --work "$W" | grep '^accept|allow')" ;;
  options) # the stop says what its accept covers
    python3 - "$W/heal.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["rows"].append({"id": "data:db.attr.Shop.X.y", "check": "db.attr.Shop.X.y", "class": "likely-real", "evidence": "values differ", "result": "open"}); json.dump(d, open(sys.argv[1], "w"))
PY
    diffstep; grep '^option: accept' "$W/NEEDS-JUDGMENT.md" ;;
  card) show_ids; ( cd "$T" && python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" > /dev/null ); echo "on the page: $(grep -c "actions completed .mx-name-image2 is covered" "$T/out.html" | sed 's/^[1-9].*/yes/')" ;;
  list) yes_ "Ana Jansen" > /dev/null; diffstep; sed -n '/^Accepted regressions/,/^$/p' "$W/gate-summary.md"
    ( set +u; eval "$(fns write_summary)"; say() { :; }; record_grade() { :; }; DRY=0 WORK=$W SOURCE=10.24.0 TARGET=11.18.0; write_summary ); echo "in SUMMARY.md: $(sed -n '/^Accepted regressions/,/^$/p' "$W/SUMMARY.md" | grep -c '^- ')" ;;
  stop-accept) # the answer at the stop that names every regression counts; the unchanged question of the final check is not asked under a new number
    echo "asked: $(asked)"; i=$(dec pending | grep -E '^stop:.*Some checks may be real' | cut -d' ' -f1); g=$(dec pending | grep -E '^stop:.*final check has open' | cut -d' ' -f1)
    dec add --item "$i" --choice accept --by "agent (auto)" --source chat 2>&1 | cut -c1-90; dec add --item "$i" --choice accept --by "Ana Jansen" --source chat --reason "on purpose"; dec add --item "$g" --choice accept --by "Ana Jansen" --source chat
    diffstep; show; echo "asked again: $(asked)" ;;
  stop-same) g=$(dec pending | grep -E '^stop:.*final check has open' | cut -d' ' -f1); dec add --item "$g" --choice accept --by "Ana Jansen" --source chat; diffstep; echo "after the same stop: $(asked)"
    world "$OTHER" 2 12; diffstep; echo "after another failure: $(asked)" ;;
  likely-real) # two data rows heal calls likely-real: each has its own question; a yes to one leaves the other a failure
    likely FullName=zz1 Email=zz2; diffstep; echo "asked: $(asked)"; grep -c 'its own question: data:db.attr.Administration.Account' "$W/NEEDS-JUDGMENT.md" | sed 's/^/named at the stop: /'
    ( cd "$T" && python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" > /dev/null ); python3 - "$B" "$W" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import cockpitpage
for i in cockpitpage.build_model(sys.argv[2])["items"]:
    if i["id"].startswith("data:"): print("card", i["tech"][0], "/".join(o["key"] for o in i["options"]), "recommended", i.get("rec"))
PY
    grep -cE 'data:db.attr.Administration.Account.FullName\.[0-9a-f]{8}' "$T/out.html" | sed 's/^[1-9].*/yes/;s/^/on the page: /'
    yesd "$(item "$FN")" "agent (auto)" | cut -c1-110; diffstep; echo "after the agent"; rows; yesd "$(item "$FN")" "Ana Jansen"; diffstep; echo "after the person"; rows; echo "asked after: $(asked)"; sed -n '/^Accepted regressions/,/^$/p' "$W/gate-summary.md" ;;
  likely-real-changed) # the same words ("non-null 3 -> 3") but other values: asked again
    likely FullName=zz1; diffstep; yesd "$(item "$FN")" "Ana Jansen"; diffstep; rows; a=$(cut -d' ' -f1-9 "$W/allow.txt" | head -n 1); likely FullName=zz9; diffstep; rows; echo "asked: $(asked)"; echo "line: $a" ;;
  likely-real-fix) likely FullName=zz1; diffstep; yesd "$(item "$FN")" "Ana Jansen"; diffstep; rows; yesd "$FN" "agent (auto)" fix | cut -c1-60; yesd "$FN" "Ben de Wit" fix; diffstep; echo "after fix"; rows; ls "$W" | grep -c '^allow\.txt$' | sed 's/^/accept files left: /' ;;
  likely-real-old-heal) # a heal.json from before the question existed: finalize fills the row in
    likely FullName=zz1; diffstep; python3 - "$W/heal.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for r in d["rows"]: r.pop("detail", None); r.pop("pin", None)
json.dump(d, open(sys.argv[1], "w"))
PY
    python3 "$B/heal.py" finalize --work "$W"; echo "asked: $(asked)" ;;
  likely-real-not-measured) # a row that was not measured cannot be accepted: it gets no question
    python3 - "$W/after.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["db"]["entities"]["Administration.Account"] = None; json.dump(d, open(sys.argv[1], "w"))
PY
    likely FullName=zz1; diffstep; grep -E '^- INVALID db\.entity' "$W/diff.md"; echo "asked: $(asked)"; yesd data:db.entity.Administration.Account "Ana Jansen" | cut -c1-90 ;;
  likely-real-short-id) # the person was asked about values A, a rerun gives B: a yes without the hash, or with A's id, is not taken for B
    likely FullName=zz1; diffstep; a=$(item "$FN"); likely FullName=zz9; diffstep; b=$(item "$FN"); [ -n "$a" ] && [ "$a" != "$b" ] && echo "another question: yes"
    echo "short id"; yesd "$FN" "Ana Jansen" > "$T/no"; cat "$T/no"; grep -cxF "Full id: $b" "$T/no" | sed 's/^/names the id of now: /'; echo "old id"; yesd "$a" "Ana Jansen"; diffstep; rows
    echo "full id"; yesd "$b" "Ana Jansen"; diffstep; rows; yesd "$FN" "Ben de Wit" fix; diffstep; echo "after fix"; rows ;;
  likely-real-back) # accepted, other values, then exactly the accepted values again: the earlier yes counts again
    likely FullName=zz1; diffstep; yesd "$(item "$FN")" "Ana Jansen"; likely FullName=zz9; diffstep; rows; likely FullName=zz1; diffstep; echo "back"; rows; echo "asked: $(asked)" ;;
  http-status) # a REST address that went from 200 to 500 without an error text. $2: accepted by a person at its question, or by a line written by hand
    python3 - "$W/before.json" "$W/after.json" <<'PY'
import json, sys
for f, st in zip(sys.argv[1:], (200, 500)):
    d = json.load(open(f)); d.setdefault("http", {})["/rest/shop/v1/order"] = {"status": st, "bytes": 10}; json.dump(d, open(f, "w"))
PY
    likely; diffstep; echo "asked: $(asked)"; heal_() { grep -o 'http[.]/rest/shop.*' "$W/diff.md" | tail -n 1; python3 -c 'import json, sys; print("heal:", *[r["class"] for r in json.load(open(sys.argv[1]))["rows"] if r["id"].startswith("data:http./rest/shop")])' "$W/heal.json"; }
    if [ "$2" = person ]; then yesd "$(item data:http)" "Ana Jansen"; else echo 'http./rest/shop/v1/order status 200 -> 500* # known' > "$W/allow.txt"; fi
    diffstep; heal_; echo "asked after: $(asked)"
    sed -i.bak 's/status 200 -> 500 (accepted/status 200 -> 500  (accepted/' "$W/diff.md"; python3 "$B/heal.py" finalize --work "$W"; echo "a diff.md from before"; heal_ ;;
  idcheck-approved) # a removal approved in approved.txt, in the words the 11.18 field run had (names replaced): idcheck.py's own JSON row hands it over
    python3 - "$W" "$2" <<'PY'
import json, sys
w = sys.argv[1]; d = json.load(open(w + "/after.json")); del d["db"]["attributes"]["Administration.Account.FullName"]; json.dump(d, open(w + "/after.json", "w"))
json.dump({"findings": [{"finding": "REMOVED", "kind": "attribute", "name": "Administration.Account.FullName", "module": "Administration", "data": True,
    "approved": f"approved: owner approved in chat 2026-12-21, relayed by the coordinator ({sys.argv[2]}, source chat): module removal", "pattern": "Administration.Account.FullName"}]}, open(w + "/idcheck.json", "w"))
PY
    diffstep; sed -n '/^Accepted regressions/,/^$/p' "$W/gate-summary.md" ;;
  *) echo "unknown case $case_"; exit 2 ;;
esac
