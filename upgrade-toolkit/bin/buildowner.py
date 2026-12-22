#!/usr/bin/env python3
"""buildowner.py: a build stop's next step: the agent's repair, an answer from a person, or not known yet?

Why (11.18 field run, findings T7 and T12): the build stopped on a module the update step had KEPT at its old version (once for
stored data its update removes, once for the app's own theme file edits). The only ways forward were a person's to choose, but the
stop was written as the agent's own work, so the cockpit said "Nothing for you to answer" and asked nothing.

  buildowner.py --work W --app APP (--check W/check-N.log | --build W/build-<target>.log)

Reads only what the run recorded, and names no module itself:
  the check log       which module each open error sits in ([where] lines, checkwhere.py), with its error code
  .stepupdate/kept.txt, W/editroute.out   the modules held at their old version and why (a route other than HOLD, or NETWORK, is the agent's)
  .stepupdate/keptdeps.json               which updated module needs which kept one, and what is missing there
  the kept line's .idcheck file           the stored data the update would remove or stop storing, minus what approved.txt accepts
  steps/repair.md     the error codes the agent has a repair row for
  force-ui.txt, accept-unsaved.txt, accept-drop.txt, java-port.txt, step-keep.txt (-Module; its last line counts), update-chosen.txt
                                          an update a person already chose is not asked again; update-chosen.txt: the agent's work comes first
  unsaved-edits-<Module>.txt              one line per change of the app that the update cannot save, written by the agent. Fewer lines than
                                          the run recorded (the kept line's count, localedits.json) = not asked yet. The yes carries the list's
                                          hash (accept-unsaved.txt: "<Module> list=<ui|settings>:<hash>"), so it holds for no other list and no other loss

                                          "list=screens:<id>": a yes to planloss.py's question about screens nobody could fully compare, for that list

  buildowner.py --work W --accepted list|files   the modules accept-unsaved.txt accepts now, one per line, for run_stepupdate:
     list    lines with the hash of the list as it is now, as <Module>:<kind of loss> -> stepupdate --accept-unsaved
     files   lines without a hash (editroute's FILES route, a yes about files) -> --accept-files: copies are saved, so no yes to a list

A held module blocks the build when (a) an open error sits in it that no repair row covers, or (b) an open error sits in an updated
module that needs it and either says the theme lacks something that held module's themesource defines, or is a missing reference and
keptdeps found references missing in it. Everything with a repair row is the agent's; the rest is not known, and is said as that.

Prints tab-separated rows for the pipeline (build_owner in upgrade-pipeline.sh):
  OWNER person|agent|unsure     AGENT yes|no (errors the agent works on)     NOTE why it is not known, or what has to rerun
  RERUN update (the answer is read by the update step)
  then per question: Q question, R recommended key or none:why, O key|label|what it does, W key|file|line, B body line
Producer of its input: the update step (stepupdate, route_kept) and the build step's mxcheck. Exit: 0 printed, 2 input error.
"""
import argparse, fnmatch, hashlib, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import idcheck  # noqa: E402
import planloss  # noqa: E402  the question about screens that could not be fully compared
import signer  # noqa: E402  who counts as a person
import uiedits  # noqa: E402

THEME_CODE = "CE6083"   # "Design property X is not supported by your theme"
REF_CODE = "CE1613"     # "the selected X no longer exists"
AUTO = {"CE0463", "CE6087"}   # what the build step repairs itself, in a kept module too (steps/repair.md rows 5 and 6)
KIND = {"entity": ("table", "tables"), "attribute": ("field", "fields"), "association": ("link between records", "links between records")}


def rd(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def rj(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def listed(p):
    """{first word: rest} of the non-comment lines."""
    out = {}
    for ln in rd(p).splitlines():
        w = ln.split(None, 1)
        if w and not w[0].startswith("#"):
            out[w[0]] = w[1] if len(w) > 1 else ""
    return out


def repair_codes():
    """The error codes steps/repair.md has a row for (its symptom column)."""
    t = rd(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "steps", "repair.md"))
    out = set(AUTO)
    for ln in t.splitlines():
        c = ln.split("|")
        if len(c) > 3 and c[1].strip().isdigit():
            out |= set(re.findall(r"\bCE\d{4}\b", c[2]))
    return out


def held_modules(st, work):
    """{module: why} of the modules a person has to release: kept, and not a network failure or a route the toolkit takes itself."""
    route = {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r"^ROUTE (\S+) ([\w+]+): (.*)$", rd(os.path.join(work, "editroute.out")), re.M)}
    out = {}
    for mod, why in listed(os.path.join(st, "kept.txt")).items():
        r = route.get(mod)
        if why.startswith("NETWORK") or (r and r[0] != "HOLD"):
            continue
        out[mod] = (why, r[1] if r else "")
    return out


