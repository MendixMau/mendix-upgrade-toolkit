#!/usr/bin/env python3
"""appid_restore.py: put the app's own Sprintr App ID (`sprintrapp`) back where a module update reset it (repair row 5, GH-213).

  appid_restore.py <app dir|.mpr> --from <old .mpr|dir> [--apply]

Why (field issue GH-213): force-updating Atlas_Core and FeedbackModule reset the feedback widget's App ID in four places
(the snippet and the building block `FeedbackWidget`, the layouts `NativePhone_Default` and `NativePhone_TopBarOnly`; Atlas_Core
4.7.1 even ships another app's ID in the native layouts). `mx check` reports 0 errors; only Studio Pro shows CE9500.
widgetvalues.py (APP_LEVEL_PROPS) finds it as WIDGET-RESET and exits 1; this writes the value back.

The old model is the app before the update (the run's original.mpr, or `git show <commit>:<app>.mpr > old.mpr`; a Git/v2
project is passed as the folder that holds its mprcontents/). Every occurrence of an app-level property in a Page, Snippet,
Layout or BuildingBlock of ANY module is compared with the same widget (document + widget name) in the old model:
  OK        the value is the old one: nothing to do
  RESTORE   it is empty or another value now: the old value of THAT widget goes back (--apply writes it; dry run lists it)
Nothing else is written, and a value is never taken from anywhere but the old widget itself. Listed, never written:
  DISAGREE   the old model holds more than one value for the property: which one is the app's is not for a script to pick
             (the whole property is left alone; every occurrence is listed with its old value)
  NO-OLD     the old widget had no value (or does not exist) and the new one holds one: nothing to put back, a person decides
  GONE       the old widget has a value but the new model has no such widget instance, or its package no longer has the property
  AMBIGUOUS  two widgets of that name in one document
A model with no value for the property in the old model gets no write at all ("nothing to restore").

Dry run unless --apply; commit the app before --apply. Only the widget's `PrimitiveValue` of the occurrence changes; a
unit whose BSON does not re-encode byte for byte is refused (exit 2) so nothing else can change. Run mx update-widgets
and mx check after, and bin/widgetvalues.py <old> <app> to see the reset lines gone.
Who runs it: the owner, as a repair commit (like widgetrestore.py, repair row 33): the pipeline notes a widget reset
(widgetvalues_note) and never writes a widget value back itself, and a write to the model needs a commit of its own.
Writes MPR v1 (Unit.Contents + ContentsHash) and v2 (mprcontents/*.mxunit).
Exit: 0 = every occurrence matches the old model (or --apply wrote them all and nothing is listed),
      1 = something is still to restore (dry run) or is listed and was not written,
      2 = refused (a project cannot be read, a unit does not re-encode byte for byte).
"""
import argparse, os, sqlite3, sys

import bson

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..")]
from copy_mappings import Mpr  # noqa: E402
from widgetdrop import find, value  # noqa: E402
from widgetvalues import APP_LEVEL_PROPS, DOC_TYPES  # noqa: E402


def die(msg):
    print(f"appid_restore: REFUSED: {msg}")
    sys.exit(2)


def occurrences(m):
    """{(document qn, widget name): [(unit id, document, value dict, text)]} for every app-level property of a pluggable
    widget in a Page, Snippet, Layout or BuildingBlock of any module; text is '' when nothing is set."""
    out = {}
    for uid in m.rows:
        d = m.decode(uid)
        if not d or d.get("$Type") not in DOC_TYPES or not d.get("Name") or d.get("Excluded") is True:
            continue
        mod = m.module_of(uid)
        if not mod:
            continue
        qn = f"{mod}.{d['Name']}"
        for w in find(d, lambda x: x.get("$Type") == "CustomWidgets$CustomWidget" and x.get("Name")):
            keys = {repr(pt.get("$ID")): pt.get("PropertyKey")
                    for pt in find(w.get("Type") or {}, lambda x: x.get("$Type") == "CustomWidgets$WidgetPropertyType")}
            for p in (w.get("Object") or {}).get("Properties") or []:
                key = keys.get(repr(p.get("TypePointer"))) if isinstance(p, dict) else None
                if key in APP_LEVEL_PROPS and isinstance(p.get("Value"), dict):
                    out.setdefault((qn, w["Name"], key), []).append((uid, d, p["Value"], value(p["Value"])))
    return out


