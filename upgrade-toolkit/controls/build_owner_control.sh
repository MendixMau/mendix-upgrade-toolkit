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
#         unsaved, unsaved-listed, forced   the theme module kept as the run's third pass recorded it (UNSAVED), with the agent's list of
#                 the changes there, and with stepupdate's FORCED-UNSAVED line instead
#         answered-unsaved   unsaved after the answer "update"; no list yet
#         answered-both      files, answered by a person, with editroute's own line for the module after it
#         skipped, answered-skipped   the theme module kept by step-keep.txt
#         only, answered-only   files, with the run started with --only build
#         many-data, long-data   data with 20 and with 60 stored elements
#         mxbuild-held, mxbuild-free   a failed mxbuild whose javac error does / does not sit in a held module
#   VIEW  brief (default) | pending | stop | writes [KEY [NAME]] | card | ledger NAME (a row put in decisions.json by hand, then apply) | keeps | png DIR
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
  repair|repair-only) sed -i.b 's/CE6083/CE6779/' "$WORK/check-1.log" ;;
  nofacts) mkdir "$T/bin"; cp -R "$B/." "$T/bin/"; cp -R "$B/../steps" "$T/"; echo 'raise SystemExit(1)' > "$T/bin/buildowner.py"; B=$T/bin ;;
  unsaved*|forced|answered-unsaved)
    w='UNSAVED: no-baseline route saved 0 of its UI edits'; [ "$case_" != forced ] || w='FORCED-UNSAVED: --force replaced 3 element(s) and did not save them'
    sed -i.b "s/^Atlas_Core .*/Atlas_Core $w/" "$APP/.stepupdate/kept.txt"; sed -i.b "s/^ROUTE Atlas_Core .*/ROUTE Atlas_Core HOLD: $w/" "$WORK/editroute.out"
    [ "$case_" != unsaved-listed ] || printf '# from localedits.json\nsnippet Atlas_Core.FeedbackWidget: opens the feedback window\nlayout Atlas_Core.Phone_Sidebar: own logo\n' > "$WORK/unsaved-edits-Atlas_Core.txt" ;;
  *skipped) sed -i.b 's/^Atlas_Core .*/Atlas_Core skipped by --skip/' "$APP/.stepupdate/kept.txt"; sed -i.b '/^ROUTE Atlas_Core /d' "$WORK/editroute.out"
    printf 'Atlas_Core # [item:stop:update:1] by Ana via chat: Keep\nMendixSSO # [item:stop:update:2] by Ana via chat: Keep\n' > "$WORK/step-keep.txt" ;;
  many-data|long-data) n=20; [ "$case_" = many-data ] || n=60
    { i=0; while [ $i -lt $n ]; do i=$((i + 1)); echo "RED  REMOVED      attribute   WorkflowCommons.Configuration.OldSetting$i  (column/table dropped; intended?)"; done; } > "$APP/.stepupdate/step4-WorkflowCommons.idcheck" ;;
  network) sed -i.b 's/^Atlas_Core .*/Atlas_Core NETWORK: i\/o timeout after 3 retries (rerun --from Atlas_Core)/' "$APP/.stepupdate/kept.txt" ;;
esac
DRY=0; TARGET=11.18.0; NJ_TMP=$WORK/nj.tmp; NJ_CODE=0; NJ_META=""; STEP=build; SELF=pipeline; ARGS_ORIG=(--work w); case "$case_" in *only) ARGS_ORIG+=(--only build) ;; esac; CHECK_LOG=$WORK/check-1.log; LOG_START=0; rc=1; n=1
fn() { awk -v f="$1" 'index($0, f "() {") == 1 { p = 1; print; if (/}( *#.*)?$/) exit; next } p { print } p && /^}$/ { exit }' "$PL"; }
eval "$(for f in nj_meta nj_add nj_file nj_writes build_owner nj_meta_build nj_meta_signer build_owner_ask quoted rerun_cmd step_keeps; do fn $f; done)"
has_code() { grep -q "\[$1\]" "$CHECK_LOG"; }; java_wait_nj() { :; }; disk_cause() { :; }; mda_new() { echo "$T/none.mda"; }; xo() { :; }
nj_flush() { { printf '# NEEDS JUDGMENT: step build, exit 10\n\nrun folder: x\nwork: x\nsource 10.24.0.73019 -> target 11.18.0\nRule: ...then rerun:\n\n    %s\n' "$(rerun_cmd)"; cat "$NJ_TMP"; } > "$WORK/NEEDS-JUDGMENT.md"; printf 'build\t10\t%s\n' "$RANDOM" >> "$WORK/state/stops.tsv"; }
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
  dec add --item "$id" --choice update --by Ana --source chat > /dev/null; dec apply > /dev/null
  [ "$case_" != answered-both ] || echo "Atlas_Core # editroute REPLAY" >> "$WORK/force-ui.txt"
  stop "$blk" ;;
esac
case "$view" in
  brief) python3 "$B/brief.py" --work "$WORK" | sed -n '1,/^$/p' | tr '\n' ' ' | sed 's/   */ /g'; echo ;;
  pending) dec pending ;;
  stop) sed -n '/^    pipeline/p;/^## /p;/^owner:/p;/^unsure:/p' "$WORK/NEEDS-JUDGMENT.md" ;;
  writes) dec add --item "$(dec pending | sed -n 's/^\(stop:build:[^ ]*\) .*/\1/p' | head -1)" --choice "${3:-update}" --by "${4:-Ana}" --source chat; echo "add: exit $?"; dec apply; for f in approved.txt force-ui.txt accept-unsaved.txt step-keep.txt; do [ ! -f "$WORK/$f" ] || sed "s/^/$f: /" "$WORK/$f"; done ;;
  ledger) id=$(dec pending | sed -n 's/^\(stop:build:[^ ]*\) .*/\1/p' | head -1)
    printf '[{"item": "%s", "choice": "update", "by": "%s", "at": "2026-12-22T00:00:00Z", "source": "%s"}]' "$id" "$3" "${4:-chat}" > "$WORK/decisions.json"; dec apply
    echo "approved lines: $(grep -c . "$WORK/approved.txt" 2> /dev/null || echo none)" ;;
  card) python3 "$B/cockpitpage.py" --work "$WORK" --out "$T/p.html" --standalone > /dev/null
    python3 - "$T/p.html" <<'PY'
import html, re, sys
b = html.unescape(re.search(r'<section class="brief".*?</section>', open(sys.argv[1]).read(), re.S).group(0))
print("card:", b.count("<li>field "))
print("question whole:", len(re.findall(r'class="atext">May [^<]*does not build with the old \w+\.</p>', b)))
print(re.sub(r"<[^>]+>", " ", b))
PY
    ;;
  keeps) step_keeps "$WORK/step-keep.txt" | sed 's/^/kept: /' ;;
  png) python3 "$B/cockpitpage.py" --work "$WORK" --out "$WORK/COCKPIT.html" --standalone; node "$B/cockpitshot.js" --work "$WORK" --to "$3" --shot ;;
esac
