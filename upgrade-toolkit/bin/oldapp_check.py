#!/usr/bin/env python3
"""oldapp_check.py: can the unchanged OLD app pass its own tests? Said right after the baseline, in plain words, with the cause of
each failing click path and what the owner must bring (test data, roles, routes), so a run whose journeys can never give a verdict
stops before the upgrade work instead of at the gate (VNV-1, FEEDBACK WK-5).

Why: only 5 of 36 runs in runs/HISTORY.md ended PASS. Most ended INVALID because the generated click paths already failed on the
unchanged old app above the gate's 30% bar (run_journeys.DEFECT_MAX): Field Service rung 1 231 of 454 (50%), the notification service
147 of 240 and 233 of 406, SNOW 424 of 495, ORG 47%. The share was measured only in the journeys step, after convert, update and build
(Field Service: 16 h of machine time, the journeys step alone 12 h), and it said a number, not why or who could fix it.

    oldapp_check.py pick <gen-dir> [--n 60]
        the sample to walk on the old app: the generated action journeys (act-*) of <gen-dir>/journeys/<Role>/, a fixed random order
        (round robin, each role's ids in a fixed hash order, so a rerun picks the same ones). Prints one comma list; nothing when
        there is no action journey.
    oldapp_check.py judge <summary.json | run_journeys work dir | label dir> [--sample] [--bar 0.30] [--md FILE] [--json FILE]
        judge an old-app run_journeys summary. Without --sample (the full set, the journeys step): the share is the gate's own,
        D / (G - deferred - blocked) from the summary's coverage block, so this says exactly what the gate will say. With --sample:
        the share of the walked sample, and the stop needs the 95% lower bound (Wilson) above the bar: a sample of 60 stops from 25
        failing (42%). A set that truly fails 30% stops 4 times in 100, one at 50% (Field Service rung 1) 92 times, one at 57% or
        more (the notification service, SNOW) 99 times or more. A sample that does not stop is said, never a pass.
        In a sample only a PASS and a real FAIL are measured. A path that never ran (runner, session limit, login, app down) is "not
        measured"; more than half of those = NOT MEASURED, no stop. More than half blocked by the entry probe (the role's first step
        fails) = ENTRY BROKEN, its own stop, naming the step.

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
show); routes = guest. A path the toolkit must fix is listed apart so nobody asks the owner for it.

Exit: 0 = the old app can be judged (or the sample is too small to say: a line says so), 3 = CANNOT JUDGE (stop: the journeys rung
would be INVALID whatever the upgrade does), 4 = ENTRY BROKEN (stop), 2 = the summary could not be read. Writes --md and --json when given.
"""
import argparse, collections, hashlib, json, math, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from run_journeys import DEFECT_MAX  # noqa: E402  the gate's 30% bar, one definition
except Exception:   # run_journeys imports nothing exotic, but a broken copy must not hide the bar
    DEFECT_MAX = 0.30

MIN_SAMPLE = 10   # fewer walked paths than this: too few to stop a run on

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
    "test data": "test data the old app works on: a copy of a test database or the publisher's demo data (steps/baseline.md, "
                 "route a), or confirmed key-user processes that create the records (route c)",
    "roles": "a test user per role that holds the records these paths need (the role that sees the button), or a line that says "
             "which role uses the page",
    "routes": "the guest and sign-out routes: confirm the anonymous process, or write the NO-SIGNOUT line for an app without "
              "sign-out (baseline-evidence.txt, steps/journeys.md)",
}


def load(path):
    p = Path(path)
    if p.is_dir():
        hits = sorted(p.glob("summary.json")) or sorted(p.glob("*/summary.json"))
        if not hits:
            raise FileNotFoundError(f"no summary.json in {p} or one folder below")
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
    for k, test, _, _ in CAUSES:
        if test(t, jid):
            return k, first
    return "other", first


def wilson_low(k, n, z=1.96):
    if not n:
        return 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d


