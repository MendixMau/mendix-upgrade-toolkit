#!/usr/bin/env python3
"""modroles.py: module roles a Marketplace update ADDED, mapped to the app's user roles by name.

Why (cold test WM1, 2026-11-17): Atlas_Core 3 had no module roles; Atlas_Core 4 brings Atlas_Core.Administrator and
Atlas_Core.User, and its layout's language selector calls Atlas_Core.DS_Account_CurrentUser, allowed for those two only.
mxcli's update restored "0 role grant(s)" (there were none), so every page on an Atlas layout failed for every user
role: "Executing action failed for security reasons". The build was clean; only the smoke walk saw it. Company brain:
UI modules' user/administrator module roles must be mapped to the app's user roles.

Rule: only roles that are NEW in this run (absent from the original model) of a module with a 'step: <Module> <version>'
commit, and held by no user role. Such a role Mod.R goes to every user role that already holds a module role named R in
another module (Administrator holds Administration.Administrator, so it gets Atlas_Core.Administrator). No name match:
UNMATCHED, nothing granted, a person decides (GH-216: each UNMATCHED role then prints what it grants, which held role
already grants the same, whether a page that uses it is reachable, and one VERDICT line; see context() below). The guest (anonymous) user role is never granted: GUEST, a person decides. A role the app left unmapped on purpose is never new, so never touched.

  modroles.py APP.mpr --original ORIGINAL.mpr [--mdl OUT.mdl] [--mxcli CMD]     (UPG_CLI=ham: reads the model file, no mxcli)
    prints GRANT / GUEST / UNMATCHED lines and a summary; --mdl writes the ALTER USER ROLE statements (no grants: no file)
"""
import argparse, os, re, shlex, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import upgcli  # noqa: E402


def mx(cmd, mpr, q):
    r = subprocess.run(shlex.split(cmd) + ["-p", mpr, "-c", q], capture_output=True, text=True)
    return r.stdout


def table_col(out, col=0):
    rows = []
    for ln in out.splitlines():
        if not ln.startswith("|") or set(ln) <= set("|-"):
            continue
        rows.append([c.strip() for c in ln.strip("|").split("|")][col])
    return rows[1:]  # drop the header


def module_roles(cmd, mpr):
    return {r for r in table_col(mx(cmd, mpr, "show module roles")) if "." in r}


