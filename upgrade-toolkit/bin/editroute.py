#!/usr/bin/env python3
"""editroute.py: route each module the update refused to a way of updating it anyway, instead of keeping it at the old version.

Why (cold test WM1, 2026-11-16): seven Marketplace modules were "kept" because "local edits refuse the update", and the cockpit
recommended "keep old version" for all seven. The owner: an edit does not mean the module cannot be updated; most edits can be
carried over, and an old module misses fixes and may not run on the next Mendix version. Looking closer, Email_Connector's one
"changed" microflow differed only in where an arrow attached; Encryption's edit was its key constant; MendixSSO's update drops an
attribute nothing in the app reads. None of that is a reason to stay behind.

Routes, per refused module (the module is updated in all of them except HOLD):
  COSMETIC  every refused microflow/nanoflow/rule equals the installed package once diagram geometry (@position, @anchor, @curve,
            @size) is ignored: forced, nothing to replay
  REPLAY    pages, layouts, snippets, images and constants: the CHANGE is replayed onto the new version, not the old element
            (replay/<Module>.mdl): a three-way merge per element of `mxcli describe` (base = installed package, ours = the
            original app, theirs = the updated app), each result passed through `mxcli check` first; mixed with COSMETIC
            logic, only the UI elements are replayed. Why (cold test WM1, Atlas_Core): the saved whole element lost the
            layout's master-layout link (empty Atlas_Default, every page would lose the company design) and carried the old
            Sprintr widget's properties onto the new widget; replaying it was refused by mxcli (MDL081, MDL-WIDGET01)
  UNREAD    mxcli could not read some elements and localedits shows no domain, logic or constant/jar edit: forced, whatever it could save replayed
  FILES     theme/JavaScript files could not be compared (installed package unreadable): the saved copies under
            .stepupdate/saved/<Module>/ stay, the update may commit (accept-unsaved.txt)
  VENDOR    the new version drops an attribute or entity of its own module and nothing outside the module refers to it
            (mxcli refs): accepted in approved.txt with that reason
  XASSOC    the update drops associations ANOTHER module owns into this one (they hold app data): forced with --save-edits, each
            association replayed and its ORIGINAL GUID restored (replay/<Module>.guids), the step-only removal in approved-step.txt
            Also an entity the update refused when its only difference from the package is grant members that are such
            associations (cold rfq: Administration.Account, the User grant read EmployeeManagement.Employee_Account):
            routed XASSOC with every association a module off the plan owns into it (planorder: the update drops them)
  THEME     theme/JavaScript file edits in a module whose plan item a PERSON answered with the update (module item "update ... carry
            the edits over", or its themesource item; DECISIONS.md, "by NAME via chat|page", signer.py): forced. The edited files are
            saved under .stepupdate/saved/<Module>/ and changed SCSS variables go to custom-variables.scss (11.18 field run: the
            answer was recorded and never read here). No answer, an unattended ASSUMED one, or a logic, domain or constant edit
            next to it: HOLD
  HOLD      a real logic edit, Java user code, a GUID change, a removal something still uses, a tool or network fault: it stays a
            card for a person, with the evidence. The recommendation there is still to update (move the edit to <Module>_Ext).

  A module kept as UNSAVED (its installed package cannot be imported any more, so the update saves no edit) is always a HOLD: a plan
  answer given before anybody listed those edits is no yes to losing them. They are listed first; then a person accepts it.
  Every edited theme/JavaScript file localedits knows of is listed, whatever the route (FILES line). Once its module is updated the new
  version's file is in the app without the edit, so it is held for a person, also when the module was forced by a person and never
  routed (`assocs` compares the versions). "adopt the package styling", answered by a person, gives up kind theme only.

  A module the routed update kept again is routed again (the pipeline runs plan up to three times): routes add up per module
  (Email_Connector, WM1: COSMETIC, then XASSOC for the 3 associations the app's Email module owns into it). The same reason
  twice is a HOLD.

  editroute.py reset   --work W [--app A]   first thing in the update step: an earlier routing's lines and files out of the way
  editroute.py score   --work W --app A --plan W/plan.txt [--ledger F]   did each route work: editroute-score.tsv, exit 1 when a
                       kept module did not end on the plan's version (held, replay failed, or kept again)
  editroute.py plan    --work W --app A --original W/original.mpr --plan W/plan.txt   writes the route files, prints ROUTE lines
  editroute.py assocs  --work W --app A --original W/original.mpr                     after the routes: holds the edited files of every
                       updated module, and an association a KEPT module
                       owns that the update of the module it points into dropped (the owner's own update, which restores it, did
                       not run) -> replay/<Target>.mdl and .guids. Exit 0 = something to replay, 1 = nothing
  editroute.py collect --work W                                                       after the routed update: builds replay/
Files: W/edit-routes.json (one row per module; held[] = edits that are not in the app. plan fills it with what the update is about to
replace, collect replaces that with the outcome, reset carries it over while the module's step commit exists), W/route-plan.txt (the plan lines of the routed modules, plan order;
W/plan-pre.txt gives the line of a module only that plan has), and
appends to W/force-ui.txt, W/accept-unsaved.txt, W/approved.txt, W/approved-step.txt. Exit 0 = something routed, 1 = nothing.
"""
import argparse, difflib, fnmatch, glob, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import localedits  # noqa: E402  (MXCLI, CACHE, fetch_pkg)
import idcheck  # noqa: E402
import mprmodel  # noqa: E402
import planorder  # noqa: E402
import signer  # noqa: E402  (is_person, HOWTO)
import themefiles  # noqa: E402

UI_KINDS = {"PAGE", "LAYOUT", "SNIPPET", "IMAGE", "IMAGECOLLECTION", "CONSTANT"}
LOGIC_KINDS = {"MICROFLOW": "microflow", "NANOFLOW": "nanoflow", "RULE": "rule"}
GEOM = re.compile(r"^\s*@(position|anchor|curve|size)\b")
NOISE = re.compile(r"^(✓|Building|Loading|Connected|WARNING)")


