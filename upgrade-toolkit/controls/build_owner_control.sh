#!/bin/bash
# build_owner_control.sh CASE [VIEW]: who a stop of the build step waits for (bin/buildowner.py, the 11.18 field run's T7 and T12).
# Runs the pipeline's OWN stop block (cut out of step_build) over what that run recorded (fixtures/cockpit/build-stop, paths replaced),
# then prints the terminal brief and the open questions.
#   CASE  data    a module held over stored data its update removes, and the app does not build with the old one (check-10 of the run)
#         files   an updated module needs a held theme module (check-20 of the run)
#         none    files, with nothing held: the errors have no repair row
#         repair  files, with only errors the agent has a repair row for
#         nofacts files, with the classifier unable to run
#         answered-data, answered-files   the same stop after the answer "update" was recorded and applied
#         network files, with the theme module kept for a network failure only (the agent reruns it)
#         mxbuild-held, mxbuild-free   a failed mxbuild whose javac error does / does not sit in a held module
#   VIEW  brief (default) | pending | stop | writes
set -u
here=$(cd "$(dirname "$0")" && pwd); B=$(cd "$here/.." && pwd)/bin; F=$here/fixtures/cockpit/build-stop; PL=$B/cloud/upgrade-pipeline.sh
case_=${1:?case}; view=${2:-brief}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
WORK=$T/work; APP=$T/app; LOG=$T/log; mkdir -p "$WORK/state" "$APP/.stepupdate"; : > "$LOG"; echo done > "$WORK/state/convert.done"
src=files-hold; case "$case_" in *data) src=data-hold ;; esac
cp "$F/$src/kept.txt" "$APP/.stepupdate/"; cp "$F/$src/editroute.out" "$F/$src/plan.txt" "$WORK/"; cp "$F/$src/check.log" "$WORK/check-1.log"
[ ! -f "$F/$src/keptdeps.json" ] || cp "$F/$src/keptdeps.json" "$APP/.stepupdate/"
cp "$F/$src/"*.idcheck "$APP/.stepupdate/" 2> /dev/null
mkdir -p "$APP/themesource/atlas_core/web"; echo '{}' > "$APP/themesource/atlas_core/web/design-properties.json"   # as the app had it
case "$case_" in
  none) rm "$APP/.stepupdate/"kept* ;;
  repair) sed -i.b 's/CE6083/CE6779/' "$WORK/check-1.log" ;;
  nofacts) mkdir "$T/bin"; cp -R "$B/." "$T/bin/"; cp -R "$B/../steps" "$T/"; echo 'raise SystemExit(1)' > "$T/bin/buildowner.py"; B=$T/bin ;;
  network) sed -i.b 's/^Atlas_Core .*/Atlas_Core NETWORK: i\/o timeout after 3 retries (rerun --from Atlas_Core)/' "$APP/.stepupdate/kept.txt" ;;
esac
DRY=0; TARGET=11.18.0; NJ_TMP=$WORK/nj.tmp; NJ_CODE=0; NJ_META=""; CHECK_LOG=$WORK/check-1.log; LOG_START=0; rc=1; n=1
fn() { sed -n "/^$1() {/,/^}/p" "$PL"; }
eval "$(for f in nj_meta nj_add nj_file nj_writes build_owner nj_meta_build build_owner_ask; do fn $f; done)"
has_code() { grep -q "\[$1\]" "$CHECK_LOG"; }; java_wait_nj() { :; }; disk_cause() { :; }; mda_new() { echo "$T/none.mda"; }; xo() { :; }
nj_flush() { { printf '# NEEDS JUDGMENT: step build, exit 10\n\nrun folder: x\nwork: x\nsource 10.24.0.73019 -> target 11.18.0\nRule: ...then rerun:\n\n    pipeline --from %s\n' "${NJ_FROM:-build}"; cat "$NJ_TMP"; } > "$WORK/NEEDS-JUDGMENT.md"; printf 'build\t10\t%s\n' "$RANDOM" >> "$WORK/state/stops.tsv"; }
stop() { : > "$NJ_TMP"; NJ_META=""; NJ_CODE=0; NJ_FROM=""; eval "$1"; }
if [ "${case_#mxbuild}" != "$case_" ]; then
  m=atlas_core; [ "$case_" = mxbuild-held ] || m=purchaseapprovals
  printf '/run/app/deployment/javasource/%s/actions/X.java:12: error: cannot find symbol\n' $m > "$WORK/build-$TARGET.log"
  blk=$(awk '/^  if \[ "\$DRY" != 1 \] && \{ \[ "\$rc" != 0 \] \|\| \[ "\$n" != 0 \]/{f=1} f{print} f&&/^  fi$/{exit}' "$PL")
else blk=$(awk '/^  if \[ "\$DRY" != 1 \] && \[ "\$n" != 0 \]; then$/{f=1} f{print} f&&/^  fi$/{exit}' "$PL"); fi
[ -n "$blk" ] || { echo "stop block not found in $PL"; exit 1; }
stop "$blk"
dec() { python3 "$B/decisions.py" "$@" --work "$WORK"; }
case "$case_" in answered-*)
  id=$(dec pending | sed -n 's/^\(stop:build:[^ ]*\) .*/\1/p' | head -1)
  dec add --item "$id" --choice update --by Ana --source chat > /dev/null; dec apply > /dev/null; stop "$blk" ;;
esac
case "$view" in
  brief) python3 "$B/brief.py" --work "$WORK" | sed -n '1,/^$/p' | tr '\n' ' ' | sed 's/   */ /g'; echo ;;
  pending) dec pending ;;
  stop) sed -n '/^    pipeline/p;/^## /p;/^owner:/p;/^unsure:/p' "$WORK/NEEDS-JUDGMENT.md" ;;
  writes) dec add --item "$(dec pending | sed -n 's/^\(stop:build:[^ ]*\) .*/\1/p' | head -1)" --choice "${3:-update}" --by Ana --source chat; dec apply; for f in approved.txt force-ui.txt; do [ ! -f "$WORK/$f" ] || sed "s/^/$f: /" "$WORK/$f"; done ;;
esac
