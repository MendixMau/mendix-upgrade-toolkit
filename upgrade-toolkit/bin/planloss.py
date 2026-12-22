#!/usr/bin/env python3
"""planloss.py: module updates that depend on each other and lose data, found BEFORE the first update, so one owner decision covers them.

Why (11.18 field run, 10.24 to 11.18): the plan took WorkflowCommons 4.13.0, whose pages use design properties only Atlas_Core 4 has,
while Atlas_Core and Atlas_Web_Content stayed on Atlas 3 for one edited scss file each: 73 CE6083 at the build. And the data the new
versions drop (LoginContext no longer stored, 6 stored elements of WorkflowCommons) came up one module at a time, after the convert.

  planloss.py report --work W --original O.mpr --app A --plan-file W/plan-pre.txt --plan-file W/plan.txt [--cache C]
      reads the plan versions' packages from the cache (never downloads) and writes W/planloss.json; prints
        NEEDS M V -> N NV: k use(s) of p design propert(y/ies) the app's N does not have: 'x' xk, ...
        LOSS M V: REMOVED attribute M.E.a       stored data of the ORIGINAL app that version V no longer has, by NAME
        GROUP list=<id> modules=...             modules linked by NEEDS where one of them loses data or holds local edits
        NOTE M V: NOT CHECKED ...               no package in the cache: never read as "no loss"
      Exit 0 = no group, 1 = at least one group, 2 = the original model could not be read.
  planloss.py apply --work W
      turns a PERSON's answer on a group's plan item (DECISIONS.md: a named signer, DECIDED/CONFIRMED/APPROVED) into the files the
      update step reads: "update ... approve list <id>" writes one approved.txt line per LOSS row of that list, "keep" writes the
      modules to step-keep.txt. An unattended ASSUMED line, a hand-off, or an answer for another list writes nothing (STALE is
      printed when the list changed since). Exit 0; 1 = a STALE answer.

NEEDS comes from the packages themselves: the design property names a package's pages use, against the design-properties.json files of
the app's themesource and of the other planned packages. No module name or version is hard-coded. A dependency that shows in no
design property is not seen here (crosscalls.py and keptdeps.py read calls and associations).
LOSS is by name: a Marketplace package carries other GUIDs than the installed copy. An element renamed with its GUID is listed too;
the step's own idcheck then finds nothing to approve.
"""
import argparse, collections, hashlib, json, os, re, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crosscalls  # noqa: E402  (package_model: the plan version's model from the cache)
import idcheck  # noqa: E402
import localedits  # noqa: E402  (CACHE)

DP = "web/design-properties.json"


def read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def props_of(text):
    """The property names of one design-properties.json."""
    try:
        j = json.loads(text)
    except ValueError:
        return set()
    out = set()
    for v in j.values() if isinstance(j, dict) else []:
        for p in v if isinstance(v, list) else []:
            if isinstance(p, dict) and p.get("name"):
                out.add(p["name"])
                out |= {x["name"] for x in p.get("properties") or [] if isinstance(x, dict) and x.get("name")}
    return out


def pkg_props(mpk):
    out = set()
    try:
        with zipfile.ZipFile(mpk) as z:
            for n in z.namelist():
                if n.endswith(DP):
                    out |= props_of(z.read(n).decode("utf-8-sig", "replace"))
    except (OSError, zipfile.BadZipFile):
        pass
    return out


def app_props(app):
    out = set()
    root = os.path.join(app, "themesource")
    for d in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        out |= props_of(read(os.path.join(root, d, DP)).lstrip("\ufeff"))
    return out


def used_props(model, mod):
    """Counter of the design property names the documents of module MOD set."""
    c = collections.Counter()

    def walk(x):
        if isinstance(x, dict):
            if "DesignProperty" in str(x.get("$Type", "")) and x.get("Key"):
                c[x["Key"]] += 1
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for d in model.all_docs:
        if d.module == mod:
            walk(d.data)
    return c


def losses(old, new, mod):
    """[FINDING kind name] for stored elements of MOD that NEW no longer has, or whose entity it no longer stores."""
    out, gone = [], set()
    for kind in ("entity", "attribute", "association"):
        for qn, i in sorted(old[kind].items()):
            if i["module"] != mod or not i["persistent"]:
                continue
            n = new[kind].get(qn)
            if n is None and not (kind == "attribute" and i["entity"] in gone):
                out.append(f"REMOVED {kind} {qn}")
                gone.add(qn)
            elif n is not None and not n["persistent"] and kind != "attribute":
                out.append(f"PERSISTENCE_LOST {kind} {qn}")
                gone.add(qn)
    return out


