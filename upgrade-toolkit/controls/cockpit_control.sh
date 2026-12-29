#!/bin/bash
# cockpit_control.sh CASE: controls for bin/cockpitpage.py and bin/decisions.py on fixtures/cockpit (a made-up shop app).
# Builds a throwaway copy with an app git repo, then runs one case and prints what it saw.
set -u
here=$(cd "$(dirname "$0")" && pwd); B=$(cd "$here/.." && pwd)/bin
case_=$1; T=${TMPDIR:-/tmp}; T=${T%/}/cockpit-ctl.$$; trap 'rm -rf "$T"' EXIT
mkdir -p "$T"; cp -R "$here/fixtures/cockpit/run" "$T/run"; W=$T/run/work
mkdir -p "$T/run/app"; (cd "$T/run/app" && git init -q && git config user.email t@t && git config user.name t \
  && for m in "original" "step: Widgetpack 2.0.0 (stepupdate, idcheck PASS)" "convert 11.1.0" "repair D2: remove the feedback button (VISIBLE UI change)" "build: regenerated stubs"; do
       echo "$m" >> f.txt; git add f.txt; git commit -q -m "$m"; done)
HASH=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
cnt() { grep -c "$@" || true; }
# ovl: the walk result behind the two overlay regressions (a step and a message each), and the id of their question
ovl() { python3 - "$W" <<'PY'
import json, os, sys
d = os.path.join(sys.argv[1], "e2e-after", "after"); os.makedirs(d, exist_ok=True)
json.dump({"journeys": {f"act-Shop.Home.{b}Button": {"verdict": "FAIL", "not_pass": [f"FAIL click .mx-name-{b}Button: covered by .mx-underlay"], "windows": [{"n": 1, "ok": False}]}
                        for b in ("menu", "logout")}}, open(os.path.join(d, "summary.json"), "w"))
PY
  OV=$(dec pending | grep -oE '^regression:overlay[^ ]*'); }
# BSD sed (macOS) takes the script after a bare -i as the backup suffix: 5 cockpit controls FAILed on every Mac (2026-11-19)
sedi() { sed -i.sedi "$1" "$2" && rm -f "$2.sedi"; }
ck() { python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html"; }
dec() { python3 "$B/decisions.py" "$@" --work "$W"; }
st() { python3 "$B/steps.py" "$@" --work "$W"; }
# three steps on the shop fixture: S-1 is P-1 (Gridmod), S-2 is P-2, S-3 has no P-n alias
mkst() {
  st open --topic module:Gridmod --title "Gridmod grid module" --say "A grid module has local edits." --alias P-1 >/dev/null
  st open --topic theme:Themepack --title "Themepack styles" --say "The theme package has local edits." --alias P-2 >/dev/null
  st open --topic change:overlay --title "Checkout overlay" --say "A layer covers the checkout button." >/dev/null
}
stapp() { st show "$1" --json | python3 -c 'import json,sys; a=json.load(sys.stdin)[0].get("approval") or {}; print(a.get("state","none"), "by", a.get("by","-"), "via", a.get("source","-"))'; }
nev() { grep -c "\"id\": \"$1\", \"field\": \"approval\"" "$W/steps.jsonl" || true; }
# a work folder holding only a captured stop file (stops/<name>.md, a real NEEDS-JUDGMENT.md with paths replaced): nothing else asks anything
minw() { W=$T/min/work; mkdir -p "$W"; cp "$here/fixtures/cockpit/stops/$1.md" "$W/NEEDS-JUDGMENT.md"; }
# a stop file written by the pipeline's own nj_meta / nj_add (so the format is the one the cockpit really reads)
mkstop() { W=$T/min/work; mkdir -p "$W"; NJ_TMP=$W/nj.tmp; : > "$NJ_TMP"; NJ_CODE=0; NJ_META=""
  eval "$(sed -n '/^nj_meta() {/,/^}/p;/^nj_add() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")"; eval "$1"
  { printf '# NEEDS JUDGMENT: step update, exit 13\n\nrun folder: x\nwork: x\nsource 10.24.0.1 -> target 11.12.5\nRule: ...\n\n    pipeline --from update\n'; cat "$NJ_TMP"; } > "$W/NEEDS-JUDGMENT.md"; }
# parkw [running-step]: a work folder with markers written by the real nj_park, no header file
parkw() { chkw "${1:-}"; NJ_TMP=$W/nj.tmp; : > "$NJ_TMP"; NJ_CODE=0; NJ_META=""; WORK=$W; STEP=gate; DRY=0; interview_auto() { return 0; }; say() { :; }
  eval "$(sed -n '/^nj_meta() {/,/^}/p;/^nj_add() {/,/^}/p;/^nj_park() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")"
  nj_meta info; nj_add 12 "Release impact needs a look" "x"; nj_park; nj_meta info; nj_add 13 "Kept modules" "y"; nj_park; rm -f "$NJ_TMP"
  ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p'; }
# the plan cell label and the ask flag of one step row, as the page model builds them
plan_cell() { python3 - "$B" "$W" "$1" <<'PY3'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage, cockpitmatrix
w = sys.argv[2]; M = cockpitmatrix.build(w, cockpitpage.build_model(w))
r = next(r for r in M["rows"] if r["id"] == sys.argv[3])
print(r["cells"]["plan"]["l"], "| ask:", r["ask"])
PY3
}
cards() { echo "cards: $(grep -o 'data-q="q[0-9]*"' "$T/out.html" | sort -u | wc -l | tr -d ' ')"; }
# a copy of a real unattended run (fixtures/cockpit/chk-unattended: plan with 19 choices taken at the recommendation, two modules held):
# chkw [running-step]: the markers of a run that finished everything up to the new app's page walk, optionally with a step running
chkw() { W=$T/chk/work; mkdir -p "$W/state" "$W/logs"; for f in PROPOSAL.md DECISIONS.md localedits.md edit-routes.json; do cp "$here/fixtures/cockpit/chk-unattended/$f" "$W/"; done
  cp "$here/fixtures/cockpit/chk-unattended/timing.tsv" "$W/state/timing.tsv"; for s in fetch triage baseline basewalk propose convert update build after; do echo done > "$W/state/$s.done"; done
  [ -z "${1:-}" ] || printf '%s\t%s\t%s\n' "$1" "$(( $(date +%s) - 120 ))" "$$" > "$W/state/running"; }
# the second rung of a two-rung run: the first rung's gate summary (a real one, fixtures/cockpit/tlt-rung1) at the top of the run, the page of <run>/rung2
r2w() { local B2=$T/r2/work; mkdir -p "$B2/rung2/state"; W=$B2/rung2; cp "$here/fixtures/cockpit/tlt-rung1/gate-summary.md" "$B2/gate-summary.md"
  printf '{"route": ["9.24.23.37735", "10.24.0.73019", "11.12.5"]}\n' > "$B2/ladder.json"
  for s in fetch triage baseline basewalk propose convert update build after; do echo done > "$W/state/$s.done"; done
  printf 'afterwalk\t%s\t%s\n' "$(( $(date +%s) - 120 ))" "$$" > "$W/state/running"; }
# the brief on top of the page (cockpit clarity): its text, one element per line. While something waits for a person the page draws it in two
# parts (that card first, the progress of the run, then the rest); this reads both in one fixed order: status, broken, not measured, do this now, who
brief_text() { python3 - "$T/out.html" <<'PY'
import html, re, sys
h = open(sys.argv[1]).read()
b = re.findall(r'<section class="brief".*?</section>', h, re.S)
if len(b) == 2:
    bl = re.search(r'<div class="bl">.*?</div></div>\n', b[1], re.S).group(0)
    b = [b[0].replace('<div class="act', bl + '<div class="act', 1), b[1].replace(bl, "")]
b = "\n".join(b)
b = re.sub(r'</(p|div|b|span|li|summary|button)>', '\n', b)
print(html.unescape("\n".join(x.strip() for x in re.sub(r'<[^>]+>', '', b).splitlines() if x.strip())))
PY
}
# term-brief: every field of `brief.py --json` (cut to what the terminal shows: whole sentences) is a substring of the page's brief text
termcmp() { python3 "$B/brief.py" --work "$W" > "$T/b.out"; python3 - "$T/b.json" "$T/b.txt" "$T/b.out" <<'PY'
import json, re, sys
f = json.load(open(sys.argv[1])); page = " ".join(open(sys.argv[2]).read().split())
miss = [k for k in ("status", "broken", "unmeasured", "who") if " ".join(f[k].split()) not in page]
act = " ".join(f["act_parts"]); miss += [] if " ".join(act.split()) in page or all(" ".join(x.split()) in page for x in f["act_parts"]) else ["act"]
print(f"fields on the page: {5 - len(miss)} of 5" + (f" | not on the page: {', '.join(miss)}" if miss else ""))
# what the terminal really printed: each labelled paragraph above the blank line, label removed, must be on the page
paras, cur = [], []
for l in open(sys.argv[3]).read().split("\n\n")[0].splitlines():
    if l.startswith("  ") and cur: cur.append(l.strip())
    else:
        if cur: paras.append(" ".join(cur))
        cur = [l.strip()]
paras.append(" ".join(cur))
body = [re.sub(r"^(Broken for your users|Not measured yet|Do this now|Who changed what): ", "", p).removesuffix(" ...") for p in paras]
off = [b for b in body if b not in page and not all(x.rstrip(".") in page for x in re.split(r"(?<=[.!?]) ", b))]
print(f"printed paragraphs: {len(body)}, off the page: {len(off)}" + (f" | {off[0][:60]}" if off else ""))
PY
}
termsize() { python3 - "$B" "$1" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import brief
ls = brief.lines(brief.fields(sys.argv[2]))
print(f"lines: {len(ls)} widest: {max(map(len, ls))} ok: {len(ls) <= 8 and max(map(len, ls)) <= 80}")
PY
}
# lane B's final findings (cockpit clarity round 6): captured stops in fixtures/cockpit/lane-b (real files, paths replaced)
LB=$here/fixtures/cockpit/lane-b
lbw() { W=$T/lb/work; mkdir -p "$W/state" "$W/logs"; cp "$LB/$1" "$W/NEEDS-JUDGMENT.md"; }   # lbw <captured stop file>
# njrun STEP CODE SECTIONS: the pipeline's own nj_flush (extracted from upgrade-pipeline.sh) writes a stop, so state/stops.tsv is the real one
njrun() { W=$T/lb/work; mkdir -p "$W/state" "$W/logs"
  ( WORK=$W; STEP=$1; NJ_CODE=$2; RUN=x; SOURCE=a; TARGET=b; DRY=0; NJ_TMP=$T/lb/nj.tmp; mkdir -p "$T/lb"; printf '%s\n' "$3" > "$NJ_TMP"
    eval "$(sed -n '/^now_utc() {/p;/^nj_flush() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh")"; rerun_cmd() { echo rerun; }; cockpit_regen() { :; }; say() { :; }; brief_say() { :; }; nj_flush ) >/dev/null; }
sections_of() { sed -n '/^## /,$p' "$LB/$1"; }   # the captured stop's own sections, as nj_flush would have collected them
case $case_ in
  # --- lane B final findings ---
  lb-box)   lbw "$2"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p' ;;
  lb-brief) lbw "$2"; ck >/dev/null && brief_text | sed -n '1p;/^Broken/,/^Who/p'; grep -o '<div class="stopbar[^"]*"' "$T/out.html" ;;
  lb-term)  lbw "$2"; python3 "$B/brief.py" --work "$W" | sed -n '1,/^$/p' | sed -e :a -e '$!N;s/\n  / /;ta' -e 'P;D' ;;
  lb-term-size) lbw "$2"; termsize "$W" ;;
  lb-norun) lbw psop-afterwalk-stop.md; sedi '/^  REGRESSION/d' "$W/NEEDS-JUDGMENT.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p' ;;
  lb-stuck) W=$T/lb/work; shift_=0; for sec in "${@:2}"; do njrun basewalk 11 "$(sections_of $sec)"; done; ck >/dev/null && brief_text | sed -n '1p;/^Broken/,/^Who/p'; echo "stops: $(wc -l < "$W/state/stops.tsv" | tr -d ' ')" ;;
  lb-stuck-agent) W=$T/lb/work; for k in 1 2 3; do njrun build 10 "$(printf '\n## mxbuild failed (exit 1, %s ERROR at lines) (exit 10)\n\nowner: agent\n\nSummary file: build.log\n' "$k")"; done; ck >/dev/null && brief_text | sed -n '1p;/^Do this/,/^Who/p' ;;
  lb-stuck-new-cause) W=$T/lb/work; for k in 1 2; do njrun build 10 "$(printf '\n## mxbuild failed (exit 1, 7 ERROR at lines) (exit 10)\n\nowner: agent\n\nSummary file: build.log\nCE0463 in the widget\n')"; done
            njrun build 10 "$(printf '\n## mxbuild failed (exit 1, 7 ERROR at lines) (exit 10)\n\nowner: agent\n\nSummary file: build.log\nOut of memory\n')"; ck >/dev/null && brief_text | sed -n '1p;/^Do this/,/^Who/p' ;;
  lb-stuck-person) W=$T/lb/work; for k in 1 2 3; do njrun afterwalk 12 "$(sections_of psop-afterwalk-stop.md)"; done; ck >/dev/null && brief_text | sed -n '1p;/^Do this/,/^Who/p' ;;
  nw-gate|nw-screens|nw-regr|nw-rung1) # the final check with 6 paths that never ran on the old app (T34), alone, beside changed screens, beside a real regression, and as the first rung of two
        nwg() { printf 'Overall: **FAIL** (exit 1): 3 PASS.\nProgress: 3 of 5 checks closed (60%%). 0 with REGRESSIONS to fix, %s not measured yet.\n\n| # | rung | verdict | rc | one line |\n|---|---|---|---|---|\n%s\n- journeys: not measured yet: journeys: 52 PASS, 6 FAIL; 6 failing journey(s) were never run on the old app (BASELINE NOT WALKED): x\n' "$1" "${2:-}"; }
        case "$1" in nw-gate) W=$T/lb/work; mkdir -p "$W"; nwg "0 need a decision, 1" > "$W/gate-summary.md" ;;
          nw-screens) W=$T/lb/work; mkdir -p "$W"; nwg "1 need a decision, 1" "$(grep '^| 10 | screens' "$LB/chk-gate-summary.md")" > "$W/gate-summary.md" ;;
          nw-regr) W=$T/lb/work; mkdir -p "$W"; nwg "0 need a decision, 1" | sed 's/ 0 with REGRESSIONS/ 1 with REGRESSIONS/; s/^- journeys: not measured yet: /- journeys: REGRESSION: /' > "$W/gate-summary.md" ;;
          nw-rung1) r2w; nwg "0 need a decision, 1" > "$W/../gate-summary.md" ;; esac
        ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  lb-screens) W=$T/lb/work; mkdir -p "$W"; cp "$LB/chk-gate-summary.md" "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p' ;;
  lb-screens-lost) W=$T/lb/work; mkdir -p "$W"; sed 's/3 REVIEW, 0 INVALID |/3 REVIEW, 0 INVALID (2 content lost) |/;s/3 REVIEW, 0 INVALID (steps/3 REVIEW, 0 INVALID (2 content lost) (steps/' "$LB/chk-gate-summary.md" > "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p'; grep -o '3 screens changed and need a look[^"<]*' "$T/out.html" | head -3 ;;
  lb-screens-lost-unpinned) W=$T/lb/work; mkdir -p "$W"; sed 's/3 REVIEW, 0 INVALID |/3 REVIEW, 0 INVALID (1 unpinned accepts, 2 content lost) |/;s/3 REVIEW, 0 INVALID (steps/3 REVIEW, 0 INVALID (1 unpinned accepts, 2 content lost) (steps/' "$LB/chk-gate-summary.md" > "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p'; grep -o '3 screens changed and need a look[^"<]*' "$T/out.html" | head -3 ;;
  lb-screens-pass) W=$T/lb/work; mkdir -p "$W"; sed 's/REVIEW 3 | PASS\* 0 | PASS 8;screens: 8 PASS, 0 PASS\*, 3 REVIEW/REVIEW 0 | PASS* 0 | PASS 11;screens: 11 PASS, 0 PASS*, 0 REVIEW/;s/^| 10 | screens | FAIL | 1 /| 10 | screens | PASS | 0 /' "$LB/chk-gate-summary.md" > "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p' ;;
  lb-screens-and-reg) W=$T/lb/work; mkdir -p "$W"; { printf 'Overall: **FAIL** (exit 1): 3 PASS.\nProgress: 3 of 5 checks closed (60%%). 2 with REGRESSIONS to fix, 1 need a decision, 0 not measured yet.\n\n| # | rung | verdict | rc | one line |\n|---|---|---|---|---|\n'; grep '^| 10 | screens' "$LB/chk-gate-summary.md"; } > "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Not measured/p' ;;
  term-brief-count) tbc() { python3 "$B/brief.py" --work "$1" | python3 -c "
import re,sys
t=sys.stdin.read(); a=re.search(r'waiting for (\d+) answer',t.replace('\n  ',' ')); b=re.search(r'Open questions: (\d+)',t)
print('status', a.group(1) if a else '-', 'footer', b.group(1) if b else '-', 'same' if (a.group(1) if a else None)==(b.group(1) if b else None) or not a else 'DIFFERENT')"; }
            ck >/dev/null; tbc "$W"; chkw; tbc "$W"; minw journeys-fail; tbc "$W" ;;
  term-brief-count-extra) ck >/dev/null; python3 - "$B" "$W" <<'PY'
