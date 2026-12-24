#!/usr/bin/env python3
"""workflowusers.py: which user entity the app's workflows look for, per user role (T37).

  workflowusers.py <app.mpr>        one line for smoke_users.py --targets: Role=Module.Entity,Role2=Module.Entity
  workflowusers.py --auto-assign <app.mpr>   the user tasks and whether each assigns a single target user by itself

A user task that targets its users with a microflow gives a task only to the entity that microflow retrieves: Purchase
Request's five microflows retrieve MendixSSO.MendixSSOUser with [System.UserRoles = '[%UserRole_Approver%]'], so an
Administration.Account test user of role Approver never got a task and every task journey lacked data (11.18 field run).
Read: Workflows$MicroflowBasedUserSource (Mendix 10) and Workflows$MicroflowUserTargeting (Mendix 11), then every database
retrieve of that microflow whose XPath names a user role. System.User itself reaches every test user and is left out, and a
role two retrieves name with different entities is left out too (a line on stderr). An XPath target on the task itself, or
a retrieve that names no role, says nothing here.
Role names are percent-encoded, so the line is one word. Exit: 0 (also with nothing found: an empty line), 2 = input error."""
import re, sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mprmodel import Model  # noqa: E402

TARGETING = ("Workflows$MicroflowBasedUserSource", "Workflows$MicroflowUserTargeting")
ROLE = re.compile(r"\[%UserRole_([^%\]]+)%\]")


def nodes(o):
    """Every typed element below o."""
    if isinstance(o, dict):
        if o.get("$Type"):
            yield o
        for v in o.values():
            yield from nodes(v)
    elif isinstance(o, list):
        for v in o:
            yield from nodes(v)


def workflows(model):
    return [d for d in model.docs.values() if d.type == "Workflows$Workflow"]


def targets(model):
    """({role: entity}, {role: [entities]} for the roles that name several)."""
    found = {}
    for w in workflows(model):
        for t in nodes(w.data):
            mf = model.docs.get(t.get("Microflow")) if t["$Type"] in TARGETING else None
            for r in nodes(mf.data) if mf else ():
                ent = r.get("Entity")
                if r["$Type"] == "Microflows$DatabaseRetrieveSource" and ent and ent != "System.User":
                    for role in ROLE.findall(str(r.get("XpathConstraint") or "")):
                        found.setdefault(role, set()).add(ent)
    return ({r: next(iter(e)) for r, e in found.items() if len(e) == 1}, {r: sorted(e) for r, e in found.items() if len(e) > 1})


def auto_assign(model):
    """[(workflow, task name, True | False | None)]: AutoAssignSingleTargetUser of every single-user task, None when the model has no such setting."""
    return [(w.qn, t.get("Name"), t.get("AutoAssignSingleTargetUser")) for w in workflows(model) for t in nodes(w.data)
            if t["$Type"] in ("Workflows$SingleUserTaskActivity", "Workflows$UserTask")]


def main():
    a = sys.argv[1:]
    auto = a[:1] == ["--auto-assign"]
    a = a[1:] if auto else a
    if len(a) != 1 or not Path(a[0]).is_file():
        print(__doc__.split("\n\n")[1] if len(a) != 1 else f"workflowusers: no file {a[0]}", file=sys.stderr)
        return 2
    model = Model.load(a[0])
    if auto:
        for w, t, v in auto_assign(model):
            print(f"{w}.{t}\t{'unknown' if v is None else 'yes' if v else 'no'}")
        return 0
    one, many = targets(model)
    for r, e in sorted(many.items()):
        print(f"workflowusers: role {r}: the workflows look for {' and '.join(e)}: no choice made; set UPG_SMOKE_ENTITY if its tasks stay empty", file=sys.stderr)
    print(",".join(f"{quote(r)}={e}" for r, e in sorted(one.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
