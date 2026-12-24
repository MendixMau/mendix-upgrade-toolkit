#!/usr/bin/env python3
"""hamupdate_control.py CASE BIN TMP: hamdiff.py, hamupdate.py and ham.sh replace-module on a small app, with a stand-in `mendix`.

The stand-in does what the field pilot saw the real one do: it saves any app as MPR v2, refuses a write to an app it never saved, a package
gets new ids, the version is stamped only when the script says so, and nothing is said about what the replace drops. WRONG names what it does
wrong. The small app holds shapes of the two pilot apps: a page, a microflow with a flow, an entity, a constant.
"""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, uuid, zipfile

import bson

case, B, T = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
STUB = '''#!/usr/bin/env python3
import os, re, shutil, sqlite3, sys, uuid, zipfile, bson
mpr = sys.argv[3]; app = os.path.dirname(mpr); v2 = os.path.join(app, "mprcontents"); wrong = os.environ.get("WRONG", "")
if os.environ.get("MENDIX_PAT"): print("GOT THE KEY")
if sys.argv[1] == "legacy": shutil.rmtree(v2); sys.exit(0)
if sys.argv[1] == "app":   # the check: one error more when WRONG says so and the app's own page is back
    import json
    con = sqlite3.connect(mpr); back = any(b"ACT_Own" in bytes(d) for d, in con.execute("select Contents from Unit"))
    n = 1 if back and (wrong == "old-error" or wrong == "new-error" and "/before/" not in mpr) else 0   # old-error: the app had it before the update too
    json.dump({"total-problems": n, "errors": [{"code": "CE1613", "message": "gone"}] * n}, open(sys.argv[sys.argv.index("-j") + 1], "w")); sys.exit(1 if n else 0)
src = open(sys.argv[4]).read(); m = re.search(r'import-module! "([^"]+)" (?:\\'|\\(quote )replace', src)
if m and not os.path.isdir(v2): print("MML5012 save once to convert this project"); sys.exit(64)
os.makedirs(v2, exist_ok=True); open(v2 + "/a.mxunit", "w").close()
b = re.search(r'open-app! "([^"]+)" .Before', src)
if b:
    open(os.path.dirname(os.path.dirname(mpr)) + "/asked.scm", "w").write(src)
    if wrong == "crash": print("(error MML9999 no)"); sys.exit(64)
    con, old = sqlite3.connect(mpr), sqlite3.connect(b[1])
    rows = lambda c: [(bytes(u), p, bson.decode(d)) for u, p, d in c.execute("select UnitID, ContainerID, Contents from Unit")]
    root = next(u for u, _, d in rows(con) if d.get("$Type") == "Projects$ModuleImpl")
    for name in re.findall(r"remove-element! '\\w+\\.(\\w+) 'force", src):
        for u, p, d in rows(con):
            if d.get("Name") == name and p == root: con.execute("delete from Unit where UnitID=?", (u,))
    for name in re.findall(r"copy-document! '\\w+\\.(\\w+) ", src):
        for u, p, d in rows(old):
            if d.get("Name") == name and d["$Type"] != "Projects$ModuleImpl":
                if wrong == "half": d["Objects"] = [3]
                if wrong == "rewired" and len(d.get("Flows", [])) > 1: d["Flows"][1]["DestinationPointer"] = d["Flows"][1]["OriginPointer"]
                con.execute("insert into Unit values (?,?,?,?)", (uuid.uuid4().bytes, root, "Documents", bson.encode(d)))
    con.commit(); sys.exit(0)
if not m or wrong == "ignores": sys.exit(0)
if wrong == "crash": print("(error MML9999 no)"); sys.exit(64)
mod = re.search(r"\\(as \\|(\\w+)\\|\\)", src)[1]; ver = re.search(r'version "([^"]+)"', src)
z = zipfile.ZipFile(m[1]); tmp = v2 + "/p.mpr"; open(tmp, "wb").write(z.read("project.mpr"))
con, pk = sqlite3.connect(mpr), sqlite3.connect(tmp)
read = lambda c: [(bytes(u), bytes(p) if p else b"", bson.decode(d)) for u, p, d in c.execute("select UnitID, ContainerID, Contents from Unit")]
root = next(u for u, _, d in read(con) if d.get("Name") == mod)
new = {}
fresh = lambda i: new.setdefault(bytes(i), bytes(i) if wrong == "own-ids" else uuid.uuid4().bytes)   # own-ids: the module came from this package
def swap(x):
    if isinstance(x, dict): return {k: swap(v) for k, v in x.items()}
    if isinstance(x, list): return [swap(v) for v in x]
    return fresh(x) if isinstance(x, bytes) and len(x) == 16 else x
con.execute("delete from Unit where UnitID<>? and ContainerID is not null", (root,))
for u, p, d in read(pk):
    if d["$Type"] == "Projects$ModuleImpl": proot = u
for u, p, d in read(pk):
    if p == proot: con.execute("insert into Unit values (?,?,?,?)", (fresh(u), root, "Documents", bson.encode(swap(d))))
if ver and wrong != "label":
    d = next(d for u, _, d in read(con) if u == root); d["AppStoreVersion"] = ver[1]
    con.execute("update Unit set Contents=? where UnitID=?", (bson.encode(d), root))
con.commit(); os.remove(tmp)
'''