def edits(entry):
    return bool(entry and (any(entry.get(k) for k in ("ui", "logic", "domain", "files")) or (entry.get("elements") or {}).get("modified")))


def cmd_report(a):
    W = os.path.abspath(a.work)
    cache = a.cache or os.environ.get("UPG_CACHE") or localedits.CACHE
    plan = {}
    for p in a.plan_file:
        for ln in read(p).splitlines():
            f = ln.split()
            if len(f) >= 3 and f[0].isdigit():
                plan[f[2]] = (f[0], f[1])   # the last file wins: the version the module ends on
    try:
        old = idcheck.build(idcheck.load(a.original)[0])
    except (SystemExit, Exception) as e:
        print(f"planloss: NOT CHECKED, {a.original} could not be read: {e}", file=sys.stderr)
        return 2
    try:
        led = {x["name"]: x for x in json.load(open(os.path.join(W, "localedits.json"))) if isinstance(x, dict)}
    except (OSError, ValueError, KeyError):
        led = {}
    have, mods, notes = app_props(a.app), {}, []
    for m, (cid, ver) in plan.items():
        pm = crosscalls.package_model(cache, cid, ver)
        mpk = os.path.join(cache, f"{cid}-{ver}")
        try:
            new = idcheck.build(idcheck.load(os.path.join(mpk, "project.mpr"))[0]) if pm else None
        except (SystemExit, Exception):
            new = None
        if new is None:
            notes.append(f"NOTE {m} {ver}: NOT CHECKED, its package is not in the cache or not readable")
            continue
        mods[m] = {"version": ver, "loss": losses(old, new, m), "props": pkg_props(mpk + ".mpk"), "used": used_props(pm, m), "edited": edits(led.get(m))}
    needs = []
    for m, x in mods.items():
        miss = {k: n for k, n in x["used"].items() if k not in have and k not in x["props"]}
        for o, y in mods.items():
            got = {k: miss[k] for k in miss if o != m and k in y["props"]}
            if got:
                needs.append({"module": m, "version": x["version"], "needs": o, "needs_version": y["version"], "uses": sum(got.values()),
                              "props": dict(sorted(got.items(), key=lambda t: (-t[1], t[0])))})
    link = {m: m for m in mods}

    def top(m):
        while link[m] != m:
            m = link[m]
        return m
    for n in needs:
        link[top(n["module"])] = top(n["needs"])
    by = {}
    for m in mods:
        by.setdefault(top(m), []).append(m)
    groups = []
    for ms in by.values():
        ms.sort()
        if len(ms) < 2 or not any(mods[m]["loss"] or mods[m]["edited"] for m in ms):
            continue
        lines = [ln for m in ms for ln in mods[m]["loss"]]
        lid = hashlib.sha256("\n".join([f"{m} {mods[m]['version']}" for m in ms] + lines).encode()).hexdigest()[:8]
        groups.append({"list": lid, "modules": [{"name": m, "version": mods[m]["version"], "loss": mods[m]["loss"], "edited": mods[m]["edited"]} for m in ms],
                       "needs": [n for n in needs if n["module"] in ms]})
    for n in needs:
        ex = ", ".join(f"'{k}' x{v}" for k, v in list(n["props"].items())[:4])
        print(f"NEEDS {n['module']} {n['version']} -> {n['needs']} {n['needs_version']}: {n['uses']} use(s) of {len(n['props'])} "
              f"design propert{'y' if len(n['props']) == 1 else 'ies'} the app's {n['needs']} does not have: {ex}")
    for m, x in mods.items():
        for ln in x["loss"]:
            print(f"LOSS {m} {x['version']}: {ln}")
    for ln in notes:
        print(ln)
    for g in groups:
        print(f"GROUP list={g['list']} modules={','.join(m['name'] for m in g['modules'])}")
    with open(os.path.join(W, "planloss.json"), "w") as f:
        json.dump({"groups": groups, "notes": notes, "loss": {m: x["loss"] for m, x in mods.items() if x["loss"]}}, f, indent=1)
    print(f"planloss: {len(mods)} of {len(plan)} planned module(s) read, {len(groups)} linked group(s) for one owner decision")
    return 1 if groups else 0


