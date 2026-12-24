#!/usr/bin/env python3
"""uiedits.py: does a localedits.py report show UI edits in a module, show there are none, or not tell?

Why (#381): the --no-baseline route of stepupdate.sh saves no edits, so the report made before the updates is the only record of them.

  uiedits.py <localedits.json> <Module>      the first word of the one line printed is the verdict:
  LISTED      the report names UI edits: its ui rows, and the elements mxcli diff lists that the comparison with the package
              (uicompare.py, "ui_checked" in the report) found different
  UNKNOWN     no report, no entry, the installed package could not be read, mxcli diff failed or could not read an element an app page can
              use, or an element it lists could not be compared with the package
  NOTCOMPARED the report was made without mxcli diff (a 9.x model has none): the offline comparison of pages, layouts and snippets lists
              nothing; only which widgets a page has and what they point at was compared (SHALLOW)
  NONE        both comparisons ran and list nothing; the line names the rows of mxcli diff that were set aside as equal to the package, and
              what that comparison does not see. Building blocks and page templates mxcli cannot read do not count: Studio Pro copies
              them into new pages, no page refers to them (11.18 field run: 93 in Atlas_Web_Content alone); the line says how many

  uiedits.py --changes <localedits.json> <Module>   every change the report records in the module, screens or not, one per line

Producer of its input: the pipeline's triage step (localedits.py --json). Exit 0; 2 = usage.
"""
import json, sys

TEMPLATES = {"BUILDING_BLOCK", "PAGE_TEMPLATE"}
UI = {"PAGE", "LAYOUT", "SNIPPET", "IMAGE", "IMAGECOLLECTION", "IMAGE_COLLECTION", "MENU"} | TEMPLATES
BLIND = "it does not see a widget value set back to its default, a widget's default text removed or a changed design property value"
SHALLOW = ("only which widgets a page has and what they point at was compared; texts, styling, data filters, attribute bindings and "
           "visibility were not")


def names(xs):
    """["KIND Name"] without the module; mxcli writes an unknown element as {"element": "KIND Name", "reason": ...}, the others as "KIND Name"."""
    ns = [str(x.get("element") or f"{x.get('type', '')} {x.get('name', '')}") if isinstance(x, dict) else str(x) for x in xs or []]
    return [f"{k} {n.split('.', 1)[-1]}" for k, _, n in (s.partition(" ") for s in ns)]


def of(xs, kinds):
    return [n for n in names(xs) if n.partition(" ")[0] in kinds]


def some(xs):
    return f"{', '.join(xs[:12])}{' and more' if len(xs) > 12 else ''}"


def judged(e):
    """The UI elements mxcli diff lists as modified: ([different from the package], [equal to it], [nothing could tell])."""
    mod = of((e.get("elements") or {}).get("modified"), UI)
    c = e.get("ui_checked") or {}
    real, same = [n for n in mod if n in (c.get("different") or {})], [n for n in mod if n in (c.get("same") or [])]
    return real, same, [n for n in mod if n not in real and n not in same]


def confirmed(e):
    """What mxcli diff lists as modified and counts as an edit of the app: a screen only when the comparison with the package found it
    different (judged), any other kind of element as mxcli lists it. Jar rows are the package's own."""
    mod = names((e.get("elements") or {}).get("modified"))
    return judged(e)[0] + [n for n in mod if n.partition(" ")[0] not in UI | {"JAR_DEPENDENCY"}]


DID = {"ADDED": "made in the app", "REMOVED": "deleted in the app", "CHANGED": "changed in the app"}


