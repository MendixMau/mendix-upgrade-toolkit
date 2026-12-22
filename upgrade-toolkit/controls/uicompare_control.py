#!/usr/bin/env python3
"""uicompare_control.py OUT MODULE [caption|class|widget|size|text|newprop|selection [ELEMENT]]: the 11.18 field run's own copies of what mxcli diff called modified.

fixtures/unsaved/elements.bson.xz holds, for WorkflowCommons (8 snippets), FeedbackModule (3 pages) and
Atlas_Core (1 of its 6 elements, the layout Phone_Sidebar), the stored document of the app
(original.mpr, 10.24) and of the installed Marketplace package. This writes OUT/app/App.mpr and OUT/cache/<cid>-<version> with them, runs
localedits.py --mxcli-diff with that run's recorded mxcli answer, and writes OUT/le.json with the module renamed to NoBaseUi for stepupdate.
  caption, class, widget   plants that edit (widget: one gets another name) in ELEMENT of the app (default: the first one)
  size      another size for a region of a layout
  text      the text of a widget's emptyOptionText ("All tasks", not the widget's default) removed
  newprop   another value in selectedItemsSorting, a property only the app's version of that widget has
  selection another selection type (Multi for Single) in optionsSourceDatabaseItemSelection, also only in the app's version
"""
import bson, json, lzma, os, sqlite3, subprocess, sys, uuid, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures", "unsaved")


def walk(x):
    if isinstance(x, dict):
        yield x
        x = list(x.values())
    if isinstance(x, list):
        for v in x:
            yield from walk(v)


def plant(doc, what):
    keys = {x["$ID"]: x.get("PropertyKey") for x in walk(doc) if x.get("$Type") == "CustomWidgets$WidgetPropertyType"}
    for x in walk(doc):
        if what == "caption" and x.get("$Type") == "Texts$Translation" and x.get("Text"):
            x["Text"] += " (own)"; return
        if what == "class" and x.get("$Type") == "Forms$Appearance":
            x["Class"] = (x.get("Class") or "") + " own-class"; return
        if what == "widget" and x is not doc and "$" in str(x.get("$Type")) and x["$Type"].startswith("Forms$") and x.get("Name"):
            x["Name"] += "Own"; return
        if what == "size" and x.get("$Type") == "Forms$ScrollContainerRegion":
            x["Size"] += 77; return
        key = keys.get(x["TypePointer"]) if x.get("$Type") == "CustomWidgets$WidgetProperty" else None
        if what == "text" and key == "emptyOptionText" and x["Value"]["TextTemplate"]:
            x["Value"]["TextTemplate"] = None; return
        if what == "newprop" and key == "selectedItemsSorting":
            x["Value"]["PrimitiveValue"] = "caption"; return
        if what == "selection" and key == "optionsSourceDatabaseItemSelection":
            x["Value"]["Selection"] = "Multi"; return
    sys.exit(f"nothing to plant {what} in")


def mpr(path, mod, cid, ver, docs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("create table _MetaData(_ProductVersion text)"); c.execute("insert into _MetaData values('10.24.0.73019')")
    c.execute("create table Unit(UnitID blob, ContainerID blob, ContainmentName text, Contents blob)")
    root, m = uuid.uuid4().bytes, uuid.uuid4().bytes

    def unit(u, parent, name, d):
        c.execute("insert into Unit values(?,?,?,?)", (u, parent, name, bson.encode({"$ID": u, **d})))
    unit(root, None, "", {"$Type": "Projects$Project"})
    unit(m, root, "Modules", {"$Type": "Projects$ModuleImpl", "Name": mod, "FromAppStore": True, "AppStorePackageId": cid, "AppStoreVersion": ver})
    unit(uuid.uuid4().bytes, m, "DomainModel", {"$Type": "DomainModels$DomainModel", "Entities": [3], "Associations": [3], "CrossAssociations": [3]})
    for d in docs.values():
        c.execute("insert into Unit values(?,?,?,?)", (d["$ID"], m, "Documents", bson.encode(d)))
    c.commit(); c.close()


def main():
    out, mod, what = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
    e = next(x for x in json.load(open(os.path.join(FX, "localedits.json"))) if x["name"] == mod)
    with lzma.open(os.path.join(FX, "elements.bson.xz")) as f:
        d = bson.decode(f.read())[mod]
    if what:
        plant(d["app"][(sys.argv[4:] or list(d["app"]))[0]], what)
    pkg = os.path.join(out, "cache", f"{e['cid']}-{e['version']}")
    mpr(os.path.join(out, "app", "App.mpr"), mod, e["cid"], e["version"], d["app"])
    mpr(os.path.join(pkg, "project.mpr"), mod, e["cid"], e["version"], d["pkg"])
    with zipfile.ZipFile(pkg + ".mpk", "w") as z:
        z.write(os.path.join(pkg, "project.mpr"), "project.mpr")
    with open(os.path.join(out, "diff.sh"), "w") as f:
        f.write("cat " + os.path.join(out, "diff.json") + "\n")
    json.dump(e["elements"], open(os.path.join(out, "diff.json"), "w"))
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "bin", "localedits.py"), os.path.join(out, "app", "App.mpr"), "--module", mod, "--mxcli-diff",
                        "--mxcli-cmd", "bash " + os.path.join(out, "diff.sh"), "--cache", os.path.join(out, "cache"), "--json", os.path.join(out, "own.json")], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    rep = json.load(open(os.path.join(out, "own.json")))
    json.dump([dict(x, name="NoBaseUi") for x in rep], open(os.path.join(out, "le.json"), "w"))


if __name__ == "__main__":
    main()