def rd(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def mx(args):
    r = subprocess.run([localedits.MXCLI] + args, capture_output=True, text=True)
    return r.returncode, "\n".join(ln for ln in (r.stdout or "").splitlines() if not NOISE.match(ln))


def describe(mpr, kind, qn):
    rc, out = mx(["describe", "-p", mpr, kind, qn])
    return out if rc == 0 and out.strip() else None


def logic_body(text):
    return [ln.rstrip() for ln in text.splitlines() if not GEOM.match(ln)]


def refusal(log):
    """(rows [(KIND, name)], unread count) of the last refusal in an update log."""
    t = rd(log)
    rows = []
    for m in re.finditer(r"refusing to update:[^\n]*\n((?:\s{2,}\S[^\n]*\n)+)", t):
        rows = [tuple(ln.split(None, 1)) for ln in m.group(1).splitlines() if len(ln.split(None, 1)) == 2 and not ln.strip().startswith("-")]
    u = re.findall(r"(\d+) element\(s\) could not be read", t)
    return [(k, n.strip()) for k, n in rows], int(u[-1]) if u else 0


def red_rows(idc, sev="RED"):
    return [m.groups() for m in re.finditer(rf"^(?:{sev})\s+(\w+)\s+(\w+)\s+([\w.]+)", rd(idc), re.M)]


def unused(original, kind, qn):
    rc, out = mx(["refs", "-p", original, qn])
    return rc == 0 and "no references found" in out


_ASSOC = {}


def assoc_model(original):
    """idcheck's model of the original app ({} when it cannot be read: a stub or no original)."""
    if original not in _ASSOC:
        try:
            _ASSOC[original] = idcheck.build(idcheck.load(original)[0])
        except (SystemExit, Exception):
            _ASSOC[original] = {}
    return _ASSOC[original]


def cross_members(mod, ent, original, pkg):
    """[association qn] when entity mod.ent differs from the installed package only by grant members that are
    associations other modules own into it, else []: that edit is the XASSOC route's other side, no logic edit."""
    model = assoc_model(original) if original else {}
    cross = {qn.split(".", 1)[1]: qn for qn, x in model.get("association", {}).items()
             if x["module"] != mod and f"{mod}.{ent}" in (x.get("parent"), x.get("child"))}
    a = describe(original, "entity", f"{mod}.{ent}") if cross else None
    b = describe(pkg, "entity", f"{mod}.{ent}") if a and pkg else None
    la, lb = norm(a), norm(b)
    if not a or not b or len(la) != len(lb):
        return []
    used = set()

    def keep(t):
        if t in cross:
            used.add(t)
            return False
        return True
    for x, y in zip(la, lb):
        if x != y and not (x.strip().startswith("grant ") and re.sub(
                r"\(([^()]*)\)", lambda m: "(" + ", ".join(t for t in (s.strip() for s in m.group(1).split(",")) if keep(t)) + ")", x) == y):
            return []
    return sorted(cross[n] for n in used)


CARRY = re.compile(r"update to the latest version and carry the edits over", re.I)


# the themesource item's options that take the update: its own three and those of the catalogue entry that can replace them (RA-6)
THEME_YES = re.compile(r"(keep module styling and replay|replay the edits after the update|adopt the package styling|replay as is|"
                       r"restore the package file|express it with design properties)\b", re.I)


def person_line(f):
    """A DECISIONS.md line a person answered ("by NAME via chat|page: ..."), not the toolkit, an unattended run or a sign-off."""
    m = re.match(r"by .+? via (chat|page)\b", f[4])
    return bool(m and re.match(r"(DECIDED|CONFIRMED|APPROVED)\b", f[6]) and signer.is_person(f[5], m.group(1)))


def standing(work, mod):
    """(update answered by a person?, theme edits given up by a person?) from the last DECISIONS.md line of the module's own item and
    its themesource item. An item that keeps the module or hands it to a person wins over the other; so does a person's answer on
    the theme item that is none of its update options."""
    mrow = trow = None
    for ln in rd(os.path.join(work, "DECISIONS.md")).splitlines():
        f = [x.strip() for x in ln.split("|")]
        if re.match(r"P-\d+$", f[0]) and len(f) >= 7 and re.match(r"(DECIDED|CONFIRMED|APPROVED|ASSUMED)\b", f[6]):
            if f[1] == mod and f[2] == "module":
                mrow = f
            elif f[1] == f"{mod} themesource edits" and f[2] == "theme":
                trow = f
    if mrow and not CARRY.match(mrow[3]):
        return False, False
    tperson = bool(trow and person_line(trow))
    if trow and (re.match(r"(hand|keep old)\b", trow[3], re.I) or tperson and not THEME_YES.match(trow[3])):
        return False, False
    return bool(mrow and person_line(mrow)) or tperson, tperson and trow[3].lower().startswith("adopt the package styling")


def edited_files(e, work, mod):
    """The theme and JavaScript files of a localedits.json entry the app changed, without the styling a person gave up (kind theme only)."""
    rows = [x for x in (e or {}).get("files") or [] if x.get("path") and x.get("kind") != "java"]
    if any(x.get("kind") == "theme" for x in rows) and standing(work, mod)[1]:
        rows = [x for x in rows if x.get("kind") != "theme"]
    return [x["path"] + (f" (variables {', '.join(v.split(':')[0] for v in x['vars'])} carried)" if x.get("vars") else "") for x in rows]


def file_held(mod, f):
    return f"file {f}: the new version's file is in the app without the edit; the edited copy is under .stepupdate/saved/{mod}/"


def pending(x):
    """What the update of a routed module is about to replace, as held[] lines, until collect says how each one ended (a run that stops
    on a later module never reaches collect)."""
    r = set(x["route"].split("+"))
    if "HOLD" in r:
        return []   # not updated: its edits are in the app
    out = [f"{q}: the app's version was not put back yet (the update step stopped before its replay)"
           for q in (x.get("ui", []) if r & {"REPLAY", "UNREAD"} else []) + [f"association {a}" for a in x.get("assocs", [])]]
    if "UNREAD" in r:
        out.append(f"saved-edits/{x['module']}: what the update saved was not put back yet (the update step stopped before its replay)")
    return out + [file_held(x["module"], f) for f in x.get("files", [])]


def edits_of(e):
    """(ui ["kind name"], other edits) of a localedits.json entry; other = what a forced update may not discard."""
    ui, other = set(), []
    for k in ("domain", "logic", "config"):
        other += [f"{x.get('kind', k)} {x.get('name', '')}" for x in e.get(k) or []]
    for x in e.get("ui") or []:
        ui.add(f"{x.get('kind', '').lower()} {str(x.get('name', '')).split('.', 1)[-1]}")
    for x in (e.get("elements") or {}).get("modified") or []:
        kind, _, name = str(x).partition(" ")
        if kind in UI_KINDS - {"CONSTANT"}:
            ui.add(f"{kind.lower()} {name}")
        elif kind != "JAR_DEPENDENCY":
            other.append(f"{kind.lower()} {name}")
    other += [f"java {x.get('path')}" for x in e.get("files") or [] if x.get("kind") == "java"]
    return sorted(ui), other


def route_answered(mod, why, ledit, work):
    """The route of a module kept for theme/JavaScript file edits (only on a person's answer to update) or as UNSAVED, else None."""
    theme, unsaved = "FILES-EDITED)" in why and "theme/javascript" in why, why.startswith("UNSAVED: no-baseline")
    if unsaved:
        return "HOLD", f"{why}; its installed package cannot be imported, so nothing tells its own edits from the package's and the update " \
            f"saves none of them. List them first (unsaved-edits-{mod}.txt), then a person says they may be overwritten (accept-unsaved.txt)", {}
    if not theme:
        return None
    if not standing(work, mod)[0]:
        return "HOLD", f"{why}; it updates once a person answers its plan item with the update (decisions.py add; " \
            f"an unattended line does not count): {signer.HOWTO}", {}
    if not ledit or ledit.get("domain") is None or ledit.get("ui") is None or ledit.get("logic") is None:
        return "HOLD", f"{why}; localedits could not read the module, so what the update would discard is not known", {}
    ui, other = edits_of(ledit)
    if other:
        return "HOLD", f"{why}; it also has edits an update may not discard: {', '.join(other[:6])}", {}
    return "REPLAY+THEME" if ui else "THEME", f"a person answered with the update: the edited files are saved under .stepupdate/saved/{mod} and " \
        "listed for a person" + (f", {len(ui)} UI element(s) replayed" if ui else ""), {"ui": ui}


def route_module(mod, why, S, ledit, original, cache, mpr, planned=(), work=""):
    """-> (route, reason, extra) for one kept module."""
    logs = sorted(glob.glob(os.path.join(S, f"step*-{mod}.log")), key=lambda p: int(re.search(r"step(\d+)-", p).group(1)))
    log = logs[-1] if logs else ""
    if work and (r := route_answered(mod, why, ledit, work)):
        return r
    if re.search(r"NETWORK|update failed|Java user code|javasource|target package made before", why):
        return "HOLD", why, {}
    if "idcheck REVIEW" in why:
        # the file the kept reason names: a later step of the same module (WM1: step10, a refusal) has no idcheck, and
        # reading its log gave "no RED rows read", so Email_Connector was held and its old snippet broke the build (CE0620)
        m = re.search(r"see \S*?(step\d+-[\w.]+\.idcheck)", why)
        idc = os.path.join(S, m.group(1)) if m and os.path.exists(os.path.join(S, m.group(1))) else \
            next((c for c in (p[:-4] + ".idcheck" for p in reversed(logs)) if os.path.exists(c)), "")
        rows, own, xassoc, bad = red_rows(idc), [], [], []
        for finding, kind, qn in rows:
            if finding == "REMOVED" and kind in ("attribute", "entity") and qn.split(".")[0] == mod:
                (own if unused(original, kind, qn) else bad).append(qn)
            elif finding == "REMOVED" and kind == "association" and qn.split(".")[0] != mod:
                xassoc.append(qn)
            else:
                bad.append(f"{finding} {kind} {qn}")
        if bad or not rows:
            return "HOLD", "idcheck finding still used or not a removal: " + ", ".join(bad or ["no RED rows read"]), {}
        # an association with no data (a non-persistent owner) is an info row, yet the app still uses it: WM1's
        # Email.EmailNP_EmailTemplate, dropped silently, broke a data view and a create activity (CE1613)
        xassoc += [qn for f, k, qn in red_rows(idc, "info") if f == "REMOVED" and k == "association"
                   and qn.split(".")[0] != mod and qn not in xassoc]
        if xassoc:
            return "XASSOC", f"the update drops {len(xassoc)} association(s) other modules own into {mod}; replayed with their original ids", \
                {"assocs": xassoc, "vendor": own}
        return "VENDOR", f"the new version drops {', '.join(own)}; nothing outside {mod} refers to it", {"vendor": own}
    if "FILES-UNKNOWN" in why:
        return "FILES", f"files could not be compared with the installed package; the copies are kept under .stepupdate/saved/{mod}", {}
    rows, unread = refusal(log)
    if unread and not rows:
        e = ledit or {}
        # GM-11: constant default / jar dependency rows are local edits too; ASSUMED: such a module is HELD, not forced
        if e and not e.get("domain") and not e.get("logic") and not e.get("config"):
            return "UNREAD", f"{unread} elements unreadable by mxcli; localedits shows no domain or logic edit", {}
        return "HOLD", f"{unread} elements unreadable and localedits shows domain, logic or constant/jar edits", {}
    if not rows:
        return "HOLD", why, {}
    pkg = None
    real, cosmetic, ui, xassoc = [], [], [], []
    for kind, name in rows:
        if kind in ("ENTITY",) + tuple(LOGIC_KINDS) and pkg is None and ledit and ledit.get("cid") and ledit.get("version"):
            pkg, _, _ = localedits.fetch_pkg(ledit["cid"], ledit["version"], cache)
        if kind == "ENTITY" and (xa := cross_members(mod, name, original, pkg)):
            xassoc += xa
        elif kind in UI_KINDS:
            ui.append(f"{kind.lower()} {name}")
        elif kind in LOGIC_KINDS:
            a = describe(mpr, LOGIC_KINDS[kind], f"{mod}.{name}")
            b = describe(pkg, LOGIC_KINDS[kind], f"{mod}.{name}") if pkg else None
            (cosmetic if a and b and logic_body(a) == logic_body(b) else real).append(f"{kind.lower()} {name}")
        else:
            real.append(f"{kind.lower()} {name}")
    if xassoc and not real and not ui:
        drop = {q for (own, tgt), qs in planorder.kept_owner_notes(assoc_model(original), set(planned) | {mod}).items()
                if tgt == mod for q in qs}
        allx = sorted(set(xassoc) | drop)
        return "XASSOC", f"entity access only: its grants name {', '.join(xassoc)} (owned by another module); the update is " \
            f"forced and {len(allx)} association(s) other modules own into {mod} are replayed with their original ids", {"assocs": allx}
    real += [f"entity access on {q}" for q in xassoc]   # mixed with other edits: a person decides
    if real:
        return "HOLD", "real logic edit: " + ", ".join(real) + f" (move it to {mod}_Ext, then update)", {"cosmetic": cosmetic, "ui": ui}
    if ui:
        return "REPLAY", f"{len(ui)} UI element(s)/constant(s) saved and replayed onto the new version" + \
            (f"; {len(cosmetic)} diagram-only change(s) dropped" if cosmetic else ""), {"ui": ui, "cosmetic": cosmetic}
    return "COSMETIC", "only diagram layout differs (" + ", ".join(cosmetic) + "); the logic equals the Marketplace version", {"cosmetic": cosmetic}


def append(path, lines):
    have = set(rd(path).splitlines())
    new = [ln for ln in lines if ln not in have]
    if new:
        with open(path, "a") as f:
            f.write("".join(ln + "\n" for ln in new))


def plan_lines(W, plan):
    """The plan lines of PLAN, after those of plan-pre.txt whose module PLAN does not have: a module updated only before the convert
    and kept there is routed here too (11.18 field run: FeedbackModule was forced and never got a plan line, so nothing updated it)."""
    def of(p):
        return [ln for ln in rd(p).splitlines() if len(ln.split()) >= 3 and not ln.startswith("#")]
    main_ = of(plan)
    have = {ln.split()[2] for ln in main_}
    return [ln for ln in of(os.path.join(W, "plan-pre.txt")) if ln.split()[2] not in have] + main_


def cmd_plan(a):
    W, app = os.path.abspath(a.work), os.path.abspath(a.app)
    S = os.path.join(app, ".stepupdate")
    kept = [ln.split(" ", 1) for ln in rd(os.path.join(S, "kept.txt")).splitlines() if ln.strip()]
    try:
        led = {x["name"]: x for x in json.load(open(a.localedits or os.path.join(W, "localedits.json"))) if isinstance(x, dict)}
    except (OSError, ValueError):
        led = {}
    cache = os.environ.get("UPG_CACHE") or localedits.CACHE
    mpr = os.path.join(app, next((f for f in os.listdir(app) if f.endswith(".mpr")), ""))
    try:   # an earlier pass of this rung: its rows stay, a module kept again adds its new route
        prev = {x["module"]: x for x in json.load(open(os.path.join(W, "edit-routes.json")))}
    except (OSError, ValueError):
        prev = {}
    rows, now = dict(prev), []
    target = {ln.split()[2]: ln.split()[1] for ln in plan_lines(W, a.plan)}
    for mod, why in kept:
        r, reason, extra = route_module(mod, why, S, led.get(mod), a.original, cache, mpr,
                                        [ln.split()[2] for ln in rd(a.plan).splitlines() if len(ln.split()) >= 3 and not ln.startswith("#")], W)
        p, earlier = prev.get(mod), []
        if p and p.get("carried"):   # an earlier run of the step updated it: no route of this run, but what it lost stays listed
            p, earlier = None, p["held"]
        if files := edited_files(led.get(mod), W, mod):
            extra["files"] = files
        # GF-31: a module the last stepupdate pass never ran still carries the line the pass before left in kept.txt: that is
        # not "kept again". ran.txt is that pass's list (absent = an older stepupdate: the old rule)
        ran = rd(os.path.join(S, "ran.txt"))
        did_run = not ran.strip() and not os.path.exists(os.path.join(S, "ran.txt")) or mod in ran.split()
        if p and p.get("kept_because") == why and r != "HOLD" and did_run:
            r, reason, extra = "HOLD", f"the routed update kept it again for the same reason: {why}", {"files": files} if files else {}
        elif p and p.get("kept_because") == why and r != "HOLD":
            reason = f"{reason} (its kept line is from an earlier pass: the last update pass did not reach {mod}, so it is routed again, not held)"
        e = led.get(mod) or {}
        if {"REPLAY", "UNREAD"} & set(r.split("+")) and e.get("cid") and (e.get("version") or e.get("compared_with")):
            extra["pkg"] = localedits.fetch_pkg(e["cid"], e.get("version") or e["compared_with"], cache)[0]
        row = {"module": mod, "route": r, "reason": reason, "kept_because": why, "original": a.original, "app_mpr": mpr, "target": target.get(mod), "earlier": earlier, **extra}
        row["brain"] = brain_for(mod, r, reason)
        if p and p["route"] != "HOLD" and r != "HOLD":
            for k in ("ui", "cosmetic", "assocs", "vendor", "files"):
                row[k] = sorted(set(p.get(k, [])) | set(row.get(k, [])))
            row["pkg"] = row.get("pkg") or p.get("pkg")
            row["route"] = "+".join(dict.fromkeys(p["route"].split("+") + r.split("+")))
            row["reason"] = p["reason"] + "; then " + reason
        row["held"] = pending(row) + earlier
        rows[mod] = row
        now.append(row)
        print(f"ROUTE {mod} {r}: {reason}")
        if files:
            print(f"FILES {mod}: {len(files)} edited theme/JavaScript file(s), {'in the app, the module is kept' if r == 'HOLD' else 'replaced by the update'}: {', '.join(files)}")
    json.dump(list(rows.values()), open(os.path.join(W, "edit-routes.json"), "w"), indent=1)
    rows = now
    go = {x["module"] for x in rows if x["route"] != "HOLD"}
    plan = [ln for ln in plan_lines(W, a.plan) if ln.split()[2] in go]
    for mod in sorted(go - {ln.split()[2] for ln in plan}):
        print(f"NOPLAN {mod}: routed, but neither plan.txt nor plan-pre.txt has a line for it, so nothing updates it")
    with open(os.path.join(W, "route-plan.txt"), "w") as f:
        f.write("# modules the update kept, routed by editroute.py (edit-routes.json)\n" + "".join(ln + "\n" for ln in plan))
    append(os.path.join(W, "force-ui.txt"), [f"{x['module']} # editroute {x['route']}" for x in rows
                                             if {"COSMETIC", "REPLAY", "UNREAD", "XASSOC", "THEME"} & set(x["route"].split("+"))])
    append(os.path.join(W, "accept-unsaved.txt"), [f"{x['module']} # editroute FILES: saved copies under .stepupdate/saved/{x['module']}" for x in rows if "FILES" in x["route"].split("+")])
    append(os.path.join(W, "approved.txt"), [f"{qn} # editroute VENDOR: the new {x['module']} drops it, nothing outside the module refers to it"
                                             for x in rows for qn in x.get("vendor", [])])
    append(os.path.join(W, "approved-step.txt"), [f"{qn} # editroute XASSOC: removed by the {x['module']} update, replayed with its original id"
                                                  for x in rows for qn in x.get("assocs", [])])
    return 0 if go else 1


HINT = {"HOLD": "edited Marketplace module extension module local edits", "REPLAY": "layout page snippet edited in Marketplace module",
        "XASSOC": "module update drops associations another module owns data", "VENDOR": "module update removes attribute data loss",
        "FILES": "theme styling files edited in module overwritten by update", "UNREAD": "Marketplace module update local edits",
        "COSMETIC": "Marketplace module update local edits"}
_NOTES = None


def brain_for(mod, route, reason, k=2):
    """[{path, title}] of the company brain's notes for this route (brainnotes.py); [] without a brain on this machine."""
    global _NOTES
    try:
        import brainnotes
        if _NOTES is None:
            b = brainnotes.brain_dir(None)
            _NOTES = brainnotes.load(b) if b and os.path.isdir(os.path.join(b, "internal")) else []
        q = f"{mod.replace('_', ' ')} {HINT.get(route.split('+')[0], '')} {reason}"
        r = brainnotes.search(_NOTES, q, k) if _NOTES else []
        return [{"path": p, "title": t} for sc, p, t in r if sc >= 0.5 * r[0][0]]   # a far weaker second match is noise
    except Exception:
        return []


def norm(t):
    return [ln.rstrip() for ln in (t or "").splitlines() if ln.strip() and not ln.startswith("mdl ")]


def merge_element(kind, qn, base_mpr, orig, app_mpr, tmp):
    """-> (mdl or None, how): the app's change carried onto the updated element, per the REPLAY rules in the docstring."""
    ours = describe(orig, kind, qn)
    if not ours:
        return None, "unreadable in the original model"
    base = describe(base_mpr, kind, qn) if base_mpr else None
    if base is not None and norm(ours) == norm(base):
        return "", "no edit (equal to the installed package)"
    theirs = describe(app_mpr, kind, qn)
    if base is None:
        return ours, "added by the app: its version"
    if theirs is None or norm(theirs) == norm(base):
        return ours, "the vendor did not change it: the app's version"
    paths = []
    for n, t in (("ours", ours), ("base", base), ("theirs", theirs)):
        paths.append(os.path.join(tmp, f"{qn}.{n}"))
        with open(paths[-1], "w") as f:
            f.write("\n".join(norm(t)) + "\n")
    r = subprocess.run(["git", "merge-file", "-p", *paths], capture_output=True, text=True)
    if r.returncode == 0:
        return "mdl 1;\n" + r.stdout, "merged: the app's change on the new version"
    props = prop_patch(norm(base), norm(ours), norm(theirs))
    if props is not None:
        return "mdl 1;\n" + "\n".join(props) + "\n", "the app's property values set on the new version"
    b, o = set(norm(base)), norm(ours)
    if sum(1 for ln in o if ln in b) < 0.3 * max(len(b), 1):
        return ours, "the app rewrote the whole element: its version kept, the vendor's change to it dropped"
    return None, "the app's change and the vendor's change overlap (merge conflict)"


PROP = re.compile(r"^(\s*)([\w.]+):\s")


def prop_patch(base, ours, theirs):
    """theirs with the app's changed property values, when every app change is a `key: value` line whose key also stands once
    in theirs (WM1 FeedbackWidget: only `sprintrapp` differed; the vendor rewrote the lines around it, so a line merge collides)."""
    sm = difflib.SequenceMatcher(None, base, ours, autojunk=False)
    sets = {}
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        if op != "replace" or i2 - i1 != j2 - j1:
            return None
        for bl, ol in zip(base[i1:i2], ours[j1:j2]):
            mb, mo = PROP.match(bl), PROP.match(ol)
            if not (mb and mo and mb.group(2) == mo.group(2)):
                return None
            sets[mo.group(2)] = ol
    out = list(theirs)
    for key, line in sets.items():
        hits = [i for i, ln in enumerate(out) if (m := PROP.match(ln)) and m.group(2) == key]
        if len(hits) != 1:
            return None
        comma = out[hits[0]].rstrip().endswith(",")
        out[hits[0]] = line.rstrip().rstrip(",") + ("," if comma else "")
    return out if sets else None


LAYOUT_OF = re.compile(r"^\s*Layout:\s*([\w]+\.[\w]+)", re.M | re.I)


def layout_route(qn, ours, orig):
    """-> (mdl or None, how) for an edited layout inside a Marketplace module. mxcli never writes a layout there (any build:
    the update would overwrite it), so the merged layout cannot go back in. WM1 (rerun 2026-11-16): Atlas_Default and
    Atlas_TopBar were rewritten to sit on DesignSystemB layouts; the replay stopped the run. What the app meant is
    "pages use the company layout": repoint the pages to it. mxcli skips and names pages inside Marketplace modules;
    those show the vendor layout after the update."""
    m = LAYOUT_OF.search(ours or "")
    if m and m.group(1).split(".")[0] != qn.split(".")[0]:
        return (f"mdl 1;\nALTER PAGES SET LAYOUT = {m.group(1)} WHERE LAYOUT = {qn};\n",
                f"the app redirected it to {m.group(1)}: the app's pages repointed there (pages in Marketplace modules "
                "keep the vendor layout)")
    rc, out = mx(["refs", "-p", orig, qn])
    if rc == 0 and "no references found" in out:
        return "", "used by nothing: not carried"
    return None, "mxcli never writes a layout into a Marketplace module: copy it to the app's own module, repoint its pages"


def table(out):
    """mxcli's | a | b | tables -> list of dicts (header row first)."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in out.splitlines()
            if ln.lstrip().startswith("|") and not re.match(r"^\s*\|[-| ]+\|\s*$", ln)]
    return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []


def nav_copies(qn, company, orig, app_mpr):
    """-> [(label, mdl)] for the Marketplace pages on the redirected layout qn that the navigation opens. ALTER PAGES skips
    them, so they keep the vendor layout: WM1's Accounts menu opened Administration.Account_Overview on plain Atlas 4,
    sidebar and header gone, the mx logo over the title (screens REVIEW, 2026-11-17). Copy each into the module where
    the app already keeps its copies of that vendor module's pages (a page with the same title: WM1's
    DesignSystemB_Extention.MyAccount_Edit), on the company layout, grants mapped by role name, the menu pointed at
    the copy. No such module, or a copy would drop a widget: the page's own layout set in place (ALTER PAGE), menu unchanged."""
    rc, out = mx(["-p", orig, "-c", "SHOW MODULES"])
    mods = table(out) if rc == 0 else []
    market = {m["Module"] for m in mods if m.get("Source", "").startswith("Marketplace")}
    rc, out = mx(["refs", "-p", orig, qn])
    pages = [r["SourceName"] for r in table(out) if r.get("SourceType") == "PAGE" and r.get("RefKind") == "layout"
             and r["SourceName"].split(".")[0] in market] if rc == 0 else []
    if not pages:
        return []
    rc, out = mx(["-p", orig, "-c", "SHOW PAGES"])
    allp = table(out) if rc == 0 else []
    res = []
    for page in pages:
        rc, out = mx(["refs", "-p", orig, page])
        navs = sorted({r["SourceName"].split(".", 1)[1] for r in table(out) if r.get("SourceType") == "NAVIGATION"})
        if not navs:
            continue
        vmod, name = page.split(".", 1)
        titles = {p["Title"] for p in allp if p["Module"] == vmod and p.get("Title")}
        homes = [p for p in allp if p["Module"] not in market | {vmod, "System"} and p.get("Title") in titles]
        # WM1 2026-11-17: ALTER PAGE sets one Marketplace page's layout in place (ALTER PAGES skips them); only that line
        # changes, every widget stays, the menu keeps the page. The way when a copy has no home or would lose a widget
        inplace = (f"mdl 1;\nALTER PAGE {page} {{ SET Layout = {company}; }};\n")
        if not homes:
            res.append((f"page {page}: opened from the navigation, no app module holds copies of {vmod} pages: its layout "
                        f"set to {company} in place, the menu keeps it", inplace))
            continue
        tmod, folder = homes[0]["Module"], homes[0]["Folder"]
        src = describe(app_mpr, "page", page) or describe(orig, "page", page)
        if not src:
            continue
        # WM1 2026-11-17: Account_Overview holds a classic data grid mxcli cannot write; describe marks it NOT re-executable
        # and the copy came out without its user list (menu back, page empty). A copy that would drop a widget is no copy
        if "NOT re-executable" in src:
            w = re.search(r"--\s*(\S+ \(\w+\))\s*-- NOT re-executable", src)
            res.append((f"page {page}: opened from the navigation, a copy would drop {w.group(1) if w else 'a widget'} "
                        f"(mxcli cannot write it): its layout set to {company} in place, the menu keeps it", inplace))
            continue
        copy = f"{tmod}.{name}"
        rc, out = mx(["-p", app_mpr, "-c", f"SHOW MODULE ROLES IN {tmod}"])
        troles = {r["Role"] for r in table(out)} if rc == 0 else set()
        body, lost = [], []
        for ln in src.splitlines():
            g = re.match(rf"^grant view on page {re.escape(page)} to (.+);$", ln.strip())
            if g:
                keep = [r.strip() for r in g.group(1).split(",") if r.strip().split(".")[-1] in troles]
                lost += [r.strip() for r in g.group(1).split(",") if r.strip().split(".")[-1] not in troles]
                if keep:
                    body.append(f"grant view on page {copy} to " + ", ".join(f"{tmod}.{r.split('.')[-1]}" for r in keep) + ";")
                continue
            ln = re.sub(rf"\bpage {re.escape(page)}\b", f"page {copy}", ln)
            ln = re.sub(r"folder '[^']*'", f"folder '{folder}'", ln, count=1) if ln.startswith("create ") else ln
            body.append(re.sub(rf"^(\s*Layout:\s*){re.escape(qn)}\b", rf"\g<1>{company}", ln))
        parts = ["\n".join(body)]
        for nav in navs:
            n = describe(app_mpr, "navigation", nav) or ""
            n2 = re.sub(rf"\bshow page {re.escape(page)}\b", f"show page {copy}", n)
            # WM1 2026-11-17: the container mxcli (78bdfa5) refuses the APP TITLE/APP ICON clauses the local describe prints;
            # an omitted clause leaves the stored value alone (ako/mxcli#1756), so the copy drops them
            if n2 != n:
                parts.append(re.sub(r"(?im)^\s*app (title|icon)\b.*\n", "", n2))
        res.append((f"page {page}: opened from the navigation, copied to {copy} on {company}, menu pointed at the copy"
                    + (f"; no {tmod} role for {', '.join(lost)}: not granted" if lost else ""),
                    "mdl 1;\n" + "\n".join(re.sub(r"^mdl 1;\s*", "", p.strip(), flags=re.M) for p in parts) + "\n"))
    return res