import sys, re; sys.path.insert(0, sys.argv[1])
import brief, decisions
real = decisions.open_items
decisions.open_items = lambda w, model=None: real(w, model) + [{"id": "x%d" % k, "kind": "plan-choice", "unattended": True, "title": "t", "meta": "m", "rec": "a", "options": [{"key": "a", "label": "A"}]} for k in (1, 2)]
t = brief.render(sys.argv[2]).replace("\n  ", " ")
a = re.search(r"waiting for (\d+) answer", t); b = re.search(r"Open questions: (\d+)", t)
print("status", a and a.group(1), "footer", b and b.group(1), "same" if a and b and a.group(1) == b.group(1) else "DIFFERENT", "| 2 more named:", "2 more are the AI" in t)
PY
 ;;
  term-brief-cli) python3 "$B/brief.py" --work "$W" > "$T/a.txt"; bash "$B/cloud/upgrade-pipeline.sh" --work "$W" --brief > "$T/b.txt"; echo "rc=$?"
            cmp -s "$T/a.txt" "$T/b.txt" && echo "the --brief flag prints the same text as brief.py"; head -1 "$T/b.txt" | cut -c1-30 ;;
  term-brief-at-stops) P="$B/cloud/upgrade-pipeline.sh"   # the brief is printed after the STOP line of nj_flush and park_finish, and before the run ends
            for f in nj_flush park_finish main; do echo "$f: $(sed -n "/^$f() {/,/^}/p" "$P" | grep -c 'brief_say')"; done ;;
  # issue 20: the final check's stop says what is open. 0 regressions: nothing failed, hand the open rows to the owner; otherwise repair first
  gate-open-0) mkstop 'eval "$(sed -n "/^gate_open_nj_meta() {/,/^}/p" "$B/cloud/upgrade-pipeline.sh")"; rc=2; gate_open_nj_meta 0 4 57; nj_add 12 "$GATE_OPEN_TITLE" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  gate-open-nw) mkstop 'eval "$(sed -n "/^gate_open_nj_meta() {/,/^}/p" "$B/cloud/upgrade-pipeline.sh")"; rc=1; gate_open_nj_meta 0 1 2 6; nj_add 12 "$GATE_OPEN_TITLE" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  gate-open-3) mkstop 'eval "$(sed -n "/^gate_open_nj_meta() {/,/^}/p" "$B/cloud/upgrade-pipeline.sh")"; rc=1; gate_open_nj_meta 3; nj_add 12 "$GATE_OPEN_TITLE" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  gate-open-none) mkstop 'eval "$(sed -n "/^gate_open_nj_meta() {/,/^}/p" "$B/cloud/upgrade-pipeline.sh")"; rc=1; gate_open_nj_meta ""; nj_add 12 "$GATE_OPEN_TITLE" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  # issue 21: an allow line that matched no row is named in the fold of the page, never silent
  allow-unmatched) printf 'allow line 1 matched nothing: data db.attr.X.Y *\n' > "$W/allow-unmatched.txt"; ck >/dev/null
            echo "fold section: $(cnt 'Accepts that matched nothing' "$T/out.html")"; grep -o 'allow line 1 matched nothing[^<]*' "$T/out.html" ;;
  allow-all-matched) ck >/dev/null; echo "fold section: $(cnt 'Accepts that matched nothing' "$T/out.html")" ;;
  # the terminal brief (bin/brief.py) is the cockpit's top, same model, same words: each field is on the page; at most 8 lines of 80 columns
  term-brief-equal) ck >/dev/null; python3 "$B/brief.py" --work "$W" --json > "$T/b.json"; brief_text > "$T/b.txt"; termcmp ;;
  term-brief-stale) ck >/dev/null; brief_text > "$T/b.txt"   # the page was drawn before the run moved on: the terminal reads the files now
            printf 'Progress: 5 of 10 checks closed (50%%). 2 with REGRESSIONS to fix, 1 need a decision, 2 not measured yet, owner sign-off pending.\n' >> "$W/gate-summary.md"
            python3 "$B/brief.py" --work "$W" --json > "$T/b.json"; termcmp ;;
  term-brief-size) chkw; termsize "$W"; termsize "$here/fixtures/cockpit/run/work"
            minw journeys-fail; termsize "$W"; minw plan-missing; termsize "$W"; r2w; termsize "$W" ;;
  term-brief-size-uncapped) chkw; python3 - "$B" "$W" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import brief
brief.MAX_LINES = 99   # the cap removed: what the same run would print
print("uncapped lines:", len(brief.lines(brief.fields(sys.argv[2]))), "| capped limit:", 8)
PY
            ;;
  term-brief-pending) ck >/dev/null; python3 "$B/brief.py" --work "$W" | sed -n '/^Open questions/,$p' | head -8
            echo "pending: $(python3 "$B/decisions.py" pending --work "$W" | head -1)" ;;
  confirm-covered) mkst; st propose --id S-1 --say "Update the grid." --decision D3 >/dev/null
            printf 'D3: Gridmod 2.0.0 rework, please confirm it looks right. D9: Cart banner moved, please confirm.\n' > "$W/gate-notes.txt"
            python3 - "$B" "$W" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage as cp
m = cp.build_model(sys.argv[2])
print("confirm items:", sorted(i["id"] for i in m["items"] if i["id"].startswith("confirm")))
PY
            ;;
  confirm-all-covered) mkst; st propose --id S-1 --say "Update the grid." --decision D3 >/dev/null
            printf 'D3: Gridmod 2.0.0 rework, please confirm it looks right.\n' > "$W/gate-notes.txt"
            python3 - "$B" "$W" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage as cp
m = cp.build_model(sys.argv[2])
print("confirm items:", sorted(i["id"] for i in m["items"] if i["id"].startswith("confirm")))
PY
            ;;
  step-add)   mkst; dec add --item S-3 --choice approve --by Ana --source chat; echo "S-3: $(stapp S-3)"; echo "approval events: $(nev S-3)" ;;
  step-reject) mkst; dec add --item S-3 --choice reject --by Ana --source chat >/dev/null; echo "S-3: $(stapp S-3)"
            dec add --item S-3 --choice approve --by Ben --source chat >/dev/null; echo "S-3 later: $(stapp S-3)"; echo "approval events: $(nev S-3)" ;;
  step-alias-import) mkst; echo '{"decisions":[{"item":"P-1","choice":"o2","by":"u_1","at":"2026-01-02T00:00:00Z","source":"page"},{"item":"S-3","choice":"reject","by":"u_1","at":"2026-01-02T00:00:00Z","source":"page"}],"signoffs":[]}' > "$T/e.json"
            echo '{"u_1":"Cleo"}' > "$T/n.json"; dec import --json "$T/e.json" --names "$T/n.json"; echo "S-1: $(stapp S-1)"; echo "S-3: $(stapp S-3)"
            cp "$W/steps.jsonl" "$T/before"; dec import --json "$T/e.json" --names "$T/n.json"; cmp "$T/before" "$W/steps.jsonl" && echo "steps file unchanged by the second import"
            echo "ledger rows: $(grep -c '"item"' "$W/decisions.json")"; echo "S-2: $(stapp S-2)" ;;
  step-person-older) mkst   # an agent approves the step, then a person's older reject comes in with the page's export; the same through the P-n alias, and against a person's sign-off
            for i in S-1 P-2; do dec add --item $i --choice $([ $i = S-1 ] && echo approve || echo rec) --by "agent (auto)" --source chat > /dev/null; done; st approve --id S-3 --state approved --by "Ben de Wit" --source sign-off > /dev/null
            echo '{"decisions":[{"item":"S-1","choice":"reject","by":"Ana Jansen","at":"2026-01-02T00:00:00Z"},{"item":"P-2","choice":"rec","by":"Ana Jansen","at":"2026-01-02T00:00:00Z"},{"item":"S-3","choice":"reject","by":"Ana Jansen","at":"2026-01-02T00:00:00Z"}]}' > "$T/e.json"
            dec import --json "$T/e.json"; for i in S-1 S-2 S-3; do echo "$i: $(stapp $i)"; done ;;
  step-agent-other-id) mkst   # a person answers P-1, an agent then answers the same step as S-1: the person's answer stays, and applying it again writes nothing more
            dec add --item P-1 --choice o2 --by "Ana Jansen" --source chat > /dev/null; echo "S-1: $(stapp S-1)"; sleep 1.1
            dec add --item S-1 --choice reject --by "agent (auto)" --source chat 2>&1 | cut -c1-120; dec apply > /dev/null; echo "after the agent: $(stapp S-1)"; dec apply > /dev/null; dec apply > /dev/null; echo "approvals written: $(nev S-1)" ;;
  step-assumed-yields) mkst; st approve --id S-3 --state assumed --by agent --source unattended >/dev/null; dec add --item S-3 --choice approve --by Ana --source page; echo "S-3: $(stapp S-3)" ;;
  step-unknown) mkst; dec add --item S-9 --choice approve --by Ana --source chat; echo "rc=$?"; test ! -f "$W/decisions.json" && echo "ledger untouched" ;;
  step-bad-choice) mkst; dec add --item S-3 --choice o1 --by Ana --source chat; echo "rc=$?"; echo "S-3: $(stapp S-3)" ;;
  step-signoff-refused) mkst; cp "$W/steps.jsonl" "$T/before"; dec add --item signoff --choice sign --by Ana --source chat; echo "rc=$?"
            cmp "$T/before" "$W/steps.jsonl" && echo "steps untouched"; test ! -f "$W/decisions.json" && echo "ledger untouched" ;;
  step-apply) mkst; dec add --item S-3 --choice approve --by Ana --source chat >/dev/null; dec apply; echo "S-3: $(stapp S-3)"; echo "approvals after apply: $(nev S-3)" ;;
  no-rung-out) rm -f "$W/data.out"; ck > /dev/null && echo "rendered with a PASS* rung and no data.out" ;;
  brief)    ck >/dev/null && brief_text ;;
  brief-order) minw journeys-fail; ck >/dev/null && python3 - "$T/out.html" <<'PY'
import re, sys
h = open(sys.argv[1]).read()
a, b, c = h.find('class="brief"'), h.find('class="stopbar"'), h.find('id="fold"')
print("order: brief, stop bar, fold" if 0 < a < b < c else f"order wrong: {a} {b} {c}")
print("fold open" if re.search(r'<details class="card fold" id="fold" open>', h) else "fold closed or missing")
sb = re.search(r'<div class="stopbar".*?</div>', h, re.S).group(0)
print("rerun command folded" if sb.find("<details>") != -1 and sb.find("<details>") < sb.find("Then rerun") else "rerun command shown")
css = h[h.find("@media (max-width:560px){.brief"):][:260]
print("phone: one column and a full-width button" if ".brief .bl{grid-template-columns:1fr}" in css and ".resolve.big{width:100%}" in css else "phone rules missing")
PY
            ;;
  # the matrix is open on the page in every state of a run (it sat folded and the owner could not find it)
  matrixrow-fold-open) for st_ in idle running stop; do
      case $st_ in idle) chkw ;; running) chkw triage ;; stop) minw plan-missing ;; esac
      ck >/dev/null; python3 - "$T/out.html" "$st_" <<'PY'
import re, sys
h = open(sys.argv[1]).read()
print(sys.argv[2] + ": " + ("fold open, matrix inside" if re.search(r'<details class="card fold" id="fold" open>.*id="r0"', h, re.S) else "fold closed or matrix missing"))
PY
    done ;;
  # a run that has triaged but written no PROPOSAL.md yet: the Mendix runtime and modules rows read versions.txt, plan.txt, localedits.json
  matrixrow-triaged|matrixrow-planned|matrixrow-empty) W=$T/np/work; mkdir -p "$W/state"
      if [ "$case_" != matrixrow-empty ]; then
        printf 'app: 9.24.1.100\ntoolset 9.24.1.100: 9.24.1.100\ntoolset 10.24.0.5: 10.24.0.5\n' > "$W/versions.txt"; echo done > "$W/state/triage.done"
        python3 -c 'import json; print(json.dumps([{"name": "Alpha", "cid": 1, "version": "1.0.0"}, {"name": "Beta", "cid": 2, "version": "2.0.0"}, {"name": "Gamma", "cid": 3, "version": "5001"}]))' > "$W/localedits.json"
        cp "$here/fixtures/cockpit/stops/plan-missing.md" "$W/NEEDS-JUDGMENT.md"
      fi
      if [ "$case_" = matrixrow-planned ]; then rm -f "$W/NEEDS-JUDGMENT.md"
        printf '11 1.1.0 Alpha   # was 1.0.0\n12 2.5.0 Beta   # was 2.0.0\n# NOT PICKED Gamma: installed version not comparable\n' > "$W/plan.txt"; fi
      ck >/dev/null; python3 - "$T/out.html" <<'PY'
