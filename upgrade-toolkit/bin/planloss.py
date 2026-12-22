#!/usr/bin/env python3
"""planloss.py: module updates that depend on each other and lose data, found BEFORE the first update, so one owner decision covers them.

Why (11.18 field run, 10.24 to 11.18): the plan took WorkflowCommons 4.13.0, whose pages use design properties only Atlas_Core 4 has,
while Atlas_Core and Atlas_Web_Content stayed on Atlas 3 for one edited scss file each: 73 CE6083 at the build. And the data the new
versions drop (LoginContext no longer stored, 6 stored elements of WorkflowCommons) came up one module at a time, after the convert.

  planloss.py report --work W --original O.mpr --app A --plan-file W/plan-pre.txt --plan-file W/plan.txt [--cache C]
      reads the plan versions' packages from the cache (never downloads) and writes W/planloss.json; prints
        NEEDS M V -> N NV: k use(s) of p design propert(y/ies) the app's N does not have: 'x' xk, ...
        LOSS M V: REMOVED attribute M.E.a       stored data of the ORIGINAL app, of M or of a module that builds on it, that is gone
                                                once M is on V, by NAME, in the form idcheck.py reports it
        NOT-COVERED M V: ...                    a change no approval of a list covers: an own entity whose parent entity is gone, an
                                                attribute that changes type or becomes calculated (idcheck.py reports neither)
        GROUP list=<id> modules=...             modules linked by NEEDS where one of them loses data or holds local edits
        NOTE M V: NOT CHECKED ...               no package in the cache: never read as "no loss"
        UNSEEN list=<id> modules=...            modules whose screens the run could not fully compare with their package, and whose
                                                installed package mxcli cannot use either (missing, or too old to import): its update
                                                replaces a screen change without noticing it (issue #387)
      Exit 0 = no group, 1 = at least one group, 2 = the original model could not be read. --target V: the Mendix version plan.txt runs on.
  planloss.py apply --work W
      turns a PERSON's answer on a group's plan item (DECISIONS.md: signed by a person, signer.py; DECIDED/CONFIRMED/APPROVED) into the files the
      update step reads: "update ... approve list <id>" writes one approved.txt line per LOSS row of that list, "keep" writes the
      modules to step-keep.txt. Each run writes its own lines (tagged [planloss]) anew: a changed, withdrawn or outdated answer takes
      its earlier lines away, every other line stays. The UNSEEN modules are one question of their own: "update" writes
      accept-unsaved.txt lines for that list, "keep", and no answer, write step-keep.txt lines. An unattended ASSUMED line, a hand-off, an answer for another list (STALE) or a
      planloss.json that no longer gives its own list id (REFUSED) approves nothing. Exit 0; 1 = a STALE or REFUSED answer.
  planloss.py fresh --work W
      exit 0 = planloss.json is there, gives its own list ids, and no package that was missing has arrived in the cache since; else 1.

NEEDS comes from the packages themselves: the design property names a package's pages use, against the design-properties.json files of
the app's themesource and of the other planned packages. No module name or version is hard-coded. A dependency that shows in no
design property is not seen here (crosscalls.py and keptdeps.py read calls and associations).
LOSS is by name: a Marketplace package carries other GUIDs than the installed copy. An element renamed with its GUID is listed too;
the step's own idcheck then finds nothing to approve.
Producer: the pipeline's plan_loss_report at triage and propose. Consumers: proposal.py, cockpitpage.py, plan_loss_apply.
"""
import argparse, collections, hashlib, json, os, re, sqlite3, subprocess, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crosscalls  # noqa: E402  (package_model: the plan version's model from the cache)
import signer  # noqa: E402  who counts as a person
import idcheck  # noqa: E402
import localedits  # noqa: E402  (CACHE)
import uiedits  # noqa: E402  (which of the app's screen edits are known, and which are not)

DP = "web/design-properties.json"
TAG = "[planloss]"   # on every line apply writes: only these are ever taken away again
NAME = "linked module updates: "
UNSEEN = "module updates whose screens could not be fully compared"
NOBODY = "nobody answered whether its update may replace screen changes"   # the reason on a kept line; buildowner.py reads it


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


