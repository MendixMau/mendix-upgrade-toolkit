#!/bin/bash
# cockpitshot_control.sh copy|clock|nobrowser|nopage|shot: bin/cockpitshot.js on the page of the build stop of the 11.18 field run's shape.
set -u
B=$(cd "$(dirname "$0")/.." && pwd)/bin; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; W=$T/w; mkdir -p "$W/state"
unset UPG_COCKPIT_OUT
[ "$1" = nopage ] || python3 "$B/cockpitpage.py" --work "$W" --out "$W/COCKPIT.html" --standalone > /dev/null || exit 1
run() { node "$B/cockpitshot.js" --work "$W" --to "$T/to" "$@"; echo "exit $?"; }
case "$1" in
  copy) run; sed -i.b 's/"generated": *"[^"]*"/"generated": "2020-01-01T00:00:00Z"/' "$W/COCKPIT.html"; run   # rewritten at another time only
        echo '<!-- a new finding -->' >> "$W/COCKPIT.html"; run | sed 's/^/changed: /' ;;
  clock) cp "$(dirname "$0")/fixtures/cockpit/build-stop/timing.tsv" "$W/state/"   # the run's own timing file, read at two moments of the wait
        printf '# NEEDS JUDGMENT: step update, exit 13\n\n## x (exit 13)\n\nowner: person\nquestion: Go on?\noption: y|Yes|Goes on\noption: n|No|Stops\n' > "$W/NEEDS-JUDGMENT.md"
        page() { python3 - "$B" "$W" "$1" <<'PY'
import sys, datetime; sys.path.insert(0, sys.argv[1]); import cockpitpage as c
f, at = c.run_clock, datetime.datetime.fromisoformat(sys.argv[3])
c.run_clock = lambda work, run=None, stopped=None, now=None: f(work, run, stopped, at)
sys.argv = ["cockpitpage.py", "--work", sys.argv[2], "--out", sys.argv[2] + "/COCKPIT.html", "--standalone"]; c.main()
PY
          grep -oE '[^·]*waiting for you' "$W/COCKPIT.html" | head -1 | sed 's/^/header:/'; }
        page 2026-12-22T02:50:00; run; page 2026-12-22T04:20:00; run ;;
  nobrowser) PW_EXECUTABLE=$T/none PLAYWRIGHT_DIR=${PLAYWRIGHT_DIR:-$T/none} run --shot; echo "picture file: $([ -f "$T/to/COCKPIT.png" ] && echo yes || echo no)" ;;
  nopage) run --shot ;;
  shot) out=$(run --shot); echo "$out"
        case "$out" in *'no picture (playwright not found'*|*"executable doesn't exist"*|*"Executable doesn't exist"*) echo "SKIP no browser on this machine"; exit 0 ;; esac
        python3 -c 'import struct,sys; print("width:", struct.unpack(">I", open(sys.argv[1], "rb").read(24)[16:20])[0])' "$T/to/COCKPIT.png" ;;
esac