def i(n):
    return uuid.uuid5(uuid.NAMESPACE_OID, str(n)).bytes


def text(s, old_style=False):
    dp = ([{"$ID": i("d1"), "$Type": "Forms$DesignPropertyValue", "Key": "Spacing top", "Value": {"$ID": i("v1"), "$Type": "Forms$OptionDesignPropertyValue", "Option": "Outer large"}}] if old_style else
          [{"$ID": i("d2"), "$Type": "Forms$DesignPropertyValue", "Key": "Spacing", "Value": {"$ID": i("v2"), "$Type": "Forms$CompoundDesignPropertyValue", "Properties": [
              {"$ID": i("q"), "$Type": "Forms$DesignPropertyValue", "Key": "margin-top", "Value": {"$ID": i("v3"), "$Type": "Forms$OptionDesignPropertyValue", "Option": "L"}}]}}])
    return {"$ID": i("t"), "$Type": "Forms$Text", "Name": "text1", "Caption": s, "Appearance": {"$ID": i("a"), "$Type": "Forms$Appearance", "DesignProperties": [3] + dp}}


def widget(value, colour):
    """A pluggable widget: its type (property mode, default "single") and the value stored for it."""
    pt = {"$ID": i("pt"), "$Type": "CustomWidgets$WidgetPropertyType", "PropertyKey": "mode", "ValueType": {"$ID": i("vt"), "$Type": "CustomWidgets$WidgetValueType", "DefaultValue": "single"}}
    return {"$ID": i("w"), "$Type": "CustomWidgets$CustomWidget", "Name": "grid1", "Type": {"$ID": i("wt"), "$Type": "CustomWidgets$CustomWidgetType", "WidgetId": "x.Grid", "ObjectType": {"$ID": i("ot"), "$Type": "CustomWidgets$WidgetObjectType", "PropertyTypes": [2, pt]}},
            "Object": {"$ID": i("wo"), "$Type": "CustomWidgets$WidgetObject", "TypePointer": i("ot"), "Properties": [2, {"$ID": i("wp"), "$Type": "CustomWidgets$WidgetProperty", "TypePointer": i("pt"),
                       "Value": {"$ID": i("wv"), "$Type": "CustomWidgets$WidgetValue", "PrimitiveValue": value, "Expression": ""}}]},
            "Appearance": {"$ID": i("wa"), "$Type": "Forms$Appearance", "DesignProperties": [3, {"$ID": i("wd"), "$Type": "Forms$DesignPropertyValue", "Key": "Colour",
                           "Value": {"$ID": i("wc"), "$Type": "Forms$CustomDesignPropertyValue", "Value": colour}}]}}


def mf(name, note="", kind="Microflow"):
    return {"$ID": i(kind + name), "$Type": "Microflows$" + kind if kind != "JavaAction" else "JavaActions$JavaAction", "Name": name, "Documentation": note}


