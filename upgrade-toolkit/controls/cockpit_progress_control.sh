#!/bin/bash
# cockpit_progress_control.sh CASE: what the cockpit says about the progress of a run (bin/cockpitprogress.py), read from the page itself,
# on a made-up run stopped in step 4 of 14. Every case reads the page cockpitpage.py wrote, so it also runs (and fails) on a toolkit without the block.
#   shape VIEW     one state of the run (the cases below): the text of the block, where it stands on the page, and "predicts", which is
#                  whether the block says anything about approval, a person being needed or nobody being needed, a deploy or time left
#   totals         every state of "shape": the steps done and skipped in the strip and in the status sentence are the same numbers
#   live           a step finishes while the server runs: the served page before and after, and the stamp it carries
#   click          the same in a browser: 390 and 1280 wide, what is visible without scrolling, tap targets, and the page left open
#   livestop       a page left open while the run goes from a running step to a stop for a person, written again before the tab first asks for the
#                  stamp: every state the reader sees (steps done in the strip and in the status, Now, Do this now), looked at ten times a second
set -u
here=$(cd "$(dirname "$0")" && pwd); B=${UPG_CTL_BIN:-$(cd "$here/.." && pwd)/bin}
T=${TMPDIR:-/tmp}; T=${T%/}/cockpit-prog.$$; sp=""; trap '[ -z "$sp" ] || kill $sp 2> /dev/null; rm -rf "$T"' EXIT
W=$T/ShopDemo/work; mkdir -p "$W/state" "$W/logs"; : > "$W/original.mpr"
now=$(date +%s)
iso() { python3 -c 'import datetime, sys; print(datetime.datetime.fromtimestamp(int(sys.argv[1]), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))' "$1"; }
# row STEP FROM TO EXIT: a row of the step timing, FROM and TO in seconds ago; exit 0 also writes the done marker
row() { printf '%s\t%s\t%s\t%s\n' "$1" "$(iso $((now - $2)))" "$(iso $((now - $3)))" "$4" >> "$W/state/timing.tsv"; [ "$4" != 0 ] || iso $((now - $3)) > "$W/state/$1.done"; }
printf 'step\tstart_utc\tend_utc\texit\n' > "$W/state/timing.tsv"
row fetch 1500 1495 0; row triage 1490 1430 13; row triage 1000 940 0; row baseline 930 240 0
printf '11 4.8.0 Alpha   # was 4.3.3\n12 2.5.0 Beta\n13 3.1.0 Gamma\n# NOT PICKED Delta: no version\n' > "$W/plan.txt"
echo '[{"name":"Alpha","version":"4.3.3","ui":[{"a":1}]},{"name":"Beta","version":"2.0.0","ui":[]}]' > "$W/localedits.json"
echo '{"db":{"entities":{"Shop.Item":1200,"Shop.Order":340,"Shop.Customer":61,"Shop.Planned":null}}}' > "$W/before.json"
run_() { printf '%s\t%s\t%s\n' "$1" "$((now - $2))" "$$" > "$W/state/running"; }
jp() { printf '{"label": "before", "done": 2, "total": 4, "left_min": 7, "started": %s, "updated": %s, "finished": false}' "$1" "$1" > "$W/state/journeys-progress.json"; }
walked() { echo '{"totals": {"PASS": 15, "FAIL": 0, "INVALID": 0, "SKIPPED": 1}}' > "$W/smoke-before.json"; }
# rest FIRST...: these steps passed, each in ten seconds
rest() { local i=200 s; for s in "$@"; do row "$s" $i $((i - 10)) 0; i=$((i - 12)); done; }
later="propose convert update build after afterwalk journeys"
ck() { python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" "$@" > /dev/null; }
text() { python3 - "$T/out.html" <<'PY'
import html, re, sys
h = open(sys.argv[1], encoding="utf-8").read(); body = h[h.index('<div class="wrap">'):h.index("const D=")]
line = lambda x: " | ".join(t.strip() for t in html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"</?(?:b|strong|time|span|i)\b[^>]*>", "", x))).splitlines() if t.strip())
print("steps: " + " ".join(re.findall(r'class="pt (\w+)"', body)))
m = re.search(r'<div class="ph">(.*?)</div>', body, re.S); print("head: " + (line(re.sub("<span>", "\n", m.group(1))) if m else "nothing"))
for k in ("done", "now", "next"):
    m = re.search(r'<div class="p%s" data-part="%s"[^>]*>(.*?)</div>' % (k, k), body, re.S)
    print(f"{k}: " + (line(m.group(1)) if m else "not on the page"))