def effect(dms, old, pkgs, mods):
    """What the app loses once MODS are on their planned versions, over the whole model: another module's association to an entity that goes,
    or its entity on a parent that is no longer stored, is lost too. -> ([(FINDING, kind, name)], [text no approval covers])."""
    new = idcheck.build([(m, d) for m, d in dms if m not in mods] + [(m, d) for x in mods for m, d in pkgs[x] if m == x])
    oe, ne = old["entity"], new["entity"]
    out, no = [], []
    for kind in ("entity", "attribute", "association"):
        for qn, i in sorted(old[kind].items()):
            if not i["persistent"]:
                continue
            n = new[kind].get(qn)
            if n is None or kind == "association" and any(e in oe and e not in ne for e in (i["parent"], i["child"])):
                out.append(("REMOVED", kind, qn))   # an association whose entity goes is dropped by the update (idcheck --xmod)
            elif not n["persistent"] and kind != "attribute":
                out.append(("PERSISTENCE_LOST", kind, qn))
            elif kind == "attribute" and ne[i["entity"]]["persistent"]:
                if not n["stored"]:
                    no.append(f"attribute {qn} is calculated in the new version, its stored values go")
                elif n["type"] != i["type"]:
                    no.append(f"attribute {qn} changes type ({i['type'].replace('AttributeType', '')} to {n['type'].replace('AttributeType', '')}), its values may not convert")
            elif kind == "entity" and i["gen"] in oe and i["gen"] not in ne:
                no.append(f"entity {qn} specializes {i['gen']}, which is gone: what happens to its rows depends on the change made to it")
    return out, no


def text(finding):
    return " ".join(finding)


def list_id(g):
    """The id of a group's list, from its content: the module versions and every line an answer approves."""
    return hashlib.sha256("\n".join([f"{m['name']} {m['version']}" for m in g["modules"]] + lines_of(g)).encode()).hexdigest()[:8]


def lines_of(g):
    """Every line an approval of this group writes: the modules' own elements, then those of other modules, then the other forms a step shows."""
    return [ln for m in g["modules"] for ln in m["loss"]] + g.get("other", []) + g.get("forms", [])


def elements(g):
    """[(finding, "kind name")], one row per element."""
    return [tuple(ln.split(" ", 1)) for ln in [ln for m in g["modules"] for ln in m["loss"]] + g.get("other", [])]


def edits(entry):
    return bool(entry and (any(entry.get(k) for k in ("ui", "logic", "domain", "files")) or uiedits.confirmed(entry)))


def mendix(mpr):
    """(major, minor) of the Mendix version a project file was saved in, or None."""
    try:
        con = sqlite3.connect(f"file:{mpr}?mode=ro", uri=True)
        try:
            v = con.execute("select _ProductVersion from _MetaData").fetchone()[0]
        finally:
            con.close()
        return tuple(int(x) for x in v.split(".")[:2])
    except (sqlite3.Error, TypeError, ValueError, AttributeError):
        return None


def too_old(pkg, app):
    """A package made in Mendix PKG cannot be imported into an app on APP: mx takes the app's own major version, and of the one before
    it only 9.18 and later (into 10) or 10.21 and later (into 11), the two ranges its refusal names (stepupdate.sh BASELINE_GONE)."""
    return pkg[0] < app[0] and not (pkg[0] == app[0] - 1 and pkg[1] >= {9: 18, 10: 21}.get(pkg[0], 0))


