#!/bin/bash
# GH-219: the toolkit's .py files must parse on the oldest Python the toolkit supports (3.10), not only on the Python
# the author happened to have. A backslash inside an f-string expression, or a quote reused inside one, parses only
# from Python 3.12 (PEP 701); on 3.9 to 3.11 the whole cockpit or proposal.py dies with a SyntaxError.
#   pycompat_control.sh scan INTERPRETER ROOT      every *.py under ROOT must parse (prints "parsed N files, 0 failed")
#   pycompat_control.sh catch INTERPRETER FILE     FILE must NOT parse (proves the scan can go red)
#   pycompat_control.sh oldest                     prints the oldest of python3.10, python3.11 on PATH (empty: none)
case "$1" in
  oldest) for p in python3.10 python3.11; do command -v "$p" 2>/dev/null && exit 0; done; exit 0;;
  scan)
    py=$2; root=$3; n=0; bad=0; err=$(mktemp)
    # a git work tree: only tracked files (untracked or ignored ones, such as stale agent worktrees, are not the repo)
    if git -C "$root" rev-parse --is-inside-work-tree > /dev/null 2>&1; then
      lister() { git -C "$root" ls-files -z -- '*.py' | while IFS= read -r -d '' g; do printf '%s\0' "$root/$g"; done; }
    else
      lister() { find "$root" -name '*.py' -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/.claude/*' -print0 | sort -z; }
    fi
    while IFS= read -r -d '' f; do
      [ -f "$f" ] || continue
      n=$((n + 1))
      if ! "$py" -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1])' "$f" 2> "$err"; then
        bad=$((bad + 1)); echo "FAIL ${f#$root/}: $(tail -1 "$err")"
      fi
    done < <(lister)
    rm -f $err
    echo "parsed $n files with $("$py" -c 'import sys; print("%d.%d" % sys.version_info[:2])'), $bad failed"
    [ "$n" -gt 0 ] && [ "$bad" = 0 ];;
  catch)
    d=$(mktemp -d); cp "$3" "$d/fixture.py"
    out=$(bash "$0" scan "$2" "$d"); rc=$?; rm -rf "$d"
    echo "$out"
    if [ "$rc" = 1 ] && echo "$out" | grep -q ', 1 failed$'; then echo "refused as expected"; else echo "scan did not go red: the instrument is blind"; exit 1; fi;;
  *) echo "usage: pycompat_control.sh scan|catch|oldest ..."; exit 2;;
esac