def kinds(who):
    """What only a person may set again. who: app, old (the installed package) or new (the next version)."""
    own = "changed in the app" if who == "app" else ""
    out = [mf("JA_Send", own, "JavaAction"), mf("Twin", own), mf("Twin", "", "Nanoflow")]
    if who != "new":
        out.append(mf("Dropped", own))
    if who != "old":
        out.append(mf("Fresh", who))
    return out


def docs(mode="double", colour="#fff", who="", caption="Hello", to="end", extra=False, constant=True, old_style=False, size="L"):
    page = {"$ID": i("page"), "$Type": "Forms$Page", "Name": "Overview", "Widgets": [2, text(caption, old_style), widget(mode, colour)]}
    if size != "L":
        page["Widgets"][1]["Appearance"]["DesignProperties"][1]["Value"]["Properties"][0]["Value"]["Option"] = size
    flow = {"$ID": i("mf"), "$Type": "Microflows$Microflow", "Name": "ACT_Save", "Objects": [3] + [{"$ID": i(n), "$Type": "Microflows$ActionActivity", "Caption": n} for n in ("start", "check", "end")],
            "Flows": [3, {"$ID": i("f"), "$Type": "Microflows$SequenceFlow", "OriginPointer": i("start"), "DestinationPointer": i(to)}]}
    out = [page, flow, {"$ID": i("dm"), "$Type": "DomainModels$DomainModel", "Entities": [3, {"$ID": i("e"), "$Type": "DomainModels$EntityImpl", "Name": "Account", "Location": "1;1", "Attributes": [3]}], "Associations": [3]}]
    if constant:
        out.append({"$ID": i("c"), "$Type": "Constants$Constant", "Name": "Limit", "DefaultValue": "5", "Type": {"$ID": i("ct"), "$Type": "DataTypes$IntegerType"}})
    if extra:
        out.append({"$ID": i("own"), "$Type": "Microflows$Microflow", "Name": "ACT_Own", "Objects": [3], "Flows": [3]})
    if who == "app":
        out[2]["Entities"][1]["Attributes"].append({"$ID": i("at"), "$Type": "DomainModels$Attribute", "Name": "Extra"})
    return out + (kinds(who) if who else [])


def model(path, version, ds, installed, mendix="11.18.0"):
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path); con.execute("create table Unit (UnitID blob, ContainerID blob, ContainmentName text, Contents blob)")
    con.execute("create table _MetaData (_ProductVersion text)"); con.execute("insert into _MetaData values (?)", (mendix,))
    add = lambda u, c, n, d: con.execute("insert into Unit values (?,?,?,?)", (u, c, n, bson.encode(d)))
    add(i("proj"), None, "", {"$ID": i("proj"), "$Type": "Projects$Project"})
    add(i("mod"), i("proj"), "Modules", {"$ID": i("mod"), "$Type": "Projects$ModuleImpl", "Name": "Shop", "FromAppStore": installed, "AppStoreVersion": version, "AppStorePackageIdString": "77"})
    add(i("fo"), i("mod"), "Folders", {"$ID": i("fo"), "$Type": "Projects$Folder", "Name": "Own"})
    for d in ds:
        add(d["$ID"], i("fo" if d["Name" if "Name" in d else "$Type"] == "ACT_Own" else "mod"), "Documents", d)
    con.commit(); con.close()


def pack(version, ds):
    model(f"{T}/project.mpr", version, ds, False)
    with zipfile.ZipFile(f"{T}/cache/77-{version}.mpk", "w") as z:
        z.write(f"{T}/project.mpr", "project.mpr")