def open_reds(app, work, why):
    """[(finding, kind, name)] still open in the idcheck file the kept line names; None when that file cannot be read."""
    m = re.search(r"see (\S+\.idcheck)", why)
    t = rd(os.path.join(app, m.group(1))) if m else ""
    if not t:
        return None
    ok = [p for p, _w in idcheck.read_approved(os.path.join(work, "approved.txt"))] if os.path.exists(os.path.join(work, "approved.txt")) else []
    rows = re.findall(r"^RED\s+(\w+)\s+(\w+)\s+([\w.]+)", t, re.M)
    return [r for r in rows if not any(fnmatch.fnmatch(" ".join(r), p) or (r[0] != "READDED_NEW_GUID" and fnmatch.fnmatch(r[2], p)) for p in ok)]


def by_person(work, name, mod):
    """The file names the module on at least one line that editroute did not write itself (it may add its own line beside a person's)."""
    return any(ln.split()[:1] == [mod] and "# editroute" not in ln for ln in rd(os.path.join(work, name)).splitlines())


def released(work, mod):
    """A person took the module off step-keep.txt, and nobody put it back since: the last line about it counts (step_keeps)."""
    last = [ln for ln in rd(os.path.join(work, "step-keep.txt")).splitlines() if ln.split()[:1] in ([mod], ["-" + mod])][-1:]
    return bool(last) and last[0].split()[0] == "-" + mod


def unsaved_list(work, mod):
    """The agent's list of the changes the update of `mod` overwrites, each once."""
    lines = (ln.strip() for ln in rd(os.path.join(work, f"unsaved-edits-{mod}.txt")).splitlines())
    return list(dict.fromkeys(ln for ln in lines if ln and not ln.startswith("#")))


def list_hash(edits):
    return hashlib.sha256("\n".join(edits).encode()).hexdigest()[:12]


def unseen(work):
    """{module: (its row, list id)} of the questions about screens that could not be fully compared (planloss.py), as they stand now: a
    module whose report records other changes than the question named is not in it."""
    out, report = {}, os.path.join(work, "localedits.json")
    for u in (planloss.load(work) or {}).get("unseen") or []:
        if planloss.unseen_id(u["modules"]) == u["list"]:
            for m in u["modules"]:
                e = uiedits.entry(report, m["name"])
                if e is not None and uiedits.changes(e) == m["changes"]:
                    out[m["name"]] = (m, u["list"])
    return out


def person_line(ln):
    """A line of accept-unsaved.txt carries a person's answer: "by NAME via chat|page" (decisions.py apply), or the lines planloss.py wrote
    from DECISIONS.md, which it checked and writes anew before every update."""
    m = re.search(r"\bby (.+?) via (\S+?)(?=:|\s|$)", ln)
    if m:
        return signer.is_person(*m.groups())
    m = re.search(r"# approved by (.+?) before the update ", ln)
    return bool(m) and planloss.TAG in ln and signer.is_name(m.group(1))


def accepted(work, kind):
    """The modules accept-unsaved.txt accepts, by kind: "files" (no list), or "list": <Module>:ui, :settings or :screens, a person's yes to
    a list of changes, for that list and that loss only (UNSAVED or FORCED-UNSAVED)."""
    out, scr = [], unseen(work)
    for ln in rd(os.path.join(work, "accept-unsaved.txt")).splitlines():
        w = ln.split("#")[0].split()
        h = next((x[5:] for x in w[1:] if x.startswith("list=")), None)
        if not w or (h is None) != (kind == "files") or h is not None and not person_line(ln):
            continue
        loss, _, digest = (h or "").partition(":")
        if h is None or digest == (scr.get(w[0], ({}, None))[1] if loss == "screens" else list_hash(unsaved_list(work, w[0]))):
            out.append(f"{w[0]}:{loss}" if h else w[0])
    return list(dict.fromkeys(out))