def checked(mdl, app_mpr, tmp, qn):
    p = os.path.join(tmp, f"{qn}.check.mdl")
    with open(p, "w") as f:
        f.write(mdl)
    # the mxcli that exec runs, when the pipeline names it: WM1's container mxcli (2026-10-13) refused a layout the local
    # one (with mendixlabs/mxcli#1411) passed, so check said yes and the replay stopped the run
    pre = os.environ.get("UPG_MXCLI_CHECK", "").split()
    if pre:
        r = subprocess.run(pre + ["check", p, "-p", app_mpr], capture_output=True, text=True)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    else:
        rc, out = mx(["check", p, "-p", app_mpr])
    return rc == 0, " ".join(ln.strip() for ln in out.splitlines() if "✗" in ln or "error" in ln.lower())[:300]


def member_grant(line, names):
    """The grant line cut down to the given members: 'grant read (A_B), write (A_B) on entity E to R [where ...];', or None
    when the line gives none of them."""
    m = re.match(r"\s*grant\s+(.*?)\s+on entity\s+(\S+\s+to\s+.*;)\s*$", line)
    if not m:
        return None
    rights = []
    for kind, members in re.findall(r"\b(read|write)\s*\(([^)]*)\)", m.group(1)):
        keep = [y.strip() for y in members.split(",") if y.strip().strip('"') in names]
        if keep:
            rights.append(f"{kind} ({', '.join(keep)})")
    return f"grant {', '.join(rights)} on entity {m.group(2)}" if rights else None