import re, sys
h = open(sys.argv[1]).read()
for rid in ("r0", "r1"):
    i = h.find('id="%s"' % rid)
    t = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' | ', h[i:i + 2500]))
    cells = [c.strip() for c in t.split("|") if c.strip()]
    print(rid, "::", " / ".join(cells[:9]))
PY
    ;;
  brief-stop-agent) minw plan-missing; ck >/dev/null && brief_text ;;
  brief-stop-judgment) minw journeys-fail; ck >/dev/null && brief_text; grep -o 'The run stopped during this step: [^<]*' "$T/out.html" ;;
  brief-who) printf 'Progress: 5 of 10 checks closed (50%%). 1 with REGRESSIONS to fix, 1 need a decision, 2 not measured yet, owner sign-off pending.\nChanges: 30 (toolkit 5, agent 1, person 0, unlabelled 24)\n' >> "$W/gate-summary.md"; ck >/dev/null && brief_text ;;
  brief-approval) ck >/dev/null && brief_text | grep -A1 '^Who changed what'
            sedi 's/ASSUMED/CONFIRMED/g' "$W/DECISIONS.md"; ck >/dev/null && brief_text | grep -A1 '^Who changed what'
            printf '\nSigned-off: Ana 2026-01-02\n' >> "$W/PROPOSAL.md"; ck >/dev/null && brief_text | grep -A1 '^Who changed what' ;;
  brief-live-bits) ck >/dev/null; grep -c 'resolve\[data-q\]' "$T/out.html" | sed 's/^/resolve wired on a copy: /'
            mkdir -p "$W/state"; printf 'basewalk\t%s\t%s\n' "$(date +%s)" "$$" > "$W/state/running"; ck > /dev/null
            grep -o '<details class="ptech"><summary>[^<]*' "$T/out.html" | sed 's/.*>/running step detail, folded: /' ;;
  pending-signed) sedi 's/ASSUMED (unattended)/CONFIRMED/g;s/ASSUMED/CONFIRMED/g' "$W/DECISIONS.md"; printf '\nSigned-off: Ana 2026-01-02\n' >> "$W/PROPOSAL.md"
            echo "chat: $(dec pending | grep -E '^[A-Za-z:0-9_-]+  ' | awk '{print $1}' | sort | paste -sd' ' -)"
            python3 - "$B" "$W" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage as cp, cockpitmatrix as cm
print("page: " + " ".join(sorted(i["id"] for i in cm.open_questions(cp.build_model(sys.argv[2])))))
PY
            ;;
  # round 7 (SNOW, issue 25): the stop strings are the pipeline's own (replay-commits and widget-skew sites of upgrade-pipeline.sh), written by its nj_meta / nj_add
  p7-replay) mkstop 'nj_meta info; nj_add 12 "Update rerun on an app that holds replay commits" "Since convert 1a2b3c4: 5d6e7f8 replay: Administration; an update rerun keeps their documents and menu changes."
                     nj_meta person "The update rerun finds replay commits already in the app. What should we do?" "" "rewind|Rewind the app to the convert commit|Tag a backup, rewind, rerun from update." "keep|Keep the replays|Create replay-keep.txt; the rerun keeps their documents and menu changes."; nj_add 12 "Decision" "Tag a backup, then rewind."'
            ck >/dev/null && brief_text | sed -n '/^Do this/,/^Who/p'; cards ;;
  p7-widgetskew) mkstop 'nj_meta agent; nj_add 13 "Module plan missing: write plan.txt" "x"; nj_meta info; nj_add 13 "A module update replaced a widget" "WIDGET-SKEW Datagrid"
                     nj_meta person "A module update replaced a widget whose styles stay with a kept module. What should we do?" "" "update|Update the kept module|One-line stepupdate plan." "restore|Put the old widget back|The old widget package returns." "accept|Accept the skew|Create widgetskew-ack.txt."; nj_add 13 "Decision" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this/,/^Who/p' ;;
  p7-one-option) mkstop 'nj_meta person "Continue with the old jar?" "" "ok|Continue|Nothing else is possible."; nj_add 13 "Decision" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this/,/^Who/p' ;;
  p7-agent-file) mkstop 'nj_meta agent; nj_add 13 "plan-pre.txt missing on a 10.x to 11 run" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this/,/^Who/p' ;;
  p7-agent-mxcheck) mkstop 'nj_meta agent; nj_add 10 "mx check: 1 errors after convert + updates + the fixed repair rows" "x"'
            ck >/dev/null && brief_text | sed -n '/^Do this/,/^Who/p' ;;
  p7-term-person) mkstop 'nj_meta person "The update rerun finds replay commits already in the app. What should we do?" "" "rewind|Rewind the app to the convert commit|Tag a backup." "keep|Keep the replays|Create replay-keep.txt."; nj_add 12 "Decision" "x"'
            python3 "$B/brief.py" --work "$W" | sed -n '/^Do this/,/^Who/p;/^stop:/,/chat:/p' ;;
  # run DVS: the widget-drop stop through the pipeline's own widget_drop_stop (bin/widgetfix.py), the page, the chat line and the answer
  dvs-stop|dvs-stop-update|dvs-stop-nofit|dvs-stop-twice|dvs-stop-flush) F=$here/fixtures/widgetfix; W=$T/min/work; rm -rf "$W"; mkdir -p "$W"; cp "$F/drops-dvs.json" "$W/widgetdrop.json"; echo "# plan" > "$W/plan.txt"
            mods=$F/modules-dvs.json; [ "$case_" != dvs-stop-nofit ] || { mods=$T/mods.json; sed 's/2\.30\.6/2.32.4/' "$F/modules-dvs.json" > "$mods"; }
            mkdvs() { mkstop 'eval "$(sed -n "/^nj_writes() /p;/^widget_drop_stop() {/,/^}/p" "$B/cloud/upgrade-pipeline.sh")"; nj_file() { :; }
              export WORK=$W APP=x TARGET=10.24.0 UPG_CACHE=$F UPG_WIDGETFIX_MODULES=$mods UPG_WIDGETFIX_VERSIONS=$F/versions-116540.txt; widget_drop_stop'; }
            mkdvs
            ck >/dev/null
            case "$case_" in
              dvs-stop|dvs-stop-nofit) brief_text | sed -n '/^Do this/,/^Who/p'; grep -o 'No recommendation:</b> [^<]*' "$T/out.html" | head -1; cards ;;
              dvs-stop-update) python3 "$B/decisions.py" pending --work "$W" | grep -- '--choice'
                  dec add --item stop:update:1 --choice update --by Ana --source page >/dev/null; dec apply | tail -1; cat "$W/plan.txt"
                  awk '$1 ~ /^[0-9]+$/ {print "stepupdate reads: cid=" $1 " ver=" $2 " module=" $3}' "$W/plan.txt" ;;
              dvs-stop-flush) secs=$(sed -n '/^## /,$p' "$W/NEEDS-JUDGMENT.md"); cp "$W/widgetdrop.json" "$W/plan.txt" "$T/min/"; W=$T/lb/work; mkdir -p "$W"; cp "$T/min/widgetdrop.json" "$T/min/plan.txt" "$W/"
                  njrun update 13 "$secs"; njrun update 13 "$secs"; echo "rows: $(wc -l < "$W/state/stops.tsv" | tr -d ' ')"
                  python3 "$B/decisions.py" pending --work "$W" | grep -o -- '--item stop:[^ ]*' | sort -u
                  dec add --item stop:update:1.2 --choice update --by Ana --source page >/dev/null; dec apply >/dev/null; grep -c '^116540 2.32.4 DataWidgets # \[item:stop:update:1\.2\]' "$W/plan.txt" ;;
              dvs-stop-twice) dec add --item stop:update:1 --choice accept --by Ana --source page >/dev/null; dec apply >/dev/null; echo "ack: $(cut -c1-40 "$W/widgetdrop-ack.txt")"
                  rm -f "$W/NEEDS-JUDGMENT.md"; echo "asked after the run went on: $(python3 "$B/decisions.py" pending --work "$W" | grep -c 'stop:update:1')"
                  rm -f "$W/widgetdrop-ack.txt"; mkdvs; echo "asked by the next stop with the same id: $(python3 "$B/decisions.py" pending --work "$W" | grep -c -- '--item stop:update:1')"
                  dec add --item stop:update:1 --choice update --by Ana --source page >/dev/null; dec apply | tail -1; grep -c '^116540 2.32.4 DataWidgets' "$W/plan.txt" ;;
            esac ;;
  brief-owner-person) mkstop 'nj_meta info; nj_add 13 "Widget list" "file: x"; nj_meta person "Widget settings would be dropped. What should we do?" "update" "update|Update the module that ships the widget|Before the build." "accept|Accept the loss|Create widgetdrop-ack.txt."; nj_add 13 "Decision" "Update or accept."'
            ck >/dev/null && brief_text && cards ;;
  nj-format) mkstop 'nj_meta person "Q one?" "a" "a|Alpha|does a" "b|Beta|does b"; nj_add 13 "T1" "body one"; nj_add 13 "T2" "body two"; nj_meta agent; nj_add 13 "T3" "body three"'
            grep -E '^(## |owner:|question:|recommended:|option:)' "$W/NEEDS-JUDGMENT.md" ;;
  # a stop site of the pipeline, as the source writes it: its nj_meta line (the real text) then one section of the given exit code
  site) P="$B/cloud/upgrade-pipeline.sh"; line=$(grep -m1 -F -- "$2" "$P" | sed -E 's/^.*(nj_meta person)/\1/; s/; nj_(file|add) .*$//')
            case "$line" in "nj_meta person"*) ;; *) echo "no person site: $2"; exit 1 ;; esac
            mkstop "$line; nj_add $3 \"A stop\" \"body\""; ck >/dev/null && brief_text && cards; grep -o 'No recommendation:</b> [^<]*' "$T/out.html" | head -1 | sed 's/^/dialog: /' ;;
  site-unmarked) P="${2:-$B/cloud/upgrade-pipeline.sh}"   # every nj_add / nj_file call has an nj_meta on its line or the line before
            awk '/^nj_(add|file)\(\)/ || /nj_add "\$1" "\$2"/ || /^[ \t]*#/ {prev=$0; next} /nj_(add|file) / { l=$0; sub(/ # .*/,"",l); if (l !~ /nj_(add|file) /) { prev=$0; next }; if ($0 !~ /nj_meta/ && (prev !~ /nj_meta/ || prev ~ /nj_(add|file) /)) { n++; print NR": "substr($0,1,100) } } {prev=$0} END { print "unmarked sites: " n+0 }' "$P" ;;
  nj-none) mkstop 'nj_meta person "Q one?" "none:Only you know." "a|Alpha|does a" "b|Beta|does b"; nj_add 13 "T1" "body one"'
            grep -E '^(## |owner:|question:|recommended:|why:|option:)' "$W/NEEDS-JUDGMENT.md" ;;
  brief-owner-agent) mkstop 'nj_meta agent; nj_add 10 "mx check: 3 errors after convert" "Summary file: x"; nj_meta info; nj_add 10 "First 20 error lines" "file: y"'
            ck >/dev/null && brief_text && cards; grep -o '<div class="stopbar[a-z ]*"' "$T/out.html" | sed 's/^/bar: /' ;;
  hero-regression) W=$T/min/work; mkdir -p "$W"; cp "$here/fixtures/runlog/gate-summary.run6.md" "$W/gate-summary.md"; ck >/dev/null
            python3 - "$T/out.html" <<'PY'
import html, re, sys
h = open(sys.argv[1]).read()
b = re.search(r'<section class="hero.*?</section>', h, re.S).group(0)
print("hero:", html.unescape(" ".join(re.sub(r'<[^>]+>', ' ', b).split())))
PY
            ;;
  brief-optional) W=$T/min/work; mkdir -p "$W/state" "$W/logs"; mkst; st approve --id S-3 --state assumed --by agent --source unattended >/dev/null
            printf 'build\t%s\t%s\n' "$(( $(date +%s) - 60 ))" "$$" > "$W/state/running"; ck >/dev/null && brief_text | sed -n '1p;/^Do this now/,/^Who/p' ;;
  own-asks) python3 - "$B" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitmatrix as cm