def unseen(W, plan, first, cache, source, target):
    """The planned modules no comparison can clear before their update: uiedits cannot tell (UNKNOWN, NOTCOMPARED), and mxcli has no usable
    package of the installed version, so the update runs without its own check for local edits. A module mxcli can check is not listed."""
    report, out = os.path.join(W, "localedits.json"), []
    try:
        led = [e for e in json.load(open(report, encoding="utf-8")) if isinstance(e, dict) and e.get("name") in plan]
    except (OSError, ValueError, TypeError):
        return {"list": "", "modules": []}
    for e in led:
        m = e["name"]
        if uiedits.verdict(report, m)[0] not in ("UNKNOWN", "NOTCOMPARED"):
            continue
        app = source if first[m] else target
        made = mendix(os.path.join(cache, f"{e.get('cid')}-{e.get('version')}", "project.mpr"))
        if e.get("ui") is None or e.get("compared_with") != e.get("version") or made is None:
            why = "its installed package could not be read"
        elif app and too_old(made, app):
            why = f"its installed package was made in Mendix {made[0]}.{made[1]}, too old to import into {app[0]}.{app[1]}"
        else:
            continue
        out.append({"name": m, "from": str(e.get("version")), "version": plan[m][1], "why": why})
    u = {"modules": sorted(out, key=lambda x: x["name"])}
    return {"list": unseen_id(u) if out else "", **u}


def unseen_id(u):
    return hashlib.sha256("\n".join(["screens"] + [f"{m['name']} {m['from']} {m['version']}" for m in u["modules"]]).encode()).hexdigest()[:8]


def has_package(mpk):
    return os.path.exists(mpk + ".mpk") or os.path.exists(os.path.join(mpk, "project.mpr"))