def assoc_parts(x, d, tmp):
    """([(label, mdl)], [held]) for x["assocs"]: associations a module update dropped, back with the member access they had."""
    parts, held = [], []
    # from the ORIGINAL model, not save-edits: on WM1 the forced update wrote no association-*.mdl for the 4
    # associations the app's Email module owns into Email_Connector (data test 2026-11-16), so nothing was replayed
    owners, others = {}, {}
    for q in x.get("assocs", []):
        f = os.path.join(d, f"association-{q.replace('.', '_')}.mdl")
        mdl = describe(x["original"], "association", q) if x.get("original") else None
        mdl = mdl or (rd(f) if os.path.exists(f) else None)
        if not mdl:
            held.append(f"association {q}: not in the original model or the saved edits")
            continue
        # GF-35: DESCRIBE ends a statement with a lone "/" line and mxcli exec refuses it; and the part is dry-run
        # like every other replay part, so a result mxcli check refuses is held, never executed
        mdl = re.sub(r"(?m)^[ \t]*/[ \t]*\r?\n?", "", mdl)
        ok, why = checked(mdl, x["app_mpr"], tmp, q) if x.get("app_mpr") else (True, "")
        if not ok:
            held.append(f"association {q}: mxcli check refuses the result: {why}")
            continue
        parts.append((f"association {q}: from the original model, original id restored after", mdl))
        m = re.search(r"\bfrom\s+([\w.]+)\s+to\s+([\w.]+)", mdl)
        if m:
            owners.setdefault(m.group(1), []).append(q.split(".", 1)[1])
            if m.group(2) != m.group(1):
                others.setdefault(m.group(2), []).append(q.split(".", 1)[1])
    # a re-created association has no member access (ReadWrite became None; a build error on a non-persistent
    # owner, data test 2026-11-16): the owner's grant lines that name it go in again
    for ent, names in owners.items():
        g = [ln.strip() for ln in (describe(x["original"], "entity", ent) or "").splitlines()
             if ln.strip().startswith("grant ") and any(re.search(rf"\b{re.escape(n)}\b", ln) for n in names)]
        if g:
            parts.append((f"member access on {ent} for {len(names)} association(s)", "\n".join(g)))
    # the other entity lost it too (cold CMM run 8: Employee_Account to Administration.Account, 5 CE2729 on the
    # Employee pages); that one is often a vendor entity, so only the association member goes back, merged into
    # each rule (mxcli's grant adds members to the role's rule, it keeps the rest)
    for ent, names in others.items():
        g = [y for ln in (describe(x["original"], "entity", ent) or "").splitlines() if (y := member_grant(ln, names))]
        if g:
            parts.append((f"member access on {ent} for {len(names)} association(s), the other side", "\n".join(g)))
    return parts, held


