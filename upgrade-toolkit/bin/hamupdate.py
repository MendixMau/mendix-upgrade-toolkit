#!/usr/bin/env python3
"""hamupdate.py: update one Marketplace module with the Mendix CLI ("HAM"), never over a change nobody decided about.

Why: HAM's module replace drops every change of the app in the module without a word and keeps the old version label; its merging update
gave broken pages in the field pilot, so it is never used. stepupdate.sh calls this instead of `mxcli marketplace update` with UPG_CLI=ham.

  hamupdate.py <content id> --to VERSION --module NAME -p App.mpr [--save-edits DIR --force]

1. The module as it is now is compared with the package of its installed version (hamdiff.py, in scratch copies).
   A change of the app: refused, with the list and, per change, whether hamback.py can put it into the new version.
   Not comparable, for any reason: refused. Nothing is written in both cases.
2. --save-edits DIR --force: the list goes to DIR/changes.json and the update goes on, but only over the very list a person accepted: a line
   "<Module> list=<id>" in the file UPG_HAM_ACCEPTED names (the pipeline's ham-accept.txt), with the id the refusal printed. Another list
   since, a yes to something else, or a module that cannot be compared: refused as well. The changes stay in the app's Git history.
3. ham.sh replace-module puts the new package in and checks that the app says the new version afterwards.
The refusals use the words of `mxcli marketplace update`, which stepupdate.sh reads. The files of the module are its own check there.
Env: UPG_CACHE (packages), MENDIX_PAT for a download. Exit: 0 updated, 1 refused, 2 usage, 4 a write did not finish: undo it, 127 no Mendix CLI.
"""
import argparse, hashlib, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["UPG_CLI"] = "ham"   # downloads go over HTTP, never through mxcli
import hamdiff  # noqa: E402
import localedits  # noqa: E402


def package(cid, version):
    _, err, net = localedits.fetch_pkg(cid, version, localedits.CACHE)
    f = os.path.join(localedits.CACHE, f"{cid}-{version}.mpk")
    if err or not os.path.isfile(f):
        raise hamdiff.Stop(f"package {cid} {version} is not there: " + ("; ".join(err or ["no .mpk file in the cache"])) + (f" ({net})" if net else ""))
    return f


def accepted(mod, lid):
    try:
        with open(os.environ.get("UPG_HAM_ACCEPTED") or os.devnull, encoding="utf-8") as f:
            return any(ln.split()[:2] == [mod, f"list={lid}"] for ln in f)
    except OSError:
        return False


def refuse(mod, why):
    print(f"refusing to update {mod}: {why}\n1 element(s) could not be read, so it cannot be shown that the module is unedited")
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cid", type=int)
    for x in ("--to", "--module", "-p"):
        ap.add_argument(x, required=True)
    ap.add_argument("--save-edits")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.force and not a.save_edits:
        ap.error("--force needs --save-edits DIR: what is lost is written down first")
    if not hamdiff.binary():
        print("hamupdate: no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)", file=sys.stderr); return 127
    now = next((m for m in localedits.modules(a.p) if m["name"] == a.module), None)
    if not now:
        print(f"hamupdate: {a.module} is no Marketplace module of this app", file=sys.stderr); return 2
    if now["version"] == a.to:   # a rerun
        print(f"hamupdate: {a.module} is on {a.to} already, nothing changed"); return 0
    try:
        new = package(a.cid, a.to)
    except hamdiff.Stop as e:
        print(f"hamupdate: nothing changed: {e}"); return 1
    try:
        r = hamdiff.compare(a.p, {a.module: package(now["cid"] or a.cid, now["version"])}, {a.module: new})[a.module]
    except hamdiff.Stop as e:
        r = {"error": str(e)}
    if "error" in r:
        return refuse(a.module, f"it could not be compared with its own package {now['version']}: {r['error']}")
    if r["unknown"]:
        return refuse(a.module, f"{len(r['unknown'])} element(s) not compared, such as {r['unknown'][0]['element']} ({r['unknown'][0]['reason']})")
    back = {x["element"] for x in r.get("back", [])}
    say = {**{n: "made in the app" for n in r["onlyInstalled"]}, **{f"{n.split(' ')[0]} {a.module}.{n.split(' ', 1)[1]}": why for n, why in r["ui_checked"]["different"].items()}}
    rows = [f"{n} ({'can go back by script' if n in back else 'for a person: ' + r['hold'][n]})" + (f"  {say[n]}" if n in say else "") for n in r["modified"] + r["onlyInstalled"] + r["onlyPackage"]]
    # the content is part of the list, not only the names: another edit of the same page is another list
    lid = hashlib.sha256(json.dumps([now["version"], a.to, rows, r["content"]], sort_keys=True).encode()).hexdigest()[:12]
    if rows and not (a.force and accepted(a.module, lid)):
        print(f"refusing to update: the update would discard {len(rows)} local element(s) of {a.module}\n" + "\n".join(f"  {n}" for n in rows)
              + f"\nSave them first: --save-edits DIR, then --force once a person accepted list={lid}")
        return 1
    if a.save_edits:
        os.makedirs(a.save_edits, exist_ok=True)
        with open(os.path.join(a.save_edits, "changes.json"), "w") as f:
            json.dump({"module": a.module, "from": now["version"], "to": a.to, **r}, f, indent=1)
    rc = subprocess.run(["bash", os.path.join(HERE, "ham.sh"), a.to, "replace-module", a.p, new, a.module, a.to]).returncode
    if rc == 0 and rows:   # stepupdate.sh writes these lines into the commit of the update
        print("\n".join(f"REPLACED {n}" for n in r["modified"] + r["onlyInstalled"] + [f"{n} (deleted in the app)" for n in r["onlyPackage"]]))
    return rc


if __name__ == "__main__":
    sys.exit(main())