def first_props(W, app, original):
    """The app's design properties before the first update. A report rerun after an update (a new plan.txt, a package that arrived) would
    find the property in the updated module, the link and its question would go, and an approval given on it with them."""
    p = os.path.join(W, "planloss-props.json")
    with open(original, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    r = subprocess.run(["git", "-C", app, "log", "--format=%s"], capture_output=True, text=True)
    if any(ln.startswith("step: ") for ln in r.stdout.splitlines()):
        try:
            d = json.load(open(p))
            if d["original"] == sha:
                return set(d["props"])
        except (OSError, ValueError, KeyError):
            pass
    have = app_props(app)
    with open(p, "w") as f:
        json.dump({"original": sha, "props": sorted(have)}, f)
    return have


def cmd_report(a):
    W = os.path.abspath(a.work)
    cache = a.cache or os.environ.get("UPG_CACHE") or localedits.CACHE
    plan, first = {}, {}   # first: the module's first update runs before the convert, on the source version
    for p in a.plan_file:
        for ln in read(p).splitlines():
            f = ln.split()
            if len(f) >= 3 and f[0].isdigit():
                plan[f[2]] = (f[0], f[1])   # the last file wins: the version the module ends on
                first.setdefault(f[2], os.path.basename(p) == "plan-pre.txt")
    out_file = os.path.join(W, "planloss.json")
    if os.path.exists(out_file):
        os.remove(out_file)   # a report that fails leaves no older answer behind
    try:
        dms = idcheck.load(a.original)[0]
        old = idcheck.build(dms)
    except (SystemExit, Exception) as e:
        print(f"planloss: NOT CHECKED, {a.original} could not be read: {e}", file=sys.stderr)
        return 2
    try:
        led = {x["name"]: x for x in json.load(open(os.path.join(W, "localedits.json"))) if isinstance(x, dict)}
    except (OSError, ValueError, KeyError):
        led = {}
    have, mods, notes, missing, pkgs = first_props(W, a.app, a.original), {}, [], [], {}
    for m, (cid, ver) in plan.items():
        pm = crosscalls.package_model(cache, cid, ver)
        mpk = os.path.join(cache, f"{cid}-{ver}")
        try:
            pkgs[m] = idcheck.load(os.path.join(mpk, "project.mpr"))[0] if pm else None
        except (SystemExit, Exception):
            pkgs[m] = None
        if pkgs[m] is None:
            notes.append(f"NOTE {m} {ver}: NOT CHECKED, its package is not in the cache or not readable")
            missing.append({"name": m, "version": ver, "file": os.path.abspath(mpk), "there": has_package(mpk)})
            continue
        if any(x == m for x, _ in dms) and not any(x == m for x, _ in pkgs[m]):
            notes.append(f"NOTE {m} {ver}: NOT CHECKED, its package holds no module named {m}")
            missing.append({"name": m, "version": ver, "file": os.path.abspath(mpk), "there": True})
            continue
        loss, no = effect(dms, old, pkgs, [m])
        mods[m] = {"version": ver, "loss": loss, "no": no, "props": pkg_props(mpk + ".mpk"), "used": used_props(pm, m), "edited": edits(led.get(m))}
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
        loss, no = effect(dms, old, pkgs, ms)
        have_form = {text(x) for x in loss}
        gone = {x[1:] for x in loss}
        g = {"modules": [{"name": m, "version": mods[m]["version"], "loss": [text(x) for x in loss if x[2].split(".")[0] == m], "edited": mods[m]["edited"]} for m in ms],
             "other": [text(x) for x in loss if x[2].split(".")[0] not in ms],
             # the modules are updated one at a time: a step can show an element of this list as "no longer stored" that is removed at the end
             "forms": sorted({text(x) for m in ms for x in mods[m]["loss"] if x[1:] in gone} - have_form),
             "not_covered": no, "needs": [n for n in needs if n["module"] in ms]}
        groups.append({"list": list_id(g), **g})
    alone = {m: x for m, x in mods.items() if not any(m == y["name"] for g in groups for y in g["modules"])}
    for n in needs:
        ex = ", ".join(f"'{k}' x{v}" for k, v in list(n["props"].items())[:4])
        print(f"NEEDS {n['module']} {n['version']} -> {n['needs']} {n['needs_version']}: {n['uses']} use(s) of {len(n['props'])} "
              f"design propert{'y' if len(n['props']) == 1 else 'ies'} the app's {n['needs']} does not have: {ex}")
    for m, x in mods.items():
        for ln in x["loss"]:
            print(f"LOSS {m} {x['version']}: {text(ln)}")
        for ln in x["no"]:
            print(f"NOT-COVERED {m} {x['version']}: {ln}")
    for ln in notes:
        print(ln)
    for g in groups:
        print(f"GROUP list={g['list']} modules={','.join(m['name'] for m in g['modules'])}")
    source = mendix(a.original if os.path.isfile(a.original) else "")
    u = unseen(W, plan, first, cache, source, tuple(int(x) for x in re.findall(r"\d+", a.target)[:2]) if a.target else source)
    if u["modules"]:
        print(f"UNSEEN list={u['list']} modules={','.join(m['name'] for m in u['modules'])}")
    with open(out_file, "w") as f:
        json.dump({"groups": groups, "unseen": u, "notes": notes, "missing": missing,
                   "outside": [{"name": m, "version": x["version"], "loss": [text(y) for y in x["loss"]]} for m, x in alone.items() if x["loss"]]}, f, indent=1)
    print(f"planloss: {len(mods)} of {len(plan)} planned module(s) read, {len(groups)} linked group(s) for one owner decision")
    return 1 if groups else 0


def load(work):
    try:
        return json.load(open(os.path.join(work, "planloss.json")))
    except (OSError, ValueError):
        return None


def covered(g):
    """["entity M.E (removed)"]: every element one answer gives up, entities (whole tables) first, then attributes, then associations."""
    rank = {"entity": 0, "attribute": 1, "association": 2}
    return [f"{qn} ({'no longer stored' if f.startswith('PERSISTENCE') else 'removed'})"
            for f, qn in sorted(elements(g), key=lambda x: rank.get(x[1].split(" ")[0], 3))]


def covers(work, name):
    """The whole list behind the plan item NAME, for `decisions.py pending`, the page and the convert stop; [] when nothing stored goes
    (or planloss.json cannot be trusted: outdated() says so). What no answer covers comes last."""
    if name == UNSEEN:
        u = (load(work) or {}).get("unseen") or {"modules": []}
        return [f"{m['name']} {m['from']} -> {m['version']}: {m['why']}" for m in u["modules"]]
    g = next((g for g in (load(work) or {}).get("groups") or [] if item_name(g) == name), None)
    if not g or list_id(g) != g["list"] or not elements(g):
        return []
    return covered(g) + [f"NOT covered by this answer, check by hand: {x}" for x in g.get("not_covered") or []]


def outside(d):
    """One line on the stored data that planned updates in no group drop (11.18 field run: MendixSSO.AuthRequest.Nonce was nowhere in the plan)."""
    rows = [f"{m['name']} {m['version']}: " + ", ".join(ln.split(" ", 1)[1] for ln in m["loss"]) for m in (d or {}).get("outside") or []]
    return "Stored data that other planned updates drop; each is asked at its own update step, nothing here approves it: " + "; ".join(rows) + "." if rows else ""


def item(g, notes=()):
    """The plan item of a group: (kind, name, evidence, options, recommendation, effort, risk) for proposal.py add3."""
    ms = g["modules"]
    names = [m["name"] for m in ms]
    loss = elements(g)
    ev = "planned together: " + ", ".join(f"{m['name']} to {m['version']}" for m in ms) + ". "
    ev += " ".join(f"{n['module']} {n['version']} uses design properties the app has only once {n['needs']} is on {n['needs_version']} ("
                   + ", ".join(f"{k} x{v}" for k, v in n["props"].items()) + f"): updated without it, up to {n['uses']} CE6083 errors at the build."
                   for n in g["needs"])
    ed = [m["name"] for m in ms if m["edited"]]
    if ed:
        ev += f" LOCAL EDITS in {', '.join(ed)}: each has its own item in this section; one kept back there breaks the others here."
    if notes:
        ev += " NOT CHECKED, so what these planned updates need or drop is not in this item: " + "; ".join(n.replace("NOTE ", "", 1).replace(": NOT CHECKED,", ",") for n in notes) + "."
    if g.get("not_covered"):
        ev += " NOT COVERED by any answer here, check by hand: " + "; ".join(g["not_covered"]) + "."
    keep = f"keep all {len(ms)} at their installed versions"
    hand = "hand to a named person; the convert waits for their answer"
    if list_id(g) != g["list"]:
        return "data", item_name(g), ev + " The list of stored data in planloss.json was changed after the report: no approval is taken on it; delete that file and rerun from triage.", \
            f"{keep} | {hand}", hand, "M", "the stored data these updates drop is not known"
    if not loss:
        yes = f"update all {len(ms)} together"
        return "module", item_name(g), ev, f"{yes} | {keep} | {hand}", yes, "S", "one of them kept back breaks the pages of the others"
    ev += f" STORED DATA that is gone after these updates, list {g['list']}, {len(loss)} element(s): " + "; ".join(covered(g))
    if g.get("other"):
        ev += ". Of these, " + ", ".join(ln.split(" ")[2] for ln in g["other"]) + (" sit" if len(g["other"]) > 1 else " sits") + " in a module of its own that builds on them"
    ev += ". Approving means the rows and values of exactly these elements are dropped from every environment's database at the first start"
    yes = f"update all {len(ms)} together and approve the loss of list {g['list']} ({len(loss)} elements)"
    return "data", item_name(g), ev, f"{yes} | {keep} | {hand}", hand, "M", f"data loss: {len(loss)} stored element(s) are dropped and cannot be read back"


def unseen_item(d):
    """The plan item of the UNSEEN list, or None. Its recommendation is to keep: no hand-off, so the convert does not wait for it."""
    u = (d or {}).get("unseen") or {}
    ms = u.get("modules")
    if not ms:
        return None
    n = len(ms)
    ev = (f"{n} planned module update(s): " + "; ".join(f"{m['name']} {m['from']} to {m['version']} ({m['why']})" for m in ms)
          + f". {uiedits.SHALLOW[0].upper()}{uiedits.SHALLOW[1:]}, or not even that; and mxcli cannot check these modules itself. An update puts the "
          "package's screens in place of the app's, so a change of that kind goes without a trace. Not answered: these modules stay at their "
          "installed versions and the convert goes on. To keep only some, name them in chat (decisions.py add --choice KEY --keep A,B)")
    both = sorted({m["name"] for m in ms} & {m["name"] for g in d.get("groups") or [] for m in g["modules"]})
    if both:
        ev += f". {', '.join(both)} {'is' if len(both) == 1 else 'are'} in a linked update too, a question of its own: kept back here, the modules it is linked with may not build"
    keep = f"keep all {n} at their installed versions until a person has looked at their screens"
    yes = f"update all {n}, the package replaces any screen change (list {u['list']})"
    return "module", UNSEEN, ev, f"{yes} | {keep}", keep, "S", "a screen change of the app's own is replaced, or a module stays on an old version"


def keep_some(option, names, work):
    """The update option of the UNSEEN question with the modules a person named to keep, or a ValueError that says what is wrong."""
    ms = [m["name"] for m in ((load(work) or {}).get("unseen") or {}).get("modules") or []]
    bad = [x for x in names if x not in ms]
    if not option.startswith("update all "):
        raise ValueError("--keep goes with the update option of the question about screens that could not be fully compared")
    if bad or not names:
        raise ValueError(f"not in the list: {', '.join(bad) or '(no name)'}; it holds {', '.join(ms)}")
    if set(names) == set(ms):
        raise ValueError("that is every module of the list: choose the keep option")
    return re.sub(r"^update all \d+", f"update {len(ms) - len(set(names))} of {len(ms)} and keep {' '.join(m for m in ms if m in names)}", option)


def is_item(name):
    return name.startswith(NAME) or name == UNSEEN


def item_name(g):
    return NAME + ", ".join(m["name"] for m in g["modules"])


def outdated(work, name, option):
    """Why this answer on a linked-updates item cannot be acted on, else None. The hold before the convert (proposal.py open_handoffs), the
    list of open questions (cockpitpage.py) and apply all ask here, so an answer apply will not write is never treated as given."""
    if not is_item(name) or re.match(r"keep all \d+ at their installed versions", option):
        return None
    d = load(work)
    if d is None:
        return "there is no readable planloss.json to check it against, rerun from triage"
    if name == UNSEEN:
        u = d.get("unseen") or {"modules": []}
        if u["modules"] and unseen_id(u) != u["list"]:
            return "planloss.json was changed after the report, delete it and rerun from triage"
        if not re.match(r"update (all \d+|\d+ of \d+ and keep [\w ]+), ", option):
            return "it is none of the options of this question"
        if not u["modules"] or f"(list {u['list']})" not in option:
            return "it is for another list, the modules in question have changed since"
        return None
    g = next((g for g in d.get("groups") or [] if item_name(g) == name), None)
    if g is None:
        return "the plan changed: these modules are no longer one group, rerun from propose"
    if list_id(g) != g["list"]:
        return f"planloss.json was changed after the report (its content is not list {g['list']}), delete it and rerun from triage"
    if not option.startswith("update all "):
        return "it is none of the options of this question"
    if elements(g) and not re.search(rf"\bapprove the loss of list {g['list']}\b", option):
        return f"it is for another list than {g['list']}, the stored data that goes has changed since"
    return None


def answered(row):
    """The DECISIONS.md fields are a person's answer: proposal.py's rule, and a stated "by NAME via SOURCE" is a person's in chat or on the
    page (signer.is_person), because this answer approves the loss of stored data."""
    import proposal
    said = proposal.said_by(row)
    return proposal.answers_handoff(row) and (not said or signer.is_person(*said))


def reopened(work, name, row):
    """Why a person's answer that was given must be asked again, else ""."""
    why = outdated(work, name, row[2]) if answered(row) else None
    return f"the answer of {row[4]} no longer counts: {why}" if why else ""


def retag(path, new):
    """Make NEW ("key # why") this tool's lines in the file: its earlier ones go, every other line stays where it is, and a key another line
    already has is not written again. -> (written, taken away)"""
    cur = read(path).splitlines()
    mine = [ln for ln in cur if TAG in ln]
    others = {ln.split("#")[0].strip() for ln in cur if TAG not in ln}
    new = [f"{ln} {TAG}" for ln in new if ln.split("#")[0].strip() not in others]
    if mine == new:
        return 0, 0
    out = [ln for ln in cur if TAG not in ln] + new
    if out:
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(ln + "\n" for ln in out))
    else:
        os.remove(path)
    return len([ln for ln in new if ln not in mine]), len([ln for ln in mine if ln not in new])