def cmd_collect(a):
    W = os.path.abspath(a.work)
    try:
        allrows = json.load(open(os.path.join(W, "edit-routes.json")))
    except (OSError, ValueError):
        return 1
    os.makedirs(os.path.join(W, "replay"), exist_ok=True)
    tmp = os.path.join(W, "replay", ".merge")
    os.makedirs(tmp, exist_ok=True)
    n = 0
    for x in allrows:
        mod, routes = x["module"], set(x["route"].split("+"))
        d = os.path.join(W, "saved-edits", mod)
        if x.get("carried"):   # updated by an earlier run of the step: nothing to build, its list stands
            for h in x["held"]:
                print(f"HELD {mod} {h}")
            continue
        parts, held = [], []
        if routes & {"REPLAY", "UNREAD"}:
            keep = {re.sub(r"\W", "", e.split(" ", 1)[1]).lower() for e in x.get("ui", [])}
            for f in sorted(glob.glob(os.path.join(d, "*.mdl"))):
                b = os.path.basename(f)[:-4]
                if b.startswith(("association-", "entity-", "microflow-", "nanoflow-")) or "-" not in b:
                    # a saved whole entity puts the vendor's widened attributes back (EmailTemplate: 5 of them String(2000)
                    # to String(200), data test 2026-11-16); logic goes to <Module>_Ext, never back into the vendor module
                    continue
                kind, name = b.split("-", 1)
                if "UNREAD" not in routes and re.sub(r"\W", "", name).lower() not in keep:
                    continue
                qn = f"{mod}.{name}"
                if kind == "layout" and x.get("original"):
                    ours = describe(x["original"], kind, qn)
                    base = describe(x["pkg"], kind, qn) if x.get("pkg") else None
                    if ours and base and norm(ours) == norm(base):
                        continue
                    mdl, how = layout_route(qn, ours, x["original"]) if ours else (None, "unreadable in the original model")
                    if mdl is not None and not mdl.strip():
                        print(f"SKIP {mod} {kind} {name}: {how}")
                        continue
                    m = LAYOUT_OF.search(ours or "") if mdl else None
                    for label, cmdl in nav_copies(qn, m.group(1), x["original"], x.get("app_mpr") or x["original"]) if m else []:
                        if not cmdl:
                            held.append(label)
                        elif not (ok_why := checked(cmdl, x["app_mpr"], tmp, label.split()[1]) if x.get("app_mpr") else (True, ""))[0]:
                            held.append(f"{label}: mxcli check refuses the result: {ok_why[1]}")
                        else:
                            parts.append((label, cmdl))
                elif kind in ("layout", "snippet", "page", "constant") and x.get("original") and x.get("app_mpr"):
                    mdl, how = merge_element(kind, qn, x.get("pkg"), x["original"], x["app_mpr"], tmp)
                else:
                    mdl, how = rd(f), "saved element (no describe for this kind)"
                if mdl is None:
                    held.append(f"{kind} {name}: {how}")
                    continue
                if not mdl.strip():
                    continue
                ok, why = checked(mdl, x["app_mpr"], tmp, qn) if x.get("app_mpr") else (True, "")
                if not ok:
                    held.append(f"{kind} {name}: mxcli check refuses the result: {why}")
                    continue
                parts.append((f"{kind} {name}: {how}", mdl))
        if "THEME" in routes:   # its element list is localedits', not the update log's: one the update did not save is said, not dropped
            have = {re.sub(r"\W", "", os.path.basename(f)[:-4].split("-", 1)[-1]).lower() for f in glob.glob(os.path.join(d, "*.mdl"))}
            for e in x.get("ui", []):
                kind, name = e.split(" ", 1)
                if re.sub(r"\W", "", name).lower() in have:
                    continue
                ours, base = (describe(m, kind, f"{mod}.{name}") if m else None for m in (x.get("original"), x.get("pkg")))
                if not (ours and base and norm(ours) == norm(base)):
                    held.append(f"{e}: the update saved no copy of the app's version; it is in the original model")
        if "XASSOC" in routes:
            ap, ah = assoc_parts(x, d, tmp)
            parts += ap
            held += ah
            with open(os.path.join(W, "replay", f"{mod}.guids"), "w") as g:
                g.write("".join(q + "\n" for q in x.get("assocs", [])))
        if "HOLD" not in routes:
            held += [file_held(mod, f) for f in x.get("files", [])]
        held += [h for h in x.get("earlier", []) if h not in held]
        for h in held:
            print(f"HELD {mod} {h}")
        x["held"] = held
        if not parts:
            if routes & {"REPLAY", "UNREAD", "XASSOC"}:
                print(f"COLLECT {mod}: nothing to replay")
            continue
        with open(os.path.join(W, "replay", f"{mod}.mdl"), "w") as out:
            out.write(f"mdl 1;\n/* replay of {mod} (editroute {x['route']}) */\n")
            for label, mdl in parts:
                out.write(f"\n/* {label} */\n" + re.sub(r"^mdl 1;\s*", "", mdl.strip(), flags=re.M) + "\n")
        print(f"COLLECT {mod}: {len(parts)} element(s) -> replay/{mod}.mdl" + (f", {len(held)} held for a person" if held else ""))
        n += 1
    json.dump(allrows, open(os.path.join(W, "edit-routes.json"), "w"), indent=1)
    return 0 if n else 1


