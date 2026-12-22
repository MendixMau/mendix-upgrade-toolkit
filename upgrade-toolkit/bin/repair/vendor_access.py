#!/usr/bin/env python3
"""vendor_access.py: entity access after a Marketplace (vendor) module update, read straight from the model.

Why (TC2, a 9.24 to 10.24 to 11.12 Teamcenter app, TcConnector 2512 to 2606; notes TC2-20, TC2-22, TC2-27, TC2-32):
  1. CE0066 after the connector update: the update added members (attributes, and associations with owner Both) to a
     connector entity that own entities specialise. Every access rule of an own specialisation must list each inherited
     member; `mxcli update security` said "up to date" and added none, and the revoke and re-grant of repair row 7 does
     not add them either. A model-only computation of the expected members missed the owner-Both cross associations.
     What held: compare each own specialisation's rule with the rule of its NEAREST VENDOR ANCESTOR, which the vendor
     ships complete. Every member that ancestor's rules list and an own rule lacks is a CE0066 cause.
  2. `mxcli create association ... owner Both` from an own entity INTO a vendor entity "reconciles" the vendor module:
     it adds member rights for the new association to the vendor entity's rules ("Reconciled 1 access rule in module
     X"). That is an edit inside a vendor module, so the next update of that module silently drops it. In the field run
     the recreate left 72 ReadWrite grants inside the connector.

The field rule: an association from an own module to a vendor entity is owner Default, set from the own side, so the
vendor rules need no member for it. One that must stay owner Both (the vendor side reads or sets it) gets ReadOnly for the
one narrowest vendor module role, never None to ReadWrite, and is replayed after every update of that vendor module.

  vendor_access.py check <project dir|mpr>
      MISSING    <Own.Entity> rule <n> (<roles>): <member>, granted by the nearest vendor ancestor <Vendor.Entity>;
                 add it with <right>
                 right = the rule's default member right; a non-persistable entity whose rule defaults to None gets
                 ReadOnly (None there is CE0073)
      VENDOR-EDIT <Vendor.Entity> rule <n> (<roles>): <right> on own association <Own.Assoc>: ...
                 a grant inside a vendor module for an own association that is ReadWrite or held by more than one module
                 role: set the association to owner Default, or lower it to ReadOnly for the narrowest vendor role
      REPLAY     <Vendor.Entity> rule <n> (<roles>): ReadOnly on own association <Own.Assoc>: the next update of
                 <Vendor> drops it; replay after every update (not a finding: the field rule's kept form)
      note       OWNER-BOTH <Own.Assoc>: owner Both into vendor entity <Vendor.Entity> (owner Default unless the vendor
                 side reads or sets it), and vendor ancestors with no access rule to compare with
  vendor_access.py changed <BEFORE project|mpr> <AFTER project|mpr>
      CHANGED    <Vendor> (<n> units): a vendor module whose units differ between the two models. Run it around every
                 `mxcli exec` that should touch own modules only: a reconcile into a vendor module shows here.
      own        <Module> (<n> units)  own modules that changed (not a finding)

Read-only: never writes the model. Needs the bson module (mprmodel.py). System and other platform entities are not in
the MPR, so a chain that ends there has no vendor ancestor to compare with and is skipped.
Exit: 0 nothing to fix, 1 a MISSING, VENDOR-EDIT or CHANGED line, 2 usage, 3 a model that cannot be read.
"""
import argparse, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

RANK = {"None": 0, "ReadOnly": 1, "ReadWrite": 2}


class Unreadable(Exception):
    pass


def dicts(xs):
    return [x for x in (xs or []) if isinstance(x, dict)]


def strs(xs):
    return [x for x in (xs or []) if isinstance(x, str)]


