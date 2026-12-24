#!/usr/bin/env python3
"""oldapp_check.py: can the unchanged OLD app pass its own tests? Said right after the baseline, in plain words, with the cause of
each failing click path and what the owner must bring (test data, roles, routes), so a run whose journeys can never give a verdict
stops before the upgrade work instead of at the gate (VNV-1, FEEDBACK WK-5).

Why: only 5 of 36 runs in runs/HISTORY.md ended PASS. Most ended INVALID because the generated click paths already failed on the
unchanged old app above the gate's 30% bar (run_journeys.DEFECT_MAX): Field Service rung 1 231 of 454 (50%), the notification service
147 of 240 and 233 of 406, SNOW 424 of 495, ORG 47%. The share was measured only in the journeys step, after convert, update and build
(Field Service: 16 h of machine time, the journeys step alone 12 h), and it said a number, not why or who could fix it.

    oldapp_check.py pick <gen-dir> [--n 60] [--plan FILE]
        the sample to walk on the old app: the generated action journeys (act-*) of <gen-dir>/journeys/<Role>/, in a fixed random order
        (a hash of the id), so a rerun picks the same ones. Prints one comma list; nothing when there is no action journey. --plan
        writes the sample cut into looks (see "Stopping early").
    oldapp_check.py look <plan> <i>          the ids of look i (0 = the first), nothing after the last
    oldapp_check.py judge <summary.json | run_journeys work dir | label dir> [--sample] [--plan FILE --look i] [--bar 0.30] [--md FILE] [--json FILE]
        judge an old-app run_journeys summary. Without --sample (the full set, the journeys step): the share is the gate's own,
        D / (G - deferred - blocked) from the summary's coverage block, so this says exactly what the gate will say. With --sample:
        the share of the walked paths, with the rule below. In a sample only a PASS and a real FAIL are measured. A path that never
        ran (runner, session limit, login, app down) is "not measured"; more than half of those = NOT MEASURED, no stop. More than
        half blocked (the role's first step fails) = ENTRY BROKEN, its own stop, naming the step.
    oldapp_check.py inputs --plan FILE --gen DIR --store FILE [--file NAME=PATH]... [--text NAME=VALUE]... [--dir NAME=PATH]...
        what the result depends on, one hash per name. First line: SAME (the stored result holds), CHANGED <names>, or NEW. The new
        hashes go to <store>.new; `keep` makes them the stored ones after a walk that measured something.
    oldapp_check.py keep --store FILE --check oldapp-check.json --walked N --minutes M
    oldapp_check.py inputs --whole --gen DIR --store FILE ...   the same for the full old-app walk of the journeys step; SAME on the day of that
        walk only. `keep-walk --store FILE --summary summary.json --day YYYY-MM-DD` stores a walk that was finished on the day it began.
    oldapp_check.py minutes --plan FILE --pace FILE       how long the walk takes: the first look and all looks

Stopping early (a sequential test, fixed before the walk; nothing here depends on what the paths showed):
  The sample is walked in at most 4 looks (15, 30, 45, 60 of 60). After each look the exact binomial tail of the measured paths is
  compared with that look's own error: 0.4% at each early look, 1.3% at the last, 2.5% together. By the union bound a set that is really at
  the bar is called over it at most 2.5 times in 100 however many looks there are, and the same holds for a set called fine early.
  A fixed-sample 95% bound read after every look would be wrong far more often. Between the two the walk goes on; after the last look
  a share over the bar that is not sure is said and stops nothing. Limits for 60 measured paths: over the bar at 10 of 15, 17 of
  30, 23 of 45 or 27 of 60 failing. When no failing path needs a record (below), a set that fails 50% (Field Service rung 1) is caught 82 times
  in 100, one at 57% 98 times, one at 65% or more 99 times. With such paths the rule stops less often.
  Paths that delete go last, as in the full walk, or an early look would take the rows a later one needs. So an early look says
  nothing about their share e of the set, and the bar is moved for it: over the bar needs a share above bar/(1-e) (all of them
  pass), fine needs one under (bar-e)/(1-e) (all of them fail). A path that could not start is left out of the failures, and counts
  against fine.
  The sample runs without the paths it left out. A path that needs a record another path makes (_path_needs, _needs: a row in a
  list, an open task) can fail here and pass in the full walk. So a NO must also hold with those counted as passed, and a broken first
  step with those left out. When it holds only with them: NEEDS DATA, a warning, no stop (exit 0).

Causes (one per failing path, from its first not-PASS line; the words are the engine's own):
  no-data     a list the path clicks into is empty, or a drop-down has no option          owner: test data
  refused     the app said no on this record (an error or warning box, or the save wrote no row)   owner: test data
  page-error  the old app throws on the page (client error, exception, unparsable value)   owner: test data, or name it a known defect
  not-shown   the button, tab or field the path needs was not on screen: it shows only for some records, roles or after an
              earlier step                                                                 owner: roles and data; toolkit: the generator
  login       the role's test user could not sign in, or the role has none                owner: roles
  guest       a guest (anonymous) or sign-out path                                         owner: routes (steps/journeys.md)
  field       the engine could not fill or pick a field (time-out, read-only drop-down)   toolkit: the generator, not the owner
  not-run     the engine did not walk the path (the runner did not run, the app or the session went away)   toolkit
  other       none of the above: read the line
Owner groups: test data = no-data + refused + page-error; roles = login (+ not-shown, which also needs the data that makes the button
show); routes = guest; open tasks = no-data, not-shown or a broken first step on a path that needs an open task or a workflow: SQL cannot build
one (steps/baseline.md, test data route c), so it is never sent to a test-setup file. A path the toolkit must fix is listed apart so nobody asks the owner for it.

Exit: 0 = the old app can be judged (or the sample is too small to say: a line says so), 5 = walk the next look, 3 = CANNOT JUDGE (stop: the journeys rung
would be INVALID whatever the upgrade does), 4 = ENTRY BROKEN (stop), 2 = the summary could not be read. Writes --md and --json when given.
"""
import argparse, collections, hashlib, json, math, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from run_journeys import DEFECT_MAX  # noqa: E402  the gate's 30% bar, one definition
except Exception:   # run_journeys imports nothing exotic, but a broken copy must not hide the bar
    DEFECT_MAX = 0.30