EDITED = dict(caption="Hello, colleague", to="check", extra=True, constant=False)
shutil.rmtree(T, ignore_errors=True); os.makedirs(f"{T}/cache"); os.makedirs(f"{T}/app")
open(f"{T}/mendix", "w").write(STUB); os.chmod(f"{T}/mendix", 0o755)
K = case == "kinds"
pack("1.0.0", docs(old_style=True, who="old" if K else "")); pack("2.0.0", docs(caption="Hello from 2", who="new" if K else ""))
LONG = "The same sixty characters at the start of a text, and more after them "
edits = {"clean": {}, "style": {"size": "S"}, "reset": {"mode": "single"}, "colour": {"colour": "#f00"}, "kinds": {"who": "app"}, "ids": {"caption": LONG + "one"}, "step-deleted": {"constant": False}, "step-files": EDITED, "step-force": EDITED, "ignores": {}, "nopackage": EDITED, "nopackage-force": EDITED, "label": {}, "crash": {}, "ten": {}, "own-ids": {}, "again": EDITED}.get(case, EDITED)
app = f"{T}/app/App.mpr"; model(app, "1.0.0", docs(**edits), True, "10.24.0" if case == "ten" else "11.18.0")
if case.startswith("nopackage"):
    os.remove(f"{T}/cache/77-1.0.0.mpk")
env = dict(os.environ, MENDIX_BIN=f"{T}/mendix", UPG_CACHE=f"{T}/cache", MENDIX_PAT="control-key", UPG_CLI="ham", TMPDIR=T, UPG_RETRY_SLEEP="0", UPG_MARKET_API="https://127.0.0.1:1",
           WRONG=case if case in ("ignores", "label", "crash", "own-ids") else "")
was = hashlib.sha256(open(app, "rb").read()).hexdigest()
def accept():
    if "force" in case or case.startswith("back"):   # a person accepted the list the refusal printed; "stale": another list than this one
        ask = subprocess.run([sys.executable, f"{B}/hamupdate.py", "77", "--to", "2.0.0", "--module", "Shop", "-p", app], env=env, capture_output=True, text=True).stdout
        lid = ask.rsplit("list=", 1)[-1].split()[0] if "list=" in ask else "none"
        open(f"{T}/accept.txt", "w").write(f"Shop list={'0123456789ab' if case == 'force-stale' else lid}\n"); env["UPG_HAM_ACCEPTED"] = f"{T}/accept.txt"


if case == "list":
    cmd = [sys.executable, f"{B}/localedits.py", app, "--ham-diff", "--json", f"{T}/le.json"]
elif case.startswith("step-"):   # through stepupdate.sh, with a report that calls the module clean and a convert commit: the routes that force an update
    git = lambda *a: subprocess.run(["git", "-C", f"{T}/app", "-c", "user.name=c", "-c", "user.email=c@c", *a], check=True, capture_output=True)
    git("init", "-q"); git("config", "user.name", "c"); git("config", "user.email", "c@c"); git("add", "-A"); git("commit", "-qm", "original"); git("commit", "-q", "--allow-empty", "-m", "convert 11.18.0")
    json.dump([{"name": "Shop", "version": "1.0.0", "compared_with": "1.0.0", "domain": [], "ui": [], "logic": [], "config": [], "files": [], "contents_compared": True,
                "elements": {"modified": [], "onlyInstalled": [], "unknown": [], "verified": True}}], open(f"{T}/le.json", "w"))
    open(f"{T}/plan.txt", "w").write("77 2.0.0 Shop\n")
    env.update(UPG_UPDATE_CMD=f"{sys.executable} {B}/hamupdate.py {{cid}} --to {{version}} --module {{module}} -p {{mpr}}", UPG_LOCK=f"{T}/lock", UPG_ROOT=T)
    accept()
    cmd = ["bash", f"{B}/stepupdate.sh", f"{T}/app", f"{T}/plan.txt", "--unattended", "--localedits", f"{T}/le.json"] + (["--force-ui", "Shop", "--saved-edits", f"{T}/saved"] if case in ("step-files", "step-force") else [])
elif case in ("ten", "label"):
    cmd = ["bash", f"{B}/ham.sh", "2.0.0", "replace-module", app, f"{T}/cache/77-2.0.0.mpk", "Shop", "2.0.0"]
else:
    shutil.copytree(f"{T}/app", f"{T}/before")
    accept()
    cmd = [sys.executable, f"{B}/hamupdate.py", "77", "--to", "1.0.0" if case == "again" else "2.0.0", "--module", "Shop", "-p", app] + (["--save-edits", f"{T}/saved", "--force"] if "force" in case or case.startswith("back") else [])