def apply(work):
    """Exit code of `apply`; called by decisions.py apply too, so a withdrawn answer is gone from the files at once."""
    import proposal
    W, rc = os.path.abspath(work), 0
    rows = {}
    for lines in proposal.decisions_all(W).values():
        d = proposal.deciding_line(lines)
        if d and is_item(d[0]):
            rows[d[0]] = d
    want = {"approved.txt": [], "step-keep.txt": [], "accept-unsaved.txt": []}
    rc = max(rc, apply_unseen(W, rows.pop(UNSEEN, None), want))
    for name, d in rows.items():
        if not answered(d):
            continue   # nobody answered, a hand-off, or an unattended ASSUMED line: nothing is approved in a person's name
        opt, who, g = d[2], d[4], next((g for g in (load(W) or {}).get("groups") or [] if item_name(g) == name), None)
        why = outdated(W, name, opt)
        if why:
            print(f"{'REFUSED' if 'planloss.json' in why else 'STALE'} {name}: the answer of {who} approves nothing: {why}")
            rc = 1
        elif opt.startswith("keep all "):
            want["step-keep.txt"] += [f"{m} # kept by {who}: {name}" for m in name[len(NAME):].split(", ")]
        else:
            want["approved.txt"] += [f"{ln} # approved by {who} before the update, list {g['list']}" for ln in lines_of(g)]
    for f, new in want.items():
        n, gone = retag(os.path.join(W, f), new)
        if gone:
            print(f"TAKEN BACK: {gone} line(s) of an earlier answer in {f}")
        who = sorted({ln.split(" # ", 1)[1] for ln in new} - {NOBODY})   # what nobody answered has its own line
        if n and who:
            print(f"APPLIED: {n} line(s) in {f}, " + ", ".join(who))
    return rc


