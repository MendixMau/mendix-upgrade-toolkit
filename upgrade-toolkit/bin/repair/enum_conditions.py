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
                     [--show Module.Document:widget=Value[,Value]] [--toolset <mxbuild folder>] [--visible] [--apply]

The 11.18 case names two attributes of the one System enumeration WorkflowActivityType:
  --attribute System.WorkflowActivityRecord.ActivityType --attribute System.WorkflowActivityDetails.ActivityType --add AdHocSubProcess --add EndOfPath
One missing value keeps the CE0456: a condition must list ALL values. Workflow Commons 3.12.0 lacks 8 older ones too, and with only
the two above all its 37 CE0456 stay (11.18.0). So the tool reads the enumeration's full value list and says what is left:
  LACKS <document>    values its conditions still miss after the given --add ones; NOT FINISHED names the --add options to give
  DUPLICATE <doc>     a condition lists a value twice, which keeps its CE0456 too: NOT FINISHED (remove it, or undo that edit)
  NOT CHECKED         the value list could not be read: whether the conditions are complete is unknown, and --apply is refused
The list of an app enumeration comes from the app itself. The list of a System enumeration comes from the target toolset
(the System module inside modeler/Mendix.Modeler.Core.dll): --toolset, else mxbuild-<version of the .mpr> in $UPG_TOOLS, else
~/.mxcli/mxbuild/<version>. An --add value the enumeration does not have is refused (exit 2).

Finds every ConditionalVisibilitySettings / ConditionalEditabilitySettings (pages, snippets, layouts, building blocks,
any module) whose Attribute is one of the given ones and whose condition list lacks an --add value, and adds it: hidden (and not
editable) by default, or visible with --visible. What a new value should do is a CHOICE SOMEONE MUST LOOK AT, not a neutral default:
hidden fits a block that shows a few values, and is often wrong in one that shows "everything except" a few.
  LOOK <document>:<widget>   a condition that shows at least half of its values gets the new ones hidden (with --visible: one that
                             hides at least half gets them visible). The tool never decides this by itself; the exit code is unchanged.
  --show Module.Document:widget=Value[,Value]   makes these --add values visible in that one condition (repeat for more; the name is the
                             one on the LOOK line). It only sets values it adds: one the condition already lists is refused.
                             So is a name that fits more than one condition (two widgets with one name, or one widget with a
                             visibility and an editability condition): set those in Studio Pro.
Workflow Commons has two such conditions: container13 in Snip_TimelineViewer_Timeline_Full and in Snip_TimelineViewer_Timeline_Tasks shows
all but 5 types, and its sibling accordion1 shows exactly those 5. With a new type hidden in both, an activity of that type is
missing from the timeline. Mendix's own 4.13.0 shows AdHocSubProcess in both container13 and hides EndOfPath.
The value goes before the "(empty)" entry when there is one. Dry run by default; --apply writes (commit the app first),
keeps ContentsHash right (MPR v1 Contents and v2 mprcontents), and reads every written unit back.