if case == "nopackage" or case == "nopackage-force":
    env.pop("MENDIX_PAT")   # no download: the package is simply not there
p = subprocess.run(cmd, env=env, capture_output=True, text=True); print(p.stdout + p.stderr); print("exit", p.returncode)
con = sqlite3.connect(app); us = [bson.decode(d) for d, in con.execute("select Contents from Unit")]
print("app:", "unchanged" if hashlib.sha256(open(app, "rb").read()).hexdigest() == was else "changed", "on", next(d["AppStoreVersion"] for d in us if d.get("Name") == "Shop"),
      "page says", next(d["Widgets"][1]["Caption"] for d in us if d["$Type"] == "Forms$Page"), "v2" if os.path.isdir(f"{T}/app/mprcontents") else "v1")
if os.path.exists(f"{T}/saved/changes.json"):
    print("saved list:", *json.load(open(f"{T}/saved/changes.json"))["modified"])
if case == "list":
    e = json.load(open(f"{T}/le.json"))[0]
    print("verdict:", subprocess.run([sys.executable, f"{B}/uiedits.py", f"{T}/le.json", "Shop"], capture_output=True, text=True).stdout.strip())
    print(subprocess.run([sys.executable, f"{B}/uiedits.py", "--changes", f"{T}/le.json", "Shop"], capture_output=True, text=True).stdout)
if case == "step-force":
    print("commit:", subprocess.run(["git", "-C", f"{T}/app", "log", "-1", "--format=%B"], capture_output=True, text=True).stdout)
if case == "ids":   # a second look at the same app, and one after an edit far into the same text
    lid = lambda out: out.rsplit("list=", 1)[-1].split()[0]
    a = lid(p.stdout); b = lid(subprocess.run(cmd, env=env, capture_output=True, text=True).stdout)
    model(app, "1.0.0", docs(caption=LONG + "two"), True); c = lid(subprocess.run(cmd, env=env, capture_output=True, text=True).stdout)
    print("same app:", "same id" if a == b else "another id", "| after another edit:", "same id" if a == c else "another id")
if case.startswith("back"):
    env["WRONG"] = case[5:]
    if case in ("back-odd-name", "back-other-version"):
        d = json.load(open(f"{T}/saved/changes.json"))
        if case == "back-odd-name": d["back"][0]["element"] = "MICROFLOW Shop.x) (delete-everything!"
        else: d["to"] = "3.0.0"
        json.dump(d, open(f"{T}/saved/changes.json", "w"))
    p = subprocess.run([sys.executable, f"{B}/hamback.py", "-p", app, "--before", f"{T}/before", "--changes", f"{T}/saved/changes.json", "--held", f"{T}/held.txt"], env=env, capture_output=True, text=True)
    print(p.stdout + p.stderr); print("back exit", p.returncode)
    con = sqlite3.connect(app); us = [bson.decode(d) for d, in con.execute("select Contents from Unit")]
    f = [d for d in us if d.get("Name") == "ACT_Save"]
    print("ACT_Save:", len(f), "goes to", next(o["Caption"] for o in f[0]["Objects"][1:] if o["$ID"] == f[0]["Flows"][1]["DestinationPointer"]) if len(f[0]["Objects"]) > 1 else "nothing",
          "| ACT_Own:", sum(d.get("Name") == "ACT_Own" for d in us), "| page says", next(d["Widgets"][1]["Caption"] for d in us if d["$Type"] == "Forms$Page"), "v2" if os.path.isdir(f"{T}/app/mprcontents") else "v1")
    print("asked for:", *[x.strip() for x in open(f"{T}/asked.scm") if "ACT_Own" in x] if os.path.exists(f"{T}/asked.scm") else ["nothing"])
    print("held file:", open(f"{T}/held.txt").read() if os.path.exists(f"{T}/held.txt") else "none")
print("left in TMP:", [x for x in os.listdir(T) if x.startswith(("ham.", "hamdiff.", "hamback."))])
