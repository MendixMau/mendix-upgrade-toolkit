#!/usr/bin/env python3
"""extdocs.py: documents a Studio Pro EXTENSION made (agents of the Agent Editor, ...) against the extensions the app carries.

  extdocs.py <project dir> [--json out.json] [--previous earlier.json]

An extension document is a unit of type CustomBlobDocuments$CustomBlobDocument. Its metadata names the extension that
made it ("CreatedByExtension": "extension/agent-editor") and its type ("CustomDocumentType": "agenteditor.agent"). Only
Studio Pro knows what such a document means, and only when the extension is loaded. The extension ships inside an add-on
module (modules/<X>.mxmodule, package.xml <extensions><extension name="agent-editor"/>), or sits in the project's own
extensions/<name>/ folder.

mx check and mxbuild do not load Studio Pro extensions: on the field apps (Agent Editor 2.6.0, Mendix 11.15) both said
0 errors while Studio Pro showed the agents as unknown-type errors, because modules/AgentEditor.mxmodule had never been
committed and a clean clone lacked it (FEEDBACK LV-7). So this check reads the model and the files, never a build:

  UNPROVIDED      documents of an extension no add-on and no extensions/<name>/ folder provides: Studio Pro shows them
                  as unknown type. Get the add-on (Marketplace, same version as the team uses) before the upgrade.
  NOT COMMITTED   the add-on that provides them exists here but git does not track it: a clean clone, a CI build or a
                  colleague lacks it. Commit modules/<X>.mxmodule. With --previous an earlier NOT COMMITTED stays when git
                  cannot be asked this time: only git that knows the file clears it.
  PROVIDED        every document has its extension; the add-on and its version are listed.
  BROKEN          an Agent Editor agent whose JSON lacks what the extension needs: a microflow tool or the context entity
                  without a document id, or a model without a model version (selectedModel). Studio Pro shows
                  "Document state could not be determined" or AE018; mx check says 0. Seen on agents written by mxcli
                  (mendixlabs/mxcli issue 1867).
  NOTE            printed whenever extension documents exist: no headless tool sees an extension's own errors (trust,
                  permissions, a document the new Studio Pro or the extension version cannot read). A person opens the
                  CONVERTED copy once in the target Studio Pro, trusts the module and enables the extension, and reads
                  the Errors pane and the Extensions Overview. Until then the extension documents are "not checked".

Exit 0 = no extension documents, or all provided, committed and whole; 1 = UNPROVIDED, NOT COMMITTED or BROKEN; 2 = unreadable input.
Read-only. No bson module: the few string fields are read straight from the unit bytes (as javaversion.py does).
"""
import argparse, json, os, sqlite3, struct, subprocess, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mprunits import unit_rows  # noqa: E402  the one Unit-table reader (MPR v1 and v2)
from mxversion import addon_extensions, addons  # noqa: E402  add-on version and the extensions it ships

MARK = b"CustomBlobDocuments$CustomBlobDocument"


def bson_str(blob, key):
    """First BSON string element named key in blob (type 0x02, cstring name, int32 length, bytes, NUL), else None."""
    pat = b"\x02" + key.encode() + b"\x00"
    i = blob.find(pat)
    while i >= 0:
        j = i + len(pat)
        if j + 4 <= len(blob):
            n = struct.unpack_from("<i", blob, j)[0]
            if 0 < n <= len(blob) - j - 4 and blob[j + 4 + n - 1] == 0:
                return blob[j + 4:j + 4 + n - 1].decode("utf-8", "replace")
        i = blob.find(pat, i + 1)
    return None


def agent_gaps(contents):
    """What an Agent Editor agent's JSON lacks that the extension needs (mxcli issue 1867, LV-7). Studio Pro shows each as an
    error ("Document state could not be determined", AE018) while mx check says 0; the editor itself always writes them."""
    try:
        j = json.loads(contents or "{}")
    except (ValueError, RecursionError):
        return ["agent JSON unreadable"]
    if not isinstance(j, dict):
        return ["agent JSON unreadable"]
    gaps = []
    tools = j.get("tools") or []
    if not isinstance(tools, list) or not all(isinstance(t, dict) for t in tools):
        gaps.append("its tools are not in a shape this check knows")
    for t in tools if isinstance(tools, list) else []:
        d = t.get("document") if isinstance(t, dict) else None
        if isinstance(t, dict) and t.get("toolType") == "Microflow" and not (isinstance(d, dict) and d.get("documentId")):
            gaps.append(f"tool {t.get('name') or '?'} has no document id")
    e = j.get("entity")
    if isinstance(e, dict) and (e.get("qualifiedName") or e.get("documentId") is not None) and not e.get("documentId"):
        gaps.append(f"context entity {e.get('qualifiedName') or '?'} has no document id")
    elif e and not isinstance(e, dict):
        gaps.append("its context entity is not in a shape this check knows")
    if j.get("model") and not j.get("selectedModel"):
        gaps.append("model set but no model version (selectedModel; Studio Pro AE018)")
    return gaps


def ext_docs(mpr):
    """[{name, type, extension}] for every extension document in the model (extension = 'agent-editor', '' if unnamed)."""
    out = []
    for _uid, _cid, blob in unit_rows(mpr):
        if not blob or MARK not in blob[:400]:   # the unit's own $Type comes first; a mention deeper inside is no document
            continue
        made = bson_str(blob, "CreatedByExtension") or ""
        typ = bson_str(blob, "CustomDocumentType") or "?"
        out.append({"name": bson_str(blob, "Name") or "?", "type": typ, "excluded": b"\x08Excluded\x00\x01" in blob,
                    "extension": made.split("/", 1)[1] if made.startswith("extension/") else made,
                    "gaps": agent_gaps(bson_str(blob, "Contents")) if typ == "agenteditor.agent" else []})
    return sorted(out, key=lambda d: (d["extension"], d["type"], d["name"]))