Output: one "ADD <module>.<document>: <n> condition(s) +<values>" line per unit, a "MARKETPLACE" line when the unit is in
a module of the Marketplace (a later update of that module replaces the edit; a newer module version may carry the value
itself), then "enum_conditions: N condition(s) in M unit(s); written | dry run ... | nothing to write".
A condition built on an expression (no attribute) is never touched. A unit that does not re-encode byte for byte is
REFUSED (exit 2) and nothing is written.
A model with units that can't be read (mprcontents/ missing, empty Contents) is refused with their number: nothing is known about them.
LIMITS: a missing "(empty)" entry is not reported. mx check afterwards proves the CE0456 are gone.
Exit: 0 = every condition on the attributes is complete (or will be after --apply); 1 = NOT FINISHED (what was asked is still done
with --apply) or, in a dry run, NOT CHECKED; 2 = input error or refused, nothing written; 3 = --apply failed while writing or
reading back: the model may be partly changed, restore it from git.
"""
import argparse, copy, os, sqlite3, struct, sys, tempfile, uuid

import bson

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from copy_mappings import Mpr  # noqa: E402  raw units of an MPR v1 or v2, write keeps ContentsHash

SETTINGS = ("Forms$ConditionalVisibilitySettings", "Forms$ConditionalEditabilitySettings")


def conditions(x, attrs, label=""):
    """(label, settings) of every condition list on one of attrs under x. label: the name of the widget that holds it; a holder
    without a name (a layout grid row) gets the name above it plus its type and place, for example layoutGrid1/LayoutGridRow2."""
    if isinstance(x, dict):
        if x.get("$Type") in SETTINGS and x.get("Attribute") in attrs and isinstance(x.get("Conditions"), list):
            yield label, x
        for v in x.values():
            if isinstance(v, dict):
                yield from conditions(v, attrs, v["Name"] if isinstance(v.get("Name"), str) and v["Name"] else label)
            elif isinstance(v, list):
                for i, e in enumerate(dicts(v), 1):
                    own = e.get("Name")
                    yield from conditions(e, attrs, own if isinstance(own, str) and own else
                                          f"{label}/{str(e.get('$Type')).split('$')[-1]}{i}")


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
        try:
            size = struct.unpack(">H", b[i + 16:i + 18])[0] * struct.unpack(">I", b[i + 28:i + 32])[0]
        except struct.error:   # the header is cut off at the end of the file
            break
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
    ap.add_argument("--show", action="append", default=[], metavar="Module.Document:widget=Value[,Value]",
                    help="add these --add values as visible in this one condition (repeat for more)")
    ap.add_argument("--visible", action="store_true", help="add the value as visible / editable (default: hidden)")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    bad = [x for x in a.attribute if x.count(".") != 2]
    if bad:
        print(f"enum_conditions: --attribute must be Module.Entity.Attribute, got {', '.join(bad)}", file=sys.stderr)
        return 2
    attrs, add, show = set(a.attribute), list(dict.fromkeys(a.add)), {}
    for x in a.show:
        where, _, vals = x.rpartition("=")
        vals = [v for v in vals.split(",") if v]
        if ":" not in where or not vals or set(vals) - set(add):
            print(f"enum_conditions: --show must be Module.Document:widget=Value[,Value] with values given to --add, got {x}", file=sys.stderr)
            return 2
        show.setdefault(where, set()).update(vals)
    try:
        m = Mpr(a.app)
    except ValueError as e:
        print(f"enum_conditions: {e}", file=sys.stderr)
        return 2
    units = m.con.execute("select count(*) from Unit").fetchone()[0]
    good = sum(1 for uid in m.rows if m.decode(uid))
    if not units or good < units:
        print(f"REFUSED: {units - good} of {units} unit(s) of the model can't be read (mprcontents/ missing or incomplete, or empty "
              f"Contents), so their conditions are unknown; nothing written")
        return 2
    full = enum_values([(m.module_of(uid), m.decode(uid)) for uid in m.rows if m.decode(uid)])
    if any(x.startswith("System.") for x in attrs):
        ts = a.toolset or toolset_of(m)
        full.update(system_values(ts) if ts else {})
    for x in sorted(attrs & set(full)):
        wrong = [v for v in add if v not in full[x]]
        if wrong:
            print(f"enum_conditions: the enumeration of {x} has no value {', '.join(wrong)}; it has {', '.join(full[x])}", file=sys.stderr)
            return 2
    unknown = sorted(attrs - set(full))
    if unknown and a.apply:
        print(f"REFUSED: the value list of {', '.join(unknown)} could not be read, so whether the conditions would be complete is unknown; "
              f"nothing written. Give --toolset <mxbuild folder of the target>")
        return 2
    todo, n, lacks, dups, looks, shown, named = [], 0, [], [], [], [], {k: [] for k in show}
    for uid in sorted(m.rows):
        d = m.decode(uid)
        d2 = copy.deepcopy(d)
        mod = m.module_of(uid) or "?"
        qn = f"{mod}.{d.get('Name') or d.get('$Type')}"
        hits, left = [], []
        for label, s in conditions(d2, attrs):
            conds, key = s["Conditions"], f"{qn}:{label}"
            have = [c.get("AttributeValue") for c in dicts(conds)]
            vis = sum(1 for c in dicts(conds) if c.get("EditableVisible"))
            on, off = ("editable", "not editable") if "Editability" in s["$Type"] else ("visible", "hidden")
            if key in named:
                named[key].append(f"{'editability' if on == 'editable' else 'visibility'} on {s['Attribute']}, {vis} of {len(have)} listed values {on}")
            twice = sorted({v for v in have if have.count(v) > 1})
            if twice:
                dups.append((key, twice))
            missing = [v for v in add if v not in have]
            for v in missing:
                new = {"$ID": uuid.uuid4().bytes, "$Type": "Enumerations$Condition", "AttributeValue": v,
                       "EditableVisible": a.visible or v in show.get(key, ())}
                at = next((i for i, c in enumerate(conds) if isinstance(c, dict) and c.get("AttributeValue") == "(empty)"), len(conds))
                conds.insert(at, new)
            if missing:
                hits.append(missing)
                if key in show:
                    yes = [v for v in missing if a.visible or v in show[key]]
                    no = [v for v in missing if v not in yes]
                    shown.append((key, set(missing), f"SHOW {key}: +{', '.join(yes)} {on}" + (f"; +{', '.join(no)} {off}" if no else "")))
                elif not a.visible and vis * 2 >= len(have):
                    looks.append(f"LOOK {key}: {vis} of {len(have)} listed values are {on}; the added ones are {off} here, check whether "
                                 f"they should show (--show {key}=<Value>)")
                elif a.visible and vis * 2 <= len(have):
                    looks.append(f"LOOK {key}: {vis} of {len(have)} listed values are {on}; the added ones are {on} here, check whether "
                                 f"they should be {off} (leave out --visible and name the others with --show)")
            rest = [v for v in full.get(s["Attribute"], ()) if v not in have and v not in add]
            if rest:
                left.append(rest)
        if left:
            lacks.append((qn, len(left), list(dict.fromkeys(v for r in left for v in r))))
        if not hits:
            continue
        if bson.encode(d) != m.rows[uid][1]:
            print(f"REFUSED {qn}: its unit does not re-encode byte for byte; nothing written (report it with the Mendix version)")
            return 2
        todo.append((uid, qn, mod, len(hits), sorted({v for h in hits for v in h}), bson.encode(d2)))
        n += len(hits)
    for key, found in named.items():
        if len(found) > 1:
            print(f"REFUSED --show {key}: {len(found)} conditions have this name ({'; '.join(found)}), and --show sets one only; nothing "
                  f"written. Leave out this --show and set the value in Studio Pro after --apply")
            return 2
    for key, vals in show.items():
        got = set().union(*(g for k, g, _t in shown if k == key))
        if vals - got:
            print(f"REFUSED --show {key}={','.join(sorted(vals - got))}: no condition of that name gets this value now (a wrong name, or the "
                  f"condition already lists the value: undo that edit first); nothing written")
            return 2
    for _uid, qn, _mod, k, vals, _b in todo:
        print(f"ADD {qn}: {k} condition(s) +{', '.join(vals)} ({'visible' if a.visible else 'hidden'}{', except as SHOW says' if any(x[0].startswith(qn + ':') for x in shown) else ''})")
    for line in [t for _k, _g, t in shown] + looks:
        print(line)
    for mod in sorted({t[2] for t in todo}):
        if is_marketplace(m, mod):
            print(f"MARKETPLACE {mod}: a later update of this module replaces these edits; first check whether a newer version "
                  f"carries the values, then the update is the fix"
                  + (" (Workflow Commons 4.13.0 has the 11.18 ones)" if mod == "WorkflowCommons" else ""))
    for qn, k, vals in lacks:
        print(f"LACKS {qn}: {k} condition(s) still miss {', '.join(vals)}")
    for key, vals in dups:
        print(f"DUPLICATE {key}: lists {', '.join(vals)} more than once")
    tail = ("written" if a.apply else "dry run, rerun with --apply (commit the app first), then mx check") if todo else "nothing to write"
    if a.apply and todo:
        try:
            for uid, _qn, _mod, _k, _v, b in todo:
                m.write(uid, b)
            back = Mpr(m.path)
            wrong = [qn for uid, qn, _mod, _k, _v, b in todo if (back.rows.get(uid) or (0, 0))[1] != b]
        except (OSError, sqlite3.Error, ValueError) as e:
            wrong = [f"stopped: {e}"]
        if wrong:
            print(f"WRITE FAILED {', '.join(wrong)}: the model does not read back as written and may be partly changed; restore it from git")
            return 3
    print(f"enum_conditions: {n} condition(s) in {len(todo)} unit(s); {tail}")
    if looks:
        print(f"{len(looks)} LOOK line(s): someone has to look at these conditions; the value written there is a choice, not a fact")
    if unknown:
        print(f"NOT CHECKED: the value list of {', '.join(unknown)} could not be read (--toolset <mxbuild folder of the target>); the "
              f"conditions may lack other values too, and then every CE0456 stays; --apply is refused until it can be read")
    if dups:
        print(f"NOT FINISHED: {len(dups)} condition(s) list a value more than once, and each keeps its CE0456: remove the extra entry, or undo "
              f"the edit that added it")
    if lacks:
        rest = dict.fromkeys(v for _qn, _k, vals in lacks for v in vals)
        print(f"NOT FINISHED: {sum(k for _qn, k, _v in lacks)} condition(s) still lack values, and each keeps its CE0456. Add "
              f"{'these' if len(rest) > 1 else 'this'} too: {' '.join('--add ' + v for v in rest)}")
    return 1 if unknown or lacks or dups else 0


if __name__ == "__main__":
    sys.exit(main())
