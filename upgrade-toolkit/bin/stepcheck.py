#!/usr/bin/env python3
"""stepcheck.py: did one module update add model errors? The question after each step, before the step is committed.

  stepcheck.py BEFORE.log AFTER.log --module M --version V [--accepted FILE] [--fields] [--max N] [--all FILE]

BEFORE.log and AFTER.log are `mx check` outputs of the app as it was before the update and as it is with the update applied.
Why (GM-23 / A-1, a community gamification app, 314 entities): stepupdate accepted a step on the data check alone, mx check ran
only at the build after every update, and steps that left 31 and 4 CE1613 were committed; the commit even went in a chained
command before the check was read. The error that the update caused was found many commits later, with the cause buried.

New errors = the error lines the AFTER log has more of than BEFORE, counted line by line (code, message and place), so an
update that fixes 3 errors and adds 3 others is still a finding. Lines that BEFORE already had are not the step's.
--accepted FILE holds earlier answers, one per line: `<Module> <CODE>[,<CODE>...]  # who and why`; errors of those codes are
left out for that module only.

Prints `NEW <code> <line>` rows (the first --max, default 8), then a summary line. --all FILE writes every new error, one
`<code> <line>` per line, and the "more" line names that file (TCR-14: a module step printed 9 of its 115 new CE1613 and named
only the whole AFTER log, old errors and all, so "where are these errors" could not be answered from the stop). After the
summary a FLOOR line when a new error is CE1613: mx check reports one layer at a time, so other error classes show only
after those are repaired (TCB-21: 8 CE1613 hid 146 errors). With --fields, for upgrade-pipeline.sh to turn into the stop
(nj_meta person ...), one field per line, tab separated, the shape bin/widgetfix.py uses:
  Q question   R recommended key   O key|label|what the reader notices   W key|file|line   B one line of the body
--later M1,M2 names the modules this plan updates after this step, --deferred FILE carries errors between steps (TCR-16,
a Teamcenter app 9.24 -> 10.24 -> 11.12): MxModelReflection 7 -> 9.1 was stepped before its dependants XLSReport 7.3 -> 8.3.3 and
SAML20, whose new versions are built for it; the step showed 115 new CE1613, all in elements of those two modules, and stopped,
although their own steps later in the plan were what clears them. A new CE1613 that names an element of a later module
('<Later>.<Name>') is not judged now: it is printed `LATER`, written to FILE with that module as owner, and judged at the owner's
step, where each one still in that step's AFTER log is a new error of that step. The FILE is rewritten only on a step that
passes (a stopped step is undone, its rerun judges again). Entries whose owner never steps are left for stepupdate to report.
--build-repairs (set by upgrade-pipeline.sh, whose build runs these rows without asking): a new error whose code the build's own
repair rows clear (AUTO_REPAIR) is printed `BUILD` and is no reason to stop (11.18 field run: DataWidgets stopped a person for
93 CE0463 and Atlas_Core for 197 CE0463 + 1 CE6087, all cleared by rows 5 and 6). One the rows cannot clear still stops the build.
--known FILE --decisions DECISIONS.md: FILE is crosscalls.py --own output (owngone.out), what the plan said before the update
that this version drops from under the app's own documents. A new CE1613 that names such a target of this module and version, in a
document the plan named with it ([where] lines; a log without them: no more errors than the plan has rows for that target), is
printed `KNOWN` and goes to the build, when the plan item about it was answered with the update (11.18 field run: the judgment
on WorkflowCommons 4.13.0 was asked in the plan and again here). An answer counts only when it is one of the update options the item
offered (update_answer); no answer, "keep", "hand off", "not yet", other free text, another version, or a target or document the
plan did not name still stops.
Exit: 0 = no new error, 1 = new errors, 2 = unreadable input, 3 = the AFTER check did not finish (a crash is no verdict).
"""
import argparse, collections, re, sys

LINE = re.compile(r"^\[error\]\s*\[(CE\d+)\]\s*(.*)$")
SUMMARY = re.compile(r"The app contains:\s*(\d+) errors")
# the codes the build's own repair rows clear without a person (upgrade-pipeline.sh step_build rows 5 and 6)
AUTO_REPAIR = {"CE6087": "renamed design properties, fixed by the build (repair row 6)",
               "CE0463": "widget settings, fixed by the build (repair row 5)"}
# what a reader notices; only codes whose meaning is certain. Anything else is said with its code.
SAYS = {"CE1613": "something refers to an element that is gone",
        "CE0463": "a widget no longer matches the settings saved on its pages"}