# titles and step-row names as a lane run (TLT, unattended) showed them: each plan item was a card (P-n) AND a step row
qs = [{"title": "R34 SSL certificate algorithm SunX509 (SslCertificateAlgorithm) (module)"}, {"title": "Administration (module)"}, {"title": "Approve the plan"}]
asks = [{"name": "R34 SSL certificate algorithm SunX509 (SslCertificateAlgorithm)"}, {"name": "Keep or update module Administration"}, {"name": "R99 A rule with no card"}]
print("step rows:", len(asks), "| not already a card:", [r["name"] for r in cm.own_asks(asks, qs)])
PY
            ;;
  chk-testing) chkw journeys; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  # journeys progress (issue 26): state/journeys-progress.json is what bin/journeys_progress.py writes while the runner walks (a real SNOW shape: 212 of 435 paths)
  prog-box) chkw journeys; printf '{"label":"new","done":212,"total":435,"left_min":40,"started":1,"updated":2,"finished":false}\n' > "$W/state/journeys-progress.json"
            ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p'; python3 "$B/brief.py" --work "$W" | grep -m1 'Testing now' | sed 's/^.*Testing now/terminal: Testing now/' ;;
  prog-unknown) chkw journeys; printf '{"label":"new","done":3,"total":435,"left_min":null,"started":1,"updated":2,"finished":false}\n' > "$W/state/journeys-progress.json"
            ck >/dev/null && brief_text | grep -m1 '^Testing now' ;;
  prog-over) chkw journeys; printf '{"label":"new","done":435,"total":435,"left_min":0,"started":1,"updated":2,"finished":true}\n' > "$W/state/journeys-progress.json"
            ck >/dev/null && brief_text | grep -m1 '^Testing now' ;;
  prog-other-step) chkw heal; printf '{"label":"new","done":212,"total":435,"left_min":40,"started":1,"updated":2,"finished":false}\n' > "$W/state/journeys-progress.json"
            ck >/dev/null && brief_text | grep -m1 '^Testing now' ;;
  # issue 24: the stop the pipeline writes for a module an update needs and the app lacks (the stop text is missing_module_stop.py's real output)
  p24-stop) mkdir -p "$T/p24"; git -C "$T/p24" init -q; git -C "$T/p24" config user.email t@t; git -C "$T/p24" config user.name t
            printf 'binary page' > "$T/p24/u"; git -C "$T/p24" add -A; git -C "$T/p24" commit -qm init; printf 'x UserCommons.SNIP_Header y' > "$T/p24/u"; git -C "$T/p24" commit -qam "step: Atlas_Core 4.7.0 (x)"
            python3 "$here/lib/mkmodel.py" "$here/fixtures/models/missing-deps.json" "$T/p24/m" > /dev/null
            python3 "$B/repair/missing_deps.py" --catalog "$here/fixtures/catalog/catalog.json" "$T/p24/m" > "$T/p24/deps.txt" 2>/dev/null
            printf '1 4.7.0 Atlas_Core\n' > "$T/p24/plan.txt"
            python3 "$B/repair/missing_module_stop.py" "$T/p24/deps.txt" "$T/p24/plan.txt" --app "$T/p24" > "$T/p24/out.txt"
            mkstop 'mq=$(sed -n "s/^Q\t//p" "$T/p24/out.txt"); mr=$(sed -n "s/^R\t//p" "$T/p24/out.txt"); mapfile -t mo < <(sed -n "s/^O\t//p" "$T/p24/out.txt"); mb=$(sed -n "s/^B\t//p" "$T/p24/out.txt"); nj_meta person "$mq" "$mr" "${mo[@]}"; nj_add 13 "An updated module needs a module the app does not have (CE1613 after the update)" "$mb"'
            sed -n '/^## /,/^```/p' "$W/NEEDS-JUDGMENT.md" | cut -c1-110 | head -12
            ck >/dev/null && { brief_text | sed -n '/^Do this now/,/^Who/p'; grep -c 'data-q=' "$T/out.html" | sed 's/^/question cards: /'; } ;;
  # auto mode parks items and the run goes on: the page must say how many wait and where, never "Nothing needed" (WTD, round 4)
  parked-idle) chkw; mkdir -p "$W/parked"; printf '# NEEDS JUDGMENT: 3 parked item(s) (Interview mode: auto), answer them in one round\n\nThe run went on past each of these.\n' > "$W/NEEDS-JUDGMENT.md"
            printf '<!-- park exit 12 step gate -->\n## a (exit 12)\n<!-- park exit 13 step gate -->\n## b (exit 13)\n' > "$W/parked/gate.md"
            ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  # markers only, no NEEDS-JUDGMENT.md header: the live-run path, written by the pipeline's own nj_park (two rounds, two markers)
  parked-markers) parkw ;;
  # a rerun in progress: answered parked files of later steps are still there (only the step that reruns deletes its own), so it must not say "waits"
  parked-rerun) parkw gate ;;
  parked-none) chkw; ck >/dev/null && brief_text | sed -n '/^Do this now/,/^Who/p' ;;
  chk-idle) chkw; rm -f "$W/state/after.done" "$W/state/build.done"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  chk-stopped-test) chkw; printf '# NEEDS JUDGMENT: step journeys, exit 11\n\nrun folder: x\nwork: x\nsource 10.6.3 -> target 10.24.0\n\n    pipeline --from journeys\n## T (exit 11)\nowner: agent\nbody\n' > "$W/NEEDS-JUDGMENT.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  chk-build-failed) chkw; rm -f "$W/state/after.done" "$W/state/build.done"; rm -f "$W/NEEDS-JUDGMENT.md"   # GF-46: the build ran and failed (last timing row exit 1, no stop file)
            printf 'build\t2026-11-18T12:00:00Z\t2026-11-18T12:01:00Z\t1\n' >> "$W/state/timing.tsv"; ck >/dev/null
            echo "failed headline: $(cnt 'The build failed' "$T/out.html")"; echo "stale words: $(cnt 'The build has not run yet' "$T/out.html")" ;;
  chk-build-judgment-stop) chkw; rm -f "$W/state/after.done" "$W/state/build.done"; printf '# NEEDS JUDGMENT: step build, exit 10\n\nrun folder: x\nwork: x\nsource 10.6.3 -> target 10.24.0\n\n    pipeline --from build\n## The disk is full, so the step cannot go on (exit 10)\n\nowner: person\nquestion: The disk is full, so the step cannot go on. What should we do?\nwhy: Only you know what else lives on this disk.\noption: free|Free space, then rerun|Delete old runs.\n\nbody\n' > "$W/NEEDS-JUDGMENT.md"
            printf 'build\t2026-11-18T12:00:00Z\t2026-11-18T12:01:00Z\t10\n' >> "$W/state/timing.tsv"; ck >/dev/null
            echo "failed headline: $(cnt 'The build failed' "$T/out.html")"; echo "waiting headline: $(cnt 'Stopped at build, waiting for you' "$T/out.html")" ;;
  chk-chosen) chkw journeys; ck >/dev/null && brief_text | sed -n '/^Do this/,$p'
            python3 - "$T/out.html" <<'PY'
import html, re, sys
h = open(sys.argv[1]).read()
d = re.search(r'<details class="chosen">.*?</details>', h, re.S).group(0)
print("ranked:", " | ".join(html.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"<li>(.*?)</li>", d)))
PY
            ;;
  chk-routine-only) chkw journeys; rm -f "$W/edit-routes.json" "$W/localedits.md"; sedi 's/held for a person/waiting/g;s/local edit/own change/g;s/changed in this app/new/g;s/changed by this app/new/g;s/would overwrite/replace/g;s/edits refuse/updates refuse/g' "$W/PROPOSAL.md"; ck >/dev/null && brief_text | sed -n '/^Do this/,$p' ;;
  clock) chkw; python3 - "$B" "$W" <<'PY'   # field run: "66 h run time" was wall clock; machine, waiting and wall apart, at a fixed now
import datetime, os, sys; sys.path.insert(0, sys.argv[1]); import cockpitpage as c
w, now = sys.argv[2], datetime.datetime(2026, 11, 18, 13, 0, 0)
print("open stop:", c.clock_label(c.run_clock(w, None, ("afterwalk", 12), now=now), False))
print("running:", c.clock_label(c.run_clock(w, {"since": int(now.replace(tzinfo=datetime.timezone.utc).timestamp()) - 600}, None, now=now), False))
os.remove(os.path.join(w, "state", "timing.tsv")); print("no timing:", c.run_clock(w, None, None, now=now))
PY
  ;;
  chk-header) chkw journeys; ck >/dev/null; grep -o '<div class="ver">[^<]*' "$T/out.html" | head -1; sedi '/^journeys/d' "$W/state/running" 2>/dev/null; rm -f "$W/state/running"
            for s in afterwalk journeys heal diff gate; do echo done > "$W/state/$s.done"; done; printf 'gate\t2026-11-18T11:50:00Z\t2026-11-18T11:51:00Z\t0\n' >> "$W/state/timing.tsv"; printf 'Overall: **PASS** (exit 0): 5 PASS.\n' > "$W/gate-summary.md"; ck >/dev/null; grep -o '<div class="ver">[^<]*' "$T/out.html" | head -1 ;;
  chk-cards) chkw; ck >/dev/null; cards; brief_text | sed -n '/^Do this/,/^Who/p' | head -4
            sedi 's/ASSUMED (unattended)/ASSUMED/' "$W/DECISIONS.md"; ck >/dev/null; echo "attended:"; cards ;;
  chk-who) chkw journeys; ck >/dev/null && brief_text | sed -n '/^Who changed/,$p' | head -2 ;;
  # round 5 (lead user test on PSOP, issue drafts 15 and 17): the stop's owner decides the top card; recording is not testing; the first rung stays visible on the second
  chk-agent-stop) chkw; rm -f "$W/state/build.done" "$W/state/after.done"; printf '# NEEDS JUDGMENT: step build, exit 10\n\nrun folder: x\nwork: x\nsource 10.6.3 -> target 10.24.0\n\n    pipeline --from build\n## mxbuild failed (exit 1, 7 ERROR at lines) (exit 10)\n\nowner: agent\n\nSummary file: build.log\n' > "$W/NEEDS-JUDGMENT.md"; ck >/dev/null && brief_text | sed -n '1p;/^Broken/,/^The AI made/p'; cards ;;
  chk-person-stop) chkw; rm -f "$W/state/build.done" "$W/state/after.done"; printf '# NEEDS JUDGMENT: step build, exit 10\n\nrun folder: x\nwork: x\nsource 10.6.3 -> target 10.24.0\n\n    pipeline --from build\n## The disk is full, so the step cannot go on (exit 10)\n\nowner: person\nquestion: The disk is full, so the step cannot go on. What should we do?\nwhy: Only you know what else lives on this disk.\noption: free|Free space, then rerun|Delete old runs.\n\nbody\n' > "$W/NEEDS-JUDGMENT.md"; ck >/dev/null && brief_text | sed -n '/^Do this/,/^The AI made/p' ;;
  chk-recording) chkw basewalk; rm -f "$W"/state/{propose,convert,update,build,after}.done "$W/state/basewalk.done" "$W/PROPOSAL.md" "$W/DECISIONS.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p;/^Who/,$p' ;;
  chk-recording-stopped) chkw; rm -f "$W"/state/{propose,convert,update,build,after}.done "$W/PROPOSAL.md" "$W/DECISIONS.md"; printf '# NEEDS JUDGMENT: step basewalk, exit 11\n\nrun folder: x\nwork: x\nsource 10.6.3 -> target 10.24.0\n\n    pipeline --from basewalk\n## T (exit 11)\nowner: agent\nbody\n' > "$W/NEEDS-JUDGMENT.md"; rm -f "$W/state/basewalk.done"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  chk-recorded-idle) chkw; rm -f "$W"/state/{propose,convert,update,build,after}.done "$W/PROPOSAL.md" "$W/DECISIONS.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p;/^Who/,$p' ;;
  rung2-first-rung) r2w ; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  rung2-own-gate) r2w; printf 'Overall: **INVALID** (exit 2): 1 PASS.\nProgress: 1 of 3 checks closed (33%%). 2 with REGRESSIONS to fix, 0 need a decision, 1 not measured yet.\n' > "$W/gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  rung2-no-first-gate) r2w; rm -f "$W/../gate-summary.md"; ck >/dev/null && brief_text | sed -n '/^Broken/,/^Do this/p' ;;
  charset) chkw; ck >/dev/null; echo "metas: $(grep -c '<meta charset="utf-8">' "$T/out.html")"; head -c 120 "$T/out.html" | head -2 ;;
  # DV-13: the sign-off card lists the rows the "n choices were assumed" count is made of (one list, one count)
  assumed-list-d-only|assumed-list-mixed|assumed-list-many)
    if [ "$case_" = assumed-list-d-only ]; then
      python3 - "$W/PROPOSAL.md" <<'PY'
import re, sys
t = open(sys.argv[1]).read()
a = t.index("## 3."); b = t.index("## 4.")
open(sys.argv[1], "w").write(t[:a] + "## 3. Needs your decision before we start\n\n" + t[b:])
PY
      rm -f "$W/DECISIONS.md"
      printf '# Agent decisions\n\n| # | Decision | Choice | Why |\n|---|---|---|---|\n| D7 (agent) | Dropped the <b>unused</b> export job | Removed with mxcli | Nothing calls it. |\n' > "$W/AGENT-DECISIONS.md"
    elif [ "$case_" = assumed-list-many ]; then
      for n in 3 4 5 6 7 8; do echo "| D$n (agent) | Extra decision $n | Chose $n | Because. |" >> "$W/AGENT-DECISIONS.md"; done
    fi
    ck >/dev/null && python3 - "$T/out.html" <<'PY'
