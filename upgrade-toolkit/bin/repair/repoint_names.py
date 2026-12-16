#!/usr/bin/env python3
"""repoint_names.py: rewrite a qualified name (association, entity, microflow, page, ...) in every OWN unit (CE1613).

  repoint_names.py <app dir|.mpr> OLD=NEW [OLD=NEW ...] [--apply]

Why (field run TCB-19, a connector app 9.24 -> 10.24 -> 11.12): associations the customer had added inside a
Marketplace connector module were recreated in an own module before the connector update. Every own microflow, page and
rule that used them by name (`Connector.Own_Assoc`, inside expressions and XPath too: `$x/Connector.Own_Assoc/...`,
`[Connector.Own_Assoc/...]`) was CE1613. mxcli has no rename across modules for these, and repoint_images.py only
handles image names. A run-local copy of this script rewrote 25 units cleanly.

Every string in an own unit that is OLD, or holds OLD bounded by a non-name character on both sides (not preceded by a
letter, digit, `_` or `.`; not followed by a letter, digit or `_`), gets OLD replaced by NEW. A longer name that starts
with OLD (`Mod.Assoc_2`) is never touched; a member path under it (`Mod.Entity.Attr` for OLD `Mod.Entity`) is, on purpose.
Own units = units of modules that are not Marketplace modules (FromAppStore / IsThemeModule / AppStoreVersion).
Marketplace modules are never edited.
  REPOINT  <Module>.<Doc>: n x OLD -> NEW     (the rewrite; dry run lists the same lines)
  LEFT     OLD: no own unit uses it
Dry run unless --apply; commit the app before --apply, then run mx check. A unit is written only when its BSON re-encodes
byte for byte before the change and the written unit reads back with no OLD left; otherwise the run is REFUSED (exit 2)
before anything is written (re-encode) or right after the unit (read back). ContentsHash is updated (MPR v1 Contents and
v2 mprcontents, through copy_mappings.Mpr).
Exit: 0 = done (or nothing to do), 2 = input error or unsafe unit.
"""
import argparse, copy, os, re, sys

import bson

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from copy_mappings import Mpr  # noqa: E402
from copydoc import module_unit, strings, APPSTORE  # noqa: E402

QN = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)+$")


def pattern(old):
    return re.compile(r"(?<![\w.])" + re.escape(old) + r"(?!\w)")


_OWN = {}


def is_own(m, mod):
    key = (id(m), mod)
    if key not in _OWN:
        _, md = module_unit(m, mod) if mod else (None, None)
        _OWN[key] = md is not None and not any(md.get(k) for k in APPSTORE) and not md.get("AppStoreVersion")
    return _OWN[key]


def rewrite(o, pats, cnt):
    """Replace in place, counting per OLD; dict keys are never names, so only values change."""
    items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
    for k, v in list(items):
        if isinstance(v, str):
            for old, (p, new) in pats.items():
                v2, n = p.subn(new.replace("\\", r"\\"), v)
                if n:
                    cnt[old] = cnt.get(old, 0) + n
                    v = v2
            o[k] = v
        elif isinstance(v, (dict, list)):
            rewrite(v, pats, cnt)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("pairs", nargs="+", metavar="OLD=NEW")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    pats = {}
    for pair in a.pairs:
        old, sep, new = pair.partition("=")
        if not sep or not QN.match(old) or not QN.match(new) or old == new:
            print(f"repoint_names: {pair!r} is not OLD=NEW with two different qualified names (Module.Name)")
            return 2
        if any(pattern(o).search(new) or pattern(old).search(n) for o, (_, n) in pats.items()):
            print(f"repoint_names: {pair!r} overlaps another pair; give chained renames in separate runs")
            return 2
        pats[old] = (pattern(old), new)
    try:
        m = Mpr(a.project)
    except (ValueError, OSError) as e:
        print(f"repoint_names: {e}")
        return 2
    todo = []
    for uid in sorted(m.rows):
        d = m.decode(uid)
        mod = m.module_of(uid)
        if not d or not mod or not is_own(m, mod):
            continue
        if not any(p.search(s) for s in strings(d) for p, _ in pats.values()):
            continue
        name = f"{mod}.{d.get('Name') or d.get('$Type')}"
        if bson.encode(d) != m.rows[uid][1]:
            print(f"REFUSED {name}: its unit does not re-encode byte for byte; nothing was written (report it with the Mendix version)")
            return 2
        d2 = copy.deepcopy(d); cnt = {}
        rewrite(d2, pats, cnt)
        todo.append((uid, name, cnt, bson.encode(d2)))
    n = 0
    for _, name, cnt, _ in todo:
        for o, c in sorted(cnt.items()):
            print(f"REPOINT {name}: {c} x {o} -> {pats[o][1]}")
            n += c
    used = {o for _, _, cnt, _ in todo for o in cnt}
    for o in pats:
        if o not in used:
            print(f"LEFT {o}: no own unit uses it")
    if a.apply:
        for uid, _, _, b in todo:
            m.write(uid, b)
        back = Mpr(m.path)
        for uid, name, cnt, _ in todo:
            if any(pats[o][0].search(s) for o in cnt for s in strings(back.decode(uid) or {})):
                print(f"REFUSED {name}: read back with an old name left")
                return 2
    tail = ("written" if a.apply else "dry run, rerun with --apply (commit the app first), then mx check") if todo else "nothing to write"
    print(f"repoint_names: {n} reference(s) in {len(todo)} unit(s); {tail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
