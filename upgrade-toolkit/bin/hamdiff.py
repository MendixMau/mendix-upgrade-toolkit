#!/usr/bin/env python3
"""hamdiff.py: what the app changed inside its Marketplace modules, listed with the Mendix CLI ("HAM") and no mxcli.

Why: HAM's module replace drops every change of the app without a word (field pilot: 20 of them on one app), and it has no command that
lists them. The package's pages cannot be read next to the app's as they are: the package was saved by another Mendix version.

  hamdiff.py <App.mpr> MODULE=PACKAGE.mpk ... [--json OUT]

How: the app is copied to a scratch folder (the app itself is only read), the Mendix CLI saves that copy, and in a second copy it puts
each package back over its module. Both sides are then written by the same tool in the same Mendix version, on the app's own widgets,
and every document, entity, association, module role and jar dependency is compared by name, its contents by uicompare.py; styling
settings too. Not seen: a widget's default text removed, a widget value the package leaves empty and the app holds as the widget's default, the folder a document is in, a note in the domain model, and settings of the
module itself other than its jar dependencies.
A 10.x app is compared in the Mendix CLI's oldest 11.x engine: only in the copies.

Output, per module, the fields localedits.py reads from `mxcli marketplace diff --json`, and "ui_checked" as uicompare.check() writes it:
  modified       ["KIND Name"] differs from the package       onlyInstalled  made in the app      onlyPackage  deleted in the app
  unknown        [{"element", "reason"}] could not be compared             verified  false when there is one
or {"error": why} for a module that could not be compared: never "no edits".
A package of a much older version can differ where nobody changed anything (its own old widgets): it is listed, a person decides.
Env: MENDIX_BIN (else `mendix` on PATH, else ~/.local/bin/mendix), TMPDIR. The Marketplace key is not passed on.
Exit: 0 every module compared (edits or not), 1 a module could not be compared, 2 usage, 3 no Mendix CLI, 4 the app could not be opened.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import uicompare  # noqa: E402
import uiedits  # noqa: E402

LEAVE = {".git", ".mendix-cache", ".mxcli", ".stepupdate", "deployment", "releases", "node_modules"}
KIND = {"DocumentTemplate": "DOCUMENT_TEMPLATE", "MenuDocument": "MENU", "Images$ImageCollection": "IMAGE_COLLECTION"}
STAMP = "0.0.0-hamdiff"
IDLE = 600   # seconds one Mendix CLI call may take


class Stop(Exception):
    pass


def binary():
    b = os.environ.get("MENDIX_BIN") or shutil.which("mendix") or os.path.expanduser("~/.local/bin/mendix")
    return b if os.path.isfile(b) and os.access(b, os.X_OK) else None


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def script(tool, mpr, body, work):
    """One Mendix CLI script on a scratch copy. Raises Stop with the tool's own last line."""
    f = os.path.join(work, "run.scm")
    with open(f, "w", encoding="utf-8") as h:
        h.write(f"(import (scheme base) (mendix))\n{body}\n(save!)\n")
    env = {k: v for k, v in os.environ.items() if k != "MENDIX_PAT"}
    env.update(DENO_NO_UPDATE_CHECK="1", NO_COLOR="1")
    try:
        p = subprocess.run([tool, "script", "run", mpr, f], capture_output=True, text=True, env=env, timeout=IDLE)
    except subprocess.TimeoutExpired:
        raise Stop(f"the Mendix CLI did not finish in {IDLE} s")
    except OSError as e:
        raise Stop(f"the Mendix CLI did not start: {e.strerror}")
    if p.returncode:
        said = [x.strip() for x in (p.stdout + p.stderr).splitlines() if x.strip()]
        raise Stop(f"the Mendix CLI refused (exit {p.returncode}): {said[-1][:300] if said else 'no output'}")