LOOKS, ALPHA_EARLY, ALPHA_ALL = 4, 0.012, 0.025   # ALPHA_EARLY is shared by the looks before the last
RUNNER = ("run_journeys.py", "settle.js", "journey-verbs.js", "widgetrender.js", "loginreveal.js", "pgdata.js", "pgmap.py", "smoke_users.py", "setup_sql.py", "runapp.py")
MIN_SAMPLE = 10   # fewer walked paths than this: too few to stop a run on

INFRA = re.compile(r"target page, context or browser has been closed|net::err_", re.I)   # the browser or the connection went away: the path was not walked
CAUSES = (   # (key, test on the lower-cased line, plain words, who brings what)
    ("login", lambda t, j: "login fail" in t or "username or password" in t or "no test user" in t or "could not sign in" in t,
     "the role's test user could not sign in, or the role has none", "roles"),
    ("guest", lambda t, j: j.startswith(("anon-", "sign-out")) or "anonymous" in t or "sign-out" in t or "sign out" in t,
     "a guest (anonymous) or sign-out path", "routes"),
    ("no-data", lambda t, j: "no row to click" in t or "list is empty" in t or "fixture gap" in t or "no option matches" in t
     or "no options" in t, "a list the path clicks into is empty, or a drop-down has no option", "test data"),
    ("refused", lambda t, j: "error dialog" in t or "warning box" in t or "answered by" in t or "the run's own row" in t,
     "the app said no on this record (an error or warning box, or the save wrote no row)", "test data"),
    ("page-error", lambda t, j: "pageerror" in t or "client error" in t or "exception" in t or "not parsable" in t,
     "the old app throws on the page (client error, exception, unparsable value)", "test data"),
    ("field", lambda t, j: "locator.fill" in t or "read-only" in t or ("timeout" in t and "exceeded" in t),
     "the engine could not fill or pick a field (time-out, read-only drop-down)", "toolkit"),
    ("not-run", lambda t, j: "did not run" in t or "app went down" in t or "session ended" in t or "session limit" in t or "concurrent-session cap" in t or "not walked (seed" in t,
     "the engine did not walk the path (the runner did not run, the app or the session went away)", "toolkit"),
    ("not-shown", lambda t, j: "never appeared" in t or "not visible" in t or "not reached" in t,
     "the button, tab or field the path needs was not on screen (it shows only for some records, roles or after an earlier step)",
     "roles"),
)
WORDS = {k: w for k, _, w, _ in CAUSES}
WORDS["other"] = "none of the known causes: read the line"
WHO = {k: b for k, _, _, b in CAUSES}
WHO["other"] = "toolkit"
SETUP = ("login", "not-run")   # the path itself was never walked; a role that cannot log in is the always-on login journey's stop
BRING = {   # what the owner brings, per group, in the words the stop shows
    "test data": "rows the old app works on. A few rows: SQL in {work}/test-setup.sql, then rerun with --from basewalk. A whole "
                 "database: load it in the container {pg} under its own name, run `docker exec {pg} dropdb -U mendix {frozen}` yourself, "
                 "then rerun with --from baseline --seed-from YOUR_DATABASE; without that drop the kept database is used again. "
                 "Confirmed key-user processes help here only with JOURNEY_BAR=processes",
    "roles": "records the role's test user holds (the role that sees the button): SQL in {work}/test-setup-users.sql, which runs after the "
             "test users are made, then rerun with --from basewalk",
    "open tasks": "SQL cannot build a workflow with a waiting task, so a test-setup file does not help here. Bring a copy of a database with "
                  "running workflows: load it in the container {pg} under its own name, run `docker exec {pg} dropdb -U mendix {frozen}` "
                  "yourself, then rerun with --from baseline --seed-from YOUR_DATABASE. Or let the confirmed key-user processes decide: "
                  "write and confirm them ({work}/processes.md, `park:` leaves a task open) and run with JOURNEY_BAR=processes",
    "routes": "the guest and sign-out routes: confirm the anonymous process, or write the NO-SIGNOUT line for an app without "
              "sign-out (baseline-evidence.txt, steps/journeys.md)",
}


