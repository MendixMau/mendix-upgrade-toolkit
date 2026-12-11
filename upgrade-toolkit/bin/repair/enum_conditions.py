#!/usr/bin/env python3
"""enum_conditions.py: add enumeration values a new Mendix version brought to the visibility and editability conditions
that list the old ones (CE0456 "Condition for visibility needs to be updated", steps/repair.md row 9).

Why (11.15.0 -> 11.18.0-rc.5 on a field app with Workflow Commons 4.11.1): 11.18 adds the values AdHocSubProcess and EndOfPath
to the System enumeration WorkflowActivityType. Workflow Commons shows one icon or detail block per activity type,
each a container whose visibility condition lists every value with a yes or no. After the convert each of those 53
conditions lacks the new values and mx check gives 53 x CE0456 with no document named; the build stops. Workflow Commons
4.12.0 (the newest, built with 11.16.0) does not know the values either, so a module update does not help. The same holds
for an app enumeration that grew. Studio Pro's quick fix adds the value per condition, by hand.

  enum_conditions.py <app dir> --attribute Module.Entity.Attribute [--attribute ...] --add Value [--add ...] [--visible] [--apply]

The 11.18 case names two attributes of the one System enumeration WorkflowActivityType:
  --attribute System.WorkflowActivityRecord.ActivityType --attribute System.WorkflowActivityDetails.ActivityType --add AdHocSubProcess --add EndOfPath
(with only AdHocSubProcess all 53 CE0456 stay; mx check gave 0 errors with both)

Finds every ConditionalVisibilitySettings / ConditionalEditabilitySettings (pages, snippets, layouts, building blocks,
any module) whose Attribute is one of the given ones and whose condition list lacks an --add value, and adds it: hidden (and not
editable) by default, so the screens stay as they were for every value they knew; --visible adds it as visible instead.
The value goes before the "(empty)" entry when there is one. Dry run by default; --apply writes (commit the app first),
keeps ContentsHash right (MPR v1 Contents and v2 mprcontents), and reads every written unit back.

Output: one "ADD <module>.<document>: <n> condition(s) +<values>" line per unit, a "MARKETPLACE" line when the unit is in
a module of the Marketplace (a later update of that module replaces the edit; a newer module version may carry the value
itself), then "enum_conditions: N condition(s) in M unit(s); written | dry run ... | nothing to write".
A condition built on an expression (no attribute) is never touched. A unit that does not re-encode byte for byte is
REFUSED (exit 2) and nothing is written.
LIMITS: the tool does not know which values an enumeration has; the person names them (--add), from the release notes or
from Studio Pro's quick fix on one widget. mx check afterwards proves the CE0456 are gone.
Exit: 0 = nothing to add, or dry run / written; 2 = input error or refused.
"""
import argparse, copy, os, sys, uuid

import bson

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from copy_mappings import Mpr  # noqa: E402  raw units of an MPR v1 or v2, write keeps ContentsHash

SETTINGS = ("Forms$ConditionalVisibilitySettings", "Forms$ConditionalEditabilitySettings")


def walk(x, attrs, add, visible, out):
    """Adds the missing values to every matching condition list under x; appends (n added) per changed list to out."""
    if isinstance(x, dict):
        if x.get("$Type") in SETTINGS and x.get("Attribute") in attrs and isinstance(x.get("Conditions"), list):
            conds = x["Conditions"]
            have = {c.get("AttributeValue") for c in conds if isinstance(c, dict)}
            missing = [v for v in add if v not in have]
            for v in missing:
                new = {"$ID": uuid.uuid4().bytes, "$Type": "Enumerations$Condition", "AttributeValue": v, "EditableVisible": visible}
                at = next((i for i, c in enumerate(conds) if isinstance(c, dict) and c.get("AttributeValue") == "(empty)"), len(conds))
                conds.insert(at, new)
            if missing:
                out.append(missing)
        for v in x.values():
            walk(v, attrs, add, visible, out)
    elif isinstance(x, list):
        for v in x:
            walk(v, attrs, add, visible, out)


def is_marketplace(m, mod):
    for uid, (_cid, _b, _f) in m.rows.items():
        d = m.decode(uid) or {}
        if d.get("$Type") in ("Projects$ModuleImpl", "Projects$Module") and d.get("Name") == mod:
            return bool(d.get("FromAppStore") or d.get("AppStoreGuid") or d.get("AppStoreVersion"))
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    ap.add_argument("--attribute", action="append", required=True,
                    help="Module.Entity.Attribute of an attribute of that enumeration (repeat for more)")
    ap.add_argument("--add", action="append", required=True, help="enumeration value to add (repeat for more)")
    ap.add_argument("--visible", action="store_true", help="add the value as visible / editable (default: hidden)")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    bad = [x for x in a.attribute if x.count(".") != 2]
    if bad:
        print(f"enum_conditions: --attribute must be Module.Entity.Attribute, got {', '.join(bad)}", file=sys.stderr)
        return 2
    attrs = set(a.attribute)
    try:
        m = Mpr(a.app)
    except ValueError as e:
        print(f"enum_conditions: {e}", file=sys.stderr)
        return 2
    todo, n = [], 0
    for uid in sorted(m.rows):
        d = m.decode(uid)
        if not d:
            continue
        d2 = copy.deepcopy(d)
        hits = []
        walk(d2, attrs, a.add, a.visible, hits)
        if not hits:
            continue
        mod = m.module_of(uid) or "?"
        qn = f"{mod}.{d.get('Name') or d.get('$Type')}"
        if bson.encode(d) != m.rows[uid][1]:
            print(f"REFUSED {qn}: its unit does not re-encode byte for byte; nothing written (report it with the Mendix version)")
            return 2
        todo.append((uid, qn, mod, len(hits), sorted({v for h in hits for v in h}), bson.encode(d2)))
        n += len(hits)
    for _uid, qn, _mod, k, vals, _b in todo:
        print(f"ADD {qn}: {k} condition(s) +{', '.join(vals)} ({'visible' if a.visible else 'hidden'})")
    for mod in sorted({t[2] for t in todo}):
        if is_marketplace(m, mod):
            print(f"MARKETPLACE {mod}: a later update of this module replaces these edits; check whether a newer version carries "
                  f"the value before you update it")
    tail = ("written" if a.apply else "dry run, rerun with --apply (commit the app first), then mx check") if todo else "nothing to write"
    if a.apply and todo:
        for uid, _qn, _mod, _k, _v, b in todo:
            m.write(uid, b)
        back = Mpr(m.path)
        for uid, qn, *_ in todo:
            left = []
            walk(copy.deepcopy(back.decode(uid) or {}), attrs, a.add, a.visible, left)
            if left:
                print(f"REFUSED {qn}: read back with a value still missing")
                return 2
    print(f"enum_conditions: {n} condition(s) in {len(todo)} unit(s); {tail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