import html, re, sys
h = open(sys.argv[1]).read()
m = re.search(r'id="assumed-list">(.*?)</div>', h, re.S)
box = m.group(1) if m else ""
li = [html.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"<li>(.*?)</li>", box, re.S)]
meta = re.search(r'"meta": "(\d+) choices? w(?:as|ere) assumed by the agent', h)
head = html.unescape(re.sub(r"<[^>]+>", "", re.search(r"<b>(.*?)</b>", box).group(1))) if m else "none"
print("card heading:", head)
for x in li: print("listed:", x)
rows = [x for x in li if re.match(r"^(D|P-|S-)\d*", x)]
named = len([x for x in li if not x.startswith("+") and not re.match(r"^\+\d+", x)])
more = next((int(re.match(r"\+(\d+)", x).group(1)) for x in li if re.match(r"\+\d+", x)), 0)
print("count in brief:", meta.group(1) if meta else "none", "| listed + more:", named + more)
print("raw tag escaped:", "<b>unused</b>" not in box)
PY
    ;;
  render)   ck && cat "$T/out.html" ;;
  nodoc)    ck >/dev/null && head -c 400 "$T/out.html"; echo; ! grep -Eqi '<(!doctype|html|head|body)[ >]' "$T/out.html" && echo "no page skeleton tags" ;;
  nohard)   ck >/dev/null; ! grep -Eq 'HTMLSnippet|run2' "$T/out.html" && echo "no hard-coded run names" ;;
  pattern)  ck >/dev/null; for p in 'claude.use\("db"\)' 'claude.use\("user"\)' 'collection\("decisions"\).doc\(it.id\).set' 'collection\("signoffs"\).doc\(await user.id\(\)\).set' 'collection\("decisions"\).onSnapshot'; do grep -Eq "$p" "$T/out.html" && echo "has $p" | tr -d '\\'; done; ! grep -q 'window.claude.db' "$T/out.html" && echo "never reads window.claude.db" ;;
  add)      dec add --item P-1 --choice o2 --by Ana --source chat && dec add --item P-1 --choice rec --by Ben --source chat && cat "$W/decisions.json" ;;
  agent-then-*) # the agent answers a module question, then an older click of a person comes in with the page's export: the person's answer counts
            old=$(python3 -c 'import datetime; print((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.250Z"))'); c=rec
            dec add --item P-1 --choice o2 --by "agent (auto)" --source chat > /dev/null; sleep 1.1
            case $case_ in *-made) (cd "$T/run/app" && echo x >> f.txt && git commit -q -am "step: Gridmod 3.0.0 (stepupdate, idcheck PASS)") ;; *-same) c=o2; mkdir -p "$W/state"; echo done > "$W/state/update.done" ;; *-ran) mkdir -p "$W/state"; echo done > "$W/state/update.done" ;; esac
            echo '{"decisions":[{"item":"P-1","choice":"'$c'","by":"Ana Jansen","at":"'$old'"}]}' > "$T/e.json"; dec import --json "$T/e.json" 2>&1; dec apply > /dev/null; grep '^P-1 ' "$W/DECISIONS.md" ;;
  person-then-agent) dec add --item P-1 --choice o2 --by "Ana Jansen" --source chat > /dev/null; dec add --item P-1 --choice rec --by "agent (auto)" --source chat 2>&1; echo "rc=$?"
            echo '{"decisions":[{"item":"P-1","choice":"rec","by":"agent (auto)","at":"2099-01-02T00:00:00Z"}]}' > "$T/e.json"; dec import --json "$T/e.json" 2>&1; dec apply > /dev/null; grep '^P-1 ' "$W/DECISIONS.md" ;;
  same-second) dec add --item P-1 --choice o2 --by "Ben de Wit" --source chat > /dev/null; at=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[-1]["at"].replace("Z", ".900Z"))' "$W/decisions.json")
            echo '{"decisions":[{"item":"P-1","choice":"rec","by":"Ana Jansen","at":"'$at'"}]}' > "$T/e.json"; dec import --json "$T/e.json" 2>&1; dec apply > /dev/null; grep '^P-1 ' "$W/DECISIONS.md" ;;
  add-bad)  dec add --item nope --choice x --by Ana --source chat ;;
  signoff-chat) dec add --item signoff --choice sign --by Ana --source chat; echo "rc=$?"; test ! -f "$W/decisions.json" && echo "ledger untouched" ;;
  sign-*)  # the plan signed in the chat: every way that is no signature, then the real one
            sg() { dec add --item signoff --choice sign --source chat "$@" 2>&1 | cut -c1-230; test -f "$W/decisions.json" && grep -c '"signoff"' "$W/decisions.json" || echo "ledger untouched"; }
            code() { C=$(dec summary | sed -n 's/.* --plan \([0-9a-f]\{8\}\) .*/\1/p'); C=${C:-aaaaaaaa}; }; code
            good() { sg --by "Ana Jansen" --plan "$C" --said "I sign, Ana Jansen"; }
            case $case_ in
              sign-good) dec summary | tail -n 2; good; good; dec apply; dec apply > /dev/null; grep '^Signed-off:' "$W/PROPOSAL.md" | sed "s/$(date -u +%Y)-.*/DATE/"; python3 "$B/proposal.py" --status --work "$W"; dec summary | tail -n 1; good | head -n 1 ;;
              sign-words) for x in "I sign - Ana Jansen." "yes, i sign the plan. ana jansen" "Ana Jansen, I sign" "I, Ana Jansen, sign"; do rm -f "$W/decisions.json"; echo "ok [$x] $(sg --by "Ana Jansen" --plan "$C" --said "$x" | head -n 1)"; done
                 rm -f "$W/decisions.json"; for x in "go ahead" "I sign" "Ana Jansen" "I sign, Ana" "I do not sign, Ana Jansen" "I sign if P-1 is kept, Ana Jansen" "should I sign, Ana Jansen?" "I will not. I sign nothing, Ana Jansen" "I design, Ana Jansen" "I sign, Ana Jansen？" "I sign, Ana Jansen 👎"; do echo "no [$x] $(sg --by "Ana Jansen" --plan "$C" --said "$x" | tr '\n' ' ')"; done ;;
              sign-names) for n in "the plan" "Go Ahead" "nothing" "Not" "Sure" "I sign" "But keep P-1" "But keep Atlas" "Keep P-1"; do echo "no [$n] $(sg --by "$n" --plan "$C" --said "I sign $n" | tr '\n' ' ')"; done
                 for n in "Zoë van der Berg-O'Neill" "Will Go" "Ok Min" "अनिल शर्मा"; do rm -f "$W/decisions.json"; echo "ok [$n] $(sg --by "$n" --plan "$C" --said "I sign, $n" | head -n 1)"; done ;;
              sign-text) cp "$W/PROPOSAL.md" "$T/P.md"; t() { sedi 's/^  - recommendation: use design properties/  - recommendation: delete all theme data/' "$W/PROPOSAL.md"; }
                 t; echo "before: $(good | tr '\n' ' ')"; cp "$T/P.md" "$W/PROPOSAL.md"; good > /dev/null; t; dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md"; cp "$T/P.md" "$W/PROPOSAL.md"; dec apply > /dev/null; t; echo "text after the line: $(dec apply | head -n 1)"
                 cp "$T/P.md" "$W/PROPOSAL.md"; rm -f "$W/decisions.json"; dec add --item P-1 --choice o2 --by Ana --source chat > /dev/null; echo "answer changed: $(good | head -n 1)" ;;
              sign-risk) cp "$here/fixtures/cockpit/chk-unattended/PROPOSAL.md" "$W/PROPOSAL.md"; cp "$here/fixtures/cockpit/chk-unattended/DECISIONS.md" "$W/DECISIONS.md"
                 dec summary > "$T/s"; grep -A 1 '^  P-5 ' "$T/s"; echo "items $(grep -c '^  P-' "$T/s") risks $(grep -c '^      risk: ' "$T/s") of $(cnt '^- \[P-' "$W/PROPOSAL.md")"
                 sedi 's/^P-5 |.*/P-5 | R14 | module | keep the old key | asked | Cleo Vos | CONFIRMED | -/' "$W/DECISIONS.md"; dec summary | sed -n '/^Already answered/,/^$/p' ;;
              sign-code) sg --by "Ana Jansen" --said "I sign, Ana Jansen"; sg --by "Ana Jansen" --plan bbbbbbbb --said "I sign, Ana Jansen"; sg --by "agent (auto)" --plan "$C" --said "I sign, agent (auto)" ;;
              sign-alone) UPG_INTERVIEW_MODE=unattended; export UPG_INTERVIEW_MODE; good; dec summary | tail -n 1; unset UPG_INTERVIEW_MODE; echo "Interview mode: auto" > "$W/interview-mode.txt"; good ;;
              sign-own) rm -f "$W/state/"{convert,update}.done; sedi 's/^  - recommendation: keep old version (kept list);/  - recommendation: hand to a named person;/' "$W/PROPOSAL.md"; dec summary | sed -n '/^First/,/^$/p;$p'; good
                 dec add --item P-1 --choice o2 --by Ana --source chat > /dev/null; dec summary | sed -n '/^Already answered/,/^$/p'; code; good | head -n 1 ;;
              sign-paused) sedi 's/^Status: open$/Status: PAUSED budget/' "$W/PROPOSAL.md"; good ;;
              sign-changed) good > /dev/null; sedi 's/inputs-hash: a/inputs-hash: b/' "$W/PROPOSAL.md"; dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md" ;;
              sign-forged) good > /dev/null; cp "$W/decisions.json" "$T/good.json"   # the real row, then the same row with one thing wrong
                 for x in 'r["said"]="go ahead"' 'del r["said"]' 'del r["shown"]' 'r["by"]="agent (auto)";r["said"]="I sign, agent (auto)"' 'r["source"]="import"' 'pass'; do
                   python3 -c "import json,sys; d=json.load(open(sys.argv[1])); r=d[-1]; $x; json.dump(d,open(sys.argv[2],'w'))" "$T/good.json" "$W/decisions.json"
                   dec apply > /dev/null; echo "[$x] lines $(cnt '^Signed-off:' "$W/PROPOSAL.md")"; done ;;
            esac ;;
  signoff-chat-apply) dec add --item signoff --choice sign --by Ana --source chat >/dev/null 2>&1; dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md" ;;
  import)   ovl; echo '{"decisions":[{"item":"'"$OV"'","choice":"accept","by":"u_1","at":"2026-01-02T00:00:00Z","source":"page"}],"signoffs":[]}' > "$T/e.json"
            echo '{"u_1":"Cleo"}' > "$T/n.json"; dec import --json "$T/e.json" --names "$T/n.json" && dec import --json "$T/e.json" --names "$T/n.json" && cat "$W/decisions.json" ;;
  apply)    ovl; dec add --item P-1 --choice o2 --by Ana --source chat >/dev/null; dec add --item "$OV" --choice accept --by Ana --source chat --reason "intended" >/dev/null
            dec apply; echo ---; grep '^P-1' "$W/DECISIONS.md"; cat "$W/regression-decisions.txt" ;;
  apply-idem) ovl; dec add --item "$OV" --choice accept --by Ana --source chat >/dev/null; dec apply >/dev/null; cp "$W/regression-decisions.txt" "$T/a"; dec apply >/dev/null; cmp "$T/a" "$W/regression-decisions.txt" && echo "same after second apply"; cnt 'item:regression:overlay' "$W/regression-decisions.txt" ;;
  apply-change) ovl; dec add --item "$OV" --choice accept --by Ana --source chat >/dev/null; dec apply >/dev/null; dec add --item "$OV" --choice fix --by Ana --source chat >/dev/null; dec apply >/dev/null; { [ -f "$W/regression-decisions.txt" ] && cnt 'Shop.Home' "$W/regression-decisions.txt" || echo 0; } ;;  # the file goes with its last line
  group-words) ovl; cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; mkdir -p "$W/cases"; echo '{"headline": "A layer covers two buttons"}' > "$W/cases/regression_overlay.json"
            python3 - "$B" "$W" "$OV" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage, cockpitmatrix
w, i = sys.argv[2:4]; M = cockpitmatrix.build(w, cockpitpage.build_model(w))
print("rows:", len([r for r in M["rows"] if r["id"].startswith("regression:overlay")]), "| case:", (M["cases"].get(cockpitmatrix.case_id(i)) or {}).get("headline"))
print("words:", "Triage lists layers that cover buttons." in str(next(r for r in M["rows"] if r["id"] == i)))
PY
            ;;
  signoff-page) echo "{\"signoffs\":[{\"id\":\"u_1\",\"plan\":\"$HASH\",\"at\":\"2026-01-03T08:00:00Z\",\"source\":\"page\"}]}" > "$T/e.json"; echo '{"u_1":"Cleo Vos"}' > "$T/n.json"
            dec import --json "$T/e.json" --names "$T/n.json" >/dev/null; dec apply; dec apply >/dev/null; grep '^Signed-off:' "$W/PROPOSAL.md"; cnt '^Signed-off:' "$W/PROPOSAL.md"; python3 "$B/proposal.py" --status --work "$W" ;;
  signoff-stale) echo '{"signoffs":[{"id":"u_1","plan":"bbbb","at":"2026-01-03T08:00:00Z","source":"page"}]}' > "$T/e.json"; echo '{"u_1":"Cleo"}' > "$T/n.json"
            dec import --json "$T/e.json" --names "$T/n.json" >/dev/null; dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md" ;;
  signoff-noname) echo "{\"signoffs\":[{\"id\":\"u_1\",\"plan\":\"$HASH\",\"at\":\"2026-01-03T08:00:00Z\",\"source\":\"page\"}]}" > "$T/e.json"
            dec import --json "$T/e.json" >/dev/null; dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md" ;;
  signoff-import-chat) echo "{\"signoffs\":[{\"id\":\"u_1\",\"plan\":\"$HASH\",\"at\":\"2026-01-03T08:00:00Z\",\"source\":\"chat\"}]}" > "$T/e.json"
            dec import --json "$T/e.json" --names <(echo '{"u_1":"Cleo"}'); dec apply; cnt '^Signed-off:' "$W/PROPOSAL.md" ;;
  words)    ck >/dev/null; echo "plural-marker count: $(cnt '(s)' "$T/out.html")"; echo "raw gate text count: $(cnt -E '(PASS|FAIL|INVALID|REVIEW|SKIPPED)\*? [0-9]|[0-9] (PASS|FAIL|INVALID|SKIPPED)\b|PASS\* [0-9]' "$T/out.html")"; echo "one thing: $(python3 - "$T/out.html" <<'PY'
import re,sys,json
t=open(sys.argv[1]).read()
d=json.loads(re.search(r"const D=(.*?);\n", t, re.S).group(1))
print(d['state']['text'])
PY
)" ;;
  pending)  dec pending ;;
  pending-norec) python3 - "$B" "$W" <<'PY'
import sys, argparse; sys.path.insert(0, sys.argv[1])
import decisions
decisions.open_items = lambda w, model=None: [{"id": "stop:update:2", "kind": "stop", "title": "Widget settings would be dropped", "meta": "stop", "rec": "", "options": [{"key": "update", "label": "Update the module"}, {"key": "accept", "label": "Accept the loss"}]}]
decisions.cmd_pending(argparse.Namespace(work=sys.argv[2], json=False))
PY
            ;;
  # run SITS: a plan choice's recommended key is the placeholder "rec"; the chat line must also say what is recommended
  pending-rec-says-what) dec pending | grep -- '--item P-2 ' ;;
  # run SITS: a later stop at the same step must not reuse the first stop's ids (state/stops.tsv holds one row per stop)
  stop-ids-first|stop-ids-later) mkstop 'nj_meta person "Widget settings would be dropped. What should we do?" "update" "update|Update the module|Before the build." "accept|Accept the loss|Create the ack file."; nj_add 13 "Decision" "x"'
            mkdir -p "$W/state"; printf 'update\t13\t111\n' > "$W/state/stops.tsv"; [ "$case_" != stop-ids-later ] || printf 'update\t13\t222\n' >> "$W/state/stops.tsv"
            dec pending | grep -o -- '--item stop:[^ ]*' ;;
  pending-after) dec add --item P-2 --choice rec --by Ana --source chat >/dev/null; dec pending ;;
  signed-page) echo "{\"signoffs\":[{\"id\":\"u_1\",\"plan\":\"$HASH\",\"at\":\"2026-01-03T08:00:00Z\",\"source\":\"page\"}]}" > "$T/e.json"; echo '{"u_1":"Cleo"}' > "$T/n.json"
            dec import --json "$T/e.json" --names "$T/n.json" >/dev/null; dec apply >/dev/null; ck >/dev/null; python3 - "$T/out.html" <<'PY'