def load(path):
    if not os.path.exists(path):
        raise Unreadable(f"{path}: no such file or directory")
    try:
        import mprmodel
        m = mprmodel.Model.load(path)
    except SystemExit as e:  # mprmodel exits on: no bson module, not exactly one .mpr, an unreadable v2 project
        raise Unreadable(f"{path}: {e.code}")
    except Exception as e:  # sqlite: not a database, no Unit table, locked
        raise Unreadable(f"{path}: {type(e).__name__}: {e}")
    if not m.modules:
        raise Unreadable(f"{path}: no module units could be read")
    return m


def member_name(ma):
    return ma.get("Attribute") or ma.get("Association") or ""


class Domain:
    def __init__(self, m):
        self.vendor = {n for n, i in m.modules.items() if i.get("from_appstore")}
        self.ents, self.assocs = {}, []
        for mod in sorted(m.modules):
            d = m.docs.get(f"{mod}.$DomainModel")
            if not d:
                continue
            byid = {}
            for e in dicts(d.data.get("Entities")):
                qn = f"{mod}.{e.get('Name')}"
                self.ents[qn] = e
                if e.get("$ID") is not None:
                    byid[bytes(e["$ID"])] = qn
            for a in dicts(d.data.get("Associations")) + dicts(d.data.get("CrossAssociations")):
                parent = byid.get(bytes(a["ParentPointer"])) if a.get("ParentPointer") is not None else None
                child = a.get("Child") if isinstance(a.get("Child"), str) else (
                    byid.get(bytes(a["ChildPointer"])) if a.get("ChildPointer") is not None else None)
                self.assocs.append({"qn": f"{mod}.{a.get('Name')}", "module": mod, "parent": parent, "child": child,
                                    "owner": a.get("Owner") or "Default"})

    def module(self, qn):
        return qn.split(".", 1)[0]

    def is_vendor(self, qn):
        return self.module(qn) in self.vendor

    def gen(self, qn):
        g = self.ents.get(qn, {}).get("MaybeGeneralization")
        return g.get("Generalization") if isinstance(g, dict) and isinstance(g.get("Generalization"), str) else None

    def persistable(self, qn, seen=0):
        e = self.ents.get(qn)
        if e is None or seen > 50:
            return True  # a platform entity (System.User, System.FileDocument): persistable
        g = e.get("MaybeGeneralization") or {}
        if isinstance(g, dict) and g.get("$Type") == "DomainModels$NoGeneralization":
            return bool(g.get("Persistable", True))
        p = self.gen(qn)
        return self.persistable(p, seen + 1) if p else True

    def vendor_ancestor(self, qn):
        p, seen = self.gen(qn), 0
        while p and p in self.ents and not self.is_vendor(p) and seen < 50:
            p, seen = self.gen(p), seen + 1
        return p if p and p in self.ents and self.is_vendor(p) else None


def roles_of(r):
    return ", ".join(strs(r.get("AllowedModuleRoles"))) or "no roles"


