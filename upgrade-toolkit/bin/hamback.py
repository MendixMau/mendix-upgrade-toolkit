#!/usr/bin/env python3
"""hamback.py: put the app's own changes in a Marketplace module back after its update, with the Mendix CLI ("HAM").

  hamback.py -p App.mpr --before DIR --changes changes.json [--held FILE]

--before: the app as it was before the update (a copy, it is written). changes.json: written by hamupdate.py --save-edits; its "back" names
the documents the new version left as the old one had them: each becomes the app's own document again, exactly. Its "hold" names the rest,
which only a person can set again; they go to FILE as "<Module> held: <element>: <why>" (heldreplays.py, the gate stops on them).
Afterwards: every document put back is read from the model and compared with the one before the update, and the Mendix CLI's check must
list no new error, apart from outdated widgets and design properties, which the build step repairs.
Exit: 0 all of "back" is in the app (or there was none), 2 usage, 3 no Mendix CLI, 4 not done or not right: undo the app, nothing counts as back.
"""
import argparse, collections, glob, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hamdiff  # noqa: E402
import localedits  # noqa: E402
import mprmodel  # noqa: E402

BUILD_REPAIRS = {"CE0463", "CE6083", "CE6085", "CE6087"}


def errors(mpr, ver):
    p = subprocess.run(["bash", os.path.join(HERE, "ham.sh"), ver, "check", mpr], capture_output=True, text=True)
    if p.returncode not in (0, 1) or "The app contains:" not in p.stdout:
        raise hamdiff.Stop("the check did not finish: " + (p.stdout + p.stderr).strip()[-200:])
    return collections.Counter(x for x in p.stdout.splitlines() if x.startswith("[error] ") and not set(re.findall(r"\[(C[A-Z]\d+)\]", x)[:1]) & BUILD_REPAIRS)


def put_back(mpr, before, d):
    mod, ver = d["module"], d["to"]
    if not re.fullmatch(r"\w+", mod) or any(not re.fullmatch(r"[A-Z_]+ \w+\.\w+", x["element"]) or re.search(r'["\\|]', x["folder"]) for x in d["back"]):
        raise hamdiff.Stop("a name in the list is not a name of a Mendix document")
    old = glob.glob(os.path.join(before, "*.mpr"))
    if len(old) != 1:
        raise hamdiff.Stop(f"{before} holds no single .mpr")
    on = {m["name"]: m["version"] for m in localedits.modules(mpr)}.get(mod)
    if on != ver:
        raise hamdiff.Stop(f"{mod} is on {on}, not on {ver}: this list belongs to another update")
    with tempfile.TemporaryDirectory(prefix="hamback.") as t:
        hamdiff.script(hamdiff.binary(), old[0], "", t)   # both apps in the same Mendix version and format
        # an error the app had in its own version of a document went away with the update and comes back with the document: not a new one
        was = errors(mpr, ver) | errors(old[0], ver)
        out = ["(import (scheme base) (mendix))", f"(open-app! {hamdiff.quote(old[0])} 'Before)", "(allow-marketplace-writes"]
        for x in d["back"]:
            q = x["element"].partition(" ")[2]
            if x["element"] in d["modified"]:   # references are by name and find the document of the same name again. Its place is asked, a folder name can hold a /
                out.append(f"  (let ((place (parent '{q}))) (remove-element! '{q} 'force) (copy-document! '{q} place '(from Before)))")
            else:   # its folder, or the module when the new version has no such folder
                out.append(f"  (copy-document! '{q} (folder '{mod} {hamdiff.quote(x['folder'])} '{mod}) '(from Before))")
        out += [")", "(save!)", ""]
        f = os.path.join(t, "back.scm")
        with open(f, "w", encoding="utf-8") as h:
            h.write("\n".join(out))
        p = subprocess.run(["bash", os.path.join(HERE, "ham.sh"), ver, "run-script", mpr, f], capture_output=True, text=True)
        if p.returncode:
            raise hamdiff.Stop((p.stdout + p.stderr).strip()[-400:])
        ma, mb = mprmodel.Model.load(old[0]), mprmodel.Model.load(mpr)
        mine, now, na, nb = hamdiff.elements(ma, mod), hamdiff.elements(mb, mod), hamdiff.entity_names(ma), hamdiff.entity_names(mb)
        for x in d["back"]:
            k = (x["element"].partition(" ")[0], x["element"].partition(" ")[2].split(".", 1)[1])
            why = "it is not in the app" if k not in now else hamdiff.differs(k[0], mine[k], now[k], na, nb)
            if why:
                raise hamdiff.Stop(f"{x['element']} is not as it was before the update: {why}")
        new = errors(mpr, ver) - was
        if new:
            raise hamdiff.Stop(f"{sum(new.values())} new error(s) with the changes back, such as {next(iter(new))[:200]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", required=True)
    for x in ("--before", "--changes"):
        ap.add_argument(x, required=True)
    ap.add_argument("--held")
    a = ap.parse_args()
    with open(a.changes) as f:
        d = json.load(f)
    if not hamdiff.binary():
        print("hamback: no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)", file=sys.stderr); return 3
    if d.get("back"):
        try:
            put_back(a.p, a.before, d)
        except (hamdiff.Stop, SystemExit) as e:
            print(f"hamback: {d['module']}: nothing counts as put back, undo the app: {e}"); return 4
    for x in d.get("back", []):
        print(f"back: {x['element']}, as it was before the update")
    rows = [f"{d['module']} held: {n}: {why}" for n, why in d.get("hold", {}).items()]
    print("\n".join(rows))
    if a.held and rows:
        with open(a.held, "a") as f:
            f.write("\n".join(rows) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
