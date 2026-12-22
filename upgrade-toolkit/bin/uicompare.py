#!/usr/bin/env python3
"""uicompare.py: is a page, snippet or layout that `mxcli marketplace diff` calls modified really different from the package?

Why (review of #383): in the 11.18 field run all 8 snippets of WorkflowCommons and all 3 pages of FeedbackModule that mxcli diff listed
were equal to the package but for what Mendix writes itself when it stores a newer widget or converts the model.

  localedits.py calls check() with both models and writes the answer as "ui_checked" in localedits.json; uiedits.py and buildowner.py read it.
      different  {"KIND Name": first difference}     same  ["KIND Name"]     unknown  {"KIND Name": why it could not be compared}

Only rows mxcli diff lists are compared, never whole modules: alone it calls 6 untouched pages of Administration changed (a package made
in an older Mendix version stores the same page in other fields).
Left out: ids, canvas sizes, widget properties only one of the two widget versions has, an empty text template the package leaves out, a
widget value that is the widget's own default in the app, and WHICH design properties a widget has (their storage changes between
versions). So it does NOT see a widget value set back to its default, nor a changed design property value (BLIND).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import uiedits  # noqa: E402

TYPES = {"PAGE": "Forms$Page", "SNIPPET": "Forms$Snippet", "LAYOUT": "Forms$Layout"}
SKIP = {"$ID", "TypePointer", "CanvasWidth", "CanvasHeight", "Size", "RelativeMiddlePoint"}
GONE = "(not there)"


def prop_types(x, out):
    """{id of a widget's property type: (its key, its default value)}: a stored value points at its type by id."""
    if isinstance(x, dict):
        if x.get("$Type") == "CustomWidgets$WidgetPropertyType":
            out[bytes(x["$ID"])] = (str(x.get("PropertyKey") or x.get("Key")), (x.get("ValueType") or {}).get("DefaultValue") or "")
        x = x.values()
    if not isinstance(x, (str, bytes)) and hasattr(x, "__iter__"):
        for v in x:
            prop_types(v, out)
    return out


def meaning(x, types):
    if isinstance(x, dict):
        t = x.get("$Type", "")
        if t == "CustomWidgets$WidgetObject":
            props = {}
            for p in x["Properties"]:
                if isinstance(p, dict):
                    key, default = types.get(bytes(p["TypePointer"]), ("?", None))
                    v = meaning(p["Value"], types)
                    if isinstance(v, dict):
                        v["is default"] = (v.get("PrimitiveValue") or v.get("Expression") or "") == default
                    props[key] = v
            return {"props": props}
        out = {k: meaning(v, types) for k, v in x.items() if k not in SKIP and k != "DesignProperties" and not (t == "CustomWidgets$CustomWidget" and k == "Type")}
        if t == "CustomWidgets$CustomWidget":
            out["WidgetId"] = (x.get("Type") or {}).get("WidgetId")
        out["has design properties"] = any(isinstance(p, dict) for p in x.get("DesignProperties") or [])
        return out
    if isinstance(x, list):
        return [meaning(v, types) for v in x if isinstance(v, bool) or not isinstance(v, int)]   # an int is the list's storage marker
    if isinstance(x, bytes):
        return "id" if len(x) == 16 else x.hex()
    return x


def differ(pkg, app, path, out):
    if type(pkg) is not type(app):
        if not (path.endswith("/TextTemplate") and app is None):
            out.append((path, pkg, app))
    elif isinstance(pkg, dict):
        default = app.get("is default")
        for k in sorted((set(pkg) | set(app)) - {"is default"}):
            if default and k in ("PrimitiveValue", "Expression"):
                continue
            if k in pkg and k in app:
                differ(pkg[k], app[k], f"{path}/{k}", out)
            elif not path.endswith("/props") and (pkg.get(k) or app.get(k)) not in (None, "", [], False):
                out.append((f"{path}/{k}", pkg.get(k, GONE), app.get(k, GONE)))
    elif isinstance(pkg, list):
        if len(pkg) != len(app):
            out.append((path, f"{len(pkg)} items", f"{len(app)} items"))
        else:
            for i, (p, a) in enumerate(zip(pkg, app)):
                differ(p, a, f"{path}[{i}]", out)
    elif pkg != app:
        out.append((path, pkg, app))
    return out


def check(app_model, pkg_model, mod, elements):
    res = {"different": {}, "same": [], "unknown": {}}
    docs = [{(d.type, d.qn): d.data for d in m.all_docs if d.module == mod} for m in (app_model, pkg_model)]
    for n in uiedits.of((elements or {}).get("modified"), uiedits.UI):
        kind, _, name = n.partition(" ")
        app, pkg = (d.get((TYPES.get(kind), f"{mod}.{name}")) for d in docs)
        if kind not in TYPES:
            res["unknown"][n] = "this kind of element is not compared"
        elif app is None or pkg is None:
            res["unknown"][n] = "not found in the " + ("app" if app is None else "package")
        else:
            try:
                rows = differ(*(meaning(d, prop_types(d, {})) for d in (pkg, app)), "", [])
            except Exception as e:   # an unexpected shape is "not compared", never "same"
                res["unknown"][n] = f"{type(e).__name__}: {e}"
                continue
            if rows:
                p, a, b = rows[0]
                res["different"][n] = f"{p.split('/')[-1]}: {str(a)[:60]!r} in the package, {str(b)[:60]!r} in the app" + (f" (and {len(rows) - 1} more)" if rows[1:] else "")
            else:
                res["same"].append(n)
    return res