WORKFLOW = re.compile(r"workflow instance|open user task|\(System\.Workflow\w*\)")   # action_inventory.py's words for a record only a workflow makes


def load(path, looks=False):
    p = Path(path)
    if p.is_dir():
        hits = sorted(p.glob("summary.json")) or sorted(p.glob("*/summary.json"))
        if not hits:
            raise FileNotFoundError(f"no summary.json in {p} or one folder below")
        if looks:   # one folder per look, one set of paths
            js = {}
            for h in hits:
                js.update(json.load(open(h)).get("journeys") or {})
            return p, {"journeys": js}
        p = hits[0]
    return p, json.load(open(p))


def split(js):
    """(measured, blocked, not measured) of the journeys the run was asked to walk; plan rows (INFO, skipped, todo) and unreachable
    ones are left out. Measured = a PASS or a real FAIL. A path the entry probe left out is blocked. Everything else (INVALID: the
    runner did not run, the runtime's session limit, no test user, app down, a cap; or a FAIL that is a failed login) never walked
    the path: it says nothing about the app."""
    ok, blocked, unmeasured = {}, {}, {}
    for j, s in js.items():
        v = s.get("verdict")
        if v in ("INFO", "UNREACHABLE") or str(s.get("why", "")).startswith(("skipped:", "todo:")):
            continue
        if s.get("blocked_by_entry"):
            blocked[j] = s
        elif v in ("PASS", "PASS*") or (v == "FAIL" and not s.get("app_down") and not setup_fault(j, s)):
            ok[j] = s
        else:
            unmeasured[j] = s
    return ok, blocked, unmeasured


def setup_fault(j, s):
    """A FAIL whose first line is a set-up fault; a later line that says so does not undo a real failure before it."""
    return cause_of(j, {**s, "not_pass": (s.get("not_pass") or [])[:1]})[0] in SETUP


def step_of(line):
    """The step a not-PASS line names: 'FAIL open Shop.Order_View: reached ...' gives 'open Shop.Order_View'."""
    m = re.match(r"(?:FAIL|INVALID)\s+(.+?): ", line)
    return m.group(1) if m else ""


def cause_of(jid, s):
    lines = [str(x) for x in (s.get("not_pass") or [])] or [str(s.get("why") or s.get("verdict") or "")]
    first = lines[0]
    t = " ".join(lines).lower()
    if INFRA.search(first):
        return "not-run", first
    for k, test, _, _ in CAUSES:
        if test(t, jid):
            return k, first
    return "other", first