def read(path):
    try:
        t = open(path, errors="replace").read()
    except OSError as e:
        print(f"stepcheck: {path}: {e}", file=sys.stderr)
        sys.exit(2)
    rows = [m.groups() for m in map(LINE.match, t.splitlines()) if m]
    died = any(l.startswith("[error] [MXCHECK]") for l in t.splitlines()) or (SUMMARY.search(t) is None and not rows)
    return rows, died


def new_errors(before, after, accepted):
    have = collections.Counter(before)
    out = []
    for r in after:
        if have[r] > 0:
            have[r] -= 1
        elif r[0] not in accepted:
            out.append(r)
    return out


QNAME = re.compile(r"'([A-Za-z_][A-Za-z0-9_]*)\.[A-Za-z_][A-Za-z0-9_.]*'")


def later_owner(code, msg, later):
    """The later-planned module whose element a new CE1613 names, else None (TCR-16)."""
    if code != "CE1613":
        return None
    return next((m for m in QNAME.findall(msg) if m in later), None)


WAITS = re.compile(r"\b(keep|kept|stay|hold|wait|leave|hand|pause|until|unless|once|not yet|do not|don't|later)\b", re.I)


def update_answer(text):
    """True when an answer on "own documents use targets ... drops" is one of the item's own update options: the toolkit's, or an
    option or the recommendation of the re-architecture catalogue that can replace them (not one that keeps, waits or hands off).
    One with a keep, stay or wait clause anywhere is none ("OIDC with the IdP once the IdP decision is made; keep until then").
    An allow-list: "no", "do not update yet" and "keep until then" passed as an update when only keep/hand/hold were refused."""
    t = re.sub(r"\s*\[RA-\d+[^\]]*\]\s*$", "", text).strip().rstrip(".").strip().lower()
    if WAITS.search(t):
        return False
    if t.startswith("change the own documents to the replacement"):
        return True
    try:
        import proposal
        ra = [x.strip() for e in proposal.load_ra() for x in e["options"].split(" | ") + [e["rec"]]]
    except Exception:
        ra = []
    hits = [x for x in ra if x.lower().rstrip(".").startswith(t)]   # a long option is stored shortened, with "...": the full text decides
    return len(t) >= 12 and bool(hits) and not any(WAITS.search(x) for x in hits)


def foretold(path, decisions, module, version):
    """{target: [own document, ...]} the plan said this module's plan version drops, when the plan item naming them was answered with the update."""
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        rows = [[x.strip() for x in ln.split("|")] for ln in open(decisions, encoding="utf-8", errors="replace") if re.match(r"P-\d+\s*\|", ln)]
    except (OSError, TypeError):
        return {}
    name = f"own documents use targets {module} {version} drops"
    row = next((r for r in reversed(rows) if len(r) >= 7 and r[1] == name), None)   # the last line of an item holds
    if not row or not re.match(r"(DECIDED|CONFIRMED|APPROVED|ASSUMED)\b", row[6]) or not update_answer(row[3]):
        return {}
    out, on = {}, False
    for ln in lines:
        if ln.startswith("OWN "):
            on = bool(re.match(rf"OWN {re.escape(module)} \S* ?-> {re.escape(version)}:", ln))
        elif on and (m := re.match(r"  GONE .*?(\S+) \(used by own (\S+)\)", ln)):
            out.setdefault(m.group(1), []).append(m.group(2))
    return out


def places(path):
    """{(code, line): Counter of documents} of a check log, from its [where] lines (checkwhere.py): paired by position when both lists
    agree, else every document that has an error of that code on an element of that name. {} for a log without them."""
    t = open(path, errors="replace").read().splitlines()
    errs = [m.groups() for m in map(LINE.match, t) if m]
    wh = [(m.group(1), f"{m.group(2)}.{m.group(3)}", m.group(4).lower()) for m in (re.match(r"\[where\] (\S+) (\S+) / \w[\w ]*'([^']+)': (.*)$", ln) for ln in t) if m]
    if not wh:
        return {}

    def same(e, w):
        return e[0] == w[0] and (" at " not in e[1] or w[2].endswith(e[1].rsplit(" at ", 1)[1].lower()))
    out = {}
    if len(errs) == len(wh) and all(map(same, errs, wh)):
        for e, w in zip(errs, wh):
            out.setdefault(e, collections.Counter())[w[1]] += 1
    else:
        for e in set(errs):
            out[e] = collections.Counter(w[1] for w in wh if same(e, w))
    return out


