#!/bin/bash
# unseen_control.sh CASE [ARGS]: the one question about modules whose screens could not be fully compared (issue #387, bin/planloss.py UNSEEN).
# A Mendix 9.6 app with four planned modules. localedits.json is written by the real localedits.py (a 9.x model: no mxcli diff), and the
# pipeline's OWN functions report, apply and build the update step's switches.
#   ExcelImporter, Encryption   package made in 9.6 / 9.12: too old to import into 10      NanoflowCommons   package not to be had
#   CommunityCommons            package made in 9.24: mxcli checks that one itself
#   THEME=1: a changed theme file is recorded in ExcelImporter
#   WORDS: the option of an answer must also hold these words
#   OWN=1: the app also has a microflow, a constant and an entity of its own in ExcelImporter, so that module has a question of its own
#   CASE  report [TARGET]           what the report prints (TARGET 9.24.1: no major step, so only the missing package is left)
#         item | pending | page     the question in PROPOSAL.md, in chat, on the page
#         run                       nobody answers (unattended): the hold, what is written, the switches of the update step
#         signed                    the plan is signed, this question is not answered
#         answer KEY NAME [KEEP]    KEY keep | update; then the same as run
#         answer-own KEY NAME       the same on ExcelImporter's own question (OWN=1)
#         changed NAME              "update" by NAME, then one more module joins the list
#         edited NAME [own]         "update" by NAME (own: on ExcelImporter's own question), then the report also records a change in the list
#         stale-line                a yes in accept-unsaved.txt, and the report that recorded nothing then records a change, planloss.json not made again
#         triage [KEY NAME]         what the end of triage says; after the answer KEY by NAME
#         ran [KEY NAME]            after the update step ran: is the question still open, and what an answer then says
#         line TEXT                 which modules accept-unsaved.txt accepts when ExcelImporter's line ends in TEXT
#         afterwards NAME [KEY]     nobody answered (or KEY by Owner before the update); all three block the build; NAME then answers the build stop's first question
#         items [WHY]               every module item and module update line of PROPOSAL.md; WHY: ExcelImporter is in kept.txt for that reason
#         record                    signed without an answer: the lines in DECISIONS.md, then "update" by Owner
#         again                     keep, a release at the build stop, keep again
#         held WORDS [STEP] [go]    ExcelImporter's own question answered with the update option that holds WORDS (OWN=1); STEP commit: the module was updated,
#                                   none: only an earlier upgrade did, rung: only the first rung did, rung-rev: the same, known by the stored commit only; go: then the person says the changes may go
#         edits FILE                what planloss.py and proposal.py call the app's own edits in the entries of FILE (a localedits.json)
set -u
here=$(cd "$(dirname "$0")" && pwd); B=$(cd "${B:-$here/../bin}" && pwd); PL=$B/cloud/upgrade-pipeline.sh; case_=${1:?case}; shift
if [ "$case_" = edits ]; then
  python3 - "$B" "$1" <<'PY'
import json, os, shutil, sys, tempfile
sys.path.insert(0, sys.argv[1]); import planloss, proposal
w = tempfile.mkdtemp(); shutil.copy(sys.argv[2], w + "/localedits.json")
for e in json.load(open(sys.argv[2])):
    print(e["name"], "planloss:", "edited" if planloss.edits(e) else "unedited", "proposal:", "edited" if e["name"] in proposal.edited_modules(w) else "unedited")
shutil.rmtree(w)
PY
  exit
fi
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; export PYTHONDONTWRITEBYTECODE=1
WORK=$T/work; APP=$T/app; mkdir -p "$WORK/state" "$APP" "$T/cache"; LOG=$T/log; : > "$LOG"
python3 - "$T" "$here/lib/mkmodel.py" <<'PY'
import json, os, subprocess, sys, zipfile
T, mk = sys.argv[1:]
page, own = [{"name": "Overview", "widgets": []}], os.environ.get("OWN")
M = [("ExcelImporter", 72, "9.0.0", "9.6.1.100"), ("Encryption", 1011, "9.1.0", "9.12.0.100"), ("NanoflowCommons", 109515, "6.0.0", None), ("CommunityCommons", 170, "9.0.4", "9.24.0.100")]
OWNED = {"docs": [{"type": "Microflows$Microflow", "name": "OwnFlow", "data": {}}], "constants": [{"name": "OwnUrl", "type": "String", "default": "x"}],
         "entities": [{"name": "OwnRows", "persistent": True, "attributes": [{"name": "Name", "type": "String"}]}]}
