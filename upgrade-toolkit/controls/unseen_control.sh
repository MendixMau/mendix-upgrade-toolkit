#!/bin/bash
# unseen_control.sh CASE [ARGS]: the one question about modules whose screens could not be fully compared (issue #387, bin/planloss.py UNSEEN).
# A Mendix 9.6 app with four planned modules. localedits.json is written by the real localedits.py (a 9.x model: no mxcli diff), and the
# pipeline's OWN functions report, apply and build the update step's switches.
#   ExcelImporter, Encryption   package made in 9.6 / 9.12: too old to import into 10      NanoflowCommons   package not to be had
#   CommunityCommons            package made in 9.24: mxcli checks that one itself
#   CASE  report [TARGET]           what the report prints (TARGET 9.24.1: no major step, so only the missing package is left)
#         item | pending | page     the question in PROPOSAL.md, in chat, on the page
#         run                       nobody answers (unattended): the hold, what is written, the switches of the update step
#         signed                    the plan is signed, this question is not answered
#         answer KEY NAME [KEEP]    KEY keep | update; then the same as run
#         changed NAME              "update" by NAME, then one more module joins the list
#         afterwards NAME           nobody answered; NAME then lets Encryption go at the build stop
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
import json, subprocess, sys, zipfile
T, mk = sys.argv[1:]
page = [{"name": "Overview", "widgets": []}]
M = [("ExcelImporter", 72, "9.0.0", "9.6.1.100"), ("Encryption", 1011, "9.1.0", "9.12.0.100"), ("NanoflowCommons", 109515, "6.0.0", None), ("CommunityCommons", 170, "9.0.4", "9.24.0.100")]
def build(d, version, mods):
    json.dump({"version": version, "modules": [{"name": n, "appstore": [c, v], "pages": page} for n, c, v in mods]}, open(d + ".json", "w"))
    subprocess.run([sys.executable, mk, d + ".json", d], check=True, stdout=subprocess.DEVNULL)
build(T + "/app", "9.6.1.100", [m[:3] for m in M])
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
pid() { sed -n 's/^- \[\(P-[0-9]*\)\] module: module updates whose screens .*/\1/p' "$WORK/PROPOSAL.md"; }
key() { dec pending | sed -n "/^$(pid)  /,/^\$/p" | sed -n "s/^    \([a-z0-9-]*\)[^:]*: $1 all .*/\1/p" | head -1; }
state() {
  plan_loss_apply
  python3 "$B/proposal.py" --handoffs --work "$WORK" | grep -c 'could not be fully compared' | sed 's/^/convert waits for it: /'
  for f in step-keep.txt accept-unsaved.txt approved.txt; do [ ! -f "$WORK/$f" ] || sed "s/^/$f: /" "$WORK/$f"; done
  eval "$(echo 'cut_() {'; sed -n '/^  local au=()/,/^  # accept-drop.txt/p' "$PL"; echo 'local sc=()'; sed -n '/^  if \[ -s "\$WORK\/step-keep.txt" \]; then$/,/^  fi$/p' "$PL"; echo 'printf "switch: %s\n" ${au[@]+"${au[@]}"} ${sc[@]+"${sc[@]}"}; }')"; cut_
}
case "$case_" in
  report) TARGET=${1:-$TARGET}; plan_loss_report; cat "$WORK/planloss.out"; exit ;;
esac
plan_loss_report > /dev/null
case "$case_" in
  item) prop; sed -n '/module: module updates whose/,/answer:/p' "$WORK/PROPOSAL.md" ;;
  pending) prop; dec pending | sed -n "/^$(pid)  /,/^\$/p" ;;
  page) prop --unattended; python3 "$B/cockpitpage.py" --work "$WORK" --out "$T/p.html" --standalone > /dev/null
    python3 - "$T/p.html" "$(pid)" <<'PY'
import html, re, sys
t = open(sys.argv[1]).read(); i = t.find(f'data-item="{sys.argv[2]}"'); c = html.unescape(t[i:t.find("</dialog>", i)]) if i >= 0 else "no card"
print("modules listed:", len(re.findall("<li>", (re.findall('<ul class="covers">.*?</ul>', c) or [""])[0]))); print(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)))
PY
    python3 "$B/cockpitcheck.py" --work "$WORK" | grep -i "$(pid)" || echo "cockpitcheck: nothing about it" ;;
  run) prop --unattended; state ;;
  signed) prop; sed 's/^Status: open$/Signed-off: Jan de Vries 2026-10-15/' "$WORK/PROPOSAL.md" > "$T/p.md"; mv "$T/p.md" "$WORK/PROPOSAL.md"; prop; state ;;
  answer) prop --unattended; dec add --item "$(pid)" --choice "$(key "$1")" --by "$2" --source chat ${3:+--keep "$3"}; echo "add: exit $?"; dec apply > /dev/null; state
    echo "still open: $(dec pending | grep -c "^$(pid)  ")" ;;
  changed) prop --unattended; dec add --item "$(pid)" --choice "$(key update)" --by "$1" --source chat > /dev/null; dec apply > /dev/null
    rm "$T/cache/170-9.0.4.mpk" "$T/cache/170-9.0.4/project.mpr" "$WORK/planloss.json"; plan_loss_report > /dev/null; prop --unattended; state
    echo "still open: $(dec pending | grep -c "^$(pid)  ")" ;;
  afterwards) prop --unattended; plan_loss_apply > /dev/null; mkdir -p "$APP/.stepupdate"
    echo "Encryption skipped by --skip: $(sed -n 's/^Encryption # \(.*\) \[planloss\]$/\1/p' "$WORK/step-keep.txt")" | tee "$APP/.stepupdate/kept.txt"
    printf '[error] [CE6083] "x" at y\n[where] CE6083 Encryption / Overview\n' > "$WORK/check.log"
    python3 "$B/buildowner.py" --work "$WORK" --app "$APP" --check "$WORK/check.log" | tee "$T/bo.out"
    sed -n 's/^W\tupdate|\([^|]*\)|\(.*\)$/\1 \2/p' "$T/bo.out" | while read -r f l; do echo "$l # [item:stop:build:1] by $1 via chat" >> "$WORK/$f"; done; state ;;
esac