def judge(summary, sample, bar):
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
    low = wilson_low(k, n) if sample else share
    if sample and total >= MIN_SAMPLE and 2 * len(blocked) > total:
        verdict = "ENTRY BROKEN"
    elif sample and total >= MIN_SAMPLE and 2 * len(unm) > total:
        verdict = "NOT MEASURED"
    elif n == 0:
        verdict = "NOT JUDGED"
    elif sample and n < MIN_SAMPLE:
        verdict = "TOO FEW"
    elif low > bar:
        verdict = "CANNOT JUDGE"
    elif share > bar:
        verdict = "LIKELY NOT"   # sample only: above the bar, but not surely
    else:
        verdict = "CAN JUDGE"
    causes, ex, steps = collections.Counter(), collections.defaultdict(list), collections.Counter()
    for j in sorted(fails):
        c, line = cause_of(j, fails[j])
        causes[c] += 1
        if step_of(line):
            steps[step_of(line)] += 1
        if len(ex[c]) < 3:
            ex[c].append((j, line[:220]))
    groups = collections.Counter()
    for c, m in causes.items():
        groups[WHO[c]] += m
    entry = {}
    for j in sorted(blocked):
        b = blocked[j]["blocked_by_entry"]
        b = b if isinstance(b, dict) else {}
        e = entry.setdefault((str(blocked[j].get("role") or "?").split("~")[0], str(b.get("step") or "the first step")), {"blocked": 0, "line": str(b.get("failure") or "")[:220]})
        e["blocked"] += 1
    why = collections.Counter(cause_of(j, s)[1][:160] for j, s in unm.items())
    return {"verdict": verdict, "sample": sample, "unit": unit, "failed": k, "of": n, "share": round(share, 3),
            "lower": round(low, 3), "bar": bar, "total": total, "blocked": len(blocked), "not_measured": len(unm),
            "entry": [{"role": r, "step": s, **e} for (r, s), e in sorted(entry.items(), key=lambda x: -x[1]["blocked"])],
            "not_measured_why": dict(why.most_common(5)), "steps": dict(steps.most_common(3)),
            "paths_failing": len(fails), "causes": dict(causes.most_common()),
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
    if v == "ENTRY BROKEN":
        return (f"NO: {r['blocked']} of a sample of {r['total']} click paths could not start on the unchanged old app, because the first step of their role fails: "
                + "; ".join(f"{x['role']}, {x['step']} ({x['blocked']} paths)" for x in r["entry"][:5])
                + ". The journeys check would have too little to compare whatever the upgrade does, so the run stops here, before any change to the app.")
    if v == "NOT MEASURED":
        return (f"NOT MEASURED: {r['not_measured']} of a sample of {r['total']} click paths did not run for a set-up reason (listed below), which says nothing "
                "about the old app. Fix the set-up; the full set in the journeys step decides.")
    if v == "CANNOT JUDGE":
        return ("NO: the old app cannot pass its own tests. " + base + ". The journeys check would say INVALID whatever the upgrade "
                + ("does, so the run stops here, before any change to the app." if r["sample"] else
                   "does: the gate will call it not measured, not a verdict on the upgrade."))
    if v == "LIKELY NOT":
        return ("PROBABLY NOT: " + base + f". The sample is too small to be sure (95% lower bound {pct(r['lower'])}); the run goes on, "
                "and the full set in the journeys step decides.")
    if v == "TOO FEW":
        return f"NOT SAID: only {r['of']} click paths walked (fewer than {MIN_SAMPLE}); the full set in the journeys step decides. " + base + "."
    if v == "NOT JUDGED":
        return "NOT SAID: no click path was walked on the old app (no action journeys, or none ran)."
    return "YES: " + base + "."


def md(r, src):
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
            who = "toolkit (the generator), not the owner" if WHO[c] == "toolkit" else f"owner: {WHO[c]}"
            out.append(f"| {c} | {n} | {WORDS[c]} | {who} |")
        out.append("")
        owner = [(g, n) for g, n in r["groups"].items() if g != "toolkit"]
        if owner:
            out += ["## What the owner must bring", ""]
            for g, n in owner:
                out.append(f"- **{g.capitalize()}** ({n} {'path' if n == 1 else 'paths'}): {BRING[g]}.")
            out.append("")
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("gen_dir")
    p.add_argument("--n", type=int, default=60)
    j = sub.add_parser("judge")
    j.add_argument("summary")
    j.add_argument("--sample", action="store_true")
    j.add_argument("--bar", type=float, default=DEFECT_MAX)
    j.add_argument("--md")
    j.add_argument("--json")
    a = ap.parse_args()
    if a.cmd == "pick":
        print(",".join(pick(a.gen_dir, a.n)))
        return 0
    try:
        src, s = load(a.summary)
    except Exception as e:
        print(f"oldapp_check: cannot read {a.summary}: {e}", file=sys.stderr)
        return 2
    r = judge(s, a.sample, a.bar)
    print(f"old app: {r['verdict']}: {headline(r)}")
    for e in r["entry"]:
        print(f"  blocked {e['blocked']}: {e['role']}: {e['step']}")
    for w, n in r["not_measured_why"].items():
        print(f"  not measured {n}: {w}")
    for c, n in r["causes"].items():
        print(f"  cause {c} {n}: {WORDS[c]} ({'toolkit' if WHO[c] == 'toolkit' else 'owner: ' + WHO[c]})")
    if a.md:
        Path(a.md).write_text(md(r, src) + "\n")
    if a.json:
        Path(a.json).write_text(json.dumps(r, indent=1) + "\n")
    return {"CANNOT JUDGE": 3, "ENTRY BROKEN": 4}.get(r["verdict"], 0)


if __name__ == "__main__":
    sys.exit(main())
