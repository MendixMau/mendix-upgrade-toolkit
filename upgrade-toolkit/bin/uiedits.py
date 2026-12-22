#!/usr/bin/env python3
"""uiedits.py: does a localedits.py report show UI edits in a module, show there are none, or not tell?

Why (#381): the --no-baseline route of stepupdate.sh saves no edits, so the report made before the updates is the only record of them.

  uiedits.py <localedits.json> <Module>      the first word of the one line printed is the verdict:
  LISTED   the report names UI edits: its ui rows, and the page, layout, snippet, image or template elements mxcli diff found modified
           or only in the app (an edit inside a page shows only there)
  UNKNOWN  no report, no entry, the installed package could not be read, or the element contents were not compared: that comparison is
           the only one that sees inside a page (a 9.x model has none), or it could not read an element an app page can use
  NONE     both comparisons ran and list nothing. Building blocks and page templates mxcli cannot read do not count: Studio Pro copies
           them into new pages, no page refers to them (11.18 field run: 93 in Atlas_Web_Content alone); the line says how many

Producer of its input: the pipeline's triage step (localedits.py --json). Exit 0; 2 = usage.
"""
import json, sys

TEMPLATES = {"BUILDING_BLOCK", "PAGE_TEMPLATE"}
UI = {"PAGE", "LAYOUT", "SNIPPET", "IMAGE", "IMAGECOLLECTION", "IMAGE_COLLECTION", "MENU"} | TEMPLATES


def names(xs):
    """Element names; an unknown element is {"element": "KIND Name", "reason": ...}, the others are "KIND Name"."""
    return [str(x.get("element", "") if isinstance(x, dict) else x) for x in xs or []]


def of(xs, kinds):
    return [n for n in names(xs) if n.partition(" ")[0] in kinds]


def verdict(report, mod):
    try:
        with open(report, encoding="utf-8") as f:
            e = next((x for x in json.load(f) if isinstance(x, dict) and x.get("name") == mod), None)
    except (OSError, ValueError, TypeError):
        return "UNKNOWN", "no localedits report to read" + (f" ({report})" if report else " (--localedits not given)")
    if e is None:
        return "UNKNOWN", f"the localedits report has no entry for {mod}"
    el = e.get("elements") if isinstance(e.get("elements"), dict) else {}
    rows = [f"{str(x.get('kind', '')).upper()} {str(x.get('name', '')).split('.', 1)[-1]}" for x in e.get("ui") or []]
    rows = list(dict.fromkeys(rows + of(el.get("modified"), UI) + of(el.get("onlyInstalled"), UI)))
    if rows:
        return "LISTED", f"localedits lists {len(rows)}: {', '.join(rows[:12])}{' and more' if len(rows) > 12 else ''}"
    if e.get("ui") is None:
        return "UNKNOWN", "localedits could not read the installed package" + (f" ({'; '.join(map(str, e['domain_error']))[:160]})" if e.get("domain_error") else "")
    if not el or e.get("elements_error"):
        return "UNKNOWN", "localedits did not compare what is inside its pages (" + str(e.get("elements_error") or "no mxcli diff in the report")[:160] + ")"
    blind = of(el.get("unknown"), UI - TEMPLATES)
    if blind:
        return "UNKNOWN", f"mxcli could not read {len(blind)} of its UI elements: {', '.join(blind[:12])}{' and more' if len(blind) > 12 else ''}"
    tpl = len(of(el.get("unknown"), TEMPLATES))
    return "NONE", f"localedits ({report}) lists no UI edits in {mod}" + (f" ({tpl} building blocks or page templates could not be read)" if tpl else "")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr); sys.exit(2)
    print(" ".join(" ".join(verdict(sys.argv[1], sys.argv[2])).split()))