def build(d, version, mods, extra={}):
    json.dump({"version": version, "modules": [{"name": n, "appstore": [c, v], "pages": page, **(extra if n == "ExcelImporter" else {})} for n, c, v in mods]}, open(d + ".json", "w"))
    subprocess.run([sys.executable, mk, d + ".json", d], check=True, stdout=subprocess.DEVNULL)
build(T + "/app", "9.6.1.100", [m[:3] for m in M], OWNED if own else {})
plan = ["# plan"]
for i, (n, c, v, made) in enumerate(M):
    for ver, v2 in ((v, made), ("10.0.0", "10.6.0.100")):
        if v2:
            build(f"{T}/pkg{i}-{ver}", v2, [(n, c, ver)])
            zipfile.ZipFile(f"{T}/cache/{c}-{ver}.mpk", "w").write(f"{T}/pkg{i}-{ver}/App.mpr", "App.mpr")
    plan.append(f"{c} 10.0.0 {n}")
open(T + "/work/plan.txt", "w").write("\n".join(plan) + "\n")
PY
cp "$APP/App.mpr" "$WORK/original.mpr"
UPG_CACHE=$T/cache UPG_MXCLI=/usr/bin/false python3 "$B/localedits.py" "$APP/App.mpr" --json "$WORK/localedits.json" > "$T/le.out" 2>&1
export UPG_CACHE=$T/cache; DRY=0; TARGET=10.24.16
fn() { sed -n "/^$1() {/,/^}/p" "$PL"; }
eval "$(fn plan_loss_report; fn plan_loss_apply; fn step_keeps)"; note() { echo "NOTE: $*"; }; say() { echo "SAY: $*"; }; xo() { local o=$1; shift; "$@" > "$o" 2>&1; }
prop() { PROPOSAL_TODAY=2026-10-15 python3 "$B/proposal.py" --work "$WORK" --source 9.6.1 --target "$TARGET" --original "$WORK/original.mpr" "$@" > "$T/prop.out" 2>&1; }
dec() { python3 "$B/decisions.py" "$@" --work "$WORK"; }
Q='module updates whose screens'
pid() { sed -n "s/^- \[\(P-[0-9]*\)\] module: $Q .*/\1/p" "$WORK/PROPOSAL.md"; }
key() { dec pending | sed -n "/^$(pid)  /,/^\$/p" | sed -n "s/^    \([a-z0-9-]*\)[^:]*: $1 .*${2:-}.*/\1/p" | head -1; }
yes() { dec add --item "$(pid)" --choice "$(key "$1" "${WORDS:-}")" --by "$2" --source chat ${3:+--keep "$3"}; echo "add: exit $?"; dec apply > "$T/apply.out"; }
opens() { echo "still open: $(dec pending | grep -c "^$(pid)  ")"; }
record() { python3 - "$WORK/localedits.json" "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
next(e for e in d if e["name"] == sys.argv[2])["logic"].append({"change": "ADDED", "kind": "microflow", "name": sys.argv[2] + ".LaterFlow", "detail": ""})
json.dump(d, open(sys.argv[1], "w"))
PY
}
state() {
  plan_loss_apply
  python3 "$B/proposal.py" --handoffs --work "$WORK" | grep -c 'could not be fully compared\|replaces changes made' | sed 's/^/convert waits for it: /'
  for f in step-keep.txt accept-unsaved.txt approved.txt; do [ ! -f "$WORK/$f" ] || sed "s/^/$f: /" "$WORK/$f"; done
  eval "$(echo 'cut_() {'; sed -n '/^  local au=()/,/^  # accept-drop.txt/p' "$PL"; echo 'local sc=()'; sed -n '/^  if \[ -s "\$WORK\/step-keep.txt" \]; then$/,/^  fi$/p' "$PL"; echo 'printf "switch: %s\n" ${au[@]+"${au[@]}"} ${sc[@]+"${sc[@]}"}; }')"; cut_
}
case "$case_" in
  report) TARGET=${1:-$TARGET}; plan_loss_report; cat "$WORK/planloss.out"; exit ;;