import re,sys,json
d=json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1))
print(sum(1 for i in d["items"] if i["id"]=="signoff"))
PY
;;
  live-script) for f in "--standalone --live:live" "--standalone:standalone without --live" ":content page"; do
              python3 "$B/cockpitpage.py" --work "$W" --out "$T/l.html" ${f%%:*} > /dev/null; echo "${f#*:}: polls stamp $(cnt -c 'fetch("stamp"' "$T/l.html")"; done ;;
  serve) python3 "$B/cockpitpage.py" --work "$W" --out "$T/COCKPIT-view.html" --standalone --live > /dev/null
         python3 "$B/cockpitserve.py" --dir "$T" --idle-exit 20 & sp=$!
         for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/.cockpit-port" ] && break; sleep 0.3; done; u=http://127.0.0.1:$(cat "$T/.cockpit-port")
         echo "page served: $(curl -s "$u/" | grep -q 'fetch("stamp"' && echo True || echo False)"
         s1=$(curl -s "$u/stamp"); echo "heartbeat written: $([ -f "$T/.cockpit-seen" ] && echo True || echo False)"
         sleep 1; touch "$T/COCKPIT-view.html"; s2=$(curl -s "$u/stamp")
         echo "stamp moved after a change: $([ -n "$s1" ] && [ "$s1" != "$s2" ] && echo True || echo False)"; kill $sp ;;
  running) # the running step under Now: own pid = running, a dead pid or no file = not running; /status serves the same; a running step never masks a bad state (the fixture has no gate, so "bad" stays)
         mkdir -p "$W/state" "$W/logs"; printf '+ python3 /x/bin/runapp.py start old\nstarting the old app on db_x\n' > "$W/logs/basewalk.log"
         printf 'basewalk\t%s\t%s\n' "$(( $(date +%s) - 300 ))" "$$" > "$W/state/running"; ck > /dev/null
         now_() { grep -o 'data-part="now">.*' "$T/out.html" | sed 's/<h3>Now<\/h3>//; s/data-part="now">//; s/<[^>]*>/ /g; s/  */ /g'; }
         echo "now: $(now_)"
         echo "state: $(grep -o '"state": {[^}]*}' "$T/out.html")"
         echo "$W" > "$T/.cockpit-work"; python3 "$B/cockpitserve.py" --dir "$T" --idle-exit 20 & sp=$!
         for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/.cockpit-port" ] && break; sleep 0.3; done
         echo "status: $(curl -s "http://127.0.0.1:$(cat "$T/.cockpit-port")/status")"; kill $sp
         printf 'basewalk\t%s\t999999\n' "$(date +%s)" > "$W/state/running"; ck > /dev/null
         echo "dead pid: $(now_)"
         rm "$W/state/running"; ck > /dev/null; echo "no file: $(now_)" ;;
  status-idle) # /status is never null: no .cockpit-work = idle/no-work-dir; a rung with no live step = idle/no-step-running; a running step keeps the old payload (no state key)
         mkdir -p "$W/state" "$W/logs"; sv() { python3 "$B/cockpitserve.py" --dir "$T" --idle-exit 20 & sp=$!
           for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/.cockpit-port" ] && break; sleep 0.3; done; curl -s "http://127.0.0.1:$(cat "$T/.cockpit-port")/status"; kill $sp; wait $sp 2> /dev/null; rm -f "$T/.cockpit-port"; }
         js() { python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(sys.argv[2], "|", d.get("state","-"), d.get("reason","-"), "step=" + str(d.get("step","-")))' "$1" "$2"; }
         rm -f "$T/.cockpit-work"; js "$(sv)" "no work file"
         echo "$W" > "$T/.cockpit-work"; rm -f "$W/state/running"; js "$(sv)" "no step"
         printf 'basewalk\t%s\t%s\n' "$(( $(date +%s) - 120 ))" "$$" > "$W/state/running"; js "$(sv)" "step running"
         python3 "$B/cockpitpage.py" --work "$W" --out "$T/live.html" --standalone --live > /dev/null
         echo "live page leaves the minutes on idle: $(grep -c 'r.state==="idle"' "$T/live.html")" ;;
  stopped) # a judgment stop (cold test WM1): a red bar with each NEEDS-JUDGMENT.md section and the rerun command, one
         # needs-you row per section, and the matrix cell lists every section; no NEEDS-JUDGMENT.md = no bar
         printf '# NEEDS JUDGMENT: step basewalk, exit 11\n\nwork: %s\nRule: the items below are pending, not passed: ..., then rerun:\n\n    upgrade-pipeline.sh --work W --from basewalk\n\n## The smoke walk SKIPPED microflow steps (exit 11)\n\nRerun with UPG_SMOKE_MICROFLOWS=1.\n\n## Role Anonymous has no walk (exit 11)\n\nfile: x\n\n```\nAnonymous: none\n```\n' "$W" > "$W/NEEDS-JUDGMENT.md"; ck > /dev/null
         echo "bar: $(grep -o '<div class="stopbar" role="alert"><b>[^<]*' "$T/out.html" | sed 's/.*<b>//')"
         echo "sections: $(grep -o '<div class="stopbar".*</ul>' "$T/out.html" | grep -o '<li>[^<]*' | sed 's/<li>//' | paste -sd '|' -)"
         echo "rerun: $(grep -o 'Then rerun: <code>[^<]*' "$T/out.html" | sed 's/.*<code>//')"
         echo "rows: $(grep -o '"id": "stop:basewalk:[0-9]"' "$T/out.html" | sort -u | paste -sd ' ' -)"
         echo "cell: $(grep -o '"l": "[0-9] decisions needed"' "$T/out.html" | head -1)"
         echo "state: $(grep -o '"state": {[^}]*}' "$T/out.html")"
         rm "$W/NEEDS-JUDGMENT.md"; ck > /dev/null; echo "no file: bars $(cnt -c 'class="stopbar' "$T/out.html")" ;;
  stopped-ok) # the widgetroute stop in the standard nj_meta shape ($WRSTOP holds the work folder with the NEEDS-JUDGMENT.md widgetroute.py wrote): reader-worded
         # options, the recommended one, the lines each answer writes; an answer applies them (decisions.py apply)
         W=$WRSTOP; [ -f "$W/NEEDS-JUDGMENT.md" ] || { echo "no stop file in WRSTOP"; exit 2; }
         python3 - "$B" "$W" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
import cockpitpage as cp
for it in cp.build_model(sys.argv[2])["items"]:
    if it["id"].startswith("stop:"):
        print("row:", it["id"], "| title:", it["title"], "| rec:", it["rec"], "| options:", " ".join(o["key"] for o in it["options"]),
              "| writes:", [w for o in it["options"] for w in o.get("writes", [])], "|", " | ".join(f"{o['key']}: {o['label']} ({o['causes']})" for o in it["options"]),
              "| problem:", it["problem"])