def steps_done(app):
    """{(module, version)} of the update step commits in the app's git log."""
    r = subprocess.run(["git", "-C", app, "log", "--format=%s"], capture_output=True, text=True)
    return {m.groups() for m in (re.match(r"step: (\S+) (\S+)", ln) for ln in r.stdout.splitlines()) if m}


def hold_files(W, app, rows, vold, vnew):
    """Every edited theme/JavaScript file of a module that WAS updated is held for a person, unless the app has the edit again. Also for
    a module that never went through a route: one a person forced (force-ui.txt), or one an earlier run of the step updated."""
    try:
        led = [x for x in json.load(open(os.path.join(W, "localedits.json"))) if isinstance(x, dict) and x.get("name")]
    except (OSError, ValueError):
        print("editroute-files: NOT CHECKED, no readable localedits.json: edited theme/JavaScript files of updated modules are not listed")
        return
    r = subprocess.run(["git", "-C", app, "log", "--reverse", "--format=%h %s"], capture_output=True, text=True)
    first = {}   # module -> its first update commit: the commit before it has the app's own files
    for m in (re.match(r"(\w+) step: (\S+) ", ln) for ln in r.stdout.splitlines()):
        if m:
            first.setdefault(m.group(2), m.group(1))
    for e in led:
        mod, new = e["name"], []
        if mod not in vnew or (vold.get(mod) == vnew[mod] and mod not in first):
            continue
        x = next((r for r in rows if r["module"] == mod), None)
        have = (x or {}).get("held") or []
        for f in edited_files(e, W, mod):
            path = f.split(" (variables ")[0]
            if any(h.startswith(f"file {f}:") for h in have):
                continue
            # not .stepupdate/saved: a second update of the module saves over it, with the package's file
            r = subprocess.run(["git", "-C", app, "show", f"{first[mod]}^:./{path}"], capture_output=True) if mod in first else None
            mine = r.stdout if r and r.returncode == 0 else None
            if mine is not None and os.path.isfile(os.path.join(app, path)):
                with open(os.path.join(app, path), "rb") as fh:
                    if themefiles.norm(mine, path) == themefiles.norm(fh.read(), path):
                        continue   # the edit is in the app again
            new.append(file_held(mod, f) if mine is None else f"file {f}: the new version's file is in the app without the edit; the edited "
                       f"file: git show {first[mod]}^:{path}")
        if not new:
            continue
        if x is None:
            rows.append({"module": mod, "route": "FORCED", "reason": "updated without a route; its edited files were replaced", "kept_because": "", "held": new})
        else:
            x["held"] = (x.get("held") or []) + new
        for h in new:
            print(f"HELD {mod} {h}")


