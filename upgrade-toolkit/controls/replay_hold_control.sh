#!/usr/bin/env bash
# replay_hold_control.sh CASE: replay_edits and step_gate from the pipeline on a real git app with a fake mxcli.
# A failed replay is held (its changes undone, the run goes on) and the gate stops 13 on replay-held.txt.
#   fail     the replay writes half the model and a new unit, then fails
#   dirty    the same, on a tree that was not clean before the replay (cannot be undone: the old stop)
#   ok       the replay succeeds after an earlier run held it (the held line goes)
#   gate     step_gate with a held replay: stop 13
#   gate-ack the same with replay-held-ack.txt: the gate goes through
#   gate-ack-other   the ack names another module: still a stop
#   again ACK [commit]   Mod was updated on "set the changes again afterwards" (unseen_control.sh covers that part); ACK is the ack line, SHA in it
#            becomes the sha of: a commit after the update (default), the one before it (old), one that changes no app file (docs), the update (step);
#            any other text is the message of the commit after the update, @ in it a new line
#   gate-ack-dotted  a held name with a dot in it, and its ack
#   rung-start       a second rung with nothing to commit at its start: the stored start commit, after a rerun, and on a first rung
#   summary          the ack closes it: what SUMMARY.md says
#   broken           heldreplays.py cannot run: a stop, never a pass
set -euo pipefail
P=$(cd "$(dirname "$0")/../bin/cloud" && pwd)/upgrade-pipeline.sh
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
APP=$T/app WORK=$T/work DRY=0 MPR=$T/app/App.mpr B=$T/b
mkdir -p "$APP" "$WORK/replay" "$WORK/state" "$B"
echo orig > "$MPR"
git -C "$APP" init -q; git -C "$APP" add -A; git -C "$APP" -c user.name=c -c user.email=c@c commit -qm original
echo 'create page Mod.P;' > "$WORK/replay/Mod.mdl"
git_app() { git -C "$APP" -c user.name=c -c user.email=c@c "$@"; }
xo() { local o=$1; shift; "$@" > "$o" 2>&1; }
note() { echo "note: $*"; }
Q=""
nj_meta() { [ "${META:-}" != 1 ] || echo "ASK: $*"; }
nj_file() { echo "STOP $1: $2"; Q=$1; }
nj_add() { echo "STOP $1: $2"; Q=$1; }
nj_flush() { [ -z "$Q" ] || { echo "EXIT $Q"; exit "$Q"; }; }
nj_park() { nj_flush; }   # Interview mode is not auto here: a parkable stop stops
parked_any() { false; }
commit_app() { git_app add -A; git_app commit -qm "$1"; echo "commit: $1"; }
REAL=$(cd "$(dirname "$P")/.." && pwd); printf 'import os, sys\nos.execv(sys.executable, [sys.executable, "%s"] + sys.argv[1:])\n' "$REAL/heldreplays.py" > "$B/heldreplays.py"
SOURCE=10.24 TARGET=11.18 LOG=$T/log; say() { echo "say: $*"; }; record_grade() { :; }; brief_say() { :; }; handover_notes() { :; }
if [ "$1" = summary ]; then eval "$(sed -n '/^write_summary() {/,/^}/p' "$P")"; else write_summary() { :; }; fi
eval "$(sed -n '/^set_again() {/,/^}/p' "$P")"
record_runlog() { :; }
case "$1" in
  fail|dirty) mxcli_run() { echo half > "$MPR"; echo unit > "$APP/new.unit"; echo "MDL081 refused" >&2; return 3; } ;;
  again|summary) say() { :; } ;;
  *) mxcli_run() { echo replayed > "$MPR"; } ;;