PY
         dec add --item stop:build:1 --choice ok --by Ana --source chat > /dev/null && dec add --item stop:build:2 --choice b --by Ana --source chat > /dev/null && dec apply > /dev/null
         echo "approved: $(cat "$W/widget-routes-approved.txt")" ;;
  decide) # Blocked on you (cold test WM1): every open question is a sidebar row and a dialog with one button per option, the sign-off last; the local
         # server's POST /decide writes the same ledger as the page import, refuses bad answers and form posts, and a card
         # disappears once answered
         ck > /dev/null
         echo "cards: $(grep -o '<div class="qcard" data-item="[^"]*"' "$T/out.html" | sed 's/.*data-item="//;s/"//' | paste -sd ' ' -)"
         echo "keep twice: $(grep -o '<div class="qcard" data-item="P-1".*' "$T/out.html" | sed 's/<div class="qcard" data-item="P-2".*//' | grep -o 'data-choice="[^"]*"' | paste -sd ' ' -)"
         d=$T/srv; mkdir -p "$d"; echo "$W" > "$d/.cockpit-work"
         # the sign-off without a name takes git config user.name: a fixed one here, never the host's (CI has none)
         export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.name GIT_CONFIG_VALUE_0="Cleo Vos"
         python3 "$B/cockpitserve.py" --dir "$d" --idle-exit 60 > /dev/null 2>&1 & sp=$!
         for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$d/.cockpit-port" ] && break; sleep 0.3; done; u=http://127.0.0.1:$(cat "$d/.cockpit-port")/decide
         post() { curl -s -X POST -H 'Content-Type: application/json' -d "$1" "$u"; echo; }
         echo "rows: $(grep -o '<button type="button" class="resolve" data-q="q[0-9]*"' "$T/out.html" | wc -l | tr -d ' ')"
         echo "says: $(grep -o '<dialog class="qdlg" id="q4">.*' "$T/out.html" | grep -c 'The module stays as it is now')"
         echo "bad option: $(post '{"item":"P-1","choice":"zzz","by":"Ana"}' | grep -o '"ok": false')"
         echo "form post: $(curl -s -o /dev/null -w '%{http_code}' -X POST -d item=P-1 "$u")"
         echo "answer: $(post '{"item":"P-2","choice":"o1","by":"Ana"}')"
         echo "ledger: $(python3 -c 'import json,sys; print(*[r["item"]+"="+r["choice"]+" by "+r["by"]+" via "+r["source"] for r in json.load(open(sys.argv[1]))])' "$W/decisions.json")"
         echo "sign: $(post '{"item":"signoff"}')"
         echo "signed: $(grep -c "^Signed-off: Cleo Vos " "$W/PROPOSAL.md")"
         echo "page cards: $(grep -o '<div class="qcard" data-item="[^"]*"' "$d/COCKPIT-view.html" | sed 's/.*data-item="//;s/"//' | paste -sd ' ' -)"
         echo "decided log: $(wc -l < "$d/.cockpit-decided" | tr -d ' ')"
         kill $sp 2> /dev/null ;;
  live-open) # cockpit_live as the pipeline runs it, with a stub opener that counts the opens
         { sed -n '/^say() /p' "$B/cloud/upgrade-pipeline.sh"; sed -n '/^cockpit_live() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh"; } > "$T/fn.sh"
         . "$T/fn.sh"; DRY=0; WORK=$W; mkdir -p "$W/state" "$W/logs"; rm -f "$W/state/triage.done"
         printf '#!/bin/bash\necho "$1" >> %s/opens\n' "$T" > "$T/opener"; chmod +x "$T/opener"
         export UPG_COCKPIT_OPEN=1 UPG_COCKPIT_OPENER=$T/opener UPG_COCKPIT_SEEN=2
         op() { cockpit_live > /dev/null; echo "$1: opened $(cat "$T/opens" 2> /dev/null | wc -l | tr -d ' ')"; }
         STEP=fetch op "before triage"; STEP=triage op "stopped in triage"; date > "$W/state/triage.done"; STEP=build op "after triage"
         touch "$W/.cockpit-seen"; STEP=build op "tab polling"
         sleep 3; STEP=build op "tab gone"; sleep 3; STEP=build UPG_COCKPIT_OPEN=0 op "off"
         kill "$(cat "$W/.cockpit-pid")" 2> /dev/null ;;
  live-noopener) # DV-4: cockpit_live on a host with no browser opener (open/xdg-open absent, no display) still starts the server and says so
         { sed -n '/^say() /p' "$B/cloud/upgrade-pipeline.sh"; sed -n '/^cockpit_live() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh"; } > "$T/fn.sh"
         . "$T/fn.sh"; DRY=0; WORK=$W; mkdir -p "$W/state" "$W/logs"; date > "$W/state/triage.done"
         unset DISPLAY WAYLAND_DISPLAY UPG_COCKPIT_OPENER; export UPG_COCKPIT_OPEN=${NOOPENER_MODE:-auto}
         uname() { echo Linux; }   # no macOS "open"; no display, so no xdg-open either
         STEP=build cockpit_live > "$T/live.out" 2>&1; unset -f uname
         sed 's#127.0.0.1:[0-9]*#127.0.0.1:PORT#' "$T/live.out"
         port=$(cat "$W/.cockpit-port" 2> /dev/null); echo "port file: ${port:+yes}"; echo "pid alive: $(kill -0 "$(cat "$W/.cockpit-pid" 2> /dev/null)" 2> /dev/null && echo 1 || echo 0)"
         echo ".cockpit-work: $(cat "$W/.cockpit-work" 2> /dev/null | sed "s#$W#WORK#")"
         [ -z "$port" ] || python3 -c 'import json,sys,urllib.request as u; r=json.load(u.urlopen("http://127.0.0.1:%s/status"%sys.argv[1])); print("status:", r.get("state"), r.get("reason"))' "$port"
         [ -z "$port" ] || python3 -c 'import sys,urllib.request as u; print("page served:", len(u.urlopen("http://127.0.0.1:%s/"%sys.argv[1]).read()) > 100)' "$port"
         kill "$(cat "$W/.cockpit-pid")" 2> /dev/null; true ;;
  live-noserver) # DV-4: the server cannot start: the log says no cockpit is running and why, never silence
         { sed -n '/^say() /p' "$B/cloud/upgrade-pipeline.sh"; sed -n '/^cockpit_live() {/,/^}/p' "$B/cloud/upgrade-pipeline.sh"; } > "$T/fn.sh"
         . "$T/fn.sh"; DRY=0; WORK=$W; mkdir -p "$W/state" "$W/logs" "$T/stub"; date > "$W/state/triage.done"
         printf '#!/bin/bash\ncase "$*" in *cockpitserve*) echo "cannot bind: boom" >&2; exit 1;; esac\nexec %s "$@"\n' "$(command -v python3)" > "$T/stub/python3"; chmod +x "$T/stub/python3"
         unset DISPLAY WAYLAND_DISPLAY UPG_COCKPIT_OPENER; export UPG_COCKPIT_OPEN=auto
         PATH=$T/stub:$PATH STEP=build cockpit_live 2>&1 | sed 's#'"$W"'#WORK#g' ;;
  resume-cockpit) # DV-10: resume.sh starts the cockpit server for a run folder with a work folder; a second resume starts no second one
         mkdir -p "$T/rr"; cp -R "$here/fixtures/cockpit/run/work" "$T/rr/work"; printf '#!/bin/bash\nexit 0\n' > "$T/rr/run-pipeline.sh"; touch "$T/rr/work/state/gate.done"
         mkdir -p "$T/rr/bare"; printf '#!/bin/bash\nexit 0\n' > "$T/rr/bare/run-pipeline.sh"
         export UPG_COCKPIT_OPEN=1 UPG_RESUME_NO_DOCKER=1
         r() { bash "$B/cloud/resume.sh" "$@" 2>&1 | grep 'cockpit:' | sed -E 's#^\[resume [0-9:]+\] ##; s#127.0.0.1:[0-9]+#127.0.0.1:PORT#; s#\(.*\)$##'; }
         r "$T/rr"; p1=$(cat "$T/rr/work/.cockpit-pid"); r "$T/rr"; p2=$(cat "$T/rr/work/.cockpit-pid")
         echo "same server after second resume: $([ "$p1" = "$p2" ] && echo yes || echo no)"
         echo "servers on this folder: $(pgrep -f "cockpitserve.py --dir $T/rr/work" | wc -l | tr -d ' ')"
         r "$T/rr/bare"; echo "no work folder: .cockpit-pid $([ -e "$T/rr/bare/work/.cockpit-pid" ] && echo made || echo none)"
         echo "open=0 cockpit lines: $(UPG_COCKPIT_OPEN=0 r "$T/rr" | wc -l | tr -d ' ')"; kill "$p1" 2> /dev/null; true ;;
  up-stale-pid) # a live pid that is not our server (sleep) in .cockpit-pid and a bogus port: started, answers /status, the sleep is left alone
         mkdir -p "$T/su/logs"; cp -R "$here/fixtures/cockpit/run/work/." "$T/su/"; sleep 60 & sp=$!
         echo $sp > "$T/su/.cockpit-pid"; echo 1 > "$T/su/.cockpit-port"
         out=$(bash "$B/cloud/cockpit-up.sh" --work "$T/su" 2>&1); echo "line: ${out%% *}"
         port=$(cat "$T/su/.cockpit-port"); echo "port replaced: $([ "$port" != 1 ] && echo yes || echo no)"
         python3 -c 'import json,sys,urllib.request as u; print("status answers:", "state" in json.load(u.urlopen("http://127.0.0.1:%s/status"%sys.argv[1])) or True)' "$port"
         echo "unrelated pid untouched: $(kill -0 $sp 2> /dev/null && echo yes || echo no)"
         echo "pid file is the server: $([ "$(cat "$T/su/.cockpit-pid")" != "$sp" ] && echo yes || echo no)"
         kill $sp "$(cat "$T/su/.cockpit-pid")" 2> /dev/null; true ;;
  cockpit-flag) cp -R "$here/fixtures/cockpit/run" "$T/r2"; bash "$B/cloud/upgrade-pipeline.sh" --cockpit --work "$T/r2/work" && test -s "$T/r2/work/COCKPIT.html" && echo "COCKPIT.html written" ;;
  matrix-*) # the matrix page: read the embedded data with a small python helper, print what it saw
            mx() { python3 - "$@" <<'PY'
import re,sys,json
t=open(sys.argv[1]).read()
D=json.loads(re.search(r"const D=(.*?);\n", t, re.S).group(1)); M=D["matrix"]
case=sys.argv[2]; ST=("triage","plan","upgrade","test")
cells=[c for r in M["rows"] for c in r["cells"].values()]
if case=="missing-empty":
    print("cells:", len(cells), "ok cells:", sum(1 for c in cells if c["s"]=="ok"), "chips ok:", sum(1 for c in M["ready"] if c["s"]=="ok"))
elif case=="missing-gate":
    print("runtime test cell:", M["rows"][0]["cells"]["test"]["s"], M["rows"][0]["cells"]["test"]["l"])
elif case=="tiles":
    rows=M["rows"]; up=[r for r in rows if r["group"]!="golive" and r["cells"]["upgrade"]["s"]!="none"]
    t=[r for r in rows if r["cells"]["test"]["s"]!="none"]
    you=sum(1 for r in rows for k in ST if r["cells"][k]["s"]=="you")
    T=M["tiles"]
    ok=(T["up"]==[sum(1 for r in up if r["cells"]["upgrade"]["s"]=="ok"),len(up)] and T["you"]==you
        and T["tested"][0]==sum(1 for r in t if r["cells"]["test"]["s"]=="ok")
        and sum(T["tested"])==len(t) and T["reg"]==sum(1 for r in rows if r["regression"]))
    print("tiles match rows" if ok else "TILES DIFFER", T["up"], T["reg"], T["upg"], T["gap"], T["own"], T["gol"], T["tested"], T["you"])
elif case=="kinds":
    K=("upgrade","testgap","owner","golive"); by={r["id"]:r["kind"] for r in M["rows"]}; T=M["tiles"]
    print("every row and chip has a kind:", all(r.get("kind") in K for r in M["rows"]+M["ready"]))
    print("kinds:", {i: by[i] for i in ("regression:overlay","confirm:D2","signoff","payment-gateway") if i in by})
    print("tiles:", T["upg"], T["gap"], T["own"], T["gol"], "no old prob tile:", "prob" not in T)
    print("tile buttons:", sum(1 for k in K if 'data-kind="%s"'%k in t or "KT(\"%s\""%k in t))
elif case=="noprop":
    bad=[r["name"] for r in M["rows"] if any(c["s"] in ("wait","bad") for c in r["cells"].values()) and not r["fix"]]
    print("non-green rows without proposal:", len(bad)); print("literal in page:", "No proposal yet" in t)
elif case=="merge":
    r=next(x for x in M["rows"] if x["id"]=="regression:overlay"); p=next(x for x in M["rows"] if x["id"]=="payment-gateway")
    print("proposal:", r["fix"]["proposal"]); print("loop:", r["fix"]["loop"]); print("new row group:", p["group"], "late:", p["cells"]["triage"]["late"], "deploy:", p["cells"]["test"]["deploy"])
    b=next(c for c in M["ready"] if c["id"]=="broker"); f=next(c for c in M["ready"] if c["id"]=="files")
    print("chip:", b["s"], b["l"], "|", b["fix"]["proposal"]); print("chip row link:", f["row"], f["s"])
    print("feed:", M["feed"][0]["text"] if any(x["text"]=="Test broker started" for x in M["feed"]) else "missing")
elif case=="stale":
    ov=next(r for r in M["rows"] if r["id"]=="regression:overlay")
    print("regressions tile:", M["tiles"]["reg"]); print("overlay test cell:", ov["cells"]["test"]["s"], ov["cells"]["test"]["l"])
    print("purple regression cells:", sum(1 for r in M["rows"] if r["id"].startswith("regression:") for c in r["cells"].values() if c["s"]=="you"))
    print("triage outline on late find:", ov["cells"]["triage"]["late"], ov["cells"]["triage"]["l"])
elif case=="seen":
    ov=next(r for r in M["rows"] if r["id"]=="regression:overlay")
    print("triage:", ov["cells"]["triage"]["l"], ov["cells"]["triage"]["late"]); print("plan:", ov["cells"]["plan"]["l"], ov["cells"]["plan"]["late"])
elif case=="openreg":
    rr=[r for r in M["rows"] if r["regression"]]
    print("regressions tile:", M["tiles"]["reg"]); print("red regression rows:", len(rr), [r["cells"]["test"]["s"] for r in rr], [bool(r["fix"] and r["fix"]["proposal"]) for r in rr])
    print("stale heal rows still red:", sum(1 for r in M["rows"] if r["id"]=="regression:overlay" and r["cells"]["test"]["s"]!="ok"))
elif case=="judg":
    print("judgment rows:", sum(1 for r in M["rows"] if r["id"].startswith("judgment:") or r["name"].startswith("How do you")))
    print("purple judgment cells:", sum(1 for r in M["rows"] for c in r["cells"].values() if (c.get("dec") or "").startswith("judgment:") and c["s"]=="you"))
    print("closed in feed:", any(f["text"].startswith("Question closed") for f in M["feed"]))
elif case=="oneRow":
    print("rows named Overlay:", sum(1 for r in M["rows"] if "overlay" in r["id"].lower() or "overlay" in r["name"].lower()))
    ids=[r["id"] for r in M["rows"]]; print("order:", [i for i in ids if i in ("payment-gateway","gift-wrap")])
elif case=="chips":
    print("chips:", len(M["ready"]), [c["id"] for c in M["ready"]]); print("grey chips:", sum(1 for c in M["ready"] if c["s"]=="none"))
    print("clickable when not ok:", "data-ready" in t and "c.s===\"ok\"?" in t)
elif case=="you":
    items=[i for i in D["items"] if not i.get("hidden")]
    yc=[c for r in M["rows"] for c in r["cells"].values() if c["s"]=="you"]
    print("you cells:", len(yc), "open decision items:", sum(1 for i in items if not (i.get("decided") and i["kind"]!="signoff") and i.get("open",1)))
PY
            }
            band() { python3 - "$@" <<'PY'
import re,sys,json
t=open(sys.argv[1]).read(); case=sys.argv[2]
D=json.loads(re.search(r"const D=(.*?);\n", t, re.S).group(1)); B=D["matrix"]["band"]
ns=re.sub(r"<script>.*?</script>","",t,flags=re.S)      # what a viewer without JavaScript gets
chips={c["label"]:c["n"] for c in B["closed"]["chips"]}
if case=="static":
    print("band without JS:", 'class="hero' in ns and "items closed successfully" in ns and "for you now" in ns)
    print("headline without JS:", bool(re.search(r"<b>The app (runs|builds) on Mendix [\d.]+</b>|Upgrade to Mendix [\d.]+ in progress|Stopped at \w+, waiting for you", ns)))
    print("matrix cells without JS:", len(re.findall(r'data-i="\d+" data-s="', ns)), "of", 4*len(D["matrix"]["rows"]))
    print("feed and readiness without JS:", ns.count("<li>")>0, ns.count('data-ready=')+ns.count('class="chip ok"')>0)
    print("viewport meta:", 'name="viewport" content="width=device-width,initial-scale=1"' in ns)
    print("closed total = sum of chips:", B["closed"]["n"]==sum(chips.values()), "| one for-you number:", ns.count("for you now")==1)
elif case=="framing":
    legend=re.search(r'<div class="legend">(.*?)</div>', ns, re.S).group(1)
    used={c["s"] for r in D["matrix"]["rows"] for c in r["cells"].values()}|{c["s"] for c in D["matrix"]["ready"]}
    print("no dashed late marker:", "late" not in " ".join(re.findall(r'class="chip[^"]*"', ns)) and "dashed" not in ns.split("<script>")[0])
    print("legend only for states on the page:", all((("var(--%s)"%k) in legend)==(k in used) for k in ("ok","wait","bad","you","none")))
    print("no unstable or failures wording:", not re.search(r"unstable|failures", ns, re.I))
elif case=="kpi":
    o=[x["text"] for x in B["open"]["items"]]
    print("closed chip added:", chips.get("custom checks passed")==7, "| renamed count:", chips.get("test gaps closed"))
    print("open added:", "Pick a launch date" in o, "| hidden gone:", not any("sign-off" in x.lower() for x in o))
    print("shown without JS:", "custom checks passed" in ns and "Pick a launch date" in ns)
elif case=="rungs":
    print("chips:", {k:chips.get(k) for k in ("journeys pass","journeys behave as on the old app","constants checked","release notes handled")})
    print("no rest chip when the rung is missing:", "REST calls match the old app" not in chips)
PY
            }
            case $case_ in
              matrix-missing-empty) mkdir -p "$T/e/work"; python3 "$B/cockpitpage.py" --work "$T/e/work" --out "$T/out.html" >/dev/null && mx "$T/out.html" missing-empty ;;
              matrix-missing-gate)  rm -f "$W/gate-summary.md"; ck >/dev/null && mx "$T/out.html" missing-gate ;;
              matrix-tiles)         cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null && mx "$T/out.html" tiles ;;
              matrix-kinds)         cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null && mx "$T/out.html" kinds ;;
              matrix-noprop)        ck >/dev/null && mx "$T/out.html" noprop ;;
              matrix-noprop-merged) cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null && mx "$T/out.html" noprop ;;
              matrix-merge)         cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null && mx "$T/out.html" merge ;;
              matrix-stale)         echo "Grade: 80% (8 of 10 required rungs done): proven 8, open regression 0 | verdict PASS" >> "$W/gate-summary.md"; ck >/dev/null && mx "$T/out.html" stale ;;
              matrix-seen)          echo "Overlay layer found by triage" > "$W/jarclash.md"; ck >/dev/null && mx "$T/out.html" seen ;;
              matrix-seen-decided)  echo "Overlay layer found by triage" > "$W/jarclash.md"; echo '| D90 (agent) | Overlay layer closed | The overlay layer covered the checkout button. | None. | |' >> "$W/AGENT-DECISIONS.md"; ck >/dev/null && mx "$T/out.html" seen ;;
              matrix-openreg)       echo "Grade: 70% (7 of 10 required rungs done): proven 7, open regression 1 | verdict FAIL" >> "$W/gate-summary.md"
                                    echo "heal: 5 failing row(s) classified, 0 stay open (0 real-regression, 0 likely-real)" >> "$W/gate-summary.md"
                                    echo '| D91 (agent) | CANDIDATE REAL REGRESSION: Login settings page | The settings page shows an error on the new app only. | Option 1: capture the failing request. Option 2: reseed the data. | OPEN |' >> "$W/AGENT-DECISIONS.md"; ck >/dev/null && mx "$T/out.html" openreg ;;
              matrix-seen-not)      ck >/dev/null && mx "$T/out.html" seen ;;
              matrix-judg-open)     echo '{"items":[{"id":"widgets-open","question":"How do you handle the open widget rows?","step":"widgets","recommended":"a","what":"3 rows are open","options":[{"key":"a","label":"Accept","effort":"S"},{"key":"b","label":"Fix","effort":"M"}]}]}' > "$W/decisions-open.json"; ck >/dev/null && mx "$T/out.html" judg ;;
              matrix-judg-closed)   echo '{"items":[{"id":"widgets-open","question":"How do you handle the open widget rows?","step":"widgets","recommended":"a","what":"3 rows are open","options":[{"key":"a","label":"Accept","effort":"S"},{"key":"b","label":"Fix","effort":"M"}]}]}' > "$W/decisions-open.json"; echo "Grade: 80% (8 of 10 required rungs done): proven 8, open regression 0 | verdict PASS" >> "$W/gate-summary.md"; ck >/dev/null && mx "$T/out.html" judg ;;
              matrix-onerow)        cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null && mx "$T/out.html" oneRow ;;
              matrix-chips)         ck >/dev/null && mx "$T/out.html" chips ;;
              matrix-you)           ck >/dev/null && mx "$T/out.html" you ;;
              matrix-nohard)        cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null
                                    ! grep -Eq 'HTMLSnippet|run2|NATS' "$T/out.html" "$B/cockpitmatrix.py" && echo "no app names in page or generator"
                                    ! grep -Eq '(^|[^a-z])https?://' "$T/out.html" | grep -v fonts.googleapis.com; echo "external requests only fonts: $(grep -Eo 'https?://[^"'"'"' )]+' "$T/out.html" | grep -vc 'fonts.googleapis.com')" ;;
              matrix-band-static)   ck >/dev/null && band "$T/out.html" static ;;
              matrix-framing)       ck >/dev/null && band "$T/out.html" framing ;;
              matrix-kpi)           python3 - "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json" <<'PY'
import json,sys
d=json.load(open(sys.argv[1])); d["kpi"]={"closed":[{"n":7,"label":"custom checks passed"},{"n":2,"label":"test gaps closed"}],
  "open":[{"group":"Your call","text":"Pick a launch date","owner":"you"}],"hide":["Plan sign-off"]}
json.dump(d,open(sys.argv[2],"w"))
PY
                                    ck >/dev/null && band "$T/out.html" kpi ;;
              matrix-rungs)         printf '%s\n' '| 6 | journeys | FAIL | 1 | journeys: 12 PASS, 0 FAIL, 3 INVALID, 4 PASS* (baseline defect);actions 9 found |' '| 7 | const | PASS | 0 | FAIL 0 \| PASS* 0 \| INFO 1 \| PASS 9 |' '| 8 | release | INVALID | 1 | release-impact check: 20 of 25 rows handled or not relevant, 5 open |' >> "$W/gate-summary.md"; ck >/dev/null && band "$T/out.html" rungs ;;
              matrix-band-nostrings) ! sed -n '/^def closed_items/,/^# ---- page ----/p' "$B/cockpitmatrix.py" | grep -Eqi 'HTMLSnippet|NATS|OIDC|Dojo|React|run2|Shop|Widgetpack' && echo "no app or module names in the band code" ;;
              matrix-trail)         cp "$here/fixtures/cockpit/trail.json" "$W/cockpit-trail.json"; ck >/dev/null && python3 - "$T/out.html" <<'PY'
import re,sys,json
t=open(sys.argv[1]).read(); M=json.loads(re.search(r"const D=(.*?);\n", t, re.S).group(1))["matrix"]
tr={r["id"]:len(r.get("trail") or []) for r in M["rows"] if r.get("trail")}
print("rows with a trail:", tr)
a=M["rows"][[r["id"] for r in M["rows"]].index("modules")]["trail"][0]["stages"]
print("commits:", sum(1 for p in a["upgrade"]["proof"] if p["kind"]=="commit"), "| tests:", len(a["test"]["results"]))
PY
;;
              matrix-trail-bad)     echo '{"rows":["not","a","map"]}' > "$W/cockpit-trail.json"; ck >/dev/null && python3 - "$T/out.html" <<'PY'
import re,sys,json
M=json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1))["matrix"]
print("rows with a trail:", sum(1 for r in M["rows"] if r.get("trail")))
PY
;;
              matrix-plan)          ck >/dev/null && python3 - "$T/out.html" <<'PY'
import re,sys,json
P=json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1))["matrix"]["plan"]
print("sections:", [s["h"] for s in P])
print("plan items:", [(i.get("id"), i.get("kind"), i.get("name")) for s in P for i in s["items"] if i.get("id")])
PY
;;
              matrix-plan-none)     rm -f "$W/PROPOSAL.md"; ck >/dev/null && python3 - "$T/out.html" <<'PY'
import re,sys,json
print("plan sections:", len(json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1))["matrix"]["plan"]))
PY
;;
  matrix-steps-ask|matrix-steps-ask-*) # slice 8: Approve and Reject in the drawer of an assumed step; the page row goes to decisions.py import
                            cp "$here/fixtures/cockpit/steps.jsonl" "$W/steps.jsonl"
                            echo '{"u_1":"Cleo"}' > "$T/n.json"
                            pg() { python3 - "$T/out.html" "$1" <<'PY'
import re,sys,json
D=json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1)); M=D["matrix"]
rows={r["id"]:r for r in M["rows"]}
for i in ("S-1","S-2","S-3"):
    r=rows[i]; print(i, "buttons:", r["ask"], "| answer:", r.get("ans"), "| plan cell:", r["cells"]["plan"]["l"])
