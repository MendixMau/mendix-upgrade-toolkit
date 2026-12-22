#!/usr/bin/env python3
"""enum_conditions.py: add enumeration values a new Mendix version brought to the visibility and editability conditions
that list the old ones (CE0456 "Condition for visibility needs to be updated", steps/repair.md row 9).

Why: 11.18 adds the values AdHocSubProcess and EndOfPath to the System enumeration WorkflowActivityType. Workflow Commons
shows one icon or detail block per activity type, each a container whose visibility condition lists every value with a yes
or no. After the convert each condition that lacks a value gives CE0456 with no document named, and the build stops (53 with
Workflow Commons 4.11.1 or 4.12.0). FIRST CHOICE for Workflow Commons: update it to 4.13.0 or newer (needs 11.18.0), which has both
values. This tool is for a module that can't be updated, and for an app enumeration that grew. Studio Pro's quick fix adds the
value per condition, by hand.

  enum_conditions.py <app dir> --attribute Module.Entity.Attribute [--attribute ...] --add Value [--add ...]
                     [--toolset <mxbuild folder>] [--visible] [--apply]

The 11.18 case names two attributes of the one System enumeration WorkflowActivityType:
  --attribute System.WorkflowActivityRecord.ActivityType --attribute System.WorkflowActivityDetails.ActivityType --add AdHocSubProcess --add EndOfPath
One missing value keeps the CE0456: a condition must list ALL values. Workflow Commons 3.12.0 lacks 8 older ones too, and with only
the two above all its 37 CE0456 stay (11.18.0). So the tool reads the enumeration's full value list and says what is left:
  LACKS <document>    values its conditions still miss after the given --add ones; NOT FINISHED names the --add options to give
  NOT CHECKED         the value list could not be read: only mx check can tell whether the conditions are complete
The list of an app enumeration comes from the app itself. The list of a System enumeration comes from the target toolset
(the System module inside modeler/Mendix.Modeler.Core.dll): --toolset, else mxbuild-<version of the .mpr> in $UPG_TOOLS, else
~/.mxcli/mxbuild/<version>. An --add value the enumeration does not have is refused (exit 2).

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
LIMITS: a missing "(empty)" entry is not reported. mx check afterwards proves the CE0456 are gone.
Exit: 0 = every condition on the attributes is complete (or will be after --apply); 1 = NOT FINISHED or NOT CHECKED (what was asked
is still done with --apply); 2 = input error or refused, nothing written.
"""
import argparse, copy, os, sqlite3, struct, sys, tempfile, uuid

import bson

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from copy_mappings import Mpr  # noqa: E402  raw units of an MPR v1 or v2, write keeps ContentsHash

SETTINGS = ("Forms$ConditionalVisibilitySettings", "Forms$ConditionalEditabilitySettings")


def walk(x, attrs, add, visible, out, full=None, left=None):
    """Adds the missing values to every matching condition list under x; appends (n added) per changed list to out, and to
    left the values of full (attribute -> all values of its enumeration) the list still lacks after that."""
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
            rest = [v for v in (full or {}).get(x["Attribute"], ()) if v not in have and v not in add]
            if rest:
                left.append(rest)
        for v in x.values():
            walk(v, attrs, add, visible, out, full, left)
    elif isinstance(x, list):
        for v in x:
            walk(v, attrs, add, visible, out, full, left)


def dicts(x):
    return [i for i in x or [] if isinstance(i, dict)]


def enum_values(units):
    """{Module.Entity.Attribute: [value names]} of the enumeration attributes in units, [(module name, decoded unit)]."""
    enums, attrs = {}, {}
    for mod, d in units:
        if d.get("$Type") == "Enumerations$Enumeration":
            enums[f"{mod}.{d.get('Name')}"] = [v.get("Name") for v in dicts(d.get("Values"))]
        elif d.get("$Type") == "DomainModels$DomainModel":
            for e in dicts(d.get("Entities")):
                for at in dicts(e.get("Attributes")):
                    t = at.get("NewType") or {}
                    if t.get("$Type") == "DomainModels$EnumerationAttributeType":
                        attrs[f"{mod}.{e.get('Name')}.{at.get('Name')}"] = t.get("Enumeration")
    return {a: enums[e] for a, e in attrs.items() if enums.get(e)}


def toolset_of(m):
    """The mxbuild folder of the .mpr's own version, or None."""
    try:
        v = m.con.execute("select _ProductVersion from _MetaData").fetchone()[0]
    except (sqlite3.Error, TypeError):
        return None
    dirs = [os.path.join(os.environ["UPG_TOOLS"], f"mxbuild-{v}")] if os.environ.get("UPG_TOOLS") else []
    dirs.append(os.path.expanduser(f"~/.mxcli/mxbuild/{v}"))
    return next((d for d in dirs if os.path.isfile(os.path.join(d, "modeler", "Mendix.Modeler.Core.dll"))), None)


