#!/usr/bin/env python3
"""uicompare.py: is a page, snippet or layout that `mxcli marketplace diff` calls modified really different from the package?

Why (review of #383): in the 11.18 field run all 8 snippets of WorkflowCommons and all 3 pages of FeedbackModule that mxcli diff listed
were equal to the package but for what Mendix writes itself when it stores a newer widget or converts the model.

  localedits.py calls check() with both models and writes the answer as "ui_checked" in localedits.json; uiedits.py and buildowner.py read it.
      different  {"KIND Name": first difference}     same  ["KIND Name"]     unknown  {"KIND Name": why it could not be compared}

Only rows mxcli diff lists are compared, never whole modules: alone it calls 6 untouched pages of Administration changed (a package made
in an older Mendix version stores the same page in other fields).
Left out: ids, canvas sizes, widget properties only the package's widget version has, a property only the app's version has while it is empty
or holds nothing but its default, a text template missing in the app when the package's text is empty or the widget's own default, a widget value
that is the widget's own default in the app, and WHICH design properties a widget has (their storage changes between versions). So it does
NOT see a widget value set back to its default, a widget's default text removed, nor a changed design property value (uiedits.BLIND).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import uiedits  # noqa: E402

TYPES = {"PAGE": "Forms$Page", "SNIPPET": "Forms$Snippet", "LAYOUT": "Forms$Layout"}
SKIP = {"$ID", "TypePointer", "CanvasWidth", "CanvasHeight", "RelativeMiddlePoint"}
GONE = "(not there)"


def prop_types(x, out):
    """{id of a widget's property type: (its key, its default value, its default texts, its first selection type)}: a stored value points at its type by id."""
    if isinstance(x, dict):
        if x.get("$Type") == "CustomWidgets$WidgetPropertyType":
            vt = x.get("ValueType") or {}
            out[bytes(x["$ID"])] = (str(x.get("PropertyKey") or x.get("Key")), vt.get("DefaultValue") or "",
                                    {z.get("Text") for z in vt.get("Translations") or [] if isinstance(z, dict)},
                                    next((s for s in vt.get("SelectionTypes") or [] if isinstance(s, str)), "None"))
        x = x.values()
    if not isinstance(x, (str, bytes)) and hasattr(x, "__iter__"):
        for v in x:
            prop_types(v, out)
    return out


def texts(x):
    """Every text that is not empty in a stored text template."""
    if isinstance(x, dict):
        own = [x["Text"]] if x.get("$Type") == "Texts$Translation" and x.get("Text") else []
        return own + [t for v in x.values() for t in texts(v)]
    return [t for v in x for t in texts(v)] if isinstance(x, list) else []


def holds(v):
    """What a widget property that only the app's version has holds besides its default, or None. Mendix itself writes the first
    selection type the widget allows (Single for a combo box's list that only allows Single and Multi)."""
    for k, x in v.items() if isinstance(v, dict) else []:
        if k in ("PrimitiveValue", "Expression"):
            if x and not v["is default"]:
                return x
        elif k == "TextTemplate":
            if texts(x) and not v["default text"]:
                return texts(x)[0]
        elif k == "Selection":
            if x and x != v["first selection"]:
                return x
        elif k not in ("$Type", "is default", "default text", "first selection") and x not in (None, "", [], False):
            if not (isinstance(x, dict) and x.get("$Type") == "Forms$NoAction"):
                return f"{k} set"
    return None


def meaning(x, types):
    if isinstance(x, dict):
        t = x.get("$Type", "")
        if t == "CustomWidgets$WidgetObject":
            props = {}
            for p in x["Properties"]:
                if isinstance(p, dict):
                    key, default, words, first = types.get(bytes(p["TypePointer"]), ("?", None, set(), "None"))
                    v = meaning(p["Value"], types)
                    if isinstance(v, dict):
                        v["is default"] = (v.get("PrimitiveValue") or v.get("Expression") or "") == default
                        v["default text"] = set(texts(v.get("TextTemplate"))) <= words   # true for an empty one too
                        v["first selection"] = first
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


def differ(pkg, app, path, out, reset=False):
    """reset: also list a widget value that is the widget's own default in the app and something else in the package. Off for a package read
    as it is, where an older widget version has other defaults; on when both sides were saved by the same tool on the same widgets."""
    if type(pkg) is not type(app):
        if not (path.endswith("/TextTemplate") and app is None and not texts(pkg)):
            out.append((path, pkg, app))
    elif isinstance(pkg, dict):
        default = app.get("is default")
        for k in sorted((set(pkg) | set(app)) - {"is default", "default text", "first selection"}):
            if k == "TextTemplate" and app.get(k, GONE) is None and pkg.get("default text"):
                continue
            if default and k in ("PrimitiveValue", "Expression"):
                said = [x.get("PrimitiveValue") or x.get("Expression") or "" for x in (pkg, app)]   # a newer widget keeps the same value in the other field
                if not reset or said[0] in ("", said[1]):   # not set in the package: the widget filled it in
                    continue
            if k in pkg and k in app:
                differ(pkg[k], app[k], f"{path}/{k}", out, reset)
            elif path.endswith("/props"):
                if k in app and holds(app[k]):
                    out.append((f"{path}/{k}", GONE, holds(app[k])))
            elif (pkg.get(k) or app.get(k)) not in (None, "", [], False):
                out.append((f"{path}/{k}", pkg.get(k, GONE), app.get(k, GONE)))
    elif isinstance(pkg, list):
        if len(pkg) != len(app):
            out.append((path, f"{len(pkg)} items", f"{len(app)} items"))
        else:
            for i, (p, a) in enumerate(zip(pkg, app)):
                differ(p, a, f"{path}[{i}]", out, reset)
    elif pkg != app:
        out.append((path, pkg, app))
    return out


def why(pkg, app, reset=False):
    """None when two stored documents mean the same, else the first difference in words."""
    rows = differ(*(meaning(d, prop_types(d, {})) for d in (pkg, app)), "", [], reset)
    if not rows:
        return None
    p, a, b = rows[0]
    return f"{p.split('/')[-1]}: {str(a)[:60]!r} in the package, {str(b)[:60]!r} in the app" + (f" (and {len(rows) - 1} more)" if rows[1:] else "")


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
                diff = why(pkg, app)
            except Exception as e:   # an unexpected shape is "not compared", never "same"
                res["unknown"][n] = f"{type(e).__name__}: {e}"
                continue
            if diff:
                res["different"][n] = diff
            else:
                res["same"].append(n)
    return res
