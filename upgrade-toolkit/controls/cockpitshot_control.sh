#!/bin/bash
# cockpitshot_control.sh copy|nobrowser|nopage|shot: bin/cockpitshot.js on the page of the build stop of the 11.18 field run's shape.
set -u
B=$(cd "$(dirname "$0")/.." && pwd)/bin; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; W=$T/w; mkdir -p "$W/state"
unset UPG_COCKPIT_OUT
[ "$1" = nopage ] || python3 "$B/cockpitpage.py" --work "$W" --out "$W/COCKPIT.html" --standalone > /dev/null || exit 1
run() { node "$B/cockpitshot.js" --work "$W" --to "$T/to" "$@"; echo "exit $?"; }
case "$1" in
  copy) run; sed -i.b 's/"generated": *"[^"]*"/"generated": "2020-01-01T00:00:00Z"/' "$W/COCKPIT.html"; run   # rewritten at another time only
        echo '<!-- a new finding -->' >> "$W/COCKPIT.html"; run | sed 's/^/changed: /' ;;
  nobrowser) PW_EXECUTABLE=$T/none PLAYWRIGHT_DIR=${PLAYWRIGHT_DIR:-$T/none} run --shot; echo "picture file: $([ -f "$T/to/COCKPIT.png" ] && echo yes || echo no)" ;;
  nopage) run --shot ;;
  shot) out=$(run --shot); echo "$out"
        case "$out" in *'no picture (playwright not found'*|*"executable doesn't exist"*|*"Executable doesn't exist"*) echo "SKIP no browser on this machine"; exit 0 ;; esac
        python3 -c 'import struct,sys; print("width:", struct.unpack(">I", open(sys.argv[1], "rb").read(24)[16:20])[0])' "$T/to/COCKPIT.png" ;;
esac