def system_values(toolset):
    """enum_values of the System module: an SQLite model (table Unit) embedded in the toolset's Mendix.Modeler.Core.dll."""
    try:
        with open(os.path.join(toolset, "modeler", "Mendix.Modeler.Core.dll"), "rb") as fh:
            b = fh.read()
    except OSError:
        return {}
    magic, out = b"SQLite format 3\0", {}
    i = b.find(magic)
    while i >= 0:
        size = (struct.unpack(">H", b[i + 16:i + 18])[0] or 0) * struct.unpack(">I", b[i + 28:i + 32])[0]
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "system.mpr")
            with open(f, "wb") as fh:
                fh.write(b[i:i + size])
            con = sqlite3.connect(f)
            try:
                out.update(enum_values([("System", bson.decode(c)) for (c,) in con.execute("select Contents from Unit") if c]))
            except (sqlite3.Error, bson.errors.BSONError):
                pass   # another embedded database, or a layout this tool does not know: the caller says NOT CHECKED
            finally:
                con.close()
        i = b.find(magic, i + 1)
    return out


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
    ap.add_argument("--toolset", help="mxbuild folder of the target version, for the values of a System enumeration")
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
    full = enum_values([(m.module_of(uid), m.decode(uid)) for uid in m.rows if m.decode(uid)])
    if any(x.startswith("System.") for x in attrs):
        ts = a.toolset or toolset_of(m)
        full.update(system_values(ts) if ts else {})
    for x in sorted(attrs & set(full)):
        wrong = [v for v in a.add if v not in full[x]]
        if wrong:
            print(f"enum_conditions: the enumeration of {x} has no value {', '.join(wrong)}; it has {', '.join(full[x])}", file=sys.stderr)
            return 2
    todo, n, lacks = [], 0, []
    for uid in sorted(m.rows):
        d = m.decode(uid)
        if not d:
            continue
        d2 = copy.deepcopy(d)
        hits, left = [], []
        walk(d2, attrs, a.add, a.visible, hits, full, left)
        mod = m.module_of(uid) or "?"
        qn = f"{mod}.{d.get('Name') or d.get('$Type')}"
        if left:
            lacks.append((qn, len(left), [v for v in dict.fromkeys(v for r in left for v in r)]))
        if not hits:
            continue
        if bson.encode(d) != m.rows[uid][1]:
            print(f"REFUSED {qn}: its unit does not re-encode byte for byte; nothing written (report it with the Mendix version)")
            return 2
        todo.append((uid, qn, mod, len(hits), sorted({v for h in hits for v in h}), bson.encode(d2)))
        n += len(hits)
    for _uid, qn, _mod, k, vals, _b in todo:
        print(f"ADD {qn}: {k} condition(s) +{', '.join(vals)} ({'visible' if a.visible else 'hidden'})")
    for mod in sorted({t[2] for t in todo}):
        if is_marketplace(m, mod):
            print(f"MARKETPLACE {mod}: a later update of this module replaces these edits; first check whether a newer version "
                  f"carries the values, then the update is the fix (Workflow Commons 4.13.0 has the 11.18 ones)")
    for qn, k, vals in lacks:
        print(f"LACKS {qn}: {k} condition(s) still miss {', '.join(vals)}")
    tail = ("written" if a.apply else "dry run, rerun with --apply (commit the app first), then mx check") if todo else "nothing to write"
    if a.apply and todo:
        for uid, _qn, _mod, _k, _v, b in todo:
            m.write(uid, b)
        back = Mpr(m.path)
        for uid, qn, *_ in todo:
            miss = []
            walk(copy.deepcopy(back.decode(uid) or {}), attrs, a.add, a.visible, miss)
            if miss:
                print(f"REFUSED {qn}: read back with a value still missing")
                return 2
    print(f"enum_conditions: {n} condition(s) in {len(todo)} unit(s); {tail}")
    unknown = sorted(attrs - set(full))
    if unknown:
        print(f"NOT CHECKED: the value list of {', '.join(unknown)} could not be read (--toolset <mxbuild folder of the target>); the "
              f"conditions may lack other values too, and then every CE0456 stays: only mx check can tell")
    if lacks:
        rest = dict.fromkeys(v for _qn, _k, vals in lacks for v in vals)
        print(f"NOT FINISHED: {sum(k for _qn, k, _v in lacks)} condition(s) still lack values, and each keeps its CE0456. Add "
              f"{'these' if len(rest) > 1 else 'this'} too: {' '.join('--add ' + v for v in rest)}")
    return 1 if unknown or lacks else 0


if __name__ == "__main__":
    sys.exit(main())