def cmd_assocs(a):
    """11.18 field run: Administration was updated before WorkflowCommons, as planorder says (the owner's import puts its association
    back), then WorkflowCommons was kept for a data finding. Nothing put WorkflowCommons.TaskAssignmentHelper_Account back, and its 12
    CE1613 hid every other error at the build. The order is right; what was missing is the owner's import."""
    W, app = os.path.abspath(a.work), os.path.abspath(a.app)
    mpr = os.path.join(app, next((f for f in os.listdir(app) if f.endswith(".mpr")), ""))
    try:
        old, new = (idcheck.build(idcheck.load(p)[0]) for p in (a.original, mpr))
        vold, vnew = ({m: v["version"] for m, v in mprmodel.Model.load(p).modules.items()} for p in (a.original, mpr))
    except (SystemExit, Exception) as e:
        print(f"editroute-assocs: NOT CHECKED, a model could not be read: {e}")
        return 2
    try:
        rows = json.load(open(os.path.join(W, "edit-routes.json")))
    except (OSError, ValueError):
        rows = []
    hold_files(W, app, rows, vold, vnew)
    if rows:
        json.dump(rows, open(os.path.join(W, "edit-routes.json"), "w"), indent=1)
    routed = {q for x in rows for q in x.get("assocs", [])}
    ap = os.path.join(W, "approved.txt")
    gone_ok = [p for p, _ in idcheck.read_approved(ap)] if os.path.exists(ap) else []
    guids = {i["guid"] for i in new["association"].values()}
    by = {}
    for q, i in sorted(old["association"].items()):
        ends = [e for e in (i["parent"], i["child"]) if e]
        target = next((e.split(".")[0] for e in ends if e.split(".")[0] != i["module"]), None)
        if q in new["association"] or i["guid"] in guids or q in routed or not target or target == "System":
            continue
        if i["module"] not in vnew or vold.get(i["module"]) != vnew[i["module"]] or vold.get(target) == vnew.get(target):
            continue   # the owner was updated (its new version decides), or the target was not (not this drop)
        if len(ends) == 2 and all(e in new["entity"] for e in ends) and not any(fnmatch.fnmatch(q, p) for p in gone_ok):
            by.setdefault(target, []).append(q)
    if not by:
        print("editroute-assocs: no association of a kept module was dropped by another module's update")
        return 1
    tmp = os.path.join(W, "replay", ".merge")
    os.makedirs(tmp, exist_ok=True)
    n = 0
    for target, qs in by.items():
        x = {"module": target, "route": "XASSOC", "assocs": qs, "original": a.original, "app_mpr": mpr, "kept_because": "",
             "reason": f"its update dropped {len(qs)} association(s) that modules kept at their version own into it"}
        parts, x["held"] = assoc_parts(x, os.path.join(W, "saved-edits", target), tmp)
        done = [q for q in qs if any(lab.startswith(f"association {q}:") for lab, _ in parts)]
        for h in x["held"]:
            print(f"HELD {target} {h}")
        if done:
            f = os.path.join(W, "replay", f"{target}.mdl")
            with open(f, "a") as out:
                out.write(("" if out.tell() else "mdl 1;\n") + f"/* associations of kept modules the {target} update dropped (editroute assocs) */\n")
                for label, mdl in parts:
                    out.write(f"\n/* {label} */\n" + re.sub(r"^mdl 1;\s*", "", mdl.strip(), flags=re.M) + "\n")
            with open(os.path.join(W, "replay", f"{target}.guids"), "a") as g:
                g.write("".join(q + "\n" for q in done))
            for r in rows:   # one an earlier, stopped run had left open
                r["held"] = [h for h in r.get("held") or [] if not any(h.startswith(f"association {q}: the app's version was not put back yet") for q in done)]
            print(f"ASSOC {target}: {', '.join(done)} -> replay/{target}.mdl, original id restored after")
            n += len(done)
        prev = next((r for r in rows if r["module"] == target), None)
        if prev is None:
            rows.append(x)
        else:
            prev["assocs"], prev["held"] = prev.get("assocs", []) + qs, (prev.get("held") or []) + x["held"]
            prev["route"] = "XASSOC" if prev["route"] == "HOLD" else "+".join(dict.fromkeys(prev["route"].split("+") + ["XASSOC"]))
    json.dump(rows, open(os.path.join(W, "edit-routes.json"), "w"), indent=1)
    return 0 if n else 1


def carried(W, app, steps):
    """The rows of edit-routes.json whose module's step commit is in the app and that hold edits for a person. A rerun of the update
    step does not update such a module again, so nothing else would list them (review of PR #378: after `--from update` the held file was
    in no list any more). The replay-held.txt lines of every other module go: this run decides about them again."""
    try:
        rows = [x for x in json.load(open(os.path.join(W, "edit-routes.json"))) if isinstance(x, dict) and x.get("module")]
    except (OSError, ValueError):
        return []
    log = subprocess.run(["git", "-C", app, "log", "--format=%s"], capture_output=True, text=True).stdout.splitlines()
    p, out = os.path.join(W, "replay-held.txt"), []
    lines = rd(p).splitlines(True)
    for x in rows:
        mod, held = x["module"], list(x.get("held") or [])
        if x.get("route") != "HOLD" and ((mod, x["target"]) in steps if x.get("target") else any(m == mod for m, _ in steps)):
            if os.path.exists(os.path.join(W, "replay", f"{mod}.mdl")) and not any(ln == f"replay: {mod}" or ln.startswith(f"replay: {mod} (") for ln in log) \
                    and not any(ln.startswith(f"{mod} exit ") for ln in lines):
                held.append("replay: its prepared replay never ran (the update step stopped before it); the script is in the .editroute-prev-* folder")
            if held:
                out.append({**x, "held": list(dict.fromkeys(held)), "carried": True, "assocs": []})
    stay = {x["module"] for x in out}
    keep = [ln for ln in lines if not any(ln.startswith(f"{x['module']} held: ") for x in rows if x["module"] not in stay)]
    if len(keep) != len(lines):
        with open(p, "w") as f:
            f.writelines(keep)
        if not keep:
            os.remove(p)
    return out


