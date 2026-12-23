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
# Any other command (convert, mxbuild, update-widgets, ...) has no HAM version in the toolkit yet: it says so and stops.
# Exit: 0 = 0 errors, 1 = errors listed, 3 = no Mendix CLI, 64 = no HAM version of this command yet, 2 = usage,
#   4 = the check did not finish: there is no "The app contains:" line then, and that is never "0 errors".
set -u
here=$(cd "$(dirname "$0")" && pwd)
usage() { echo "usage: ham.sh <ver> [mx] check <App.mpr> [-j OUT.json]" >&2; exit 2; }
[ $# -ge 2 ] || usage
ver=$1; shift
[ "$1" != mx ] || shift
cmd=${1:-}; [ -n "$cmd" ] || usage; shift
[ "$cmd" = check ] || { echo "ham.sh: '$cmd' has no HAM version in this toolkit yet (UPG_CLI=ham): not run, and nothing else was used instead" >&2; exit 64; }
mpr=${1:-}; [ -n "$mpr" ] || usage; shift
json=""
if [ "${1:-}" = -j ]; then json=${2:-}; [ -n "$json" ] || usage; shift 2; fi
[ $# = 0 ] || usage
[ -f "$mpr" ] || { echo "ham.sh: $mpr: no such file" >&2; exit 2; }
bin=${MENDIX_BIN:-$(command -v mendix 2> /dev/null || true)}
[ -n "$bin" ] || bin=$HOME/.local/bin/mendix
[ -x "$bin" ] || { echo "ham.sh: no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)" >&2; exit 3; }
t=$(mktemp -d "${TMPDIR:-/tmp}/ham.XXXXXX") || exit 4
trap 'rm -rf "$t"' EXIT
rc=0
env -u MENDIX_PAT DENO_NO_UPDATE_CHECK=1 NO_COLOR=1 "$bin" app check "$mpr" --read-only-cache --no-settings -j "$t/check.json" > "$t/out" 2>&1 || rc=$?
case $rc in
  0|1) ;;
  *) echo "ham.sh: the Mendix CLI check of a Mendix $ver app did not finish (exit $rc):"; tail -n 20 "$t/out"; exit 4 ;;
esac
python3 "$here/hamcheck.py" "$t/check.json" "$rc" || exit 4
[ -z "$json" ] || cp "$t/check.json" "$json" || exit 4
exit $rc