def kind(t):
    if t in KIND:
        return KIND[t]
    n = t.split("$")[-1]
    return KIND.get(n) or re.sub(r"\d", "", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", n.replace("JavaScript", "Javascript"))).upper()   # letters only: stepupdate.sh reads it


def elements(model, mod):
    """{("KIND", name): stored data} of one module: its documents, and its entities and associations one by one."""
    out = {(kind(d.type), d.name if hasattr(d, "name") else d.qn.split(".", 1)[1]): d.data for d in model.all_docs if d.module == mod}
    for uid, (_c, _n, d) in model.units.items():
        t = d.get("$Type")
        if t == "DomainModels$DomainModel" and model._module_of(uid)[0] == mod:
            for key, k in (("Entities", "ENTITY"), ("Associations", "ASSOCIATION"), ("CrossAssociations", "ASSOCIATION")):
                for x in d.get(key) or []:
                    if isinstance(x, dict):
                        out[(k, x["Name"])] = {a: b for a, b in x.items() if a not in ("Location", "ParentConnection", "ChildConnection")}
        elif t == "Security$ModuleSecurity" and model._module_of(uid)[0] == mod:
            for x in d.get("ModuleRoles") or []:
                if isinstance(x, dict):
                    out[("MODULE_ROLE", x["Name"])] = x
        elif t == "Projects$ModuleSettings" and model._module_of(uid)[0] == mod:
            for x in d.get("JarDependencies") or []:
                if isinstance(x, dict):
                    out[("JAR_DEPENDENCY", f"{x.get('GroupId')}:{x.get('ArtifactId')}")] = x
    return out


def setting(v):
    """The value of a design property: an option, a colour or other free value, or a toggle that is on. Another kind is an error: not compared."""
    t = str(v.get("$Type")).split("$")[-1]
    if t == "ToggleDesignPropertyValue":
        return "on"
    if t in ("OptionDesignPropertyValue", "CustomDesignPropertyValue"):
        return str(v["Option"] if t.startswith("Option") else v["Value"])
    if t == "CompoundDesignPropertyValue":
        return ""
    raise ValueError(f"design property value {t}")


def styles(x, out):
    """The design properties of every widget in the order of the document, spacing in one notation: older packages say `Spacing top:
    Outer large` where the app says `Spacing: margin-top L`, and `Hide on phone` for `Hide on: Phone`. Needs no path: it is only asked when the documents are otherwise equal."""
    if isinstance(x, dict):
        if "DesignProperties" in x:
            got = set()
            for d in x["DesignProperties"] or []:
                if isinstance(d, dict):
                    key, v = str(d.get("Key")).lower(), d.get("Value") or {}
                    option = setting(v)
                    side, size = re.fullmatch(r"spacing (top|right|bottom|left)", key), option.lower().split(" ")
                    if side and len(size) == 2 and size[0] in ("inner", "outer"):
                        got.add(("spacing", f"{'padding' if size[0] == 'inner' else 'margin'}-{side[1]}", "none" if size[1] == "none" else size[1][:1]))
                    elif isinstance(v.get("Properties"), list):
                        got |= {(key, str(q.get("Key")).lower(), setting(q.get("Value") or {}).lower()) for q in v["Properties"] if isinstance(q, dict)}
                    elif re.fullmatch(r"hide on \w+", key):
                        got.add(("hide on", key[8:], option.lower()))
                    else:
                        got.add((key, "", option.lower()))
            out.append(got)
        for k, v in x.items():
            if k != "DesignProperties":
                styles(v, out)
    elif isinstance(x, list):
        for v in x:
            styles(v, out)
    return out


def restyled(pkg, app):
    p, a = styles(pkg, []), styles(app, [])
    if len(p) != len(a):
        return "design properties: another number of styled widgets"
    for x, y in zip(p, a):
        if x != y:
            say = lambda z: ", ".join(sorted(": ".join(str(w) for w in t if w) for t in z)) or "none"
            return f"design properties: {say(x - y)[:80]} in the package, {say(y - x)[:80]} in the app"
    return None


def pointed(d, names):
    """A microflow, entity or other document without screens, its ids replaced by what they point at: the place of that element in the
    document, or the name of an entity. A flow drawn to another action is a change."""
    order = {}

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("$ID"), bytes):
                order[bytes(x["$ID"])] = f"element {len(order)}"
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    def put(x):
        if isinstance(x, dict):
            return {k: v if k == "$ID" else put(v) for k, v in x.items()}
        if isinstance(x, list):
            return [put(v) for v in x]
        if isinstance(x, bytes) and len(x) == 16:
            return order.get(bytes(x)) or names.get(bytes(x), "elsewhere")
        return x
    walk(d)
    return put(d)


def entity_names(model):
    return {bytes(e["$ID"]): f"{model._module_of(u)[0]}.{e['Name']}" for u, (_c, _n, d) in model.units.items() if d.get("$Type") == "DomainModels$DomainModel"
            for e in d.get("Entities") or [] if isinstance(e, dict)}