def cmd_reset(a):
    """A rerun of the update step starts as the first run did: editroute's own lines leave the decision files (a person's
    lines stay), the earlier routes and replays move aside. Why (WM1 rerun, 2026-11-16): the earlier run's 'Atlas_Core #
    editroute REPLAY' in force-ui.txt made the first update pass force Atlas_Core before any routing, so its edits were saved
    and never merged back: every page on the vendor layouts again."""
    W = os.path.abspath(a.work)
    n = 0
    # GF-36: an approval whose module's step commit exists in the app was acted on: removing it reopens the finding on the
    # next idcheck of the finished tree (a field run's reset dropped 12 and the findings came back). Only approvals of
    # steps not yet committed go; force-ui / accept-unsaved lines are routing and always go.
    steps = steps_done(a.app) if getattr(a, "app", None) else set()
    done = {m for m, _ in steps}

    def acted(ln, f):
        if f not in ("approved.txt", "approved-step.txt"):
            return False
        m = re.search(r"# editroute (?:VENDOR: the new (\S+) drops it|XASSOC: removed by the (\S+) update)", ln)
        return bool(m and (m.group(1) or m.group(2)) in done)
    for f in ("force-ui.txt", "accept-unsaved.txt", "approved.txt", "approved-step.txt"):
        p = os.path.join(W, f)
        lines = rd(p).splitlines(True)
        keep = [ln for ln in lines if "# editroute " not in ln or acted(ln, f)]
        if len(keep) != len(lines):
            n += len(lines) - len(keep)
            with open(p, "w") as fh:
                fh.writelines(keep)
    kept_rows = carried(W, a.app, steps) if getattr(a, "app", None) else []
    old = os.path.join(W, ".editroute-prev-" + time.strftime("%Y%m%d%H%M%S"))
    moved = []
    for f in ("edit-routes.json", "replay", "editroute-score.tsv"):
        if os.path.exists(os.path.join(W, f)):
            os.makedirs(old, exist_ok=True)
            os.replace(os.path.join(W, f), os.path.join(old, f))
            moved.append(f)
    if kept_rows:
        json.dump(kept_rows, open(os.path.join(W, "edit-routes.json"), "w"), indent=1)
        print(f"editroute-reset: {sum(len(x['held']) for x in kept_rows)} held edit(s) of {', '.join(x['module'] for x in kept_rows)} stay listed: "
              "the module is updated, a rerun of the step does not update it again")
    print(f"editroute-reset: {n} line(s) of an earlier routing removed from the decision files"
          + (f", {', '.join(moved)} moved to {os.path.basename(old)}" if moved else ""))
    return 0


def cmd_score(a):
    """Did each route work? One row per module the update kept, judged on the app's own git log and the run's files."""
    W, app = os.path.abspath(a.work), os.path.abspath(a.app)
    try:
        rows = json.load(open(os.path.join(W, "edit-routes.json")))
    except (OSError, ValueError):
        print("editroute-score: no edit-routes.json, nothing was routed")
        return 0
    r = subprocess.run(["git", "-C", app, "log", "--format=%s"], capture_output=True, text=True)
    log = r.stdout.splitlines() if r.returncode == 0 else []
    want = {}
    for ln in plan_lines(W, a.plan) if a.plan else []:
        f = ln.split()
        if len(f) >= 3 and f[0].isdigit():
            want[f[2]] = f[1]
    kept = {ln.split(" ", 1)[0] for ln in rd(os.path.join(app, ".stepupdate", "kept.txt")).splitlines() if ln.strip()}
    out, tot = [], {"modules": 0, "routed": 0, "on_target": 0, "held_modules": 0, "held_elements": 0, "replay_failed": 0}
    for x in rows:
        mod = x["module"]
        got = next((m.group(1) for ln in log if (m := re.match(rf"step: {re.escape(mod)} (\S+) \(stepupdate, idcheck PASS", ln))), "")
        replayed = any(ln.startswith(f"replay: {mod}") for ln in log)
        rp = os.path.join(W, "replay", f"{mod}.mdl")
        failed = os.path.exists(rp) and not replayed and os.path.exists(os.path.join(W, f"replay-{mod}.out"))
        on = bool(got) and mod not in kept and (not want.get(mod) or got == want[mod])
        held = len(x.get("held") or [])
        verdict = ("HOLD" if x["route"] == "HOLD" else "REPLAY FAILED" if failed else "ON TARGET" if on
                   else "KEPT" if mod in kept else "OFF TARGET")
        tot["modules"] += 1; tot["routed"] += x["route"] != "HOLD"; tot["on_target"] += on
        tot["held_modules"] += x["route"] == "HOLD"; tot["held_elements"] += held; tot["replay_failed"] += failed
        out.append([mod, x["route"], got or "-", want.get(mod, "-"), "yes" if replayed else "no" if os.path.exists(rp) else "-",
                    str(held), verdict, x.get("reason", "")[:160]])
    head = ["module", "route", "installed", "plan_target", "replayed", "held_elements", "verdict", "reason"]
    with open(os.path.join(W, "editroute-score.tsv"), "w") as f:
        f.write("\t".join(head) + "\n" + "".join("\t".join(o) + "\n" for o in out))
    if a.ledger:   # one line per module per run, across apps: the route that was chosen and whether it worked
        new = not os.path.exists(a.ledger)
        with open(a.ledger, "a") as f:
            if new:
                f.write("\t".join(["date", "app", "work"] + head) + "\n")
            for o in out:
                f.write("\t".join([time.strftime("%Y-%m-%d"), a.label or os.path.basename(app), W] + o) + "\n")
    for o in out:
        print(f"SCORE {o[0]} {o[1]} -> {o[6]} (installed {o[2]}, plan {o[3]}, held {o[5]})")
    print(f"editroute-score: {tot['on_target']}/{tot['modules']} kept module(s) ended on the plan's version, "
          f"{tot['held_modules']} held, {tot['held_elements']} element(s) held, {tot['replay_failed']} replay(s) failed")
    return 0 if tot["on_target"] == tot["modules"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("plan")
    p.add_argument("--work", required=True); p.add_argument("--app", required=True)
    p.add_argument("--original", required=True); p.add_argument("--plan", required=True); p.add_argument("--localedits")
    c = sp.add_parser("collect")
    c.add_argument("--work", required=True)
    s = sp.add_parser("score")
    s.add_argument("--work", required=True); s.add_argument("--app", required=True); s.add_argument("--plan")
    s.add_argument("--ledger", help="append the rows here too (cross-run: UPG_ROUTE_LEDGER)"); s.add_argument("--label")
    o = sp.add_parser("assocs")
    o.add_argument("--work", required=True); o.add_argument("--app", required=True); o.add_argument("--original", required=True)
    r = sp.add_parser("reset")
    r.add_argument("--work", required=True); r.add_argument("--app", help="keeps the approvals of modules whose step commit exists here (GF-36)")
    a = ap.parse_args()
    return {"plan": cmd_plan, "collect": cmd_collect, "score": cmd_score, "reset": cmd_reset, "assocs": cmd_assocs}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
