#!/usr/bin/env python3
"""pkill_order_control.py [FILE...]: no pkill or pgrep has an option after its pattern (issue #423).

macOS stops reading options at the first pattern: `pkill -f 'sleep 1000' -P 1` there kills every process of the user
with a "1" in its command line. Without FILE it reads every *.sh and *.py of the toolkit except controls/fixtures.
Comments are skipped. It reads a call on one line, not a list of arguments in Python or a call after `\\`. Exit 0 none, 1 at least one (file:line), 2 nothing was read.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALL = re.compile(r"(?<![\w./-])(?:[\w./-]*/)?(pkill|pgrep)(?=[ \t])")
# one shell word: quoted and unquoted parts glued together; a separator, a redirect or the line end stops the call
WORD = re.compile(r"""[ \t]+((?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s;|&()<>"'`\\])+)""")
REDIRECT = re.compile(r"""[ \t]*[0-9]*(?:&>>?|[<>]>?&?)[ \t]*[^\s;|&()<>]*""")
TAKES_VALUE = set("PuUgGtFsd")


def option_after_pattern(line, pos):
    seen = False
    while True:
        r = REDIRECT.match(line, pos)
        if r:
            pos = r.end()
            continue
        m = WORD.match(line, pos)
        if not m or m.group(1).startswith("#"):
            return None
        word, pos = m.group(1), m.end()
        if not (word.startswith("-") and len(word) > 1):
            seen = True
        elif seen:
            return word
        elif word == "--":
            return None  # everything after it is a pattern on both systems
        elif not word.startswith("--") and word[-1] in TAKES_VALUE:
            m = WORD.match(line, pos)
            pos = m.end() if m else pos


def files():
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x not in (".git", "node_modules", "__pycache__", "fixtures"))
        for n in sorted(names):
            if n.endswith((".sh", ".py")):
                yield os.path.join(d, n)


def main():
    given = sys.argv[1:]
    read = calls = bad = 0
    for f in given or files():
        if not given and os.path.samefile(f, __file__):
            continue
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as e:
            print(f"cannot read {f}: {e.strerror}")
            return 2
        read += 1
        for no, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for m in CALL.finditer(line):
                calls += 1
                opt = option_after_pattern(line, m.end())
                if opt:
                    bad += 1
                    print(f"FAIL {os.path.relpath(f, ROOT)}:{no}: {m.group(1)} has {opt} after its pattern; macOS reads it as one more pattern")
    print(f"pkill-order: {read} files, {calls} calls, {bad} with an option after the pattern")
    return 2 if not read else 1 if bad else 0


sys.exit(main())