def told_by_plan(new, known, before, after):
    """The errors of NEW the plan foretold: a target itself or a member of one (the parameter of a dropped microflow), in a document it named."""
    was, now, out, used = places(before), places(after), [], collections.Counter()
    for r in new:
        code, msg = r
        hit = next(((q, t) for q in re.findall(r"'([A-Za-z_][\w.]*)'", msg) for t in known if q == t or q.startswith(t + ".")), None)
        if code != "CE1613" or not hit:
            continue
        q, t = hit
        if now:
            docs = now.get(r, collections.Counter()) - was.get(r, collections.Counter())
            ok = bool(docs) and set(docs) <= set(known[t])
        else:
            used[q] += 1
            ok = used[q] <= len(known[t])
        if ok:
            out.append(r)
    return out


def read_deferred(path):
    out = []
    try:
        for line in open(path, encoding="utf-8", errors="replace"):
            p = line.rstrip("\n").split("\t", 2)
            if len(p) == 3:
                out.append(tuple(p))
    except (OSError, TypeError):
        pass
    return out


def accepted_for(path, module):
    codes = set()
    if not path:
        return codes
    try:
        for line in open(path, errors="replace"):
            body = line.split("#", 1)[0].split()
            if len(body) >= 2 and body[0] == module:
                codes |= {c.strip().upper() for c in " ".join(body[1:]).replace(",", " ").split()}
    except OSError:
        pass
    return codes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before"); ap.add_argument("after")
    ap.add_argument("--module", required=True); ap.add_argument("--version", default="")
    ap.add_argument("--accepted"); ap.add_argument("--force-ui", default="", help="the run's --force-ui list (comma separated): a module on it is meant to be updated, so the recommendation is accept")
    ap.add_argument("--fields", action="store_true"); ap.add_argument("--max", type=int, default=8)
    ap.add_argument("--all", help="write every new error to this file (written empty when there is none)")
    ap.add_argument("--later", default="", help="modules this plan updates after this step, comma separated (TCR-16)")
    ap.add_argument("--deferred", help="file of CE1613 deferred to a later module's step: <owner> TAB <code> TAB <line>")
    ap.add_argument("--build-repairs", action="store_true", help="the build of this run clears the AUTO_REPAIR codes itself: no stop for them")
    ap.add_argument("--known", help="crosscalls.py --own output: targets the plan said this version drops (needs --decisions)")
    ap.add_argument("--decisions", help="DECISIONS.md, where the plan item about those targets is answered")
    a = ap.parse_args()
    (before, bdied), (after, adied) = read(a.before), read(a.after)
    if adied:
        print(f"stepcheck: the check after {a.module} did not finish (see {a.after}); a crash is not 0 errors", file=sys.stderr)
        return 3
    if bdied:
        print(f"stepcheck: the check before {a.module} did not finish (see {a.before}): no baseline to compare with", file=sys.stderr)
        return 3
    acc = accepted_for(a.accepted, a.module)
    new = new_errors(before, after, acc)
    later = {m for m in a.later.split(",") if m and m != a.module}
    carried = read_deferred(a.deferred)
    still = collections.Counter(after)
    due = [(c, m) for o, c, m in carried if o == a.module and still[(c, m)] > 0 and c not in acc]   # this step was to clear them and did not; an accept of the code here holds
    waits = [(later_owner(c, m, later), c, m) for c, m in new]
    deferred = [w for w in waits if w[0]]
    new = due + [(c, m) for o, c, m in waits if not o]
    known = foretold(a.known, a.decisions, a.module, a.version) if a.known and a.decisions else {}
    told = told_by_plan(new, known, a.before, a.after) if known else []
    build = [x for x in new if a.build_repairs and x[0] in AUTO_REPAIR]
    left = collections.Counter(told)   # by count: the same line can stand in the log more often than the plan has rows for it
    new = [x for x in new if x not in build and not (left[x] > 0 and not left.subtract([x]))]
    for c, n in sorted(collections.Counter(c for c, _ in build).items()):
        print(f"BUILD {c} x{n} ({AUTO_REPAIR[c]})")
    for c, m in told[:a.max]:
        print(f"KNOWN {c} {m} (the plan named this target as dropped; repaired in the build step)")
    if len(told) > a.max:
        print(f"KNOWN ... {len(told) - a.max} more")
    if told and not any(c == "CE1613" for c, _ in new):   # else the FLOOR line below says it
        print(f"FLOOR the {len(told)} foretold is a lower bound: mx check reports one layer at a time, and errors of other classes "
              f"show only after the CE1613 are repaired (field run: 8 CE1613 hid 146 more)")
    for o, c, m in deferred[:a.max]:
        print(f"LATER {c} {m} (judged at the {o} step later in this plan)")
    if len(deferred) > a.max:
        print(f"LATER ... {len(deferred) - a.max} more")
    for c, m in due[:a.max]:
        print(f"DUE {c} {m} (deferred to this step by an earlier one; still there)")
    if a.deferred and not new:
        with open(a.deferred, "w", encoding="utf-8") as f:
            f.writelines(f"{o}\t{c}\t{m}\n" for o, c, m in [x for x in carried if x[0] != a.module] + deferred)
    dsay = ""
    if deferred:
        per_owner = collections.Counter(o for o, _, _ in deferred)
        dsay = "; " + ", ".join(f"{n} wait for {o}" for o, n in sorted(per_owner.items())) + " (later in this plan)"
    if build:
        dsay += f"; {len(build)} new error(s) the build's own repair rows clear"
    if told:
        dsay += f"; {len(told)} new error(s) the plan foretold, repaired in the build step"
    if a.all:
        with open(a.all, "w", encoding="utf-8") as f:
            f.writelines(f"{c} {m}\n" for c, m in new)
    if not new:
        print(f"stepcheck: {a.module} {a.version}: no new error{' to decide' if build or told else ''} ({len(before)} before, {len(after)} after){dsay}")
        return 0
    per = collections.Counter(c for c, _ in new)
    codes = ", ".join(f"{c} x{n}" for c, n in sorted(per.items()))
    for c, m in new[:a.max]:
        print(f"NEW {c} {m}")
    if len(new) > a.max:
        print(f"NEW ... {len(new) - a.max} more (all {len(new)} new errors: {a.all})" if a.all else
              f"NEW ... {len(new) - a.max} more (the full check log, old errors too: {a.after})")
    print(f"stepcheck: {a.module} {a.version}: {len(new)} new error(s) ({codes}); {len(before)} before, {len(after)} after{dsay}")
    # TCB-21: mx check reports one layer at a time; while CE1613 (a reference to something gone) is open, errors of other
    # classes do not show (8 CE1613 hid 146 errors: CE0066, CE0463, CE2729 ...). The count is then a floor, not the work.
    floor = "CE1613" in per
    if floor:
        print(f"FLOOR the {len(new)} is a lower bound: mx check reports one layer at a time, and errors of other classes "
              f"show only after the CE1613 are repaired (field run: 8 CE1613 hid 146 more)")
    if not a.fields:
        return 1
    mod, ver = a.module, a.version
    says = "; ".join(f"{c}: {SAYS[c]}" for c in sorted(per) if c in SAYS)
    q = (f"Updating {mod}{' to ' + ver if ver else ''} breaks the model: {len(new)} new error(s) ({codes}) that the app did not have "
         f"before this update{' (' + says + ')' if says else ''}{'; more can show once these are repaired, mx check reports one layer at a time' if floor else ''}. "
         f"The app would not build until they are repaired. What should we do?")
    print(f"Q\t{q}")
    forced = mod in [m for m in a.force_ui.split(",") if m]  # exact match, like stepupdate.sh
    print("R\taccept" if forced or set(per) <= set(AUTO_REPAIR) else "R\tkeep")
    print(f"O\tkeep|Keep {mod} at the installed version|The update is undone and {mod} stays as it is, so the app has no more errors than before; "
          f"modules whose update needs the newer {mod} are reported before the build")
    print(f"O\taccept|Carry on with the update and repair these errors in the build step|The update stays, the app does not build until "
          f"each error is repaired (steps/repair.md), and these errors are listed there")
    print(f"O\thand|Stop here and look at the errors first|The update is undone and the run stays stopped; nothing else changes")
    print(f"W\tkeep|step-keep.txt|{mod}")
    print(f"W\taccept|stepcheck-accepted.txt|{mod} {','.join(sorted(per))}")
    print(f"B\tThe step was undone before anything was committed. The errors the update added:")
    for c, m in new[:a.max]:
        print(f"B\t  {c} {m}")
    if len(new) > a.max:
        print(f"B\t  ... and {len(new) - a.max} more" + (f"; all {len(new)}, one per line: {a.all}" if a.all else f"; the full check log: {a.after}"))
    if floor:
        print(f"B\tThis count is a floor: while CE1613 errors are open, mx check does not report errors of other classes "
              f"(a field run had 8 CE1613 that hid 146 more). Plan the repair for more than this list.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