esac
eval "$(sed -n '/^ham_on() {/p;/^ham_none() {/,/^}/p;/^replay_edits() {/,/^}/p' "$P")"
eval "$(sed -n '/^step_gate() {/,/^}/p' "$P")"
case "$1" in
  dirty) echo stray > "$APP/stray.txt"; replay_edits ;;
  ok) echo "Mod exit 3: old (log: x)" > "$WORK/replay-held.txt"; echo "Other exit 1: y (log: z)" >> "$WORK/replay-held.txt"; replay_edits ;;
  again|summary) shift; : > "$WORK/release-impact.md"; printf '#!/bin/sh\n' > "$B/release_impact.py"; ack=${1:-}
        old=$(git_app rev-parse HEAD); echo new > "$MPR"; git_app commit -qam "step: Mod 2.0.0 (stepupdate, idcheck PASS)"; step=$(git_app rev-parse HEAD)
        case "${2:-}" in docs) echo x > "$APP/README.md" ;; *) echo back > "$MPR" ;; esac
        git_app add -A; m="set the changes of Mod again"; case "${2:-}" in ""|docs|old|step) ;; *) m=$(printf '%s' "$2" | tr @ '\n') ;; esac; git_app commit -qm "$m"; case "${2:-}" in old) sha=$old ;; step) sha=$step ;; *) sha=$(git_app rev-parse --short HEAD) ;; esac
        echo 'Mod set-again: microflow OwnFlow: made in the app; constant OwnUrl: made in the app' > "$WORK/replay-held.txt"
        nj_file() { echo "STOP $1: $2"; cat "$3"; Q=$1; }
        [ -z "$ack" ] || printf '%s\n' "$ack" | sed "s/SHA/$sha/" > "$WORK/replay-held-ack.txt"
        echo 'gate PASS, of an earlier run' > "$WORK/SUMMARY.md"; trap 'sed "s/^/summary: /" "$WORK/SUMMARY.md"; rm -rf "$T"' EXIT
        step_gate; echo "gate went through"; exit ;;
  broken) echo 'Mod exit 3: r (log: l)' > "$WORK/replay-held.txt"; echo 'Mod: ok' > "$WORK/replay-held-ack.txt"; : > "$WORK/release-impact.md"; printf '#!/bin/sh\n' > "$B/release_impact.py"; echo 'raise SystemExit("no")' > "$B/heldreplays.py"; step_gate; echo "gate went through"; exit 0 ;;
  rung-start) rs() { eval "$(sed -n '/^    if \[ -z "$OLD_MDA" \]; then rm -f "$WORK\/state\/rung-start-rev"/,/^    fi$/p' "$P")"; }; f=$WORK/state/rung-start-rev; git_app branch start
        OLD_MDA=/x.mda; rs; [ "$(cat "$f")" = "$(git_app rev-parse start)" ] && echo "stored: yes"; git_app commit -q --allow-empty -m later; rs; [ "$(cat "$f")" = "$(git_app rev-parse start)" ] && echo "rerun keeps it: yes"
        OLD_MDA=""; rs; [ -e "$f" ] || echo "first rung: none"; exit 0 ;;
  gate-ack-dotted) echo 'Atlas_Core.theme held: x' > "$WORK/replay-held.txt"; echo 'Atlas_Core.theme: done by hand' > "$WORK/replay-held-ack.txt"; : > "$WORK/release-impact.md"; printf '#!/bin/sh\n' > "$B/release_impact.py"; step_gate; echo "gate went through"; exit 0 ;;
  gate|gate-ack|gate-ack-other) echo 'Mod exit 3: r (log: l)' > "$WORK/replay-held.txt"; : > "$WORK/release-impact.md"; printf '#!/bin/sh\n' > "$B/release_impact.py"
        [ "$1" != gate-ack-other ] || echo 'Other exit 1: accepted' > "$WORK/replay-held-ack.txt"
        [ "$1" != gate-ack ] || echo 'Mod exit 3: accepted, the page edit is redone by hand' > "$WORK/replay-held-ack.txt"
        step_gate; echo "gate went through"; exit 0 ;;
  *) replay_edits ;;
esac
echo "mpr: $(cat "$MPR")"
echo "untracked: $(git_app ls-files --others --exclude-standard | tr '\n' ' ')"
[ ! -f "$WORK/replay-held.txt" ] || sed 's/^/held: /' "$WORK/replay-held.txt"
echo "commits: $(git_app log --format=%s | tr '\n' '|')"
