#!/usr/bin/env python3
"""tcconnector.py: what the app's own modules use of the Teamcenter connector, compared with the connector version the plan updates to.

Why: a Teamcenter app has no check on its connector integration. When TcConnector goes 3.5.0 -> 2512.x, the app's entities that
specialize connector entities, its reads of connector attributes, its calls of connector microflows and Java actions, its module
roles and its business object (BO) mapping strings break silently (FEEDBACK TCU-2, playbooks/teamcenter-connector.md section 2).
This is the static, offline check, run at triage with no Teamcenter system.

How the connector keeps a BO mapping (docs.mendix.com Teamcenter Connector domain model and 3.7 -> 2512 upgrade pages): there is NO
mapping config entity or file. The mapping is the app's own domain model plus a string. (1) An own entity is named like the
Teamcenter object type and its generalization is the matching connector entity (TcConnector.Item, ItemRevision, WorkspaceObject,
ModelObject ...); its attributes are named like the Teamcenter properties and a reference property is an association. (2) The
microflow hands the connector a mapping string of the form `ItemRevision=Module.MyRevision;Item=Module.MyItem`. So the check reads
the generalization chain, the attributes and associations, and every string of the form Type=Module.Entity[;...] in a document.

  tcconnector.py APP [--connector TcConnector] [--target VER | --plan-file plan.txt] [--cache DIR] [--notes FILE]
                 [--javasource DIR] [--json out.json] [--md out.md]
  APP            the app folder (the .mpr, mprcontents/ and javasource/ side by side) or the .mpr itself
  --target       the connector version the plan updates to; --plan-file reads it from stepupdate's plan.txt
                 ("<content id> <version> <Module>", repeatable, a later file wins)
  --cache        the package cache (default UPG_CACHE or ~/.cache/upgrade-toolkit/mpk): <content id>-<version>.mpk; a target
                 package that is not cached is downloaded with `mxcli marketplace download` as planbuild.py and localedits.py do
                 (UPG_MXCLI, else the mxcli on PATH), unless --no-download. Field run TCX: it was never downloaded and the NOT
                 COMPARED line did not say how to get it; when the download is off or fails, the line now names the command
  --notes        the connector's release notes (default brain/baseline/versions/modules/teamcenter-connector.md): a removed
                 element with a documented replacement is reported RENAMED, one the notes only mention gets the note

The OLD model is the connector module installed in the app; the NEW model is the target package's project.mpr. Per use by an
own module (Marketplace modules are updated by the plan, crosscalls.py covers the kept ones; they are counted, not compared):
  REMOVED       entity, attribute, association, enumeration value, document (microflow, Java action, page ...) or module role the
                target package does not have
  RENAMED       as REMOVED, and the release notes name the replacement (a same-type attribute that is new in the target is
                listed as "possible rename", a guess)
  CHANGED TYPE  attribute type or string length, association Reference <-> ReferenceSet, document kind, entity generalization
  CLASH         an own specialization has a member the target connector entity (or its connector ancestor) now has under the same name:
                CE0069 "Duplicate member name" after the update. A member is an attribute, or an association the entity OWNS: the
                parent end, and with owner Both the child end too (rule read off mx check 11.18.0 over the real 2512.1.4, 2606.0.1
                and 2606.1.1 packages, issue #384)
  BO MAPPING    a mapping string whose entity is not in the app, or whose entity does not chain to a connector entity
Then, never verifiable offline, printed as a list for the owner: "CHECK AGAINST THE TEAMCENTER SERVER": the Teamcenter property
names that sit in own attribute names of connector specializations (names with `__` listed first: the connector suffixes an
attribute that exists on several entities, playbooks/teamcenter-connector.md), string literals in own documents that call the
connector, and the property names own Java passes to getProperty*.
Exit: 0 = compared and nothing found (or no such connector module), 1 = at least one REMOVED / RENAMED / CHANGED / CLASH / BO MAPPING
line, 2 = input error, 3 = NOT COMPARED and nothing else found (no target version, or its package is not in the cache): the inventory is still
printed, never read as clean; BO mapping lines need no package and still give exit 1.
Limits (stated in the output too): attributes read inside XPath or expression paths without a module qualifier (`$Item/item_id`)
are not resolved; a document moved to the connector's private folder is not seen; constants' default values are not compared;
the module is read from the package's project.mpr as the other bin/ scripts do; a document the target still ships but EXCLUDES (the 25
deprecated ones of 2606: CE1613 at every caller) counts as present.
A BO mapping string is read bare (a constant default) and as each quoted literal inside an expression ('Item=Plm.X;...', either
quote style, a doubled quote as the escape, also inside $x + '...'); one assembled at run time from pieces ('Item=' + $name) is not seen.
Evidence: CLASH is proven on captures cut from the real 3.7.0, 2512.1.4 and 2606.1.1 packages, against what mx check reports; the other
lines on synthetic fixtures (BACKLOG 176 holds the 3.5.0 model, which the Marketplace no longer serves).
Producer: triage step 12 writes $W/tcconnector.md and $W/tcconnector.json; proposal.py reads the json.
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mprmodel  # noqa: E402
import crosscalls  # noqa: E402  package_model, read_first_words: the readers the other cross-module checks use

DEFAULT_NOTES = os.path.join(HERE, "..", "..", "brain", "baseline", "versions", "modules", "teamcenter-connector.md")
MAPPING = re.compile(r"^\s*[A-Za-z_]\w*\s*=\s*[A-Za-z_]\w*\.[A-Za-z_]\w*(?:\s*;\s*[A-Za-z_]\w*\s*=\s*[A-Za-z_]\w*\.[A-Za-z_]\w*)*\s*;?\s*$")
PAIR = re.compile(r"([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)")
LITERAL = re.compile(r"'([^'\n]{1,300})'")
# a quoted literal inside an expression, either quote style, with Mendix's doubled quote as the escape
QUOTED = re.compile(r"'((?:[^'\n]|'')*)'|\"((?:[^\"\n]|\"\")*)\"")
TOKEN = re.compile(r"^[A-Za-z_][\w.]*$")
STOP = {"true", "false", "empty", "null", "yes", "no", "Active", "Inactive"}
JPROP = re.compile(r"\bgetProperty\w*\s*\(\s*\"([^\"]+)\"")
KIND = crosscalls.KIND


def vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def owned_ends(model, module):
    """[(association name, entity that has it as a member)] of one module. Mendix makes an association a member of the entity that owns
    it: the parent end, and with owner Both the child end too. An end outside the module is its qualified name."""
    dm = model.docs.get(f"{module}.$DomainModel")
    if not dm:
        return []
    byid = {bytes(e["$ID"]): f"{module}.{e.get('Name')}" for e in dm.data.get("Entities") or [] if isinstance(e, dict) and e.get("$ID") is not None}
    out = []
    for k in ("Associations", "CrossAssociations"):
        for a in dm.data.get(k) or []:
            if not isinstance(a, dict) or not a.get("Name"):
                continue
            ends = [byid.get(bytes(a["ParentPointer"])) if a.get("ParentPointer") is not None else None]
            if a.get("Owner") == "Both":
                ends.append(a["Child"] if isinstance(a.get("Child"), str) else
                            byid.get(bytes(a["ChildPointer"])) if a.get("ChildPointer") is not None else None)
            out += [(a["Name"], e) for e in dict.fromkeys(ends) if e]
    return out


def members(cm, c, ent, below=False):
    """{member name: (attribute | association, the connector entity that has it)} of a connector entity and its connector ancestors;
    below: and of every connector entity that specializes it (a member added to an entity is inherited by those)."""
    out, seen = {}, set()
    for e in sorted(cm["ents"]) if below else ():
        cur, chain = e, []
        while cur and cur != ent and cur in cm["ents"] and cur not in chain:
            chain.append(cur)
            g = cm["ents"][cur]["gen"]
            cur = g.split(".", 1)[1] if g.startswith(c + ".") else None
        if cur == ent:
            for n, v in members(cm, c, e).items():
                out.setdefault(n, v)
    while ent and ent in cm["ents"] and ent not in seen:
        seen.add(ent)
        for n in cm["ents"][ent]["attrs"]:
            out.setdefault(n, ("attribute", ent))
        for n in cm["owned"].get(ent, ()):
            out.setdefault(n, ("association", ent))
        g = cm["ents"][ent]["gen"]
        ent = g.split(".", 1)[1] if g.startswith(c + ".") else None
    return out


def conn_model(model, c):
    """What one module of a model holds: entities {name: {gen, attrs {name: (type, length)}}}, associations {name: type},
    enumerations {name: {values}}, documents {name: type}, roles {names}, owned {entity name: {association names it has as members}}."""
    ents, assocs, enums, docs, roles = {}, {}, {}, {}, set()
    for d in model.all_docs:
        if d.module != c or d.type.startswith("DomainModels$"):
            continue
        docs[d.data.get("Name")] = d.type
        if d.type == "Enumerations$Enumeration":
            enums[d.data.get("Name")] = {v.get("Name") for v in d.data.get("Values") or [] if isinstance(v, dict)}
    dm = model.docs.get(f"{c}.$DomainModel")
    if dm:
        for e in dm.data.get("Entities") or []:
            if not isinstance(e, dict) or not e.get("Name"):
                continue
            g = e.get("MaybeGeneralization") or {}
            attrs = {}
            for a in e.get("Attributes") or []:
                if isinstance(a, dict) and a.get("Name"):
                    t = a.get("NewType") or a.get("Type") or {}   # a real model holds the type in NewType (seen in 3.7.0 to 2606.1.1)
                    attrs[a["Name"]] = (str(t.get("$Type", "")).split("$")[-1].replace("AttributeType", ""), t.get("Length"))
            ents[e["Name"]] = {"gen": g.get("Generalization") or "", "attrs": attrs}
        for k in ("Associations", "CrossAssociations"):
            for a in dm.data.get(k) or []:
                if isinstance(a, dict) and a.get("Name"):
                    assocs[a["Name"]] = a.get("Type") or "Reference"
    ms = model.docs.get(f"{c}.$ModuleSecurity")
    if ms:
        roles = {r.get("Name") for r in ms.data.get("ModuleRoles") or [] if isinstance(r, dict)}
    owned = {}
    for n, e in owned_ends(model, c):
        owned.setdefault(e.split(".", 1)[1], set()).add(n)
    return {"ents": ents, "assocs": assocs, "enums": enums, "docs": docs, "roles": roles, "owned": owned}


def notes_index(path, lo, hi):
    """{element name: [(version, type, change, replaced by)]} from the release-note rows with lo < version <= hi."""
    out = {}
    if not path or not os.path.isfile(path):
        return None
    for ln in open(path, encoding="utf-8", errors="replace"):
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) < 5 or not re.match(r"^\d", c[0]) or not re.match(r"^[a-z]+$", c[1]):
            continue
        if not (vkey(lo) < vkey(c[0]) <= vkey(hi)):
            continue
        for name in re.split(r"[,;]\s*", c[3]):
            name = name.strip()
            if name:
                out.setdefault(name, []).append((c[0], c[1], c[2], c[4]))
    return out


def own_docs(model, own):
    """Every non-excluded document of the own modules (domain models and the project security included) as (label, data)."""
    for d in list(model.all_docs) + [x for x in model.docs.values() if x.type in ("DomainModels$DomainModel", "Security$ModuleSecurity")]:
        if d.module in own and not d.data.get("Excluded"):
            yield (f"{d.module} domain model" if d.type == "DomainModels$DomainModel" else
                   f"{d.module} security" if d.type == "Security$ModuleSecurity" else f"{d.module}.{d.data.get('Name')}"), d
    sec = model.singletons.get("Security$ProjectSecurity")
    if sec:
        yield "project security", type("D", (), {"data": sec, "module": "", "type": "Security$ProjectSecurity"})


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    ap.add_argument("--connector", default="TcConnector")
    ap.add_argument("--target")
    ap.add_argument("--plan-file", action="append")
    ap.add_argument("--cache", default=os.environ.get("UPG_CACHE") or os.path.expanduser("~/.cache/upgrade-toolkit/mpk"))
    ap.add_argument("--no-download", action="store_true", help="never download a target package that is not cached")
    ap.add_argument("--notes", default=DEFAULT_NOTES)
    ap.add_argument("--javasource")
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args()
    C = a.connector
    try:
        model = mprmodel.Model.load(a.app)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    if C not in model.modules:
        print(f"tcconnector: no module {C} in the model: nothing to compare")
        return 0
    target = a.target
    for f in a.plan_file or []:
        try:
            for n, v in crosscalls.read_first_words(f, True):
                if n == C:
                    target = v
        except OSError as e:
            print(f"tcconnector: {e}", file=sys.stderr)
            return 2
    inst = model.modules[C].get("version") or ""
    own = {n for n, v in model.modules.items() if not v.get("from_appstore") and n != C}
    old = conn_model(model, C)
    base = os.path.abspath(a.app) if os.path.isdir(a.app) else os.path.dirname(os.path.abspath(a.app))
    jdir = a.javasource or os.path.join(base, "javasource")

    # ---- inventory: what the own modules use -------------------------------------------------------------------------
    ref_rx = re.compile(r"(?<![\w.])" + re.escape(C) + r"\.([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?")
    uses, maps, lits, ndocs = {}, [], {}, 0
    for label, d in own_docs(model, own):
        ndocs += 1
        calls_conn = False
        strs = list(mprmodel.strings(d.data))
        for s in strs:
            for n1, n2 in ref_rx.findall(s):
                kind = ("entity" if n1 in old["ents"] else "association" if n1 in old["assocs"] else
                        "enumeration" if n1 in old["enums"] else "document" if n1 in old["docs"] else
                        "role" if n1 in old["roles"] else None)
                if not kind:
                    continue
                if kind in ("entity", "enumeration") and n2:
                    uses.setdefault((kind + " member", n1, n2), set()).add(label)
                else:
                    uses.setdefault((kind, n1, ""), set()).add(label)
                if kind == "document":
                    calls_conn = True
            # the bare string (a constant default) and every quoted literal in the expression ('Item=Plm.Gone;...', $x + '...')
            cands = [s] + [(a or b).replace("''", "'").replace('""', '"') for a, b in QUOTED.findall(s)]
            for cand in dict.fromkeys(cands):
                if MAPPING.match(cand):
                    maps.append((label, [m.groups() for m in PAIR.finditer(cand)]))
        if calls_conn:
            for s in strs:
                for lit in LITERAL.findall(s):
                    toks = [t.strip() for t in lit.split(",")]
                    if all(TOKEN.match(t) and t not in STOP for t in toks) and not MAPPING.match(lit) and not ref_rx.search(lit) \
                            and not re.match(r"^[A-Za-z_]\w*\.[A-Za-z_]\w*$", lit):
                        lits.setdefault(lit, set()).add(label)
    # own entities that specialize connector entities, directly or through another own entity
    ownent = {}
    for n in own:
        dm = model.docs.get(f"{n}.$DomainModel")
        for e in (dm.data.get("Entities") or []) if dm else []:
            if isinstance(e, dict) and e.get("Name"):
                g = (e.get("MaybeGeneralization") or {}).get("Generalization") or ""
                ownent[f"{n}.{e['Name']}"] = (g, e)

    def root_of(qn, seen=()):
        g = ownent.get(qn, ("", None))[0]
        if not g or g in seen:
            return None
        if g.startswith(C + "."):
            return g.split(".", 1)[1]
        return root_of(g, seen + (qn,)) if g in ownent else None
    specs = {qn: root_of(qn) for qn in ownent}
    specs = {qn: r for qn, r in specs.items() if r}
    for qn, r in specs.items():
        uses.setdefault(("entity", r, ""), set()).add(f"{qn} specializes it")
    marketplace = sum(1 for d in model.all_docs if d.module not in own and d.module != C and not d.data.get("Excluded")
                      and any(ref_rx.search(s) for s in mprmodel.strings(d.data)))
    jprops = {}
    if os.path.isdir(jdir):
        for n in own:
            for root, _, files in os.walk(os.path.join(jdir, n.lower())):
                for f in files:
                    if f.endswith(".java"):
                        t = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
                        for p in JPROP.findall(t):
                            jprops.setdefault(p, set()).add(os.path.relpath(os.path.join(root, f), jdir))
    props = {}
    for qn, r in specs.items():
        for an in ownent[qn][1].get("Attributes") or []:
            if isinstance(an, dict) and an.get("Name"):
                props.setdefault(an["Name"], set()).add(qn)

    print(f"tcconnector: {C} {inst or 'unknown'} installed, target {target or 'not given'}; own modules {len(own)}, {ndocs} documents scanned, "
          f"{len(uses)} connector element(s) used, {len(specs)} own entit(ies) specializing a connector entity, {len(maps)} BO mapping string(s), "
          f"{marketplace} Marketplace-module document(s) use it (not compared)")
    findings = []

    def add(kind, what, name, where, detail=""):
        findings.append({"kind": kind, "what": what, "name": name, "where": sorted(where) if not isinstance(where, str) else [where], "detail": detail})

    # ---- compare ------------------------------------------------------------------------------------------------------
    compared, why = False, ""
    new = None
    if not target:
        why = "no target version (--target, or --plan-file with a line for the connector)"
    elif inst and target == inst:
        print(f"tcconnector: target {target} is the installed version: nothing changes")
        return 0
    else:
        # a model converted to Mendix 11 keeps the id as a string (AppStorePackageIdString), which mprmodel does not read
        cid = model.modules[C].get("package_id") or next((d["AppStorePackageIdString"] for _, _, d in model.units.values()
                                                          if d.get("Name") == C and d.get("AppStorePackageIdString")), 0)
        fetched = ""
        if cid and not os.path.isfile(os.path.join(a.cache, f"{cid}-{target}.mpk")) and not os.path.isfile(os.path.join(a.cache, f"{cid}-{target}", "project.mpr")):
            if a.no_download:
                fetched = "--no-download"
            else:
                from planbuild import package as fetch_package  # the same download planbuild.py and localedits.py do
                _mpk, fetched = fetch_package(cid, target, a.cache, True)
                if not fetched:
                    print(f"tcconnector: downloaded {cid}-{target}.mpk into {a.cache}", file=sys.stderr)
        pkg = crosscalls.package_model(a.cache, cid, target)
        if pkg is None or C not in pkg.modules:
            why = f"the package {cid}-{target}.mpk is not in the cache {a.cache} (or has no module {C})"
            if fetched or pkg is None:
                why += (f" ({fetched})" if fetched else "") + (f"; get it with: mxcli marketplace download {cid} --version {target} -o "
                                                               f"{os.path.join(a.cache, f'{cid}-{target}.mpk')}, then rerun" if cid else "")
        else:
            new, compared = conn_model(pkg, C), True
    notes = notes_index(a.notes, inst, target) if compared else None

    def renamed(*names):
        rows = [r for n in names for r in (notes or {}).get(n, [])]
        for ver, typ, chg, rep in rows:
            if rep:
                return f"release notes {ver}: replaced by {rep}"
        rows = [r for r in rows if r[1] in ("removal", "breaking", "deprecation")]
        return f"release notes {rows[0][0]} ({rows[0][1]}): {rows[0][2][:140]}" if rows else ""

    if compared:
        for (kind, n1, n2), where in sorted(uses.items()):
            if kind == "entity":
                if n1 not in new["ents"]:
                    rn = renamed(n1)
                    add("RENAMED" if "replaced by" in rn else "REMOVED", "entity", f"{C}.{n1}", where, rn)
                elif old["ents"][n1]["gen"] != new["ents"][n1]["gen"]:
                    add("CHANGED TYPE", "entity generalization", f"{C}.{n1}", where, f"{old['ents'][n1]['gen'] or 'none'} -> {new['ents'][n1]['gen'] or 'none'}")
            elif kind == "entity member":
                ne = new["ents"].get(n1)
                oa = old["ents"][n1]["attrs"].get(n2)
                if ne is None:
                    continue   # the entity itself is reported
                if oa is None:
                    continue   # not an attribute of the old entity (an association end or a path step): not judged
                if n2 not in ne["attrs"]:
                    rn = renamed(f"{n1}.{n2}", n2)
                    cand = [k for k, v in ne["attrs"].items() if k not in old["ents"][n1]["attrs"] and v[0] == oa[0]]
                    gone = [k for k in old["ents"][n1]["attrs"] if k not in ne["attrs"]]
                    if not rn and len(cand) == 1 and len(gone) == 1:
                        rn = f"possible rename to {cand[0]} (same type, new in the target; a guess)"
                    add("RENAMED" if "replaced by" in rn else "REMOVED", "attribute", f"{C}.{n1}.{n2}", where, rn)
                elif ne["attrs"][n2] != oa:
                    add("CHANGED TYPE", "attribute", f"{C}.{n1}.{n2}", where, f"{oa[0]}({oa[1] or '-'}) -> {ne['attrs'][n2][0]}({ne['attrs'][n2][1] or '-'})")
            elif kind == "enumeration member":
                if n1 in new["enums"] and n2 in old["enums"][n1] and n2 not in new["enums"][n1]:
                    add("REMOVED", "enumeration value", f"{C}.{n1}.{n2}", where, renamed(n2))
                elif n1 not in new["docs"]:
                    pass
            elif kind == "enumeration":
                if n1 not in new["docs"]:
                    add("REMOVED", "enumeration", f"{C}.{n1}", where, renamed(n1))
            elif kind == "association":
                if n1 not in new["assocs"]:
                    rn = renamed(n1)
                    add("RENAMED" if "replaced by" in rn else "REMOVED", "association", f"{C}.{n1}", where, rn)
                elif new["assocs"][n1] != old["assocs"][n1]:
                    add("CHANGED TYPE", "association", f"{C}.{n1}", where, f"{old['assocs'][n1]} -> {new['assocs'][n1]}")
            elif kind == "document":
                if n1 not in new["docs"]:
                    rn = renamed(n1)
                    add("RENAMED" if "replaced by" in rn else "REMOVED", KIND.get(old["docs"][n1], old["docs"][n1].split("$")[-1].lower()), f"{C}.{n1}", where, rn)
                elif new["docs"][n1] != old["docs"][n1]:
                    add("CHANGED TYPE", "document", f"{C}.{n1}", where, f"{old['docs'][n1].split('$')[-1]} -> {new['docs'][n1].split('$')[-1]}")
            elif kind == "role":
                if n1 not in new["roles"]:
                    add("RENAMED" if renamed(n1) and "replaced by" in renamed(n1) else "REMOVED", "module role", f"{C}.{n1}", where, renamed(n1))
        # CLASH: a member of an own specialization (or an own owner-Both association into a connector entity) whose name the target's
        # entity or its connector ancestors now has, and the installed connector's did not
        mine = [("attribute", qn, r, an["Name"]) for qn, r in sorted(specs.items()) for an in ownent[qn][1].get("Attributes") or []
                if isinstance(an, dict) and an.get("Name")]
        for n in sorted(own):
            for name, end in owned_ends(model, n):
                r = specs.get(end) or (end.split(".", 1)[1] if end.startswith(C + ".") else None)
                if r:
                    mine.append(("association", end, r, f"{n}.{name}"))
        cache = {}
        for kind, qn, r, name in mine:
            short = name.split(".")[-1]
            below = qn not in specs   # an own owner-Both association into the connector entity itself
            if (r, below) not in cache:
                cache[r, below] = members(old, C, r, below), members(new, C, r, below)
            was, now = cache[r, below]
            if short not in now or short in was:
                continue
            ckind, cent = now[short]
            if kind == ckind == "attribute":
                add("CLASH", kind, f"{qn}.{name}", [qn], f"{C}.{r} now ships {name}: duplicate attribute name after the update")
            else:
                add("CLASH", kind, f"{qn}.{name}" if kind == "attribute" else name, [qn],
                    f"{C}.{cent} now has the {ckind} {short}: duplicate member name (CE0069) after the update")
    for label, pairs in maps:
        for typ, mod, ent in pairs:
            q = f"{mod}.{ent}"
            if q not in ownent and not (mod == C and ent in old["ents"]):
                add("BO MAPPING", "mapping entry", f"{typ}={q}", [label], "the entity is not in the app")
            elif q in ownent and q not in specs:
                add("BO MAPPING", "mapping entry", f"{typ}={q}", [label], f"{q} does not specialize a {C} entity")
            elif mod == C and compared and ent not in new["ents"]:
                add("BO MAPPING", "mapping entry", f"{typ}={q}", [label], f"{q} is not in {C} {target}")

    # ---- output -------------------------------------------------------------------------------------------------------
    out = []
    P = out.append
    if not compared:
        P(f"NOT COMPARED: {why}: the uses below are an inventory, not a verdict")
    for f in findings:
        w = "; ".join(f["where"][:4]) + (f"; and {len(f['where']) - 4} more" if len(f["where"]) > 4 else "")
        P(f"{f['kind']} {f['what']} {f['name']} (used by {w})" + (f": {f['detail']}" if f["detail"] else ""))
    if compared:
        P(f"tcconnector: {len(findings)} finding(s) comparing {C} {inst} with {target}: " +
          ", ".join(f"{sum(1 for f in findings if f['kind'] == k)} {k}" for k in ("REMOVED", "RENAMED", "CHANGED TYPE", "CLASH", "BO MAPPING")))
    P("USES " + "; ".join(f"{k} {C}.{n1}{('.' + n2) if n2 else ''} x{len(w)}" for (k, n1, n2), w in sorted(uses.items())[:60]) +
      (f"; and {len(uses) - 60} more" if len(uses) > 60 else "") if uses else "USES none")
    for qn, r in sorted(specs.items()):
        P(f"SPECIALIZES {qn} -> {C}.{r}")
    P(f"CHECK AGAINST THE TEAMCENTER SERVER (not verifiable offline): {len(props)} own attribute name(s) on connector specializations, "
      f"{len(lits)} string literal(s) in own documents that call the connector, {len(jprops)} property name(s) own Java passes to getProperty*")
    for n in sorted(props, key=lambda x: ("__" not in x, x)):
        P(f"  property attribute {n} (on {', '.join(sorted(props[n])[:3])})")
    for n in sorted(lits):
        P(f"  string literal '{n}' in {', '.join(sorted(lits[n])[:3])} (a candidate, may not be a property name)")
    for n in sorted(jprops):
        P(f"  java getProperty \"{n}\" in {', '.join(sorted(jprops[n])[:3])}")
    P("NOT SEEN: attribute reads in XPath or expression paths without a module qualifier ($Item/item_id), connector documents moved to the "
      "private folder, constant defaults, anything in a Marketplace module, and every Teamcenter-side property or type name")
    text = "\n".join(out)
    print(text)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(f"# Teamcenter connector use: {C} {inst} -> {target or '?'}\n\n```\n{text}\n```\n")
    if a.json:
        json.dump({"connector": C, "installed": inst, "target": target or "", "compared": compared, "why": why, "findings": findings,
                   "uses": len(uses), "specializations": len(specs), "mappings": len(maps),
                   "server_check": {"attributes": sorted(props), "literals": sorted(lits), "java": sorted(jprops)}},
                  open(a.json, "w"), indent=1)
    if findings:
        return 1
    return 0 if compared else 3


if __name__ == "__main__":
    sys.exit(main())