def differs(k, pkg, app, pkg_names, app_names):
    """None when two elements of kind k mean the same, else the first difference. The names: entity_names() of each side's model."""
    if k in uiedits.UI:
        return uicompare.why(pkg, app, True) or restyled(pkg, app)
    return uicompare.why(pointed(pkg, pkg_names), pointed(app, app_names), True)


def content_id(k, d, names):
    """A hash of everything an element holds, ids left out: the same for two savings of the same element, another one after any change."""
    said = [uicompare.meaning(d, uicompare.prop_types(d, {})), [sorted(x) for x in styles(d, [])]] if k in uiedits.UI else uicompare.meaning(pointed(d, names), {})
    return hashlib.sha256(json.dumps(said, sort_keys=True, default=lambda x: sorted(x) if isinstance(x, set) else str(x)).encode()).hexdigest()


def judge(app, pkg, mod):
    a, p = elements(app, mod), elements(pkg, mod)
    if not p:
        raise Stop(f"the package holds nothing under the name {mod}")
    r = {"modified": [], "onlyInstalled": [], "onlyPackage": [], "unknown": [], "verified": True}
    c = {"different": {}, "same": [], "unknown": {}}
    an, pn = entity_names(app), entity_names(pkg)
    for k in sorted(set(a) | set(p)):
        n = f"{k[0]} {mod}.{k[1]}"
        if k not in p:
            r["onlyInstalled"].append(n)
        elif k not in a:
            r["onlyPackage"].append(n)
        else:
            try:
                why = differs(k[0], p[k], a[k], pn, an)
            except Exception as e:   # an unexpected shape is "not compared", never "same"
                r["unknown"].append({"element": n, "reason": f"{type(e).__name__}: {e}"}); r["verified"] = False
                continue
            if why:
                r["modified"].append(n)
                c["different"][f"{k[0]} {k[1]}"] = why
    r["ui_checked"] = c
    r["content"] = {n: content_id(k[0], a[k], an) for k in a if (n := f"{k[0]} {mod}.{k[1]}") in r["modified"] + r["onlyInstalled"]}
    return r


BYHAND = {"ENTITY": "stored data hangs on it", "ASSOCIATION": "stored data hangs on it", "MODULE_ROLE": "it decides who may do what",
          "JAR_DEPENDENCY": "the new version brings its own list", "JAVA_ACTION": "its Java file belongs to it", "JAVASCRIPT_ACTION": "its script file belongs to it"}


def way_back(r, moved, app, new, mod):
    """Which listed changes can go into the new version by script, and which a person has to set again. By script only a document the new
    version left as the old one had it (then the app's document is exactly what it was), or one the app added under a name still free."""
    changed = set(moved["modified"] + moved["onlyInstalled"] + moved["onlyPackage"]) | {x["element"] for x in moved["unknown"]}
    now, had = elements(new, mod), elements(app, mod)
    spots = {(kind(d.type), d.qn.split(".", 1)[1]): d.folder or "" for d in app.all_docs if d.module == mod}
    r["back"], r["hold"] = [], {}
    for n in r["modified"] + r["onlyInstalled"] + r["onlyPackage"]:
        k = (n.partition(" ")[0], n.partition(" ")[2].split(".", 1)[1])
        if k[0] in BYHAND:
            r["hold"][n] = BYHAND[k[0]]
        elif n in r["onlyPackage"]:
            r["hold"][n] = "deleted in the app, it is there again: look whether it may go"
        elif n in r["onlyInstalled"] and any(x[1].lower() == k[1].lower() for x in now):
            r["hold"][n] = "the new version has something of this name"
        elif n in r["modified"] and k not in now:
            r["hold"][n] = "the new version does not have it any more"
        elif n in r["modified"] and n in changed:
            r["hold"][n] = "the new version changed it too"
        elif sum(x[1] == k[1] for x in had) > 1:
            r["hold"][n] = "another document has the same name"
        else:
            r["back"].append({"element": n, "folder": spots.get(k, "")})


