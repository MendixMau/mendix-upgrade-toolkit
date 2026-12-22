#!/usr/bin/env python3
"""urlflows.py: a microflow behind a page-URL wrapper must not be callable on its own (TC2 security review, R4).

Why (TC2, a 9.24 to 10.24 to 11.12 run): the Deep Link module was removed and its links became microflow URLs (R4 in
playbooks/replacements.tsv). The target microflow had run under DeepLink's handler, so it had entity access off, and it
kept its allowed roles. The anonymous user role held one of those module roles. A client can call any microflow its
roles allow straight from the browser, so an anonymous visitor could run the target with full rights and skip the URL
wrapper's checks. Fix in the field: the inner microflow gets NO allowed roles, and only the URL wrapper calls it (a
microflow called from another microflow needs no roles of its own).

Rule checked: for every microflow with a URL set (not excluded), each microflow it calls that runs WITHOUT entity access
and still has allowed module roles is EXPOSED. The line names the roles, and the anonymous user role when guest access
is on and that role holds one of them.

  urlflows.py <project dir|mpr>
    EXPOSED <Mod.Inner>: runs without entity access and is called by the URL microflow <Mod.Wrapper> ('<url>'), but its
            allowed roles (<roles>) let a client call it directly, skipping the wrapper[; the anonymous user role <Guest>
            holds <role>]: remove all its allowed roles; only the URL microflow should call it
    note: <Mod.Inner> is also called by <n> other document(s): <names>       (check they do not need the roles)
    urlflows: <W> URL microflow(s), <C> callee(s) checked, <E> exposed

A callee found by name in the wrapper's model strings (the call action, also a nested one). Only the callee's
own setting counts: a callee that applies entity access is not this risk and is not reported, whatever the wrapper does
(a direct client call never runs the wrapper).
Exit: 0 none exposed, 1 at least one EXPOSED, 2 usage, 3 a model that cannot be read.
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FLOW = "Microflows$Microflow"


def strs(xs):
    return [x for x in (xs or []) if isinstance(x, str)]


def load(path):
    if not os.path.exists(path):
        raise ValueError(f"{path}: no such file or directory")
    try:
        import mprmodel
        m = mprmodel.Model.load(path)
    except SystemExit as e:
        raise ValueError(f"{path}: {e.code}")
    except Exception as e:
        raise ValueError(f"{path}: {type(e).__name__}: {e}")
    if not m.modules:
        raise ValueError(f"{path}: no module units could be read")
    return m


def check(m):
    flows = {d.qn: d for d in m.of_type(FLOW) if not d.data.get("Excluded")}
    sec = m.singletons.get("Security$ProjectSecurity", {})
    guest = sec.get("GuestUserRole") if sec.get("EnableGuestAccess") else None
    guest_roles = set(m.user_roles().get(guest, [])) if guest else set()
    wrappers = sorted(q for q, d in flows.items() if str(d.data.get("Url") or "").strip())
    callers = m.callers_index()
    checked, exposed = set(), []
    lines = []
    for w in wrappers:
        url = str(flows[w].data.get("Url")).strip()
        for inner in sorted(r for r in m.refs(w) if r in flows and r != w):
            checked.add(inner)
            d = flows[inner]
            roles = strs(d.data.get("AllowedModuleRoles"))
            if d.data.get("ApplyEntityAccess") is not False or not roles:
                continue
            g = sorted(set(roles) & guest_roles)
            tail = f"; the anonymous user role {guest} holds {', '.join(g)}" if g else ""
            lines.append(f"EXPOSED {inner}: runs without entity access and is called by the URL microflow {w} "
                         f"('{url}'), but its allowed roles ({', '.join(roles)}) let a client call it directly, "
                         f"skipping the wrapper{tail}: remove all its allowed roles; only the URL microflow should "
                         f"call it")
            exposed.append(inner)
            others = sorted(c for c in callers.get(inner, set()) if c not in wrappers and c != inner
                            and m.docs[c].type != "Security$ModuleSecurity")
            if others:
                lines.append(f"note: {inner} is also called by {len(others)} other document(s): {', '.join(others[:8])}"
                             f"{' ...' if len(others) > 8 else ''} (check they do not need its roles)")
    for ln in lines:
        print(ln)
    print(f"urlflows: {len(wrappers)} URL microflow(s), {len(checked)} callee(s) checked, {len(set(exposed))} exposed")
    return 1 if exposed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Microflows behind a URL wrapper that a client can still call directly.")
    ap.add_argument("model", help="project dir or .mpr")
    a = ap.parse_args(argv)
    try:
        return check(load(a.model))
    except ValueError as e:
        print(f"urlflows: cannot read: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