def recorded_edits(work, mod):
    """{name: kind} of the module's changed elements in localedits.json (jar rows are no edit); None when the run did not compare it.
    A page, snippet or layout only mxcli diff lists and the package comparison found equal is no edit (uiedits.judged)."""
    e = next((x for x in rj(os.path.join(work, "localedits.json")) or [] if isinstance(x, dict) and x.get("name") == mod), None)
    if not e or e.get("ui") is None:
        return None
    rows = [(str(x.get("name", "")), x.get("kind", "")) for k in ("ui", "domain", "logic", "config") for x in e.get(k) or []]
    rows += [(str(x).partition(" ")[2], str(x).partition(" ")[0].lower()) for x in (e.get("elements") or {}).get("modified") or []
             if str(x) not in uiedits.judged(e)[1]]
    return {n[len(mod) + 1:] if n.startswith(mod + ".") else n: k for n, k in rows if n and k != "jar_dependency"}


def screens_question(mods, new, nobody):
    """One question about held modules whose screens could not be fully compared (planloss.py): letting them go is the same yes as to the
    question before the updates. MODS: [(row, list id, the updated module that needs it or "")]; one with recorded changes comes alone."""
    names = [m["name"] for m, _u, _n in mods]
    said, own, many = ", ".join(names[:-1]) + " and " * (len(names) > 1) + names[-1], mods[0][0]["changes"], len(names) > 1
    needs = sorted({n for _m, _u, n in mods if n})
    who = f"{'The new ' + ', '.join(needs) if needs and all(n for _m, _u, n in mods) else 'The new app'} does not build with the old {'ones' if many else said}"
    what = f"replace {len(own)} {'change' if len(own) == 1 else 'changes'} made in the app" if own else "replace screen changes nobody could see"
    rows = [f"Q\tMay the {'updates' if many else 'update'} of {said}{' to ' + new[names[0]] if not many and new.get(names[0]) else ''} {what}? {who}, which {'were' if many else 'was'} kept "
            + ("because nobody answered this before the update." if nobody else "on request."),
            "R\tnone:" + ("Only you know whether each of them still matters." if own else "The run could not fully compare the screens with the package; only you know whether the app changed them."),
            f"O\tupdate|Yes, update {said if not many else 'all ' + str(len(names))}|" + ("Everything on the list goes, and any screen change the run could not see; the last commit still has it" if own else
                                                 "The package's screens replace the app's. A text, style, filter or visibility setting changed in the app goes; the last commit still has it"),
            f"O\treplan|Look for another way without {'these updates' if many else 'this update'}|The run stays stopped while the agent looks for other versions, or a replacement; the changed plan comes back for your approval",
            "O\thand|Stop here, a person looks at it first|Nothing changes; the run stays stopped"]
    for m, uid, _n in mods:
        rows += [f"W\tupdate|step-keep.txt|-{m['name']}", f"W\tupdate|accept-unsaved.txt|{m['name']} list=screens:{uid}"]
    if own:
        rows += ["B\tThe update replaces these changes; it copies only theme, JavaScript and Java files first. A yes covers every item listed here, and any screen change the run could not see."] + [f"B\t- {x}" for x in own]
    return rows + [f"B\t{'- ' if many else ''}{m['name']}: {m['why']}" for m, _u, _n in mods]


def count_words(reds):
    n = {}
    for _f, k, _x in reds:
        n[k] = n.get(k, 0) + 1
    return " and ".join(f"{c} {KIND.get(k, (k, k + 's'))[c != 1]}" for k, c in sorted(n.items(), key=lambda x: list(KIND).index(x[0]) if x[0] in KIND else 9))