print("open topics naming jQuery:", [(o["group"], o["owner"]) for o in M["band"]["open"]["items"] if "jQuery" in o["text"]])
PY
                            }
                            case $case_ in
                              matrix-steps-ask) ck >/dev/null; pg x; P=$T/out.html
                                for t in 'data-sid=' 'data-choice="approve"' 'data-choice="reject"' 'class="reason"' 'decideStep'; do grep -q "$t" "$P" && echo "page has $t"; done
                                echo "buttons only when it.ask: $(grep -c 'it.fromSteps&&it.ask?' "$P")"
                                echo "step answer goes to the decisions collection: $(grep -c 'collection("decisions").doc(row.item).set(row)' "$P")" ;;
                              matrix-steps-ask-approve) echo '{"decisions":[{"item":"S-2","choice":"approve","by":"u_1","at":"2026-01-04T09:00:00Z","source":"page","reason":"Bridge is fine for now"}],"signoffs":[]}' > "$T/e.json"
                                dec import --json "$T/e.json" --names "$T/n.json"; echo "S-2: $(stapp S-2)"; ck >/dev/null; pg x
                                st show S-2 --json | python3 -c 'import json,sys; print("reason kept:", json.load(sys.stdin)[0]["approval"].get("reason"))'
                                cp "$W/steps.jsonl" "$T/before"; dec import --json "$T/e.json" --names "$T/n.json"; cmp "$T/before" "$W/steps.jsonl" && echo "rerun adds nothing" ;;
                              matrix-steps-ask-reject) echo '{"decisions":[{"item":"S-2","choice":"reject","by":"u_1","at":"2026-01-04T09:00:00Z","source":"page"}],"signoffs":[]}' > "$T/e.json"
                                dec import --json "$T/e.json" --names "$T/n.json"; echo "S-2: $(stapp S-2)"; ck >/dev/null; pg x ;;
                              matrix-steps-ask-garbage) echo '{"decisions":[{"item":"S-2","choice":"maybe","by":"u_1","at":"2026-01-04T09:00:00Z","source":"page"},{"item":"S-99","choice":"approve","by":"u_1","at":"2026-01-04T09:00:00Z","source":"page"},{"item":"S-2","choice":"approve","at":"2026-01-04T09:00:00Z","source":"page"}],"signoffs":[]}' > "$T/e.json"
                                cp "$W/steps.jsonl" "$T/before"; dec import --json "$T/e.json" --names "$T/n.json"; echo "S-2: $(stapp S-2)"; cmp "$T/before" "$W/steps.jsonl" && echo "steps file untouched" ;;
                            esac ;;
              matrix-steps-*) # slice 7: work/steps.jsonl (the made-up shop fixture) drives the rows; a missing or damaged file falls back
                            case $case_ in
                              matrix-steps-bad)   printf '%s\n' "$(sed -n 1,2p "$here/fixtures/cockpit/steps.jsonl")" 'this is not an event' > "$W/steps.jsonl"; cp "$here/fixtures/cockpit/trail.json" "$W/cockpit-trail.json" ;;
                              matrix-steps-none)  cp "$here/fixtures/cockpit/trail.json" "$W/cockpit-trail.json" ;;
                              matrix-steps-incomplete) echo '{"id":"S-1","field":"topic","value":"a","by":"x","at":"2026-01-01T00:00:00Z"}
{"id":"S-1","field":"commit:abc1234","value":{"say":"no sha here"},"by":"x","at":"2026-01-01T00:00:01Z"}' > "$W/steps.jsonl" ;;
                              *) cp "$here/fixtures/cockpit/steps.jsonl" "$W/steps.jsonl"; cp "$here/fixtures/cockpit/trail.json" "$W/cockpit-trail.json" ;;
                            esac
                            ck >/dev/null; rc=$?; echo "page rc=$rc"; python3 - "$T/out.html" "$case_" <<'PY'
import re,sys,json
D=json.loads(re.search(r"const D=(.*?);\n", open(sys.argv[1]).read(), re.S).group(1)); M=D["matrix"]; c=sys.argv[2]
rows={r["id"]:r for r in M["rows"]}
sr=[r for r in M["rows"] if r.get("fromSteps")]
op=M["band"]["open"]["items"]
if c=="matrix-steps-rows":
    print("groups:", [g["key"] for g in M["groups"]])
    print("step rows:", [(r["id"], r["name"], r["group"]) for r in sr])
    for i in ("S-1","S-2","S-3"):
        print(i, {k: rows[i]["cells"][k]["l"] for k in ("triage","plan","upgrade","test")})
    print("steps file flag:", M["stepsFile"], "| trail file ignored:", not any(r.get("trail") and not r.get("fromSteps") for r in M["rows"]))
    print("signoff meta:", [i["meta"] for i in D["items"] if i["id"]=="signoff"])
elif c=="matrix-steps-drawer":
    a=rows["S-2"]["trail"][0]["stages"]; b=rows["S-1"]["trail"][0]["stages"]
    print("S-2 found:", a["triage"]["say"])
    print("S-2 proposed:", a["plan"]["say"]); print("S-2 why:", a["plan"]["why"]); print("S-2 who:", a["plan"]["who"]); print("S-2 other options:", len(a["plan"]["options"]))
    print("S-2 commits:", [p["h"] for p in a["upgrade"]["proof"]]); print("S-2 tests:", [(r[0], r[1]) for r in a["test"]["results"]]); print("S-2 proof behind toggle:", len(a["test"]["proof"]))
    print("S-1 who:", b["plan"]["who"]); print("S-1 commits:", len(b["upgrade"]["proof"]), "| tests:", len(b["test"]["results"]))
    print("S-3 test:", rows["S-3"]["trail"][0]["stages"]["test"]["results"], rows["S-3"]["cells"]["test"]["s"])
    print("JS skips the old plan box for step rows:", "!it.fromSteps?propBox" in open(sys.argv[1]).read())
elif c=="matrix-steps-band":
    print("open topics:", [(o["group"], o["text"], o["owner"]) for o in op if "S-" not in o["text"]][:0] or [(o["group"], o["text"], o["owner"]) for o in op if any(n in o["text"] for n in ("jQuery","Themepack","Widgetpack"))])
    print("routine step in open band:", any("Widgetpack" in o["text"] for o in op))
    print("you tile:", M["tiles"]["you"], "| S-2 kind:", rows["S-2"]["kind"], "| S-3 kind:", rows["S-3"]["kind"])
elif c in ("matrix-steps-none","matrix-steps-bad","matrix-steps-incomplete"):
    print("step rows:", len(sr)); print("groups:", [g["key"] for g in M["groups"]]); print("steps file flag:", M["stepsFile"])
    print("old trail used:", sorted(r["id"] for r in M["rows"] if r.get("trail")))
    print("damage notice:", [o["text"] for o in op if "damaged" in o["text"]])
    print("signoff meta:", [i["meta"] for i in D["items"] if i["id"]=="signoff"])
PY
;;
              matrix-dashes)        cp "$here/fixtures/cockpit/items.json" "$W/cockpit-items.json"; ck >/dev/null
                                    echo "dash count: $(cnt -E $'\xe2\x80\x94|\xe2\x80\x93' "$T/out.html")"; echo "generator dash count: $(cnt -E $'\xe2\x80\x94|\xe2\x80\x93' "$B/cockpitmatrix.py")" ;;
            esac ;;
  # cockpitcheck.py: the page never contradicts itself (cold test WM1: ghost "Not approved yet" rows, a red stop bar while running)
  check-ghost) mkst; st open --topic module:Oldmod --title "Keep or update module Oldmod" --say "A module needs a decision." --alias P-99 >/dev/null
            python3 "$B/cockpitcheck.py" --work "$W"; echo "rc=$?" ;;
  check-ghost-note) mkst; st open --topic module:Oldmod --title "Keep or update module Oldmod" --say "A module needs a decision." --alias P-99 >/dev/null
            printf '## 3. Needs your decision before we start\n\n- [P-1] module: Gridmod\n\n## Agent notes\n\n> Oldmod is the [P-99] case, I looked at it by hand.\n\n## 6. Sign-off\n' > "$W/PROPOSAL.md"
            python3 "$B/cockpitcheck.py" --work "$W"; echo "rc=$?" ;;
  check-withdraw) mkst; st open --topic module:Oldmod --title "Keep or update module Oldmod" --say "A module needs a decision." --alias P-99 >/dev/null
            python3 -c "import sys; sys.path.insert(0,'$B'); import steps; print('withdrawn', steps.withdraw('$W', {'S-1','S-2','S-3'}, 'No longer in the plan.'))"
            python3 "$B/cockpitcheck.py" --work "$W"; echo "rc=$?"
            python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" >/dev/null; echo "rows Oldmod: $(cnt 'module Oldmod' "$T/out.html")" ;;
  check-running) sleep 300 & sp=$!; mkdir -p "$W/state" "$W/logs"; printf 'update\t%s\t%s\n' "$(date +%s)" "$sp" > "$W/state/running"
            printf '# NEEDS JUDGMENT: step propose, exit 14\n\n## Upgrade proposal awaits sign-off (exit 14)\n\nsign it\n' > "$W/NEEDS-JUDGMENT.md"
            python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" >/dev/null; echo "stopbar: $(cnt 'class="stopbar' "$T/out.html")"
            python3 "$B/cockpitcheck.py" --work "$W" | grep -c 'stop-and-running'; kill $sp 2>/dev/null ;;
  plan-wait-bar) # exit 14: the plan waits for sign-off. A normal wait for answers: amber and "paused", never the red "stopped" of a failure
            printf '# NEEDS JUDGMENT: step propose, exit 14\n\n## Upgrade proposal awaits sign-off (exit 14)\n\nsign it\n' > "$W/NEEDS-JUDGMENT.md"
            python3 "$B/cockpitpage.py" --work "$W" --out "$T/out.html" >/dev/null
            echo "bar: $(grep -o '<div class="stopbar[a-z ]*"' "$T/out.html" | head -1)"
            echo "text: $(grep -o '<div class="stopbar[^>]*><b>[^<]*' "$T/out.html" | head -1 | sed 's/.*<b>//')"
            echo "red stopped: $(cnt 'The run stopped' "$T/out.html")" ;;
  # GH-294: the stand-ins step (assumed, source unattended) asks nobody (no card), so its plan cell must not say "Needs your OK" once the plan is signed
  check-standins-signed) mkst; st open --topic standins --title "Review the stand-ins for outside calls" --say "22 need a real test system." >/dev/null
            printf '{"endpoints": [{"id": "rest:Shop.Pay", "doc": "Shop.Pay", "kind": "rest", "status": "UNKNOWN", "why": "location from data: Shop.Req.Url"}]}' > "$W/apimock-inventory.json"
                        st propose --id S-4 --say "22 need a real test system before go-live." >/dev/null
            st approve --id S-4 --state assumed --by agent --source unattended >/dev/null
            printf '\nSigned-off: Ana 2026-01-02\n' >> "$W/PROPOSAL.md"
            python3 "$B/cockpitcheck.py" --work "$W" | grep "S-4"; echo "plan cell: $(plan_cell S-4)"
            ck >/dev/null; echo "cards naming S-4: $(cnt 'The agent chose this on its own: Review the stand-ins' "$T/out.html")" ;;
  # the same step in an attended run (source "agent"): a person is asked, so the cell still says it and the card is there
  check-standins-open) mkst; st open --topic standins --title "Review the stand-ins for outside calls" --say "22 need a real test system." >/dev/null
            printf '{"endpoints": [{"id": "rest:Shop.Pay", "doc": "Shop.Pay", "kind": "rest", "status": "UNKNOWN", "why": "location from data: Shop.Req.Url"}]}' > "$W/apimock-inventory.json"
                        st propose --id S-4 --say "22 need a real test system before go-live." >/dev/null
            st approve --id S-4 --state assumed --by agent --source chat >/dev/null
            echo "cell: $(plan_cell S-4)" ;;
  # the learnings card (field report, Dec: one drafted learning sat in learnings/ for days; the only ask was a printed hint and a
  # chat line at a run end that never came). learnw: a work folder holding only drafts; a stand-in submit script logs its call
  # and, like the real one, takes the sent drafts out of the inbox (exit $LS_RC, default 0)
  learn-card|learn-send|learn-send-fail|learn-later-new|learn-never)
            W=$T/learn/work; mkdir -p "$W/learnings"; printf '# draft one\nA fix the run made by hand.\n' > "$W/learnings/2026-12-01-XX1-harvest.md"
            printf '#!/bin/bash\necho "submit $*" >> "%s/submit.log"; [ "${LS_RC:-0}" = 0 ] || { echo "push failed"; exit "$LS_RC"; }\nrm -f "$3"/*.md; echo submitted\n' "$T" > "$T/submit.sh"
            export UPG_LEARNINGS_SUBMIT=$T/submit.sh
            lid() { dec pending | grep -o '^learnings:[0-9a-f]*'; }
            id1=$(lid)
            case $case_ in
              learn-card) dec pending | sed -n '/^learnings:/,/chat:/p'; ck >/dev/null; brief_text | head -1; echo "card on the page: $(cnt 'Send 1 learning back to the toolkit' "$T/out.html")" ;;
              learn-send) dec add --item "$id1" --choice send --by Ana --source chat >/dev/null; dec apply | grep learnings
                          echo "stub: $(cat "$T/submit.log")"; echo "drafts left: $(ls "$W/learnings" | grep -c '\.md$')"; echo "asked after: $(dec pending | grep -c '^learnings:')" ;;
              learn-send-fail) export LS_RC=3; dec add --item "$id1" --choice send --by Ana --source chat >/dev/null; dec apply | grep learnings
                          echo "asked again: $(dec pending | grep -c "^$id1")"; python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import cockpitpage as c; print(next(i["problem"] for i in c.build_model(sys.argv[2])["items"] if i["kind"] == "learnings")[:60])' "$B" "$W" ;;
              learn-later-new) dec add --item "$id1" --choice later --by Ana --source chat >/dev/null; echo "after later: $(dec pending | grep -c '^learnings:')"
                          printf '# draft two\n' > "$W/learnings/2026-12-02-XX1-harvest.md"; id2=$(lid); echo "after a new draft: $(dec pending | grep -c '^learnings:') new id: $([ -n "$id2" ] && [ "$id2" != "$id1" ] && echo yes)" ;;
              learn-never) dec add --item "$id1" --choice never --by Ana --source chat >/dev/null
                          printf '# draft two\n' > "$W/learnings/2026-12-02-XX1-harvest.md"; echo "after never and a new draft: $(dec pending | grep -c '^learnings:')"; dec apply >/dev/null; echo "sent: $([ -f "$T/submit.log" ] && echo yes || echo no)" ;;
            esac ;;
  *) echo "unknown case $case_"; exit 2 ;;
esac
