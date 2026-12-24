#!/usr/bin/env bash
# ham.sh <ver> [mx] check <App.mpr> [-j OUT.json]: the Mendix CLI (the `mendix` command, "HAM") with the arguments of mx10.sh
# and the output lines of `mx check`, so checkdiff.py, stepcheck.py and the error counts read it as they read mx check.
#   Why: mx check reports one layer at a time. Field pilot, app 2 after its module updates: mx check said 1 error, HAM said
#   all 11 at once; the other 10 showed in mx check only after the first was repaired.
#   It is a list to work from, never the verdict: the run goes on only when Mendix's own mx check says 0 errors. HAM can use
#   another code for the same error (a nanoflow that is gone: CE7710, in mx check CE1613), so never compare the two by code.
#   Neither check sees a removed Java call or an empty layout block.
#   The project is opened read only and its cache is left alone. The Marketplace key is not passed on (the check needs none).
# Binary: MENDIX_BIN, else `mendix` on PATH, else ~/.local/bin/mendix. Tested with 0.9.0-beta. Nothing is downloaded here.
# ham.sh <ver> [mx] update-widgets <App.mpr>             the widgets of every page to the packages in widgets/
# ham.sh <ver> [mx] rename-design-properties <App.mpr>   design properties and options the theme renamed
# ham.sh <ver> grant-roles <App.mpr> <GRANTS>            GRANTS: one "user role<TAB>Module.Role" a line (repair/modroles.py --grants)
# ham.sh <ver> replace-module <App.mpr> <PACKAGE.mpk> <MODULE> <MODULE VERSION>   the module becomes the package, changes of the app
#   in it are LOST without a word: call bin/hamupdate.py, which compares first. The app must say the new version afterwards.
# ham.sh <ver> run-script <App.mpr> <FILE.scm>   a script another tool of this toolkit wrote (bin/hamback.py); it saves the app itself
#   These write the app. The storage format stays what it was: the Mendix CLI saves every app as MPR v2 (one file per unit), so
#   an MPR v1 app is written back as v1 afterwards. grant-roles reads the model again and fails when a role is not there.
#   Its backup folder .mendix-cache/ is kept out of the app's Git repository through .git/info/exclude.
# Convert and build have no HAM version on purpose: Mendix's own mx convert and mxbuild do them without mxcli, a field trial of
# HAM's convert gave the same 38 errors in more time, and HAM's build makes another package than the start scripts read.
# Any other command: it says so and stops.
# Exit: 0 = 0 errors / done, 1 = errors listed, 3 = no Mendix CLI, 64 = no HAM version of this command, 2 = usage,
#   4 = it did not finish: a check has no "The app contains:" line then (never "0 errors"); a repair may have written, so undo it.
set -u
here=$(cd "$(dirname "$0")" && pwd)
usage() { echo "usage: ham.sh <ver> [mx] check <App.mpr> [-j OUT.json] | update-widgets <App.mpr> | rename-design-properties <App.mpr> | grant-roles <App.mpr> <GRANTS> | replace-module <App.mpr> <PACKAGE.mpk> <MODULE> <VERSION> | run-script <App.mpr> <FILE.scm>" >&2; exit 2; }
[ $# -ge 2 ] || usage
ver=$1; shift
[ "$1" != mx ] || shift
cmd=${1:-}; [ -n "$cmd" ] || usage; shift
case $cmd in check|update-widgets|rename-design-properties|grant-roles|replace-module|run-script) ;; *) false ;; esac || { echo "ham.sh: '$cmd' has no HAM version in this toolkit yet (UPG_CLI=ham): not run, and nothing else was used instead" >&2; exit 64; }
mpr=${1:-}; [ -n "$mpr" ] || usage; shift
json="" grants=""
if [ "$cmd" = grant-roles ]; then grants=${1:-}; [ -s "$grants" ] || usage; shift; fi
scm=""; if [ "$cmd" = run-script ]; then scm=${1:-}; [ -s "$scm" ] || usage; shift; fi
if [ "$cmd" = replace-module ]; then
  mpk=${1:-}; mod=${2:-}; mver=${3:-}; [ -s "$mpk" ] && [ -n "$mver" ] || usage; shift 3
  case $mod in *[!A-Za-z0-9_]*|"") usage ;; esac; case $mver in *[!A-Za-z0-9._+-]*) usage ;; esac; case $mpk in *[\"\\]*) usage ;; esac
  mpk=$(cd "$(dirname "$mpk")" && pwd)/$(basename "$mpk")
fi
if [ "$cmd" = check ] && [ "${1:-}" = -j ]; then json=${2:-}; [ -n "$json" ] || usage; shift 2; fi
[ $# = 0 ] || usage
[ -f "$mpr" ] || { echo "ham.sh: $mpr: no such file" >&2; exit 2; }
bin=${MENDIX_BIN:-$(command -v mendix 2> /dev/null || true)}
[ -n "$bin" ] || bin=$HOME/.local/bin/mendix
[ -x "$bin" ] || { echo "ham.sh: no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)" >&2; exit 3; }
t=$(mktemp -d "${TMPDIR:-/tmp}/ham.XXXXXX") || exit 4
trap 'rm -rf "$t"' EXIT
if [ "$cmd" != check ]; then
  app=$(cd "$(dirname "$mpr")" && pwd)
  v2() { [ -n "$(find "$app/mprcontents" -name '*.mxunit' -print -quit 2> /dev/null)" ]; }
  run() { env -u MENDIX_PAT DENO_NO_UPDATE_CHECK=1 NO_COLOR=1 "$bin" "$@"; }
  stop() { echo "ham.sh: $cmd did not finish: $1" >&2; exit 4; }
  ex=$(git -C "$app" rev-parse --git-path info/exclude 2> /dev/null) && case $ex in /*) ;; *) ex=$app/$ex ;; esac
  [ -z "$ex" ] || grep -qxF '.mendix-cache/' "$ex" 2> /dev/null || { mkdir -p "$(dirname "$ex")"; echo '.mendix-cache/' >> "$ex"; }
  was=v1; ! v2 || was=v2
  made() { python3 -c 'import sqlite3, sys; print(sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True).execute("select _ProductVersion from _MetaData").fetchone()[0])' "$mpr"; }
  if [ "$cmd" = replace-module ]; then
    from=$(made) || stop "the app's Mendix version could not be read"
    case $from in [0-9].*|10.*) echo "ham.sh: the app is on Mendix $from and the Mendix CLI writes no app below 11: update $mod after the convert. Nothing changed" >&2; exit 64 ;; esac
  fi
  if [ "$cmd" = grant-roles ] || [ "$cmd" = replace-module ] || [ "$cmd" = run-script ]; then
    if [ "$cmd" = run-script ]; then cp "$scm" "$t/do.scm"
    elif [ "$cmd" = grant-roles ]; then python3 "$here/hamgrants.py" script "$grants" > "$t/do.scm" || exit 2
    else printf '(import (scheme base) (mendix))\n(import-module! "%s" (quote replace) (quote (as |%s|)) (quote (marketplace (version "%s"))))\n(save!)\n' "$mpk" "$mod" "$mver" > "$t/do.scm"; fi
    if [ $was = v1 ]; then   # the Mendix CLI refuses a write to an app it has never saved; this save makes it v2, undone below
      printf '(import (scheme base) (mendix))\n(save!)\n' > "$t/save.scm"; run script run "$mpr" "$t/save.scm" || stop "the first save failed"
    fi
    run script run "$mpr" "$t/do.scm" || stop "the script failed (exit $?)"
  else run legacy "$cmd" "$mpr" || stop "exit $?"; fi
  if [ $was = v1 ] && v2; then run legacy apply-mpr-format-v1 "$mpr" || stop "the app is MPR v2 now and could not be written back as v1"; fi
  now=v1; ! v2 || now=v2; [ $now = $was ] || stop "the storage format went from MPR $was to $now"
  [ "$cmd" != grant-roles ] || python3 "$here/hamgrants.py" verify "$grants" "$mpr" || stop "the roles are not all in the model"
  if [ "$cmd" = replace-module ]; then
    [ "$(made)" = "$from" ] || stop "the app went from Mendix $from to $(made)"
    python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import localedits as l; m = {x["name"]: x["version"] for x in l.modules(sys.argv[2])}; sys.exit(m.get(sys.argv[3]) != sys.argv[4])' \
      "$here" "$mpr" "$mod" "$mver" || stop "the app does not say that $mod is on $mver"
  fi
  echo "ham.sh: $cmd done (MPR $was)"; exit 0
fi
rc=0
env -u MENDIX_PAT DENO_NO_UPDATE_CHECK=1 NO_COLOR=1 "$bin" app check "$mpr" --read-only-cache --no-settings -j "$t/check.json" > "$t/out" 2>&1 || rc=$?
case $rc in
  0|1) ;;
  *) echo "ham.sh: the Mendix CLI check of a Mendix $ver app did not finish (exit $rc):"; tail -n 20 "$t/out"; exit 4 ;;
esac
python3 "$here/hamcheck.py" "$t/check.json" "$rc" || exit 4
[ -z "$json" ] || cp "$t/check.json" "$json" || exit 4
exit $rc