m = re.search(r'id="pd-triage"[^>]*>(.*?)</div>', body, re.S); print("tap triage: " + (line(m.group(1)) if m else "nothing"))
for k in ("propose", "convert", "heal", "gate"):
    m = re.search(r'id="pd-%s"[^>]*>(.*?)</div>' % k, body, re.S); print(f"tap {k}: " + (line(m.group(1)) if m else "nothing"))
m = re.search(r'id="prog".*?</section>', body, re.S)
bad = re.findall(r"(?i)needs? (?:you|a person)|nobody|no one|nothing needed|approv\w*|sign\w*|unless|deploy|(?:min|minute) left|time left|expected duration", line(m.group(0)) if m else "")
print("predicts: " + (("yes " + ", ".join(bad)) if bad else "no" if m else "no block"))
m = re.search(r'<p class="status">(.*?)</p>', body, re.S); print("status: " + (line(m.group(1)) if m else "nothing"))
n = re.search(r"(\d+) of 14 steps done(?:, (\d+) skipped)?", m.group(1) if m else ""); tiles = lambda k: len(re.findall(f'"pt {k}"', body))
print(f"totals: strip done {tiles('done')} skipped {tiles('skipped')}, status " + (f"done {n.group(1)} skipped {n.group(2) or 0}" if n else "counts checks"))
at = {n: body.find(t) for n, t in (("progress", 'id="prog"'), ("broken", "Broken for your users"), ("act", "Do this now</b>"))}
print("order: " + " ".join(sorted((n for n in at if at[n] >= 0), key=at.get)))
print("act minutes: " + (re.search(r"This step (?:has run|just)[^/]*", line(body)) or [""])[0].replace(" | ", " ")[:40])
print("just started: " + ("yes" if re.search("just started", h, re.I) else "no"))
PY
}
page() { python3 "$B/cockpitpage.py" --work "$W" --out "$T/srv/COCKPIT-view.html" --standalone --live > /dev/null; }   # the pipeline writes it at the start and the end of every step
serve() { mkdir -p "$T/srv"; echo "$W" > "$T/srv/.cockpit-work"; page
  python3 "$B/cockpitserve.py" --dir "$T/srv" --idle-exit 90 > /dev/null 2>&1 & sp=$!
  for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/srv/.cockpit-port" ] && break; sleep 0.3; done; u=http://127.0.0.1:$(cat "$T/srv/.cockpit-port"); }
# the running step ends as the pipeline ends it: no "running", its timing row, its done marker; the next step starts
finish4() { rm -f "$W/state/running"; walked; row basewalk 240 0 0; run_ propose 0; }
waits5() { cp "$here/fixtures/cockpit/run/work/PROPOSAL.md" "$here/fixtures/cockpit/run/work/DECISIONS.md" "$W/"
  printf '# NEEDS JUDGMENT: step propose, exit 14\n\nwork: x\n\n## The plan waits for your approval (exit 14)\n\nowner: person\n' > "$W/NEEDS-JUDGMENT.md"; }
stop5() { rm -f "$W/state/running"; walked; row basewalk 240 5 0; row propose 4 1 14; waits5; }
# onGo CHANGE: when the browser says go, the run changes and the page is written; "went" tells the browser so
onGo() { for _ in $(seq 1 300); do [ -e "$T/go" ] && { "$1"; page; : > "$T/go.went"; break; }; kill -0 $np 2> /dev/null || break; sleep 0.2; done; }
case ${1:-} in
  shape)
    case ${2:-} in
      running) run_ basewalk 245; jp $((now - 30)); printf 'progress: 2 of 4 user paths done, about 7 min left\n' > "$W/logs/basewalk.log" ;;
      countover) run_ basewalk 245; jp $((now - 30)); sed -i.b 's/"finished": false/"finished": true/' "$W/state/journeys-progress.json" ;;   # the "running" shape with only the finished flag changed
      # the real line proposal.py leaves in the step's log
      signlog) walked; row basewalk 240 30 0; run_ propose 20; printf '+ python3 /x/bin/proposal.py --work w\nproposal awaits sign-off: PROPOSAL.md (12 done by the toolkit, 5 to decide, 3 for a person)\n' > "$W/logs/propose.log" ;;
      otherwalk) run_ propose 30; walked; row basewalk 240 30 0; jp $((now - 30)) ;;   # that walk again, never marked finished: it is not the plan's
      # everything a run can hold about approvals: signed and paused, unattended, and an environment of an earlier launch
      approval) printf 'UPG_INTERVIEW_MODE=auto\n' > "$W/state/env"; printf 'Interview mode: auto\n' > "$W/interview-mode.txt"
        printf '# Proposal\n\n## 6. Sign-off\n\nSigned-off: A Person 2026-01-02\nStatus: PAUSED budget\n' > "$W/PROPOSAL.md"; run_ basewalk 245 ;;
      # steps the run's notes call off: they did nothing. The REST replay has no tile, so it is not counted either way
      off) walked; rest basewalk $later heal apidirect diff
        printf 'convert: project already at 11.18.0, convert skipped\nheal: heal is off (UPG_HEAL=0): failing rows go to the gate unclassified\napidirect: apidirect is off (UPG_APIDIRECT=0, or no original.mpr / stand-in inventory)\n' > "$W/state/notes.txt"; run_ gate 30 ;;
      offlog) walked; rest basewalk $later heal; printf 'heal is off (UPG_HEAL=0): failing rows go to the gate unclassified\n' > "$W/logs/heal.log"; run_ diff 30 ;;
      offbefore) walked; rest basewalk $later heal; printf 'heal: heal is off (UPG_HEAL=0): failing rows go to the gate unclassified\n' > "$W/state/notes.txt"   # an earlier attempt; the last one ran
        echo '{"rows": [{"class": "startup-noise"}]}' > "$W/heal.json"; printf '+ python3 heal.py plan\n' > "$W/logs/heal.log"; run_ diff 30 ;;
      # --from diff after heal stopped: nothing recorded a skip, so heal is not done
      passedover) walked; rest basewalk $later; row heal 102 101 4; rest diff gate ;;
      rebuilt) walked; rest basewalk $later heal apidirect diff gate; run_ build 20 ;;   # --only build: every later step is done
      repaused) walked; rest basewalk $later heal apidirect diff; printf '# NEEDS JUDGMENT: step diff, exit 12\n\nwork: x\n' > "$W/NEEDS-JUDGMENT.md" ;;   # stopped at a step an earlier try had finished
      # questions of the plan wait in the "Do this now" card, after a build that failed and with nothing running
      failedasks|idleasks) walked; rest basewalk propose; cp "$here/fixtures/cockpit/run/work/PROPOSAL.md" "$here/fixtures/cockpit/run/work/DECISIONS.md" "$W/"
        [ "$2" = idleasks ] || { rest convert update; row build 90 60 4; } ;;
      rung1done) printf '{"route": ["9.24.23.1", "10.24.0.1", "11.18.0.1"]}\n' > "$W/ladder.json"; walked; rest basewalk $later heal apidirect diff gate ;;   # only the route names version 2
      # an auto run that went past two stops and ended: parked.py writes the one stop file, as park_finish in upgrade-pipeline.sh does
      parked|parkedpart) walked; [ "$2" != parked ] || later="$later heal apidirect diff gate"; rest basewalk $later
        [ "$2" != parked ] || printf 'Overall: **PASS** (exit 0)\nProgress: 10 of 10 checks closed (100%%). 0 with REGRESSIONS to fix, 0 need a decision, 0 not measured yet.\n' > "$W/gate-summary.md"
        mkdir -p "$W/parked"; for s in build journeys; do printf '<!-- park exit 13 step %s -->\n## A choice at %s (exit 13)\n\nKeep or replace?\n' $s $s > "$W/parked/$s.md"; done
        python3 "$B/parked.py" report --work "$W" --steps "fetch triage baseline basewalk propose convert update build after afterwalk journeys heal apidirect diff gate" | sed '$d' > "$W/NEEDS-JUDGMENT.md" ;;
      # version 2 of 2 has done all its steps and was cut off before the one stop file: the answer missing is of version 1
      rung2parked) printf '{"route": ["9.24.23.1", "10.24.0.1", "11.18.0.1"]}\n' > "$W/ladder.json"; mkdir -p "$W/parked" "$W/rung2/state" "$W/rung2/logs"
        printf '<!-- park exit 13 step build -->\n## A choice at build (exit 13)\n\nKeep or replace?\n' > "$W/parked/build.md"; W=$W/rung2
        for s in fetch triage baseline basewalk propose convert update build after afterwalk journeys heal apidirect diff gate; do iso $((now - 60)) > "$W/state/$s.done"; done ;;
      lastparked) walked; rest basewalk $later heal apidirect diff
        mkdir -p "$W/parked"; printf '<!-- park exit 13 step build -->\n## A choice at build (exit 13)\n' > "$W/parked/build.md"; run_ gate 30 ;;
      norecord) rm "$W/plan.txt" "$W/localedits.json" "$W/before.json" "$W/state/timing.tsv"; run_ basewalk 20 ;;   # nothing recorded: nothing claimed
      stale) run_ basewalk 245; jp $((now - 900)) ;;   # the count belongs to an earlier step
      broken) printf '[1, "x"' > "$W/localedits.json"; echo '{"db": {"entities": {"a": "x"}}}' > "$W/before.json"; echo '[]' > "$W/state/journeys-progress.json"; printf 'odd\n' > "$W/plan.txt"; run_ basewalk 245 ;;
      rung2) printf '{"route": ["9.24.23.1", "10.24.0.1", "11.18.0.1"]}\n' > "$W/ladder.json"; mkdir -p "$W/rung2/state" "$W/rung2/logs"; W=$W/rung2
        echo 2026-01-01T09:00:00Z > "$W/state/fetch.done"; run_ triage 245 ;;
      waiting) walked; row basewalk 240 120 0; row propose 110 100 14; waits5 ;;
      failed) walked; row basewalk 240 200 0; row propose 190 180 0; row convert 170 150 0; row update 150 100 0; row build 90 60 4; printf 'build\tupgrade-pipeline.sh --work w --from build\n' > "$W/state/failed-rerun.txt"
        printf 'Gamma kept: edits\n' > "$W/kept.txt"; printf 'CONVERTED 10.24.0 -> 11.18.0\n  3 errors, 1 warnings, 0 deprecations\n' > "$W/convertcheck.out" ;;
      finished) walked; rest basewalk $later heal apidirect diff gate
        printf 'Overall: **PASS** (exit 0)\nProgress: 10 of 10 checks closed (100%%). 0 with REGRESSIONS to fix, 0 need a decision, 0 not measured yet.\n' > "$W/gate-summary.md" ;;
      *) echo "usage: $0 shape VIEW"; exit 2 ;;
    esac
    ck; text ;;
  totals) n=0; for v in $(sed -n '/^  shape)$/,/^    esac$/p' "$0" | sed -n 's/^      \([a-z0-9|]*\)) .*/\1/p' | tr '|' ' '); do
      l=$(bash "$0" shape "$v" | grep '^totals: '); n=$((n + 1))
      case $l in *", status counts checks") ;; *) [ "$(echo "$l" | sed 's/.*strip \(.*\), status .*/\1/')" = "$(echo "$l" | sed 's/.*status //')" ] || echo "DIFFERENT $v: $l" ;; esac
    done; echo "states compared: $n" ;;
  live) run_ basewalk 245; jp $((now - 30)); serve
    say() { curl -s "$u/" > "$T/out.html"; text | grep '^done\|^now' | paste -sd'|' - | sed "s/^/$1: /"
      python3 -c 'import re, sys; m = re.search(r"UPG_STAMP=\"(\d+)\"", open(sys.argv[1], encoding="utf-8").read()); print(sys.argv[2] + " stamp in the page: " + ("the one served" if m and m.group(1) == sys.argv[3] else "no"))' "$T/out.html" "$1" "$(curl -s "$u/stamp")"; }
    say before; echo "count in /status: $(curl -s "$u/status" | python3 -c 'import json, sys; print(json.load(sys.stdin).get("count"))')"; finish4; page; say after ;;
  click) run_ basewalk 245; jp $((now - 30)); serve
    node "$here/cockpit_progress.js" "$u/" "$T/go" "${2:-}" & np=$!; onGo finish4; wait $np ;;
  livestop) run_ basewalk 245; jp $((now - 30)); serve
    node "$here/cockpit_progress.js" "$u/" "$T/go" stop & np=$!; onGo stop5; wait $np ;;
  *) echo "usage: $0 shape VIEW | totals | live | click [DIR] | livestop"; exit 2 ;;
esac