def check(m):
    dom = Domain(m)
    find, notes, replay = [], [], []
    own_assoc = {a["qn"] for a in dom.assocs if a["module"] not in dom.vendor}

    for qn in sorted(dom.ents):
        if dom.is_vendor(qn):
            continue
        anc = dom.vendor_ancestor(qn)
        if not anc:
            continue
        rules = dicts(dom.ents[qn].get("AccessRules"))
        arules = dicts(dom.ents[anc].get("AccessRules"))
        if rules and not arules:
            notes.append(f"note: {qn}: vendor ancestor {anc} has no access rule to compare with")
            continue
        want = sorted({member_name(ma) for r in arules for ma in dicts(r.get("MemberAccesses"))} - {""})
        for i, r in enumerate(rules, 1):
            have = {member_name(ma) for ma in dicts(r.get("MemberAccesses"))}
            right = r.get("DefaultMemberAccessRights") or "None"
            why = ""
            if right == "None" and not dom.persistable(qn):
                right, why = "ReadOnly", " (None is CE0073 on a non-persistable entity)"
            for mem in want:
                if mem not in have:
                    find.append(f"MISSING {qn} rule {i} ({roles_of(r)}): {mem}, granted by the nearest vendor "
                                f"ancestor {anc}; add it with {right}{why}")

    for qn in sorted(dom.ents):
        if not dom.is_vendor(qn):
            continue
        for i, r in enumerate(dicts(dom.ents[qn].get("AccessRules")), 1):
            roles = strs(r.get("AllowedModuleRoles"))
            for ma in dicts(r.get("MemberAccesses")):
                a = ma.get("Association") or ""
                rights = ma.get("AccessRights") or "None"
                if a not in own_assoc or rights == "None":
                    continue
                vmod = dom.module(qn)
                if rights == "ReadOnly" and len(roles) == 1:
                    replay.append(f"REPLAY {qn} rule {i} ({roles_of(r)}): ReadOnly on own association {a}: the next "
                                  f"update of {vmod} drops it; replay it after every update of {vmod}")
                else:
                    find.append(f"VENDOR-EDIT {qn} rule {i} ({roles_of(r)}): {rights} on own association {a}: an edit "
                                f"inside {vmod} that its next update drops; set {a} to owner Default from the own side "
                                f"and drop this grant, or, if {vmod} must read or set it, ReadOnly for the narrowest "
                                f"{vmod} role only (never ReadWrite) and replay it after every update of {vmod}")

    for a in dom.assocs:
        if a["module"] in dom.vendor or a["owner"] != "Both":
            continue
        far = a["child"] if a["child"] and dom.is_vendor(a["child"]) else (
            a["parent"] if a["parent"] and dom.is_vendor(a["parent"]) else None)
        if far:
            notes.append(f"note: OWNER-BOTH {a['qn']}: owner Both into vendor entity {far}: owner Default unless "
                         f"{dom.module(far)} reads or sets it from its side")

    for ln in find + replay + sorted(notes):
        print(ln)
    nm = sum(ln.startswith("MISSING") for ln in find)
    print(f"vendor access: {nm} missing inherited member(s), {len(find) - nm} vendor edit(s), {len(replay)} replay "
          f"line(s) over {len(dom.vendor)} vendor module(s)")
    return 1 if find else 0


def unit_modules(m):
    """uid -> (module, decoded unit) for every unit inside a module."""
    out = {}
    for uid in m.units:
        mod, _ = m._module_of(uid)
        if mod:
            out[uid] = (mod, m.units[uid][2])
    return out


def changed(before, after):
    a, b = unit_modules(before), unit_modules(after)
    vendor = {n for n, i in list(before.modules.items()) + list(after.modules.items()) if i.get("from_appstore")}
    count = {}
    for uid in set(a) | set(b):
        x, y = a.get(uid), b.get(uid)
        if (x and x[1]) != (y and y[1]):
            mod = (y or x)[0]
            count[mod] = count.get(mod, 0) + 1
    rc = 0
    for mod in sorted(count):
        if mod in vendor:
            print(f"CHANGED {mod} ({count[mod]} units): a vendor module changed; an mxcli reconcile or a hand edit "
                  f"inside it is dropped by its next update: undo it, or keep it with a replay line")
            rc = 1
        else:
            print(f"own {mod} ({count[mod]} units)")
    print(f"vendor modules changed: {sum(1 for x in count if x in vendor)}; own modules changed: "
          f"{sum(1 for x in count if x not in vendor)}")
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description="Entity access after a vendor module update (TC2-20/22/27/32).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="own specialisations against their nearest vendor ancestor; grants for own "
                                     "associations inside vendor modules")
    c.add_argument("model")
    d = sub.add_parser("changed", help="vendor modules whose units differ between two models")
    d.add_argument("before")
    d.add_argument("after")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            return check(load(a.model))
        return changed(load(a.before), load(a.after))
    except Unreadable as e:
        print(f"vendor_access: cannot read: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
