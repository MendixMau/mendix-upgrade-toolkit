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
    while IFS= read -r f; do
      n=$((n + 1))
      if ! "$py" -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1])' "$f" 2> $err; then
        bad=$((bad + 1)); echo "FAIL ${f#$root/}: $(tail -1 $err)"
      fi
    done < <(find "$root" -name '*.py' -not -path '*/node_modules/*' -not -path '*/.git/*' | sort)
    rm -f $err
    echo "parsed $n files with $("$py" -c 'import sys; print("%d.%d" % sys.version_info[:2])'), $bad failed"
    [ "$n" -gt 0 ] && [ "$bad" = 0 ];;
  catch)
    if "$2" -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$3" 2> /dev/null; then echo "parsed: the instrument is blind"; exit 1; fi
    echo "refused as expected";;
  *) echo "usage: pycompat_control.sh scan|catch|oldest ..."; exit 2;;
esac
