#!/usr/bin/env python3
"""hamgrants.py: module roles for user roles through the Mendix CLI (bin/ham.sh grant-roles calls it).

  hamgrants.py script GRANTS          the Scheme script that adds them and saves
  hamgrants.py verify GRANTS APP.mpr  read the model file again: every role of GRANTS is held

GRANTS: one "user role<TAB>Module.Role" a line, as repair/modroles.py --grants writes them. A name with a character that means
something in a script is refused, never escaped.
Exit: 0, 1 = a role is missing, 2 = a line that is no grant, or an unreadable model.
"""
import os, re, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "repair"))


def grants(path):
    out = {}
    for ln in open(path, encoding="utf-8").read().splitlines():
        if not ln.strip():
            continue
        m = re.fullmatch(r"(\w[\w .-]*)\t(\w+\.\w+)", ln)
        if not m:
            print(f"hamgrants: {path}: not a grant: {ln!r}", file=sys.stderr); sys.exit(2)
        out.setdefault(m.group(1), []).append(m.group(2))
    if not out:
        print(f"hamgrants: {path}: no grants", file=sys.stderr); sys.exit(2)
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "script":
        print("(import (scheme base) (mendix))")
        for user, roles in grants(sys.argv[2]).items():
            print(f"(add-module-roles! '|{user}| '({' '.join(f'|{r}|' for r in roles)}))")
        print("(save!)")
    elif len(sys.argv) == 4 and sys.argv[1] == "verify":
        from modroles import file_roles
        held = file_roles(sys.argv[3])[1]
        gone = [f"{r} -> {u}" for u, rs in grants(sys.argv[2]).items() for r in rs if r not in held.get(u, [])]
        if gone:
            print("hamgrants: not in the model: " + ", ".join(gone), file=sys.stderr); sys.exit(1)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