def question(mod, needs, new, why, route, app, work):
    """The question about held module `mod` (needs: the updated module that needs it, "" when the errors sit in `mod` itself).
    -> (rows, None), or (None, note) when there is nothing to ask a person."""
    to = f" to {new[mod]}" if new.get(mod) else ""
    who = f"The new {needs} does not build with the old {mod}" if needs else f"The new app does not build with the old {mod}"
    again = f"The update of {mod} is already approved; the update step has to run again"
    if mod not in new and os.path.exists(os.path.join(work, "plan.txt")):   # #382: planned only before the convert and held, so editroute gives it no line either
        again = (f"The update of {mod} is approved, but plan.txt has no line for it, so rerunning the update step alone changes nothing; "
                 "the agent adds its line from plan-pre.txt, then the update step runs again")
    hand = "O\thand|Stop here, a person looks at it first|Nothing changes; the run stays stopped"
    if needs:
        replan = (f"O\treplan|Keep {mod}, and take a {needs} version that works with it|The agent looks for such a version and changes the plan; "
                  "the changed plan comes back for your approval")
    else:
        replan = (f"O\treplan|Look for another way without this update|The run stays stopped while the agent looks for another version of {mod}, "
                  "or a replacement; the changed plan comes back for your approval")
    if why.startswith("idcheck"):
        reds = open_reds(app, work, why)
        if reds is None:
            return None, f"{mod} was kept over stored data, but the list of that data cannot be read"
        if not reds:
            return None, again
        if any(f not in ("REMOVED", "PERSISTENCE_LOST") for f, _k, _n in reds):   # a changed id is repaired (restore_guid.py), never approved away
            return None, f"{mod} was kept because its update changes the ids of stored data; the agent has to repair that first"
        what = count_words(reds)
        rows = [f"Q\tMay {what} be deleted? Updating {mod}{to} drops them, and {who[0].lower() + who[1:]}.",
                "R\tnone:Only you know whether anyone still needs that data.",
                f"O\tupdate|Yes, update {mod} and let that data go|The {what} go from the database with this upgrade; the run then updates {mod} and builds again",
                replan, hand]
        rows += [f"W\tupdate|approved.txt|{f} {k} {n}" for f, k, n in reds]
        return rows + [f"B\t{mod} was kept at its old version because its update deletes stored data. A yes covers every item listed here, all in {mod}."] + \
            [f"B\t- {KIND.get(k, (k,))[0]} {n[len(mod) + 1:] if n.startswith(mod + '.') else n}" for _f, k, n in reds], None
    text = f"{why} {route}"
    if re.search(r"made before", text):
        rows = [f"Q\t{who}, and the planned {mod} package cannot be imported here. What should we do?", "R\treplan", replan, hand]
        return rows + [f"B\tWhy it was kept: {why}"], None
    if "skipped by --skip" in text:
        if released(work, mod):
            return None, again
        rows = [f"Q\t{who}, which was left at its version on request. What should we do?", "R\tnone:Someone chose to keep it; only you can change that.",
                f"O\tupdate|Update {mod} after all|It comes off the keep list; the run then updates it and builds again", replan, hand, f"W\tupdate|step-keep.txt|-{mod}"]
        return rows + [f"B\tWhy it was kept: {why}"], None
    held, does = "the app has changes of its own in it", ""
    if re.search(r"FILES-EDITED javasource|Java user code", text):
        files, held = ["java-port.txt"], "the app has its own Java code in it"
        does = "The old Java files are saved first; the agent moves your code onto the new version and shows you the result"
    elif "UNSAVED" in text:
        return unsaved(mod, who, to, text, why, work, again, replan, hand)
    elif "FILES-EDITED" in text or "theme/javascript file edits" in text:
        files, held = ["force-ui.txt"], "the app has its own changes in its style or script files"
        does = "The changed files are saved first; the agent puts your changes back on the new version. The look may shift a little"
    elif "FILES-DROP" in text:
        if by_person(work, "accept-drop.txt", mod) and mod in accepted(work, "files"):
            return None, again
        m = re.search(r"files from (\d+) to (\d+)", text)
        n = f" from {m.group(1)} to {m.group(2)}" if m else ""
        rows = [f"Q\tMay the update of {mod}{to} cut its style and script files{n}? {who}.",
                "R\tnone:The files that go may be your own work; only you know whether they are still needed.",
                f"O\tupdate|Yes, update {mod}; the agent puts back what is yours|The old files are saved first (.stepupdate/saved/{mod}); the agent compares them with the new version and shows you what it put back",
                replan, hand]
        return rows + [f"W\tupdate|{f}|{mod}" for f in ("accept-drop.txt", "accept-unsaved.txt")] + [f"B\tWhy it was kept: {why}"], None
    elif "FILES-UNKNOWN" in text:
        files, held = ["accept-unsaved.txt"], "nothing can show whether its style or script files hold changes of your own"
        does = f"The replaced files are saved first (.stepupdate/saved/{mod}); the agent compares them with the new version and puts your changes back"
    else:
        # nothing the update step could act on yet: the answer is recorded, and the agent's work comes before the next update
        files, first = ["update-chosen.txt"], f"settles why it was kept ({route or why})"
        does = f"The agent first settles why it was kept, then updates {mod}"
        if "local edits refuse" in text:
            held, first = "the app has logic of its own in it", f"moves that logic into a module of the app's own ({mod}_Ext)"
            does = f"The agent first {first}, then updates {mod}"
        if by_person(work, files[0], mod):
            return None, f"You chose to update {mod}; the agent first {first}, then runs the update step again"
    if all(by_person(work, f, mod) and (f != "accept-unsaved.txt" or mod in accepted(work, "files")) for f in files):
        return None, again
    rows = [f"Q\tShould {mod} be updated? {who}, which was kept because {held}.", "R\tupdate",
            f"O\tupdate|Update {mod}{to} and carry your changes over|{does}", replan, hand]
    return rows + [f"W\tupdate|{f}|{mod}" for f in files] + [f"B\tWhy it was kept: {route or why}"] + (["LIST\tfirst"] if files == ["update-chosen.txt"] else []), None


