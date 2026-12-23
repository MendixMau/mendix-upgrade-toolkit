#!/bin/bash
# shard_control.sh CASE DIR: run-controls.sh --shard and lib/shards.py on a small suite with the REAL head of
# run-controls.sh (options, ctl, skip, the shard functions) and a body of four short sections.
set -u
here=$(cd "$(dirname "$0")" && pwd); case=$1; D=$2; S=$D/controls
rm -rf "$D"; mkdir -p "$S/lib" "$D/ran"; cp "$here/lib/shards.py" "$S/lib/"
{ sed '/^echo "== synthetic controls/,$d' "$here/run-controls.sh"; cat <<'BODY'; } > "$S/run-controls.sh"
# --- one: a file that setup code leaves for a later section
echo from-setup > $T/shared.txt
ctl one-a 0 'x' -- echo x
for k in 1 2; do ctl one-loop-$k 0 -- true; done
# --- two: a helper that calls ctl, and a control that reads what the one before it wrote
helped() { ctl "$1" 0 -- true; }
helped two-helped
ctl two-writes 0 -- sh -c "echo mine > $T/two.txt"
ctl two-reads 0 '^mine$' -- cat $T/two.txt
# --- three: the setup of an earlier shard is there
ctl three-reads-setup 0 '^from-setup$' -- cat $T/shared.txt
skip three-skipped "not here"
# --- four: the end
ctl four-a 0 -- true

echo
controls_summary
BODY
[ "$case" != grown ] || { sedi() { sed "$1" "$2" > "$2.n" && mv "$2.n" "$2"; }
  sedi 's/^# --- three/ctl two-new 0 -- true\n&/' "$S/run-controls.sh"
  sedi 's/^# --- four/# --- a section nobody weighed\nctl new-section 0 -- true\n&/' "$S/run-controls.sh"
  sedi 's/^echo$/# --- a block added right above the summary\nctl new-last 0 -- true\n\n&/' "$S/run-controls.sh"; }
# sections two and three both go with one: two pieces are left, one+two+three and four
[ "$case" != together ] || python3 - "$S/run-controls.sh" <<'PY'
import sys
s = open(sys.argv[1]).read()
open(sys.argv[1], "w").write(s.replace("\n# --- t", "\n# shard: goes with the section above (why)\n# --- t"))
PY
# a control that looks for a file which a control in another part writes, and that fails when it does run
case $case in hidden*|stale) python3 - "$S/run-controls.sh" $case <<'PY' ;; esac
import sys
s = open(sys.argv[1]).read()
if sys.argv[2] == "hidden-quoted":   # a here-document inside a quoted string: it closes with PY", not with PY on its own line
    s = s.replace("# --- four: the end\n", "# --- four: the end\n: \"python3 - <<'PY'\npass\nPY\"\n")
open(sys.argv[1], "w").write(s.replace("ctl four-a 0 -- true\n", "ctl four-a 0 -- true\n[ -f $T/two.txt ] && ctl four-hidden 0 -- false\n"))
PY
run() { bash "$S/run-controls.sh" --fast "$@"; }
shards() { for k in 1 2 3; do run --shard $k/3 --ran "$D/ran/$k" > "$D/out-$k"; echo "shard $k rc $?"; done; }
check() { python3 "$S/lib/shards.py" check "$D/ran" 3 "$S/run-controls.sh"; echo "check rc $?"; }
names() { grep -hoE '^(ok|FAIL|SKIP) +[^ ]+' "$@" | tr -s ' ' | sort; }
drop() { grep -vE "$1" "$2" > "$2.n"; mv "$2.n" "$2"; }
case $case in
  whole|grown) shards; check; run > "$D/unsplit"; names "$D/unsplit" > "$D/a"; names "$D"/out-? > "$D/b"
    cmp "$D/a" "$D/b" && echo "same names and verdicts as unsplit: $(grep -c . "$D/a")" ;;
  lost) shards > /dev/null; f=$(grep -l '^ok.two-reads' "$D"/ran/*); drop '^ok.two-reads' "$f"; check ;;
  hidden*) run | grep -E '^FAIL' | sed 's/^FAIL *\([^ ]*\).*/unsplit: FAIL \1/'; shards; check
    printf 'four-hidden\twhy\n' > "$S/shard-not-in-ci.tsv"; echo "listed: $(check | tail -1)" ;;
  stale) shards > /dev/null; printf 'gone\twhy\none-a\twhy\nfour-hidden\n' > "$S/shard-not-in-ci.tsv"; check ;;
  lost-shard) shards > /dev/null; rm "$D/ran/2"; check ;;
  cut-short) shards > /dev/null; drop '^end$' "$D/ran/1"; check ;;
  twice) shards > /dev/null; f=$(grep -l '^ok.one-a' "$D"/ran/*); r=$(grep '^ok.one-a' "$f"); echo "$r" >> "$f"; check ;;
  other-split) shards > /dev/null; run --shard 1/2 --ran "$D/ran/1" > /dev/null; check ;;
  failed) printf 'ctl five-bad 0 -- false\ncontrols_summary\n' > "$D/tail"; drop '^controls_summary$' "$S/run-controls.sh"
    cat "$D/tail" >> "$S/run-controls.sh"; shards; check ;;
  bad) n=0; t=0
    refused() { "$@" > "$D/out" 2>&1; rc=$?; t=$((t + 1)); if [ $rc = 2 ] && ! grep -qE '^(ok|FAIL|SKIP) ' "$D/out"; then n=$((n + 1)); else echo "rc $rc: $*"; fi; }
    for a in 0/3 4/3 3 1/0 a/b 1/3/3 '' 1/9; do refused run --shard "$a"; done   # 1/9: more parts than sections
    refused run --shard 1/3 --only one
    refused bash "$S/run-controls.sh" --shard 1/3   # without --fast: CI only
    run --shard 1/3 | grep '^controls: '
    echo "refused with exit 2, no control ran: $n of $t" ;;
  together) echo "2 parts: $(run --shard 1/2 | grep -c '^ok .*two-')+$(run --shard 2/2 | grep -c '^ok .*four-')"; run --shard 1/3 > "$D/out" 2>&1; echo "3 parts rc $?" ;;
  *) echo "no case $case"; exit 2 ;;
esac