def compare(mpr, packages, new=None):
    """({module: result or {"error": why}}). Raises Stop when the app itself cannot be opened. new: {module: package of the new version};
    the result then says per change whether it can go back into that version by script ("back") or not ("hold": {element: why})."""
    import mprmodel
    tool = binary()
    if not tool:
        raise Stop("no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)")
    src, name = os.path.dirname(os.path.abspath(mpr)), os.path.basename(mpr)
    res = {}
    with tempfile.TemporaryDirectory(prefix="hamdiff.") as t:
        mine, theirs = os.path.join(t, "app"), os.path.join(t, "pkg")
        shutil.copytree(src, mine, ignore=lambda d, ns: [n for n in ns if n in LEAVE and d == src], symlinks=True)
        script(tool, os.path.join(mine, name), "", t)
        try:
            app = mprmodel.Model.load(os.path.join(mine, name))
        except SystemExit as e:
            raise Stop(f"the saved copy could not be read: {e}")
        shutil.rmtree(os.path.join(mine, ".mendix-cache"), ignore_errors=True)
        shutil.copytree(mine, theirs, symlinks=True)
        after = os.path.join(t, "new")
        if new:
            shutil.copytree(mine, after, symlinks=True)
        there = {m["Name"] for _c, _n, m in app.units.values() if str(m.get("$Type")).startswith("Projects$Module") and "Name" in m}
        for mod, mpk in packages.items():
            try:
                if not re.fullmatch(r"\w+", mod) or mod not in there:
                    raise Stop("the app has no module of this name")
                if not os.path.isfile(mpk):
                    raise Stop(f"no package {os.path.basename(mpk)}")
                script(tool, os.path.join(theirs, name), f"(import-module! {quote(os.path.abspath(mpk))} 'replace '(as |{mod}|) '(marketplace (version \"{STAMP}\")))", t)
            except Stop as e:
                res[mod] = {"error": str(e)}
        try:
            pkg = mprmodel.Model.load(os.path.join(theirs, name))
        except SystemExit as e:
            raise Stop(f"the copy with the packages could not be read: {e}")
        # the ids prove nothing: a module the Mendix CLI put in before has the ids of its package. So the import stamps a version of its own
        put = {m["Name"] for _c, _n, m in pkg.units.values() if m.get("AppStoreVersion") == STAMP}
        for mod in packages:
            if mod not in res and mod not in put:
                res[mod] = {"error": "the package was not put in place of the module"}
            if mod not in res:
                try:
                    res[mod] = judge(app, pkg, mod)
                except Stop as e:
                    res[mod] = {"error": str(e)}
        for mod, mpk in (new or {}).items():
            r = res.get(mod) or {}
            if not (r.get("modified") or r.get("onlyInstalled") or r.get("onlyPackage")):
                continue
            try:
                script(tool, os.path.join(after, name), f"(import-module! {quote(os.path.abspath(mpk))} 'replace '(as |{mod}|) '(marketplace (version \"{STAMP}\")))", t)
                nxt = mprmodel.Model.load(os.path.join(after, name))
                way_back(r, judge(nxt, pkg, mod), app, nxt, mod)
            except (Stop, SystemExit) as e:
                r["back"], r["hold"] = [], {n: "the new version could not be compared" for n in r["modified"] + r["onlyInstalled"] + r["onlyPackage"]}
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mpr")
    ap.add_argument("package", nargs="+", metavar="MODULE=PACKAGE.mpk")
    ap.add_argument("--json")
    a = ap.parse_args()
    if not os.path.isfile(a.mpr) or not all("=" in x for x in a.package):
        ap.error("an .mpr file and MODULE=PACKAGE.mpk pairs are needed")
    if not binary():
        print("hamdiff: no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)", file=sys.stderr); return 3
    try:
        res = compare(a.mpr, dict(x.split("=", 1) for x in a.package))
    except Stop as e:
        print(f"hamdiff: nothing compared: {e}", file=sys.stderr); return 4
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1)
    for m, r in res.items():
        if "error" in r:
            print(f"{m}: NOT COMPARED: {r['error']}"); continue
        print(f"{m}: {len(r['modified'])} changed, {len(r['onlyInstalled'])} made in the app, {len(r['onlyPackage'])} deleted in the app"
              + (f", {len(r['unknown'])} NOT COMPARED" if r["unknown"] else ""))
        for w, xs in (("changed", r["modified"]), ("made in the app", r["onlyInstalled"]), ("deleted in the app", r["onlyPackage"]),
                      ("NOT COMPARED", [x["element"] for x in r["unknown"]])):
            for n in xs:
                k, _, q = n.partition(" ")
                why = r["ui_checked"]["different"].get(f"{k} {q.split('.', 1)[1]}")
                print(f"  {w}: {n}" + (f" ({why})" if why and w == "changed" else ""))
    return 1 if any("error" in r for r in res.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