def load(work):
    try:
        return json.load(open(os.path.join(work, "planloss.json")))
    except (OSError, ValueError):
        return None


def item(g):
    """The plan item of a group: (kind, name, evidence, options, recommendation, effort, risk) for proposal.py add3."""
    ms = g["modules"]
    names = [m["name"] for m in ms]
    loss = [ln for m in ms for ln in m["loss"]]
    ev = "planned together: " + ", ".join(f"{m['name']} to {m['version']}" for m in ms) + ". "
    ev += " ".join(f"{n['module']} {n['version']} uses design properties the app has only once {n['needs']} is on {n['needs_version']} ("
                   + ", ".join(f"{k} x{v}" for k, v in n["props"].items()) + f"): updated without it, up to {n['uses']} CE6083 errors at the build."
                   for n in g["needs"])
    ed = [m["name"] for m in ms if m["edited"]]
    if ed:
        ev += f" LOCAL EDITS in {', '.join(ed)}: each has its own item in this section; one kept back there breaks the others here."
    keep = f"keep all {len(ms)} at their installed versions"
    hand = "hand to a named person; the convert waits for their answer"
    if not loss:
        yes = f"update all {len(ms)} together"
        return "module", item_name(g), ev, f"{yes} | {keep} | {hand}", yes, "S", "one of them kept back breaks the pages of the others"
    ev += f" STORED DATA the new versions no longer have, list {g['list']}, {len(loss)} element(s), all of them: " + "; ".join(
        f"{ln.split(' ', 1)[1]} ({'no longer stored' if ln.startswith('PERSISTENCE') else 'removed'})" for ln in loss)
    ev += ". Approving means the rows and values of exactly these elements are dropped from every environment's database at the first start"
    yes = f"update all {len(ms)} together and approve the loss of list {g['list']} ({len(loss)} elements)"
    return "data", item_name(g), ev, f"{yes} | {keep} | {hand}", hand, "M", f"data loss: {len(loss)} stored element(s) are dropped and cannot be read back"


def item_name(g):
    return "linked module updates: " + ", ".join(m["name"] for m in g["modules"])


def cmd_apply(a):
    import proposal
    W, rc = os.path.abspath(a.work), 0
    rows = {}
    for lines in proposal.decisions_all(W).values():
        d = proposal.deciding_line(lines)
        if d:
            rows[d[0]] = d
    for g in (load(W) or {}).get("groups", []):
        d = rows.get(item_name(g))
        if not proposal.answers_handoff(d):
            continue   # nobody answered, a hand-off, or an unattended ASSUMED line: nothing is approved in a person's name
        opt, who, loss = d[2], d[4], [ln for m in g["modules"] for ln in m["loss"]]
        if re.match(r"keep all \d+ at their installed versions", opt):
            f, new = "step-keep.txt", [f"{m['name']} # kept by {who}: {item_name(g)}" for m in g["modules"]]
        elif not opt.startswith("update all ") or not loss:
            continue
        elif re.search(rf"\bapprove the loss of list {g['list']}\b", opt):
            f, new = "approved.txt", [f"{ln} # approved by {who} before the update, list {g['list']}" for ln in loss]
        else:
            print(f"STALE {item_name(g)}: the answer of {who} is for another list than {g['list']}: nothing approved, ask again")
            rc = 1
            continue
        p = os.path.join(W, f)
        cur = read(p)
        old = {ln.split("#")[0].strip() for ln in cur.splitlines()}
        new = [ln for ln in new if ln.split("#")[0].strip() not in old]
        if new:
            with open(p, "a") as out:
                out.write(("" if not cur or cur.endswith("\n") else "\n") + "".join(ln + "\n" for ln in new))
            print(f"APPLIED {item_name(g)}: {len(new)} line(s) in {f}, answered by {who}")
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("report")
    r.add_argument("--work", required=True); r.add_argument("--original", required=True); r.add_argument("--app", required=True)
    r.add_argument("--plan-file", action="append", default=[]); r.add_argument("--cache")
    p = sp.add_parser("apply")
    p.add_argument("--work", required=True)
    a = ap.parse_args()
    return cmd_report(a) if a.cmd == "report" else cmd_apply(a)


if __name__ == "__main__":
    sys.exit(main())
