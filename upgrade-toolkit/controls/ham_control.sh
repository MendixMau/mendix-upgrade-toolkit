#!/usr/bin/env bash
# ham_control.sh CASE PIPELINE TMP: the HAM functions cut out of the real upgrade-pipeline.sh, on a stub `mendix` that hands out the
# captured results of the field pilot (fixtures/ham: two Marketplace apps, 10.24 -> 11.18, Mendix CLI 0.9.0-beta against mx check).
set -u
case_=$1 P=$2 T=$3; here=$(cd "$(dirname "$0")" && pwd); B=$here/../bin; FX=$here/fixtures/ham
rm -rf "$T"; mkdir -p "$T/work"; : > "$T/App.mpr"
export UPG_LOCK=$T/lock HAM_FIX=$FX/app2-modules-ham.json HAM_RC=1
[ "$case_" != crash ] || export HAM_RC=18
printf '#!/bin/sh\necho "$*" >> "%s/calls"\n[ -z "${MENDIX_PAT:-}" ] || echo "got the key" >> "%s/calls"\nwhile [ $# -gt 0 ]; do [ "$1" != -j ] || cp "$HAM_FIX" "$2"; shift; done\nexit $HAM_RC\n' "$T" "$T" > "$T/mendix"; chmod +x "$T/mendix"
export MENDIX_BIN=$T/mendix MENDIX_PAT=control-key
eval "$(sed -n '/^ham_on() {/p;/^ham_none() {/,/^}/p;/^ham_code() {/p;/^mxcli_bin() {/p;/^update_widgets() {/,/^}/p;/^try_dprops() {/,/^}/p;/^mpr_v2() {/p;/^ham_list() {/,/^}/p;/^open_errors() {/,/^}/p' "$P")"
say() { echo "$*"; }; note() { echo "NOTE: $*"; }
DRY=0 STEP=build TARGET=11.18.0 WORK=$T/work MPR=$T/App.mpr APP=$T CHECK_N=1 CHECK_LOG=$FX/app2-modules-mx.log HAM_LOG=""
case "$case_" in
  list|crash) UPG_CLI=ham; ham_list; echo "log: ${HAM_LOG:+kept}"; cat "$T/calls" ;;
  default) unset UPG_CLI; ham_list; ham_none "anything"; echo "calls: $(cat "$T/calls" 2> /dev/null | wc -l | tr -d ' ')"; echo "went on" ;;
  vars) # every variable a tool takes its mxcli from, as the pipeline sets them with an mxcli present
    export UPG_CLI=ham MXCLI=/usr/bin/mxcli UPG_MXCLI=/usr/bin/mxcli
    eval "$(sed -n '/^# UPG_CLI=ham: the Mendix CLI/,/export UPG_MXCLI=/p' "$P")"
    for v in MXCLI UPG_MXCLI UPG_MXCLI_READ; do bash -c 'case "${!1:-unset}" in */mxcli-container.sh) echo "$1 refuses";; *) echo "$1 ${!1:-unset}";; esac' _ $v; done ;;
  stop) UPG_CLI=ham; ham_none "module updates"; echo "went on" ;;
  v1|v2|v2-mxcli) # which tool the widget and design property repairs call; every tool is a stub that prints its name
    [ "$case_" = v2-mxcli ] || UPG_CLI=ham; [ "$case_" = v1 ] || { mkdir -p "$T/mprcontents"; : > "$T/mprcontents/a.mxunit"; }
    mkdir -p "$T/bin/repair"; printf '#!/bin/sh\nshift; echo "runs $*"\n' > "$T/bin/heavy-lock.sh"; chmod +x "$T/bin/heavy-lock.sh"; B=$T/bin; MXCLI=""
    heavy() { echo "runs mx $*"; }; mxw() { echo mx10.sh; }; widgetvalues_note() { echo "settings compared"; }; try_fix() { echo "fix $*"; }
    update_widgets; try_dprops "design properties" ;;
  code) UPG_CLI=ham; HAM_LOG=$T/h; echo '[error] [CE0463] "x"' > "$HAM_LOG"; ham_code CE0463 && echo "seen"; ham_code CE6087 || echo "other not"
    UPG_CLI=mxcli; ham_code CE0463 || echo "off in default mode" ;;
  left) # mx check says 0, HAM not: said before the build
    eval "left() { $(sed -n '/^  \[ "\$DRY" = 1 \] || \[ "\$n" != 0 \] || \[ -z "\$HAM_LOG" \]/,/sign-off/p' "$P")
    }"; HAM_LOG=$T/h; echo 'The app contains: 128 errors.' > "$HAM_LOG"; n=0; left; n=3; left; echo "end" ;;
  *) echo "ham_control: $case_?"; exit 2 ;;
esac