def show(v):
    return f'"{v}"' if v else "empty"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--from", dest="old", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    try:
        cur, old = Mpr(a.project), Mpr(a.old)
    except (ValueError, sqlite3.Error) as e:
        die(str(e))
    oo, no = occurrences(old), occurrences(cur)
    print(f"appid_restore: {os.path.basename(cur.path)} against {os.path.basename(old.path)} ({', '.join(APP_LEVEL_PROPS)})")
    lines, ok, todo, listed = [], 0, [], 0
    for prop in APP_LEVEL_PROPS:
        olds = {k: v for k, v in oo.items() if k[2] == prop}
        values = sorted({v[0][3] for v in olds.values() if len(v) == 1 and v[0][3]})
        if len(values) > 1:       # the old app disagrees with itself: list every occurrence, restore none
            for k in sorted(olds):
                listed += 1
                lines.append(f"  DISAGREE {k[0]} {k[1]} {prop}: old {show(olds[k][0][3])}; the old model holds {len(values)} different values, none restored")
            for k in sorted(k for k in no if k[2] == prop and k not in olds):
                listed += 1
                lines.append(f"  NO-OLD {k[0]} {k[1]} {prop}: now {show(no[k][0][3])}, not in the old model")
            continue
        for k in sorted(set(olds) | {k for k in no if k[2] == prop}):
            o, n = olds.get(k), no.get(k)
            ov = o[0][3] if o and len(o) == 1 else ""
            if (o and len(o) > 1) or (n and len(n) > 1):
                listed += 1
                lines.append(f"  AMBIGUOUS {k[0]} {k[1]} {prop}: more than one widget of that name in the document, not touched")
            elif n is None:
                if ov:
                    listed += 1
                    lines.append(f"  GONE {k[0]} {k[1]} {prop}: old {show(ov)}; no such widget instance or property in the new model")
            elif ov and n[0][3] == ov:
                ok += 1
            elif ov:
                todo.append((k, n[0], ov))
                lines.append(f"  RESTORE {k[0]} {k[1]} {prop}: {show(n[0][3])} -> {show(ov)}")
            elif n[0][3]:
                listed += 1
                lines.append(f"  NO-OLD {k[0]} {k[1]} {prop}: now {show(n[0][3])}; the old widget had no value, nothing to put back")
            else:
                ok += 1                       # empty before and now
    if lines:
        print("\n".join(lines))
    if not any(t[3] for v in oo.values() for t in v):
        print("appid_restore: the old model holds no value for it: nothing to restore, nothing written"
              + (f"; {listed} occurrence(s) listed above" if listed else ""))
        return 1 if listed else 0
    if todo and a.apply:
        for uid in {t[1][0] for t in todo}:     # refuse before writing anything
            if bson.encode(cur.decode(uid)) != cur.rows[uid][1]:
                die(f"{cur.decode(uid).get('Name')}: its unit does not re-encode byte for byte; not edited (report it with the Mendix version)")
        for k, (uid, d, v, _t), ov in todo:
            v["PrimitiveValue"] = ov
        for uid in {t[1][0] for t in todo}:
            cur.write(uid, bson.encode(cur.decode(uid)))
    tail = (f"{len(todo)} restored" if a.apply else f"{len(todo)} to restore" + (" (dry run: rerun with --apply, commit the app first)" if todo else ""))
    print(f"appid_restore: {ok} ok, {tail}, {listed} listed and not written"
          + ("; now run mx update-widgets, mx check and bin/widgetvalues.py" if todo and a.apply else ""))
    return 1 if (listed or (todo and not a.apply)) else 0


if __name__ == "__main__":
    sys.exit(main())