esac
[ -z "${THEME:-}" ] || python3 - "$WORK/localedits.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
next(e for e in d if e["name"] == "ExcelImporter").setdefault("files", []).append({"change": "CHANGED", "kind": "theme", "path": "themesource/excelimporter/web/main.scss"})
json.dump(d, open(sys.argv[1], "w"))
PY
plan_loss_report > /dev/null
case "$case_" in
  items) [ $# = 0 ] || printf 'ExcelImporter skipped by --skip: %s\n' "$1" > "$WORK/kept.txt"; prop; grep '^- \[P-[0-9]*\] module: \|themesource edits$\|^- module update \|^Signing\|accepts the rec' "$WORK/PROPOSAL.md" ;;
  record) prop; sed 's/^Status: open$/Signed-off: Jan de Vries 2026-10-15/' "$WORK/PROPOSAL.md" > "$T/p.md"; mv "$T/p.md" "$WORK/PROPOSAL.md"; prop; cat "$T/prop.out" "$WORK/DECISIONS.md"
    python3 "$B/steps.py" show --work "$WORK" 2> /dev/null | grep -i "$Q\|replaces changes" ; yes update Owner; state; opens; prop; grep -A5 "$Q" "$WORK/PROPOSAL.md" | grep answer: ;;
  again) prop --unattended; yes keep Owner > /dev/null; for m in Encryption ExcelImporter NanoflowCommons; do echo "-$m # [item:stop:build:1] by Ana via chat: yes" >> "$WORK/step-keep.txt"; done
    dec apply > /dev/null; state | sed 's/^/released: /'; dec add --item "$(pid)" --choice rec --by Owner --source chat; dec apply > "$T/apply.out"; cat "$T/apply.out"; state ;;
  held) Q='module update that replaces'; g() { git -C "$APP" -c user.name=c -c user.email=c@c "$@"; }; eval "$(fn set_again)"; echo "$APP" > "$WORK/state/app-dir"
    st() { g commit -q --allow-empty -m "step: ExcelImporter $1 (stepupdate, idcheck PASS)"; }; g init -q; st 9.0.0
    g commit -q --allow-empty -m original -m 'Upgrade-Change: config run-start'; WORDS=$1; prop --unattended; yes update Owner > /dev/null; plan_loss_apply > /dev/null
    case "$2" in commit) st 10.0.0 ;; rung) st 10.0.0; g commit -q --allow-empty -m 'rung start 10.24.16' -m 'Upgrade-Change: config rung-start' ;;
      rung-rev) st 10.0.0; g rev-parse HEAD > "$WORK/state/rung-start-rev" ;; esac; echo "Other exit 1: x (log: y)" > "$WORK/replay-held.txt"; set_again; set_again gate; sed 's/^/held: /' "$WORK/replay-held.txt"
    python3 "$B/brief.py" --work "$WORK" | grep -A1 '^Broken'
    [ "${3:-}" != go ] || { dec add --item "$(pid)" --choice "$(python3 -c 'import json,sys; sys.path.insert(0, sys.argv[1]); import cockpitpage as c; print(next(o["key"] for i in c.build_model(sys.argv[2])["items"] if i["id"] == sys.argv[3] for o in i["options"] if "of the app go" in o["label"]))' "$B" "$WORK" "$(pid)")" --by Owner --source chat; dec apply > /dev/null; set_again; sed 's/^/then held: /' "$WORK/replay-held.txt"; } ;;
  item) prop; sed -n '/module: module update.* \(whose\|that replaces\)/,/answer:/p' "$WORK/PROPOSAL.md" ;;
  pending) prop; [ $# = 0 ] || Q=$1; dec pending | sed -n "/^$(pid)  /,/^\$/p" ;;
  page) prop --unattended; [ $# = 0 ] || Q=$1; python3 "$B/cockpitpage.py" --work "$WORK" --out "$T/p.html" --standalone > /dev/null
    python3 - "$T/p.html" "$(pid)" <<'PY'
import html, re, sys
t = open(sys.argv[1]).read(); i = t.find(f'data-item="{sys.argv[2]}"'); c = html.unescape(t[i:t.find("</dialog>", i)]) if i >= 0 else "no card"
print("modules listed:", len(re.findall("<li>", (re.findall('<ul class="covers">.*?</ul>', c) or [""])[0]))); print(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)))
PY
    python3 "$B/cockpitcheck.py" --work "$WORK" | grep -i "$(pid)" || echo "cockpitcheck: nothing about it" ;;
  run) prop --unattended; state ;;
  signed) prop; sed 's/^Status: open$/Signed-off: Jan de Vries 2026-10-15/' "$WORK/PROPOSAL.md" > "$T/p.md"; mv "$T/p.md" "$WORK/PROPOSAL.md"; prop; state ;;
  answer|answer-own) [ "$case_" = answer ] || Q='module update that replaces'; prop --unattended; yes "$@"; state; opens ;;
  changed) prop --unattended; yes update "$1" > /dev/null
    rm "$T/cache/170-9.0.4.mpk" "$T/cache/170-9.0.4/project.mpr" "$WORK/planloss.json"; plan_loss_report > /dev/null; prop --unattended; state; opens ;;
  edited) m=Encryption; [ "${2:-}" != own ] || { m=ExcelImporter; Q='module update that replaces'; }; prop --unattended; yes update "$1" > /dev/null; state | grep "^switch: $m\|:screens" | sed 's/^/before: /'
    record $m; touch -d '+2 seconds' "$WORK/localedits.json"; plan_loss_report > /dev/null; prop --unattended; state; opens ;;
  stale-line) prop --unattended; yes update Owner > /dev/null; plan_loss_apply; record Encryption; python3 "$B/buildowner.py" --work "$WORK" --accepted list ;;
  triage) if [ $# != 0 ]; then prop --unattended; yes "$@" > /dev/null; fi
    eval "$(fn answers_ahead)"; proposal_args() { PA=(--work "$WORK" --source 9.6.1 --target "$TARGET" --original "$WORK/original.mpr"); }; answers_ahead ;;
  ran) prop; sed 's/^Status: open$/Signed-off: Jan de Vries 2026-10-15/' "$WORK/PROPOSAL.md" > "$T/p.md"; mv "$T/p.md" "$WORK/PROPOSAL.md"; prop; plan_loss_apply; echo done > "$WORK/state/update.done"; opens
    [ $# = 0 ] || { yes "$@"; cat "$T/apply.out"; opens; } ;;
  line) echo "ExcelImporter list=screens:$(sed -n 's/^UNSEEN list=\([^ ]*\) .*/\1/p' "$WORK/planloss.out" | head -1) # $1" > "$WORK/accept-unsaved.txt"
    echo "accepted: $(python3 "$B/buildowner.py" --work "$WORK" --accepted list)"; prop --unattended; state | grep NOTE ;;
  afterwards) prop --unattended; [ $# -lt 2 ] || yes "$2" Owner > /dev/null; plan_loss_apply > /dev/null; mkdir -p "$APP/.stepupdate"
    sed -n 's/^\([A-Za-z]*\) # \(.*\) \[planloss\]$/\1 skipped by --skip: \2/p' "$WORK/step-keep.txt" > "$APP/.stepupdate/kept.txt"
    for m in Encryption ExcelImporter NanoflowCommons; do printf '[error] [CE6083] "x" at y\n[where] CE6083 %s / Overview\n' $m; done > "$WORK/check.log"
    python3 "$B/buildowner.py" --work "$WORK" --app "$APP" --check "$WORK/check.log" | tee "$T/bo.out"; echo "questions: $(grep -c '^Q' "$T/bo.out")"
    awk '/^Q/ { n++ } n == 1' "$T/bo.out" | sed -n 's/^W\tupdate|\([^|]*\)|\(.*\)$/\1 \2/p' | while read -r f l; do echo "$l # [item:stop:build:1] by $1 via chat: yes" >> "$WORK/$f"; done
    [ $# -lt 2 ] || echo "Gone # kept by Owner: a line that goes at the next apply [planloss]" >> "$WORK/step-keep.txt"; state ;;
esac