def unsaved(mod, who, to, text, why, work, again, replan, hand):
    """The update of `mod` replaces changes of the app that nothing saves. Two questions, never one: may it be updated (the agent then
    lists the changes in unsaved-edits-<Module>.txt), and with that list on the card, may they be overwritten (accept-unsaved.txt)."""
    n = re.search(r"--force replaced (\d+) element", text)
    if n:   # FORCED-UNSAVED
        what = f"{n.group(1)} {'setting' if n.group(1) == '1' else 'settings'} of the app's own (such as constant values)"
    else:
        what = "the app's own screen changes"
    name, edits = f"unsaved-edits-{mod}.txt", unsaved_list(work, mod)
    known = None if n else recorded_edits(work, mod)
    total = int(n.group(1)) if n else len(known) if known else 0
    gone = [x for x in known or {} if not re.search(rf"(?<!\w){re.escape(x)}(?!\w)", "\n".join(edits))]
    short = max(total - len(edits), len(gone))
    if edits and short:   # a yes to a short list would cover changes it does not name
        if not by_person(work, "force-ui.txt", mod):
            edits = []
        else:
            return None, (f"The list in {name} misses {short} of the {total} changes the run recorded in {mod}"
                          + (f" ({', '.join(f'{known[x]} {x}'.strip() for x in gone[:8])}{' and more' if len(gone) > 8 else ''})" if gone else "")
                          + "; the agent completes it before you are asked")
    loss = "settings" if n else "ui"
    if f"{mod}:{loss}" in accepted(work, "list"):
        return None, again
    if edits:
        rows = [f"Q\tMay the update of {mod}{to} overwrite {len(edits)} {'change' if len(edits) == 1 else 'changes'} of your own? {who}.",
                "R\tnone:Only you know whether each of them still matters."
                + ("" if total else " The run did not record how many there are, so this is the agent's own list."),
                f"O\tupdate|Yes, update {mod}; the agent puts them back by hand|The update overwrites everything listed; the agent then sets each one again from the list",
                replan, hand]
        rows += [f"W\tupdate|force-ui.txt|{mod}", f"W\tupdate|accept-unsaved.txt|{mod} list={loss}:{list_hash(edits)}"]
        return rows + [f"B\tThe update cannot save {what}. A yes covers every item listed here."] + [f"B\t- {e.lstrip('- ')}" for e in edits], None
    if by_person(work, "force-ui.txt", mod):
        return None, f"You chose to update {mod}; the agent first has to list {what} in {name}, then asks whether they may be overwritten"
    rows = [f"Q\tShould {mod} be updated? {who}, which was kept because the update cannot save {what}.", "R\tupdate",
            f"O\tupdate|Prepare the update of {mod}{to}|Nothing is overwritten yet: the agent lists {what} first and then asks you", replan, hand]
    blind = not n and uiedits.verdict(os.path.join(work, "localedits.json"), mod)[0] in ("UNKNOWN", "NOTCOMPARED")
    return rows + [f"W\tupdate|force-ui.txt|{mod}", f"B\tWhy it was kept: {why}"] \
        + ([f"B\tThe run could not tell whether the app changed any screen of {mod}; the agent looks and tells you."] if blind else []) + ["LIST\tfirst"], None