def tail_up(k, n, p):
    """P(at least k of n) when each fails with chance p, exact."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def alphas(looks):
    """The error of each look, at most ALPHA_ALL together."""
    return [ALPHA_ALL] if looks <= 1 else [ALPHA_EARLY / (looks - 1)] * (looks - 1) + [ALPHA_ALL - ALPHA_EARLY]


def judge(summary, sample, bar, plan=None, look=0, workflow=()):
    """plan and look: the sequential rule (module docstring). Without a plan a sample is one look with the whole error.
    workflow: the paths that need an open task or a workflow (a plan names its own)."""
    js = summary.get("journeys") or {}
    w, blocked, unm = split(js)
    fails = {j: s for j, s in w.items() if s.get("verdict") == "FAIL"}
    total = len(w) + len(blocked) + len(unm)
    cov = summary.get("coverage") or {}
    if not sample and isinstance(cov.get("G"), int) and isinstance(cov.get("D"), int):
        den = cov["G"] - (cov.get("Y") or 0) - (cov.get("Z") or 0)
        k, n, unit = cov["D"], den, "actions"
        # the gate counts actions; the causes are read per failing journey (the gate's own defect list when it has one)
        dl = cov.get("defects")
        if isinstance(dl, dict) and dl:
            fails = {j: js.get(j, {}) for j in dl}
    else:
        k, n, unit = len(fails), len(w), "click paths"
    share = k / n if n else 0.0
    looks = plan["looks"] if plan else [list(js)]
    last = look >= len(looks) - 1
    planned = max(total, sum(len(x) for x in looks)) if plan else total   # half of the whole sample, not of what is walked so far
    al = alphas(len(looks))[min(look, len(looks) - 1)]
    e = 0.0 if last or not plan else plan["late_share"]
    sure_over = share > bar if not sample else bool(n) and (bar / (1 - e) if e < 1 - bar else 1) < 1 and tail_up(k, n, bar / (1 - e)) <= al
    kb, nb = k + len(blocked), n + len(blocked)   # a path behind a broken first step would fail too: left out of "over", counted against "fine"
    needs = set((plan or {}).get("needs") or [])
    kn, bn = sum(j in needs for j in fails), sum(j in needs for j in blocked)   # may fail only because the path that creates the record was left out
    if sample:
        over_all, sure_over = sure_over, bool(n) and bar / (1 - e) < 1 and tail_up(k - kn, n, bar / (1 - e)) <= al
    else:
        over_all = sure_over
    # sure only with those paths: walk on while the others alone may still get there, else say it now
    data_only = sample and over_all and not sure_over and (last or (k - kn) / n <= bar / (1 - e))
    sure_fine = sample and bool(n) and e < bar and 1 - tail_up(kb + 1, nb, (bar - e) / (1 - e)) <= al
    entry_all = sample and planned >= MIN_SAMPLE and 2 * len(blocked) > planned
    if entry_all and 2 * (len(blocked) - bn) > planned:
        verdict = "ENTRY BROKEN"
    elif entry_all and not sure_over:
        verdict = "NEEDS DATA"
    elif sample and total >= MIN_SAMPLE and (2 * len(unm) > planned or len(unm) == total):   # nothing at all ran: more looks only cost time
        verdict = "NOT MEASURED"
    elif sample and not last and not (n >= MIN_SAMPLE and (sure_over or sure_fine or data_only)):
        verdict = "GO ON"
    elif n == 0:
        verdict = "NOT JUDGED"
    elif sample and n < MIN_SAMPLE:
        verdict = "TOO FEW"
    elif sure_over:
        verdict = "CANNOT JUDGE"
    elif data_only:
        verdict = "NEEDS DATA"   # sample only: over the bar only with the paths that need a record another path may create
    elif share > bar:
        verdict = "LIKELY NOT"   # sample only: above the bar, but not surely
    else:
        verdict = "CAN JUDGE"
    wf = set(workflow) | set((plan or {}).get("workflow") or [])
    causes, ex, steps = collections.Counter(), collections.defaultdict(list), collections.Counter()
    groups, by = collections.Counter(), collections.defaultdict(collections.Counter)
    for j in sorted(fails):
        c, line = cause_of(j, fails[j])
        causes[c] += 1
        g = "open tasks" if j in wf and c in ("no-data", "not-shown") else WHO[c]
        groups[g] += 1
        by[c][g] += 1
        if step_of(line):
            steps[step_of(line)] += 1
        if len(ex[c]) < 3:
            ex[c].append((j, line[:220]))
    bw = sum(j in wf for j in blocked)
    if bw:
        groups["open tasks"] += bw
    entry = {}
    for j in sorted(blocked):
        b = blocked[j]["blocked_by_entry"]
        b = b if isinstance(b, dict) else {}
        e = entry.setdefault((str(blocked[j].get("role") or "?").split("~")[0], str(b.get("step") or "the first step")), {"blocked": 0, "line": str(b.get("failure") or "")[:220]})
        e["blocked"] += 1
    why = collections.Counter(cause_of(j, s)[1][:160] for j, s in unm.items())
    return {"verdict": verdict, "sample": sample, "unit": unit, "failed": k, "of": n, "share": round(share, 3),
            "bar": bar, "look": look + 1, "looks": len(looks), "planned": planned, "early": bool(sample and not last), "total": total, "need_record": kn, "blocked": len(blocked), "blocked_need_record": bn, "entry_broken": entry_all, "not_measured": len(unm),
            "entry": [{"role": r, "step": s, **e} for (r, s), e in sorted(entry.items(), key=lambda x: -x[1]["blocked"])],
            "not_measured_why": dict(why.most_common(5)), "steps": dict(steps.most_common(3)),
            "paths_failing": len(fails), "causes": dict(causes.most_common()), "cause_groups": {c: dict(x.most_common()) for c, x in by.items()},
            "groups": dict(groups.most_common()), "examples": {c: [{"id": j, "line": l} for j, l in v] for c, v in ex.items()}}


def pct(x):
    return f"{int(100 * x)}%"   # rounded down, as the gate prints its share


def headline(r):
    what = "a sample of " if r["sample"] else ""
    base = f"{r['failed']} of {what}{r['of']} {r['unit']} fail on the unchanged old app ({pct(r['share'])}; the gate's bar is {pct(r['bar'])})"
    v = r["verdict"]
    rest = [f"{r[k]} more {w}" for k, w in (("blocked", "not walked, their first step is broken"), ("not_measured", "not measured, a set-up fault")) if r[k]]
    if rest:
        base += "; " + " and ".join(rest)
    if v == "GO ON":
        return f"NOT CLEAR YET after {r['total']} of {r['planned']} paths: {base}. The next look is walked."
    rec = "a record (a row, an open task) that another path may create, and the sample does not walk all of those"
    if v == "NEEDS DATA":
        lead = (f"{r['blocked']} of a sample of {r['total']} click paths could not start on the unchanged old app, but {r['blocked_need_record']} of them need {rec}"
                if r["entry_broken"] else
                f"{base}. But {r['need_record']} of the {r['failed']} failing paths need {rec}; without them {r['failed'] - r['need_record']} of {r['of']} fail, which is not surely over the bar")
        return (f"WARNING, NOT SURE: {lead}. A healthy app can look like this too, so the run goes on; the full walk in the journeys step decides, and that takes "
                "hours. " + ("A database copy with running workflows" if r["groups"].get("open tasks") else "Test data")
                + " brought now avoids a journeys check without a verdict." + (f" Said after {r['total']} of {r['planned']} paths." if r["early"] else ""))
    if v == "ENTRY BROKEN":
        return (f"NO, very likely: {r['blocked']} of a sample of {r['total']} click paths could not start on the unchanged old app, because the first step of their role fails: "
                + "; ".join(f"{x['role']}, {x['step']} ({x['blocked']} paths)" for x in r["entry"][:5])
                + ". The journeys check would very likely have too little to compare whatever the upgrade does, so the run stops here, before any change to the app.")
    if v == "NOT MEASURED":
        return (f"NOT MEASURED: {r['not_measured']} of a sample of {r['total']} click paths did not run for a set-up reason (listed below), which says nothing "
                "about the old app. Fix the set-up; the full set in the journeys step decides.")
    if v == "CANNOT JUDGE":
        sure = "NO, very likely: the old app cannot pass its own tests. " if r["sample"] else "NO: the old app cannot pass its own tests. "
        more = (f". {r['need_record']} of the failing paths need{'s' if r['need_record'] == 1 else ''} {rec}; the others alone are already over the bar" if r["need_record"] else "")
        return (sure + base + more + ". The journeys check would " + ("very likely " if r["sample"] else "") + "say INVALID whatever the upgrade "
                + ("does, so the run stops here, before any change to the app."
                   + (f" Clear after {r['total']} of {r['planned']} paths." if r["early"] else "") if r["sample"] else
                   "does: the gate will call it not measured, not a verdict on the upgrade."))
    if v == "LIKELY NOT":
        return ("PROBABLY NOT: " + base + f". The sample is too small to be sure (the rule leaves at most 2.5% error); the run goes on, "
                "and the full set in the journeys step decides.")
    if v == "TOO FEW":
        return f"NOT SAID: only {r['of']} click paths walked (fewer than {MIN_SAMPLE}); the full set in the journeys step decides. " + base + "."
    if v == "NOT JUDGED":
        return "NOT SAID: no click path was walked on the old app (no action journeys, or none ran)."
    return "YES: " + base + "." + (f" Clear after {r['total']} of {r['planned']} paths." if r["early"] else "")


def md(r, src, names=None):
    names = {"work": "$W", "pg": "mig-pg", "frozen": "<X>_frozen", **{k: v for k, v in (names or {}).items() if v}}
    out = ["# Can the old app pass its own tests?", "", headline(r), "", f"Read from: `{src}`", ""]
    if r["entry"]:
        out += ["## Paths that could not start", "", "Open this page as this role in the old app: what the path looks for is not there.", ""]
        out += [f"- {e['role']}: {e['step']} ({e['blocked']} paths not walked): {e['line']}" for e in r["entry"]] + [""]
    if r["not_measured"]:
        out += [f"## Not measured: {r['not_measured']} paths", "", "A set-up fault, not counted as a failure of the old app.", ""]
        out += [f"- {n} x {w}" for w, n in r["not_measured_why"].items()] + [""]
    if r["steps"] and r["paths_failing"] > 2:
        out += ["## Where most of them break", ""] + [f"- {s} ({n} of {r['paths_failing']} failing paths)" for s, n in r["steps"].items()] + [""]
    if r["causes"]:
        out += [f"## Why {r['paths_failing']} click paths fail on the old app", "",
                "| cause | paths | what happened | who fixes it |", "|---|---|---|---|"]
        for c, n in r["causes"].items():
            who = "toolkit (the generator), not the owner" if WHO[c] == "toolkit" else "owner: " + ", ".join(r["cause_groups"][c])
            out.append(f"| {c} | {n} | {WORDS[c]} | {who} |")
        out.append("")
    owner = [(g, n) for g, n in r["groups"].items() if g != "toolkit"]
    if owner:
        out += ["## What the owner must bring", ""]
        for g, n in owner:
            out.append(f"- **{g.capitalize()}** ({n} {'path' if n == 1 else 'paths'}): {BRING[g].format(**names)}.")
        out.append("")
    if r["causes"]:
        if r["groups"].get("toolkit"):
            tk = r["groups"]["toolkit"]
            out += [f"Not the owner's job: {tk} {'path fails' if tk == 1 else 'paths fail'} on the toolkit's own side (a field it cannot fill, or an "
                    "unknown cause). They count toward the bar all the same.", ""]
        out += ["## Examples (up to 3 per cause)", ""]
        for c in r["causes"]:
            for e in r["examples"].get(c, []):
                out.append(f"- {c}: `{e['id']}`: {e['line']}")
        out.append("")
    return "\n".join(out)


def pick(gen_dir, n):
    """A fixed sample in the order of a hash of the id: every path has the same chance, so each role has its own share and the bound in
    judge() holds. (A sample of equal size per role over-counts a small role whose paths all fail.)"""
    ids = {f.name[:-len(".journey.json")] for f in (Path(gen_dir) / "journeys").glob("*/*.journey.json")}
    return sorted((j for j in ids if j.startswith("act-")), key=lambda j: hashlib.sha1(j.encode()).hexdigest())[:n]


def deletes(d):
    """A path of the full walk's last passes (run_journeys.data_waves): it deletes, or it resets shared data."""
    return bool(d.get("_destructive")) or d.get("_scope") in ("identity", "delete-all", "reimport")