def apply_unseen(W, d, want):
    """The UNSEEN question into WANT. Kept without an answer, and that is said in one line; a module a person let go later, at the build stop
    (the last step-keep.txt line about it is "-Module"), is not put back."""
    import buildowner
    u = (load(W) or {}).get("unseen") or {"modules": []}
    ms, given = [m["name"] for m in u["modules"]], bool(d) and answered(d)
    why = outdated(W, UNSEEN, d[2]) if given else None
    if why:
        print(f"{'REFUSED' if 'planloss.json' in why else 'STALE'} {UNSEEN}: the answer of {d[4]} approves nothing: {why}")
    if given and not why:
        some = re.match(r"update \d+ of \d+ and keep ([\w ]+), ", d[2])
        keep = ms if d[2].startswith("keep all ") else some.group(1).split() if some else []
        want["step-keep.txt"] += [f"{m} # kept by {d[4]}: {UNSEEN}" for m in keep if m in ms]
        want["accept-unsaved.txt"] += [f"{m} list=screens:{u['list']} # approved by {d[4]} before the update" for m in ms if m not in keep]
        return 0
    left = [m for m in ms if not buildowner.released(W, m)]
    want["step-keep.txt"] += [f"{m} # {NOBODY}" for m in left]
    if left:
        print(f"KEPT, {len(left)} module(s) whose screens could not be fully compared, nobody answered whether they may be updated: {', '.join(left)}")
    return 1 if why else 0


def cmd_fresh(a):
    d = load(a.work)
    if d is None or "missing" not in d or "unseen" not in d or any(list_id(g) != g["list"] for g in d["groups"]):
        return 1
    return 1 if any(not x["there"] and has_package(x["file"]) for x in d["missing"]) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("report")
    r.add_argument("--work", required=True); r.add_argument("--original", required=True); r.add_argument("--app", required=True)
    r.add_argument("--plan-file", action="append", default=[]); r.add_argument("--cache"); r.add_argument("--target")
    for c in ("apply", "fresh"):
        sp.add_parser(c).add_argument("--work", required=True)
    a = ap.parse_args()
    return cmd_report(a) if a.cmd == "report" else apply(a.work) if a.cmd == "apply" else cmd_fresh(a)


if __name__ == "__main__":
    sys.exit(main())