def changes(e):
    """["microflow OwnFlow: made in the app"]: every change of the app a localedits entry records in the module, of any kind, that an update
    without a baseline replaces. Jar rows and screens found equal to the package are no change of the app."""
    out = {}
    for k in ("ui", "domain", "logic", "config", "files"):
        for x in e.get(k) or []:
            if x.get("kind") != "jar":
                n = str(x.get("path") or x.get("name") or "").removeprefix(f"{e.get('name')}.")
                out.setdefault(f"{x.get('kind', '')} {n}".strip(), DID.get(x.get("change"), "changed in the app"))
    el, seen = e.get("elements") or {}, {k.lower().replace("_", "") for k in out}
    for ns, did in ((confirmed(e), DID["CHANGED"]), (judged(e)[2], "may be changed in the app"), (names(el.get("onlyInstalled")), DID["ADDED"]),
                    (names(el.get("onlyPackage")), DID["REMOVED"])):
        for n in ns:
            if n.partition(" ")[0] != "JAR_DEPENDENCY" and n.lower().replace("_", "") not in seen:
                k, _, name = n.partition(" ")
                out.setdefault(f"{k.lower().replace('_', ' ')} {name}", did)
    return [f"{k}: {v}" for k, v in sorted(out.items())]


def entry(report, mod):
    """The module's entry in the report, or None."""
    try:
        with open(report, encoding="utf-8") as f:
            return next((x for x in json.load(f) if isinstance(x, dict) and x.get("name") == mod), None)
    except (OSError, ValueError, TypeError):
        return None


def verdict(report, mod):
    try:
        with open(report, encoding="utf-8") as f:
            e = next((x for x in json.load(f) if isinstance(x, dict) and x.get("name") == mod), None)
    except (OSError, ValueError, TypeError):
        return "UNKNOWN", "no localedits report to read" + (f" ({report})" if report else " (--localedits not given)")
    if e is None:
        return "UNKNOWN", f"the localedits report has no entry for {mod}"
    el = e.get("elements") if isinstance(e.get("elements"), dict) else {}
    real, same, open_ = judged(e)
    rows = [f"{str(x.get('kind', '')).upper()} {str(x.get('name', '')).split('.', 1)[-1]}" for x in e.get("ui") or []]
    rows = list(dict.fromkeys(rows + real + of(el.get("onlyInstalled"), UI)))
    if rows:
        return "LISTED", f"localedits lists {len(rows)}: {some(rows)}"
    if e.get("ui") is None:
        return "UNKNOWN", "localedits could not read the installed package" + (f" ({'; '.join(map(str, e['domain_error']))[:160]})" if e.get("domain_error") else "")
    if not el and not e.get("elements_error") and not e.get("contents_compared"):
        return "NOTCOMPARED", f"localedits ran without mxcli diff: {SHALLOW}"
    if not el or e.get("elements_error"):
        return "UNKNOWN", f"mxcli diff failed, so what is inside its pages was not compared ({str(e.get('elements_error') or 'no answer')[:160]})"
    if open_:
        why = (e.get("ui_checked") or {}).get("unknown") or {}
        return "UNKNOWN", (f"mxcli diff lists {len(open_)} UI element(s) and nothing shows whether they are edits: "
                           + some([n + (f" ({why[n][:80]})" if n in why else "") for n in open_])
                           + ("" if "ui_checked" in e else "; the report is older than that comparison, a new triage makes it"))
    blind = of(el.get("unknown"), UI - TEMPLATES)
    if blind:
        return "UNKNOWN", f"mxcli could not read {len(blind)} of its UI elements: {some(blind)}"
    if el.get("verified") is False and not el.get("unknown"):
        return "UNKNOWN", "mxcli diff says its answer is not complete and does not say what is missing"
    tpl = len(of(el.get("unknown"), TEMPLATES))
    return "NONE", (f"localedits ({report}) lists no UI edits in {mod}" + (f" ({tpl} building blocks or page templates could not be read)" if tpl else "")
                    + (f"; {len(same)} that mxcli diff lists were set aside, equal to the package but for what Mendix writes itself ({some(same)}; {BLIND})" if same else ""))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--changes":
        print("\n".join(changes(entry(*sys.argv[2:]) or {}))); sys.exit(0)
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr); sys.exit(2)
    print(" ".join(" ".join(verdict(sys.argv[1], sys.argv[2])).split()))