def classify(work, app, check=None, build=None):
    st = os.path.join(app, ".stepupdate")
    held = held_modules(st, work)
    if build is not None:   # javac and the theme compile name files, not modules
        bad = "\n".join(ln for ln in rd(build).splitlines() if re.search(r"error|ERROR", ln)).lower()
        hit = [m for m in held if re.search(rf"(?:javasource|themesource|javascriptsource)[/\\]{re.escape(m.lower())}[/\\]", bad)]
        if hit:
            return ["OWNER\tunsure", "AGENT\tyes", f"NOTE\tThe errors sit in {', '.join(hit)}, which was kept at its old version"]
        return ["OWNER\tagent", "AGENT\tyes"]
    text = rd(check)
    errs = set(re.findall(r"^\[where\] (\w+) (\S+) / ", text, re.M))
    codes = set(re.findall(r"^\[error\]\s*\[(C[EW]\d+)\]", text, re.M))
    errs |= {(c, "-") for c in codes - {c for c, _m in errs}}   # mx 9 names no module
    if not errs:
        return ["OWNER\tunsure", "AGENT\tyes", "NOTE\tThe check's error list could not be read"]
    known = repair_codes()
    kd = rj(os.path.join(st, "keptdeps.json"))
    new = {m.group(2): m.group(1) for m in re.finditer(r"^\s*\d+\s+(\S+)\s+(\w+)", rd(os.path.join(work, "plan.txt")), re.M)}
    ask, notes, agent = {}, [], False
    for code, mod in sorted(errs):
        if mod in held:
            if code in AUTO:
                agent = True
            elif code in known:   # the row may do it, or the module's own update may be the only way
                agent = True
                notes.append(f"Some errors sit in {mod}, which was kept at its old version")
            else:
                ask[mod] = ""
            continue
        need = [p for p in (kd or {}).get("pairs", []) if p.get("updated") == mod and p.get("direction") == "needs" and p.get("kept") in held]
        if code == THEME_CODE:
            hit = [p["kept"] for p in need if os.path.exists(os.path.join(app, "themesource", p["kept"].lower(), "web", "design-properties.json"))]
        else:
            hit = [p["kept"] for p in need if code == REF_CODE and p.get("missing")]
        for k in hit:
            ask.setdefault(k, mod)
        if hit:
            continue
        agent = True
        if code not in known:
            notes.append(f"The toolkit has no repair for {code}" + (f" in {mod}" if mod != "-" else "")
                         + (f", and {', '.join(p['kept'] for p in need)}, which {mod} needs, was kept at its old version" if need else ""))
        elif mod == "-" and held and not (code in {c for c, m in errs if m != "-"}) and "[where]" not in text:
            notes.append("The check does not say which module the errors sit in, and some modules were kept at their old version")
    qs, again = [], False
    scr = {m: x for m, x in unseen(work).items() if m in ask and "skipped by --skip" in held[m][0] and not released(work, m)}
    plain = [m for m in scr if not scr[m][0]["changes"]]
    for ms in ([plain] if plain else []) + [[m] for m in scr if m not in plain]:
        qs += screens_question([(*scr[m], ask.pop(m)) for m in ms], new, all(planloss.NOBODY in held[m][0] for m in ms))
        again = True
    for mod, needs in ask.items():
        rows, note = question(mod, needs, new, *held[mod], app, work)
        if rows:
            first = "LIST\tfirst" in rows   # the agent's list comes next, so nothing is ready for the update step yet
            qs += [r for r in rows if not r.startswith("LIST")]
            again = again or not first
        else:
            notes.insert(0, note)
            agent, again = True, again or "update step" in note
    out = ["OWNER\t" + ("person" if qs else "unsure" if notes else "agent"), "AGENT\t" + ("yes" if agent else "no")]
    out += [f"NOTE\t{notes[0]}"] if notes else []
    return out + (["RERUN\tupdate"] if again else []) + qs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--app")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--accepted", choices=("list", "files"))
    g.add_argument("--check")
    g.add_argument("--build")
    a = ap.parse_args()
    if a.accepted:
        print("\n".join(accepted(a.work, a.accepted)))
        for ln in rd(os.path.join(a.work, "accept-unsaved.txt")).splitlines() if a.accepted == "list" else []:
            if " list=" in ln.split("#")[0] and not person_line(ln):   # an older run wrote these without a name
                print(f"accept-unsaved.txt: not used, no person's answer: '{ln.strip()}'. Expected: '{ln.split('#')[0].strip()} # by NAME via chat'", file=sys.stderr)
        return 0
    if not a.app:
        ap.error("--app is needed with --check and --build")
    if not os.path.isfile(a.check or a.build):
        print(f"buildowner: no log {a.check or a.build}", file=sys.stderr)
        return 2
    print("\n".join(classify(a.work, a.app, a.check, a.build)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