def user_roles(cmd, mpr):
    out = {}
    for u in table_col(mx(cmd, mpr, "show user roles")):
        d = mx(cmd, mpr, f"describe user role {u}")  # "describe userrole X" is a parse error in -c
        m = re.search(r"ModuleRoles:\s*\(([^)]*)\)", d)
        out[u] = [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []
    return out


def file_roles(mpr):
    """UPG_CLI=ham: (module roles, {user role: [module roles]}, guest role or None) read from the model file, no mxcli. A model that
    cannot be read or has no security document ends with exit 2: an empty list would read as "no new roles"."""
    import bson
    from mprunits import unit_rows
    units = {}
    for uid, cid, blob in unit_rows(mpr):
        if blob:
            units[uid] = (cid, bson.decode(blob))
    roles, users, guest, found = set(), {}, None, False
    for cid, d in units.values():
        if d.get("$Type") == "Security$ProjectSecurity":
            found, guest = True, d.get("GuestUserRole") or None
            users = {r["Name"]: [x for x in r.get("ModuleRoles") or [] if isinstance(x, str)] for r in d.get("UserRoles") or [] if isinstance(r, dict)}
        elif d.get("$Type") == "Security$ModuleSecurity":
            while cid in units and not units[cid][1].get("$Type", "").startswith("Projects$Module"):
                cid = units[cid][0]
            if cid in units:
                roles |= {f"{units[cid][1]['Name']}.{r['Name']}" for r in d.get("ModuleRoles") or [] if isinstance(r, dict)}
    if not found:
        print(f"modroles: {mpr}: no security document in the model: roles NOT compared", file=sys.stderr); sys.exit(2)
    return roles, users, guest


def updated_modules(app_dir):
    r = subprocess.run(["git", "-C", app_dir, "log", "--format=%s"], capture_output=True, text=True)
    return {m.group(1) for m in re.finditer(r"^step: (\w+) \S+", r.stdout, re.M)}


KIND = (("$Page", "page"), ("$Snippet", "snippet"), ("$Layout", "layout"), ("$Microflow", "microflow"),
        ("$Nanoflow", "microflow"), ("$Rule", "microflow"))
ROOT_TYPES = ("ScheduledEvents$ScheduledEvent", "Rest$PublishedRestService", "Rest$PublishedODataService",
              "WebServices$PublishedWebService")


def load_model(mpr):
    """(Model, '') or (None, why). A model that cannot be read gives 'unknown', never a guess."""
    try:
        from mprmodel import Model
        return Model.load(mpr), ""
    except (Exception, SystemExit) as e:
        return None, f"model not readable ({str(e).splitlines()[0][:80] if str(e) else type(e).__name__})"


def kind_of(t):
    return next((k for suf, k in KIND if t.endswith(suf)), "other")


def grant_sets(m, roles):
    """GH-216 fact 1: role -> {(kind, name[, rule])}: every document that names the role (page allowed roles, microflow
    allowed roles, a widget's visibility roles inside a page, snippet or layout) and every entity access rule that lists it."""
    from mprmodel import strings
    g = {r: set() for r in roles}
    for qn, d in m.docs.items():
        if "$" in qn.split(".", 1)[-1]:
            if d.type == "DomainModels$DomainModel":
                for e in d.data.get("Entities") or []:
                    for rule in [x for x in (e.get("AccessRules") or []) if isinstance(x, dict)] if isinstance(e, dict) else []:
                        if "AllowedModuleRoles" not in rule:  # a shape this reader does not know: never read it as "no roles"
                            raise ValueError(f"{d.module}.{e.get('Name')}: access rule without AllowedModuleRoles")
                        sig = (bool(rule.get("AllowCreate")), bool(rule.get("AllowDelete")), rule.get("DefaultMemberAccessRights"),
                               rule.get("XPathConstraint") or "",
                               tuple(sorted((x.get("Attribute") or x.get("Association") or "", x.get("AccessRights") or "")
                                            for x in rule.get("MemberAccesses") or [] if isinstance(x, dict))))
                        for r in rule.get("AllowedModuleRoles") or []:
                            if r in g:
                                g[r].add(("entity", f"{d.module}.{e.get('Name')}", sig))
            continue
        for r in {s for s in strings(d.data) if s in g}:
            g[r].add((kind_of(d.type), qn))
    return g


def reach(m):
    """GH-216 fact 3: {qn: how it is reached} over the documents reachable from the navigation (home pages, login page,
    menu items), from every document of an app (non-Marketplace) module, and from the entry points that run without a menu
    (after startup, scheduled events, published services), following name references. None when the model has no
    navigation document: that input is missing, so the answer is unknown."""
    nav = m.singletons.get("Navigation$NavigationDocument")
    if not nav:
        return None
    roots = []
    for pr in m.navigation().values():
        roots += [("navigation", t) for t in [h["page"] or h["microflow"] for h in pr["homes"]] + [pr["login_page"]]
                  + [x["target"] for x in pr["menu"]] if t]
    roots += [("an app module", qn) for qn, d in sorted(m.docs.items())
              if not (m.modules.get(d.module) or {}).get("from_appstore") and "$" not in qn.split(".", 1)[-1]]
    roots += [("an entry point", qn) for qn, d in sorted(m.docs.items()) if d.type in ROOT_TYPES]
    roots += [("an entry point", v) for v in m.after_startup().values() if v]
    seen, queue = {}, []
    for how, qn in roots:
        if qn not in seen:
            seen[qn] = how; queue.append(qn)
    while queue:
        q = queue.pop(0)
        for r in m.refs(q):
            if r not in seen and r in m.docs and "$" not in r.split(".", 1)[-1]:
                seen[r] = seen[q]; queue.append(r)
    return seen


def names(items, n=5):
    items = sorted(items)
    return ", ".join(items[:n]) + (f" (+{len(items) - n} more)" if len(items) > n else "")


def context(r, m, why, gs, held_roles, seen, users=None):
    """Print the three GH-216 facts for the unmatched role r and one VERDICT line. Never says 'safe' without the inputs."""
    if m is None:
        print(f"  {r} grants: unknown ({why})\n  {r} covered: unknown ({why})\n  {r} reachable: unknown ({why})")
        print(f"VERDICT {r}: unknown, {why}: decide by hand")
        return
    g = gs[r]
    by = {}
    for k, n, *_ in g:
        by.setdefault(k, []).append(n)
    print(f"  {r} grants: " + ("; ".join(f"{len(v)} {k}{'' if len(v) == 1 else 's' if k != 'entity' else ' access rules'}: {names(set(v))}"
                                   for k, v in sorted(by.items())) or "nothing: no page, snippet, layout, microflow or entity access names it"))
    sup = sorted([c for c in held_roles if c != r and g and g <= gs[c]], key=lambda c: (len(gs[c]), c))
    cov = sup[0] if sup else None
    print(f"  {r} covered: " + (f"yes, {'equal to' if g == gs[cov] else 'a subset of'} {cov}, held by user role(s) {', '.join(sorted(u for u, rs in (users or {}).items() if cov in rs)) or '?'}" if cov
                           else "no held role grants all of it" if g else "n/a (grants nothing)"))
    ui = sorted({n for k, n, *_ in g if k != "entity"})
    if seen is None:
        rz = "unknown (the model has no navigation document)"
    elif not ui:
        rz = "no (it guards no page, snippet, layout or microflow)"
    else:
        hit = [(n, seen[n]) for n in ui if n in seen]
        rz = (f"yes, {hit[0][0]} is reached from {hit[0][1]}" + (f" (+{len(hit) - 1} more)" if len(hit) > 1 else "")) if hit \
            else f"no ({len(ui)} using document(s): {names(set(ui), 3)}; none is reached from navigation or an app module)"
    print(f"  {r} reachable: {rz}")
    ent = any(k == "entity" for k, *_ in g)
    if cov:
        v = f"covered by {cov}" + ("; reachable too: map it only if users other than its holders need it" if rz.startswith("yes") else "")
    elif seen is None:
        v = "unknown, the model has no navigation document, so reachability cannot be answered: decide by hand"
    elif rz.startswith("yes"):
        v = "reachable: map it"
    elif ent:
        v = "unknown, it grants entity access and data reach is not analysed: decide by hand"
    else:
        v = "no reachable use: safe to leave unmapped (pages opened only by URL are not checked)"
    print(f"VERDICT {r}: {v}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpr"); ap.add_argument("--original", required=True)
    ap.add_argument("--mdl"); ap.add_argument("--grants", help="the same grants as 'user role<TAB>Module.Role' lines (bin/ham.sh grant-roles)"); ap.add_argument("--mxcli", default=os.environ.get("UPG_MXCLI_READ", "mxcli"))
    a = ap.parse_args()
    if upgcli.cli() == "ham":
        (now, users, guest), orig = file_roles(a.mpr), file_roles(a.original)[0]
    else:
        now, orig = module_roles(a.mxcli, a.mpr), module_roles(a.mxcli, a.original)
        users = user_roles(a.mxcli, a.mpr)
        m = re.search(r"Guest User Role:\s*(\w+)", mx(a.mxcli, a.mpr, "describe app security"))
        guest = m.group(1) if m else None
    held = {r for rs in users.values() for r in rs}
    moved = updated_modules(os.path.dirname(os.path.abspath(a.mpr)))
    grants, unmatched = [], []
    for r in sorted(now - orig - held):
        mod, name = r.split(".", 1)
        if mod not in moved:
            continue
        to = [u for u, rs in sorted(users.items()) if any(x.split(".", 1)[1].lower() == name.lower()
                                                          and x.split(".", 1)[0] != mod for x in rs)]
        gu = guest in to
        if gu:  # what anonymous visitors may run is a person's call
            to.remove(guest)
            print(f"GUEST {r}: the guest role {guest} holds a '{name}' role elsewhere; not granted, decide by hand")
        if to:
            for u in to:
                grants.append((u, r))
                print(f"GRANT {r} -> user role {u} (new in the {mod} update; {u} holds a '{name}' role in another module)")
        else:
            unmatched.append(r)
            gu or print(f"UNMATCHED {r}: new in the {mod} update, no user role holds a '{name}' role elsewhere; map it by hand")
    if unmatched:  # GH-216: context is advice; a failure here must never lose the GRANT file below
        mdl_m, why = load_model(a.mpr)
        gs = seen = None
        try:
            gs = grant_sets(mdl_m, now) if mdl_m else None
            seen = reach(mdl_m) if mdl_m else None
        except Exception as e:
            mdl_m, why = None, f"context failed ({type(e).__name__}: {str(e)[:80]})"
        for r in unmatched:
            context(r, mdl_m, why, gs, sorted(held & now), seen, users)
    if grants and a.mdl:
        with open(a.mdl, "w") as f:
            f.write("mdl 1;\n" + "".join(f"ALTER USER ROLE {u} ADD MODULE ROLES ({r});\n" for u, r in grants))
    if grants and a.grants:
        with open(a.grants, "w") as f:
            f.write("".join(f"{u}\t{r}\n" for u, r in grants))
    print(f"modroles: {len(grants)} grant(s), {len(unmatched)} unmatched new module role(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