def gen_files(gen_dir):
    """{journey id: [its files]} of the generated act-* paths."""
    out = {}
    for f in sorted((Path(gen_dir) / "journeys").glob("*/act-*.journey.json")):
        out.setdefault(f.name[:-len(".journey.json")], []).append(f)
    return out


def needs_of(files):
    """{path: what must be there already}: _path_needs, _needs (gen_journeys.py): a row in a list, a workflow instance or an open task."""
    out = {j: [n for f in fs for d in [json.loads(f.read_text() or "{}")] for n in (d.get("_path_needs") or []) + (d.get("_needs") or [])] for j, fs in files.items()}
    return {j: x for j, x in out.items() if x}


def workflow_of(needs):
    return [j for j, x in needs.items() if any(WORKFLOW.search(n) for n in x)]


def make_plan(gen_dir, n):
    ids, files = pick(gen_dir, n), gen_files(gen_dir)
    late = {j for j, fs in files.items() if any(deletes(json.loads(f.read_text() or "{}")) for f in fs)}
    order = [j for j in ids if j not in late] + [j for j in ids if j in late]
    k = min(LOOKS, max(1, len(ids) // MIN_SAMPLE))
    size = -(-len(ids) // k) if ids else 1
    early = len([j for j in ids if j not in late])
    looks = [order[i * size:(i + 1) * size] for i in range(k)]
    # an early look holds no path that deletes: such a look joins the last one
    m = min(k - 1, early // size)
    looks = looks[:m] + [order[m * size:]]
    need = needs_of({j: files[j] for j in order})
    return {"needs": list(need), "workflow": workflow_of(need), "n": len(ids), "of": len(files), "late_share": round(len(late) / len(files), 4) if files else 0.0, "looks": [x for x in looks if x]}


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        b = p if isinstance(p, bytes) else str(p).encode()
        h.update(str(len(b)).encode() + b":" + b)
    return h.hexdigest()


def file_sha(p):
    p = Path(p)
    return sha(p.read_bytes()) if p.is_file() else "absent"


# Settings the walk's tools read from the environment (settle.js, run_journeys.py, runapp.py, the engine). By family, not by a list of names: a
# setting somebody adds later counts too, and one too many only walks the old app again. Left out: what differs per launch or names no setting of the walk
SETTING = re.compile(r"^(UPG_|SETTLE_|DEMO_|BROWSER_|PW_|PLAYWRIGHT_|FALLBACK_|OTEL_|LC_)|^WIDGETRENDER|^(HEADED|SLOWMO|TOOLKIT_E2E|XMX|RT_IMAGE|READY_SELECTORS|CONST_OVERRIDES|JAEGER_URL|TZ|LANG)$")
NOT_THE_WALK = re.compile(r"^UPG_(JOURNEYS_REUSE_OLD|INTERVIEW_MODE|RUNTIME_LOG_CMD|BROWSER_SPKI|NATS_\w+|APIMOCK_PORT|PROGRESS_\w+|PACE_FILE|MXCLI\w*)$")


def env_settings():
    """NAME=value of every such setting; a value that names files (UPG_LOGIN_OVERRIDE, CONST_OVERRIDES, UPG_HARNESS_FILE) with their content."""
    out = []
    for k, v in sorted(os.environ.items()):
        if v and SETTING.search(k) and not NOT_THE_WALK.search(k):
            files = [p for p in dict.fromkeys([v, *re.split(r"[,\s]+", v)]) if 0 < len(p) < 1000 and "\n" not in p and os.path.isfile(p)]
            out += [f"{k}={v}"] + [f"{k} {file_sha(p)}" for p in files]
    return out


def inputs(a):
    """{plain name: hash}. Several parts may share one name ("the test data")."""
    parts = collections.defaultdict(list)
    if a.whole:   # every path of the journeys step: the hash the gate itself compares between the old and the new walk (E2E-11)
        import run_journeys as rj
        parts["the click paths"].append((rj.journey_set(a.gen) or {}).get("sha256") or f"unreadable {time.time()}")
        parts["the browser and runtime settings"] += env_settings()
    else:
        plan = json.load(open(a.plan))
        files = gen_files(a.gen)
        parts["the click paths"] += [json.dumps(plan, sort_keys=True)] + [f"{f.parent.name}/{f.name} {file_sha(f)}" for x in plan["looks"] for j in x for f in files.get(j, [])]
    for x in a.file or []:
        k, v = x.split("=", 1)
        parts[k].append(f"{Path(v).name} {file_sha(v)}")
    for x in a.dir or []:
        k, v = x.split("=", 1)
        parts[k] += [f"{f.relative_to(v)} {file_sha(f)}" for f in sorted(Path(v).rglob("*")) if f.is_file()]
    for x in a.text or []:
        k, v = x.split("=", 1)
        parts[k].append(v)
    here = Path(__file__).resolve().parent
    parts["the toolkit's walker"] += [f"{f} {file_sha(here / f)}" for f in RUNNER]
    try:
        import run_journeys as rj
        parts["the toolkit's walker"] += [f"{f} {file_sha(Path(rj.TOOLKIT_E2E) / f)}" for f in rj.ENGINE]
    except Exception:
        parts["the toolkit's walker"].append("engine unknown")
    return {k: sha(*v) for k, v in parts.items()}


def cmd_inputs(a):
    new = inputs(a)
    Path(a.store + ".new").write_text(json.dumps(new, indent=1) + "\n")
    try:
        old = json.load(open(a.store))
        was = old["inputs"]
    except (OSError, ValueError, KeyError, TypeError):
        print("NEW")
        return 0
    diff = sorted(k for k in set(new) | set(was) if new.get(k) != was.get(k))
    if a.whole and not diff and old.get("day") != time.strftime("%Y-%m-%d"):
        diff = [f"the day (walked on {old.get('day')}: a page can show the date)"]
    if diff:
        print("CHANGED " + ", ".join(diff))
    elif a.whole:
        print(f"SAME {old.get('when')}")
    else:
        print(f"SAME {old.get('walked')} paths, {old.get('minutes')} min, {old.get('when')}")
    return 0


def cmd_keep(a):
    """Only a result about the app is kept: a walk that mostly did not run is walked again next time."""
    v = json.load(open(a.check)).get("verdict")
    if v not in ("CAN JUDGE", "CANNOT JUDGE", "LIKELY NOT", "NEEDS DATA", "ENTRY BROKEN"):
        Path(a.store).unlink(missing_ok=True)
        print(f"not kept: {v}")
        return 0
    d = {"inputs": json.load(open(a.store + ".new")), "verdict": v, "walked": a.walked, "minutes": a.minutes, "when": time.strftime("%Y-%m-%d %H:%M")}
    Path(a.store).write_text(json.dumps(d, indent=1) + "\n")
    print("kept")
    return 0


def cmd_keep_walk(a):
    """The full old-app walk of the journeys step: kept only when it was finished, on one calendar day, and every path was really tried."""
    Path(a.store).unlink(missing_ok=True)
    s, why, today = json.load(open(a.summary)), "", time.strftime("%Y-%m-%d")
    js = s.get("journeys") or {}
    unwalked = [j for j, x in js.items() if x.get("app_down") or x.get("deferred")] + [r for r, x in (s.get("roles") or {}).items() if x.get("login") == "INVALID"]
    if s.get("partial") or s.get("app_down") or not js:
        why = "the walk was not finished"
    elif unwalked:
        why = f"{len(unwalked)} path(s) or role(s) were not walked, such as {unwalked[0]}"
    elif a.day != today:
        why = "it ran past midnight"
    if why:
        print(f"not kept: {why}")
        return 0
    d = {"inputs": json.load(open(a.store + ".new")), "day": today, "when": time.strftime("%Y-%m-%d %H:%M %Z")}
    Path(a.store).write_text(json.dumps(d, indent=1) + "\n")
    print("kept")
    return 0


def cmd_minutes(a):
    looks = json.load(open(a.plan))["looks"]
    n = sum(len(x) for x in looks)
    try:
        from journeys_progress import pace_of
        s = pace_of(a.pace)
    except Exception:
        s = None
    head = f"{len(looks[0])} to {n} paths" if len(looks) > 1 else f"{n} paths"
    if s is None:
        print(f"{head}, expected time unknown (no earlier walk here to measure it from)")
    else:
        lo, hi = max(1, round(len(looks[0]) * s / 60)), max(1, round(n * s / 60))
        print(f"{head}, about {f'{lo} to {hi}' if lo != hi else hi} min (earlier walks here: {s:.0f} s per path), plus the app start")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("gen_dir")
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--plan")
    k = sub.add_parser("look")
    k.add_argument("plan")
    k.add_argument("i", type=int)
    i = sub.add_parser("inputs")
    for x in ("--gen", "--store"):
        i.add_argument(x, required=True)
    w = i.add_mutually_exclusive_group(required=True)
    w.add_argument("--plan")
    w.add_argument("--whole", action="store_true", help="the full walk of the journeys step, good for the same calendar day only")
    for x in ("--file", "--text", "--dir"):
        i.add_argument(x, action="append")
    s = sub.add_parser("keep")
    s.add_argument("--store", required=True)
    s.add_argument("--check", required=True)
    s.add_argument("--walked", type=int, required=True)
    s.add_argument("--minutes", type=int, required=True)
    k = sub.add_parser("keep-walk")
    for x in ("--store", "--summary", "--day"):
        k.add_argument(x, required=True)
    m = sub.add_parser("minutes")
    m.add_argument("--plan", required=True)
    m.add_argument("--pace", required=True)
    j = sub.add_parser("judge")
    j.add_argument("summary")
    j.add_argument("--sample", action="store_true")
    j.add_argument("--plan")
    j.add_argument("--look", type=int, default=0)
    j.add_argument("--gen", help="the folder the paths were generated in, to tell which need an open task (a --plan knows it already)")
    j.add_argument("--bar", type=float, default=DEFECT_MAX)
    j.add_argument("--md")
    for x in ("--work", "--pg", "--frozen"):
        j.add_argument(x, help="named in the owner's rerun commands")
    j.add_argument("--json")
    a = ap.parse_args()
    if a.cmd == "pick":
        print(",".join(pick(a.gen_dir, a.n)))
        if a.plan:
            Path(a.plan).write_text(json.dumps(make_plan(a.gen_dir, a.n), indent=1) + "\n")
        return 0
    if a.cmd == "look":
        looks = json.load(open(a.plan))["looks"]
        print(",".join(looks[a.i]) if a.i < len(looks) else "")
        return 0
    if a.cmd in ("inputs", "keep", "keep-walk", "minutes"):
        return {"inputs": cmd_inputs, "keep": cmd_keep, "keep-walk": cmd_keep_walk, "minutes": cmd_minutes}[a.cmd](a)
    try:
        src, s = load(a.summary, looks=a.sample)
        plan = json.load(open(a.plan)) if a.plan else None
        wf = workflow_of(needs_of(gen_files(a.gen))) if a.gen else []
    except Exception as e:
        print(f"oldapp_check: cannot read {a.summary}: {e}", file=sys.stderr)
        return 2
    r = judge(s, a.sample, a.bar, plan, a.look, wf)
    r["headline"] = headline(r)
    print(f"old app: {r['verdict']}: {headline(r)}")
    for e in r["entry"]:
        print(f"  blocked {e['blocked']}: {e['role']}: {e['step']}")
    for w, n in r["not_measured_why"].items():
        print(f"  not measured {n}: {w}")
    for c, n in r["causes"].items():
        print(f"  cause {c} {n}: {WORDS[c]} ({'toolkit' if WHO[c] == 'toolkit' else 'owner: ' + ', '.join(r['cause_groups'][c])})")
    if a.md:
        Path(a.md).write_text(md(r, src, {"work": a.work, "pg": a.pg, "frozen": a.frozen}) + "\n")
    if a.json:
        Path(a.json).write_text(json.dumps(r, indent=1) + "\n")
    return {"CANNOT JUDGE": 3, "ENTRY BROKEN": 4, "GO ON": 5}.get(r["verdict"], 0)


if __name__ == "__main__":
    sys.exit(main())