def tracked(project, rel):
    """True/False whether git tracks rel in project; None when project is no git work tree (or git is missing)."""
    try:
        r = subprocess.run(["git", "-C", project, "ls-files", "--error-unmatch", "--", rel],
                           capture_output=True, text=True)
    except OSError:
        return None
    return {0: True, 1: False}.get(r.returncode)   # 1 = git looked and does not know the file; anything else (128: no repository, dubious ownership) = git did not look


def not_committed_before(path):
    """The extensions an earlier report (--previous) calls NOT COMMITTED; none without a readable one."""
    try:
        return {x["extension"] for x in json.load(open(path))["extensions"] if x["status"] == "NOT COMMITTED"} if path else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def report(project, before=()):
    mprs = sorted(f for f in os.listdir(project) if f.endswith(".mpr"))
    if len(mprs) != 1:
        raise ValueError(f"{project}: expected exactly one .mpr, found {len(mprs)}")
    docs = ext_docs(os.path.join(project, mprs[0]))
    providers = {}   # extension name -> [(source, version, tracked)]
    unreadable = []
    for f, v in addons(project):
        shipped = addon_extensions(os.path.join(project, "modules", f))
        if shipped is None:   # not the same as "ships no extension": it may be the one that is missing
            unreadable.append(f"modules/{f}")
        for e in shipped or []:
            providers.setdefault(e, []).append((f"modules/{f}", v, tracked(project, f"modules/{f}")))
    ed = os.path.join(project, "extensions")
    if os.path.isdir(ed):
        for e in sorted(os.listdir(ed)):
            if os.path.isdir(os.path.join(ed, e)):
                providers.setdefault(e, []).append((f"extensions/{e}/", None, tracked(project, f"extensions/{e}")))
    by_ext = {}
    for d in docs:
        by_ext.setdefault(d["extension"], []).append(d)
    rows = []
    for e, ds in sorted(by_ext.items()):
        types = sorted({d["type"] for d in ds})
        ps = providers.get(e, [])
        status = ("UNPROVIDED" if not ps else
                  "NOT COMMITTED" if all(t is False for _s, _v, t in ps) else "PROVIDED")
        # git could not be asked now: that does not take back what it said before
        kept = status == "PROVIDED" and (e or "(unnamed)") in before and not any(t is True for _s, _v, t in ps)
        status = "NOT COMMITTED" if kept else status
        rows.append({"git_unknown": kept, "extension": e or "(unnamed)", "documents": len(ds), "types": types, "status": status,
                     "providers": [{"source": s, "built_with": v, "tracked": t} for s, v, t in ps],
                     "all_excluded": all(d["excluded"] for d in ds),
                     "names": [d["name"] for d in ds],
                     "gaps": [{"name": d["name"], "gaps": d["gaps"]} for d in ds if d["gaps"]]})
    return {"project": project, "documents": len(docs), "extensions": rows, "unreadable_addons": unreadable}


def lines(r):
    out = []
    for x in r["extensions"]:
        head = f"{x['status']} extension {x['extension']}: {x['documents']} document(s) ({', '.join(x['types'])})" + (", all excluded from the project" if x["all_excluded"] else "")
        src = "; ".join(p["source"] + (f" built with {p['built_with']}" if p["built_with"] else "")
                        + {True: "", False: ", NOT tracked by git", None: ", git unknown"}[p["tracked"]] for p in x["providers"])
        if x["status"] == "UNPROVIDED":
            bad = f" ({', '.join(r['unreadable_addons'])} could not be read)" if r["unreadable_addons"] else ""
            out.append(f"{head}: no add-on (modules/*.mxmodule){bad} and no extensions/{x['extension']}/ provides it; Studio Pro "
                       f"shows these as unknown type while mx check says 0. Install the add-on (same version the team uses) first")
        elif x["status"] == "NOT COMMITTED":
            out.append(f"{head}: provided by {src}; a clean clone lacks it, so Studio Pro shows unknown type there. "
                       f"Commit the add-on before the upgrade" + (" (an earlier check found this; git could not be asked this time)" if x["git_unknown"] else ""))
        else:
            out.append(f"{head}: provided by {src}")
    for f in r["unreadable_addons"] if r["documents"] else []:
        out.append(f"UNREADABLE {f}: the extensions it ships are not known (encrypted or damaged file)")
    for x in r["extensions"]:
        for g in x["gaps"]:
            out.append(f"BROKEN {x['extension']} document {g['name']}: {'; '.join(g['gaps'])}. Studio Pro shows an error, mx check "
                       f"says 0; open the document in the Agent Editor and pick the reference again, or repair the JSON")
    if r["documents"]:
        out.append("NOTE mx check and mxbuild do not load Studio Pro extensions and report 0 errors for these documents. "
                   "After the convert a person opens the converted copy once in the target Studio Pro, trusts the module, "
                   "enables the extension (Extensions Overview: permissions) and reads the Errors pane; until then the "
                   "extension documents are not checked")
    else:
        out.append("no extension documents")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--json")
    ap.add_argument("--previous", help="the --json of an earlier run: its NOT COMMITTED stays while git cannot be asked")
    a = ap.parse_args()
    try:
        r = report(a.project, not_committed_before(a.previous))
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile) as e:
        print(f"extdocs: {e}", file=sys.stderr)
        return 2
    print("\n".join(lines(r)))
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1)
    return 1 if any(x["status"] != "PROVIDED" or x["gaps"] for x in r["extensions"]) else 0


if __name__ == "__main__":
    sys.exit(main())
