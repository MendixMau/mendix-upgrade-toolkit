#!/usr/bin/env python3
"""java_base_class.py: rewrite Java actions that still extend com.mendix.webui.CustomJavaAction (removed in Mendix 11) to UserAction.

  java_base_class.py <project dir> [--apply]

Why (field report CR1, 10.24 to 11.12): java-api.tsv J16 counts on the build writing every Java action of the model again onto
the Mendix 11 base class (194 of 195 files on an earlier field build). On this run three own Java actions kept
`extends CustomJavaAction`, and javac stopped the build on them. Studio Pro writes the same file with
`import com.mendix.systemwideinterfaces.core.UserAction;` and `extends UserAction<...>`; this does exactly that and nothing
else: the import, the base class in the class declaration, and a fully qualified com.mendix.webui.CustomJavaAction.
The USER CODE blocks are not touched. Comments and string literals are not rewritten.

Read: javasource/**/*.java, proxies/ excluded. Prints one REWRITE line per file (dry run unless --apply).
Exit: 0 = no file uses the old base class, 1 = files listed (dry run) or rewritten (--apply), 2 = no javasource folder.
"""
import argparse, os, re, sys

OLD, NEW = "com.mendix.webui.CustomJavaAction", "com.mendix.systemwideinterfaces.core.UserAction"
SUBS = [(re.compile(r"\bimport\s+com\.mendix\.webui\.CustomJavaAction\s*;"), f"import {NEW};"),
        (re.compile(r"\bcom\.mendix\.webui\.CustomJavaAction\b"), NEW),
        (re.compile(r"\bextends\s+CustomJavaAction\b"), "extends UserAction")]
LITERAL = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:[^"\\\n]|\\.)*"', re.S)


def rewrite(text):
    """The text with the base class rewritten outside comments and string literals, and the number of replacements."""
    out, n, pos = [], 0, 0
    for m in LITERAL.finditer(text):
        part = text[pos:m.start()]
        for rx, rep in SUBS:
            part, k = rx.subn(rep, part)
            n += k
        out += [part, m.group(0)]
        pos = m.end()
    part = text[pos:]
    for rx, rep in SUBS:
        part, k = rx.subn(rep, part)
        n += k
    return "".join(out + [part]), n


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    js = os.path.join(a.project, "javasource")
    if not os.path.isdir(js):
        print(f"java_base_class: no javasource folder in {a.project}", file=sys.stderr)
        return 2
    hits = 0
    for root, dirs, files in os.walk(js):
        dirs[:] = sorted(d for d in dirs if d != "proxies")
        for f in sorted(files):
            if not f.endswith(".java"):
                continue
            p = os.path.join(root, f)
            text = open(p, encoding="utf-8", errors="surrogateescape").read()
            new, n = rewrite(text)
            if not n:
                continue
            hits += 1
            print(f"REWRITE {os.path.relpath(p, a.project)}: CustomJavaAction -> UserAction ({n} place(s)){'' if a.apply else ' (dry run)'}")
            if a.apply:
                with open(p, "w", encoding="utf-8", errors="surrogateescape") as fh:
                    fh.write(new)
    print(f"java_base_class: {hits} file(s) {'rewritten' if a.apply else 'to rewrite'}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
