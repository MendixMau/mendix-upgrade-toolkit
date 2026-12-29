#!/usr/bin/env python3
"""cockpitpage.py: the upgrade cockpit, one calm page from the files of a run. Nothing about a run is hard-coded.

  cockpitpage.py --work W --out FILE

The model (build_model) reads the run files and lists the decisions that need the owner; the page is the matrix cockpit drawn by
cockpitmatrix.py: top tiles, a readiness strip, one row per upgrade item with four stage columns (Triage, Plan, Upgrade, Test),
a proposed-solution box on every non-green cell, and the decision buttons inside the cell panels. The model also stays in the page
data (phases, items) for the decision tools and the technical folds.

Reads from W (all optional; a missing file only makes that part say "not measured"):
  PROPOSAL.md (versions, section 2 to 6, plan hash), DECISIONS.md (P-n answers), AGENT-DECISIONS.md (here or in the run folder,
  rows with the word "confirm" become items to confirm), gate-summary.md (one row per rung), heal.json (classes, real regressions),
  decisions-open.json (judgment items: id, question, options, recommended), NEEDS-JUDGMENT.md (where the run stopped),
  apimock-inventory.json, findings.json, release-impact.md, state/*.done and state/timing.tsv (time), the app's git log (how each
  change was built), cockpit-items.json (agent-written words per item, see steps/report.md), run-cost.json (optional {"usd": N}), decisions.json (the ledger written by decisions.py).

Effort per item: Large = Complex, Medium, Small = Simple, none = No work.
Every "Needs you" row has a stable id (P-n, signoff, confirm:Dn, regression:<page or module>.<hash of its failures>, data:<check>.<hash of its failure>, judgment:<id>). The same items are returned by
build_model() for decisions.py, so the page buttons and the chat path share one list.

The page records decisions through the artifact db capability (claude.use("db"), claude.use("user")); with db null it is read only.
Output is page content only (title, style, markup, script), no doctype/html/head/body.
Exit: 0 written, 2 usage.
"""
import argparse, datetime, glob, html, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evidence  # noqa: E402  (what exactly sits behind a plan item)
import planloss  # noqa: E402  (which answer on linked module updates still counts)
import javaapi  # noqa: E402  (owner decision: the Java rewrite needs an explicit answer)
import regaccept  # noqa: E402  (what accepting a regression writes)
import signer  # noqa: E402  (who counts as a person)
import runlog  # noqa: E402  (machine time and person wait, one reader of state/timing.tsv)

PHASES = [("find", "Find", ("fetch", "triage")), ("plan", "Plan", ("propose",)),
          ("upgrade", "Upgrade", ("baseline", "convert", "update", "build")),
          ("test", "Test", ("basewalk", "after", "afterwalk", "journeys", "heal", "diff", "gate")), ("golive", "Go-live", ())]
STEP_ORDER = ["fetch", "triage", "baseline", "basewalk", "propose", "convert", "update", "build", "after", "afterwalk",
              "journeys", "heal", "diff", "gate"]
EFFORT = {"l": "C", "large": "C", "complex": "C", "m": "M", "medium": "M", "s": "S", "small": "S", "simple": "S", "none": "N"}
RUNG_NAMES = {"build": "Build", "idcheck": "Data identity", "const": "Settings", "data": "Data compare", "rest": "REST contract",
              "logdiff": "Log compare", "smoke": "Click through pages", "journeys": "User journeys", "screens": "Screens",
              "release": "Release notes", "apis": "Outside systems", "widgets": "Widgets"}
CLASS_TEXT = {"startup-noise": ("Rewritten on every start", "The old app differs between two of its own starts too. Accepted."),
              "test-setup": ("Test setup", "A test problem, not an app problem. The test is repaired and rerun."),
              "no-click-path": ("No click path", "The test found no way to reach the button. Needs a better test, not an app change."),
              "no-test-data": ("Empty lists", "The test needs rows to click. Add test rows, rerun."),
              "outside-call": ("Outside systems", "These need an outside system. Point them at the mock."),
              "removed": ("Removed on purpose", "Their module was removed by an approved decision. Accepted with that reason."),
              "real-regression": ("Real problems", "Worked on the old app, fails on the new one.")}
STEP_HOW = {"step": "Automatic module update (stepupdate), identity check passed", "convert": "Automatic Mendix converter",
            "replay": "Our own earlier edits applied again", "repair": "Repaired", "build": "Rebuilt"}
SIGNED = re.compile(r"^Signed-off:[ \t]+(\S.*?)[ \t]+(\d{4}-\d{2}-\d{2})[ \t]*$")
HASH = re.compile(r"^<!-- proposal inputs-hash: ([0-9a-f]{64}) -->$")


def rd(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def rj(path):
    t = rd(path)
    try:
        return json.loads(t) if t else None
    except ValueError:
        return None


def short(s, n=150):
    s = " ".join(str(s).replace("`", "").replace(" \u2014 ", ", ").replace(" \u2013 ", ", ").split())
    if len(s) <= n:
        return s
    cut = s[:n]
    for sep in (". ", "; ", ", ", " "):
        i = cut.rfind(sep)
        if i > n * 0.5:
            return cut[:i].rstrip(".;,") + "..."
    return cut + "..."


def effort_of(text):
    m = re.search(r"effort[: ]+(none|large|medium|small|[SML])\b", text or "", re.I) or re.search(r"\((none|[SML])\)", text or "")
    return EFFORT.get(m.group(1).lower(), "N") if m else "N"


def mins(a, b):
    try:
        f = "%Y-%m-%dT%H:%M:%SZ"
        return (datetime.datetime.strptime(b, f) - datetime.datetime.strptime(a, f)).total_seconds() / 60
    except ValueError:
        return 0


def pl(n, one, many=None):
    """'1 thing', '5 things': real singular and plural, never '(s)'."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def dur(m):
    if m is None:
        return ""
    if m < 1:
        return "< 1 min"
    if m < 60:
        return f"{int(round(m))} min"
    h, r = divmod(int(round(m)), 60)
    return f"{h} h {r:02d}" if r else f"{h} h"


# ---- proposal ----
def parse_proposal(text):
    P = {"title": "", "hash": "", "sec2": [], "sec3": [], "sec4": [], "summary": [], "signed": None, "paused": False, "present": bool(text)}
    if not text:
        return P
    sec, cur = "", None
    for ln in text.splitlines():
        m = HASH.match(ln)
        if m:
            P["hash"] = m.group(1)
        if ln.startswith("# "):
            P["title"] = ln[2:].strip()
        if ln.startswith("## "):
            sec = ln[3:4]
            cur = None
            continue
        if sec == "6":
            m = SIGNED.match(ln)
            if m:
                P["signed"] = (m.group(1), m.group(2))
            if ln.startswith("Status: PAUSED"):
                P["paused"] = True
        if sec in ("1", "2", "3", "4") and ln.startswith("- "):
            body = ln[2:].strip()
            if sec == "1":
                P["summary"].append(body)
                continue
            cur = {"text": body, "sub": {}}
            m = re.match(r"^\[(P-\d+)\] (\w+): (.*)$", body)
            if m:
                cur.update(id=m.group(1), kind=m.group(2), name=m.group(3).strip())
            P["sec" + sec].append(cur)
        elif cur is not None and re.match(r"^\s+- ", ln):
            b = ln.strip()[2:]
            k, _, v = b.partition(": ")
            cur["sub"][k if _ else "note"] = v if _ else b
    return P


def parse_decisions_md(text):
    out = {}
    for ln in (text or "").splitlines():
        m = re.match(r"^(P-\d+)\s*\|(.*)$", ln)
        if m:
            f = [x.strip() for x in m.group(2).split("|")]
            out[m.group(1)] = f
    return out


def parse_agent_decisions(text):
    """{base id: {"id","title","choice","why","rows":[...],"confirm":bool,"commits":[...]}} from the markdown table."""
    out = {}
    for ln in (text or "").splitlines():
        if not ln.startswith("|"):
            continue
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        m = re.match(r"^(D\d+[a-z]?)\b", c[0]) if c else None
        if not m or len(c) < 3:
            continue
        bid = re.match(r"^(D\d+)", m.group(1)).group(1)
        d = out.setdefault(bid, {"id": bid, "title": "", "choice": "", "why": "", "rows": [], "confirm": False, "commits": []})
        row = " ".join(c)
        d["rows"].append(row)
        if not d["title"]:
            d["title"] = re.sub(r"\s*\((agent|OPEN)[^)]*\)\s*", " ", c[1]).strip() if len(c) > 1 else ""
            d["choice"] = c[2] if len(c) > 2 else ""
            d["why"] = c[3] if len(c) > 3 else ""
        if re.search(r"\bconfirm\b", row, re.I) and not re.search(r"\bnot\b.{0,10}\bconfirm", row, re.I):
            d["confirm"] = True
        d["commits"] += re.findall(r"\bcommit(?:ted)? ([0-9a-f]{7,})", row)
    return out


# ---- gate / heal ----
def parse_gate(text):
    rungs = []
    for ln in (text or "").splitlines():
        m = re.match(r"^\| (\d+) \| (\w+) \| (PASS\*?|FAIL|INVALID|NOT RUN|REVIEW|EXCEPT)[^|]*\|[^|]*\|(.*)\|\s*$", ln)
        if m:
            rungs.append({"rung": m.group(2), "verdict": m.group(3), "detail": m.group(4).strip()})
    ov = re.search(r"^Overall: \*\*(\w+)\*\*", text or "", re.M)
    return {"rungs": rungs, "overall": ov.group(1) if ov else ""}


def gate_sentence(r, causes, heal_repairs, nreal):
    """One short sentence for a gate rung: the result in words, then the cause when known. Never the raw gate line."""
    v, rung = r["verdict"], r["rung"]
    d = r["detail"].replace("\\|", "|")
    cause = f" Cause: {', '.join(dict.fromkeys(causes))}." if causes else ""

    def n(pat):
        m = re.search(pat, d)
        return int(m.group(1)) if m else 0
    if rung == "smoke":
        p, f, i = n(r"PASS (\d+)"), n(r"FAIL (\d+)"), n(r"INVALID (\d+)")
        t = p + f + i
        bits = [f"{f} of {pl(t, 'page check')} fail" if f != 1 else f"1 of {pl(t, 'page check')} fails"]
        if i:
            bits.append(f"{i} could not run")
        return ", ".join(bits) + "." + cause
    if rung == "journeys":
        p, f, i = n(r"journeys: (\d+) PASS"), n(r"(\d+) FAIL"), n(r"(\d+) INVALID")
        txt = f"{p} pass, {f} fail, {i} cannot run yet."
        if nreal:
            txt += f" {pl(nreal, 'real problem')}" + (f" ({', '.join(dict.fromkeys(causes))})" if causes else "") + "."
        if heal_repairs:
            txt += " The other failures are test problems that get repaired."
        return txt
    if rung == "screens":
        rv, iv = n(r"(\d+) REVIEW"), n(r"screens: .*?(\d+) INVALID")
        bits = []
        cl = n(r"(\d+) content lost\)")
        if rv:
            bits.append(f"{pl(rv, 'screen')} changed and {'needs' if rv == 1 else 'need'} a look"
                        + (f" ({cl} had content where the new screen is empty, open those first)" if cl else ""))
        if iv:
            bits.append(f"{pl(iv, 'screen')} could not be compared")
        return (", ".join(bits) + ".") if bits else "Screens are not measured yet."
    if rung == "apis":
        found, mocked, unk = n(r"apis (\d+) found"), n(r"mocked (\d+)"), n(r"unknown (\d+)")
        txt = f"{pl(found, 'outside call')}: {mocked} can be mocked, {unk} unknown."
        if re.search(r"MOCKED endpoints NOT", d):
            txt += " Mock was not switched on."
        return txt + " Real test needed before go-live."
    bits = []
    for pat, w in ((r"(\d+) FAIL", "fail"), (r"(\d+) REVIEW", "need a look"), (r"(\d+) INVALID", "cannot run yet")):
        c = n(pat)
        if c:
            bits.append(f"{c} {w}")
    if bits:
        return ", ".join(bits) + "." + cause
    return {"FAIL": "Failed.", "REVIEW": "Needs a look.", "INVALID": "Could not be measured yet."}.get(v, "Not measured yet.") + cause


def accepted_reasons(work, rung, detail=""):
    # WM1 2026-11-17: the card said "All pass, 1 with accepted differences" or "Failed" and nobody could tell what was
    # accepted. Each PASS* row carries its reason "(accepted: ...)" / "(noted: ...)" in the rung's output: group them by reason
    if detail.startswith("noted, not a failure"):
        return [detail.split(";")[0]]
    got = {}
    for ln in (rd(os.path.join(work, f"{rung}.out")) or "").splitlines():
        m = re.match(r"^\|\s*PASS\*\s*\|[^|]*\|.*\((accepted|noted): (.+)\)\s*\|?\s*$", ln)
        if m:
            why = re.split(r"[:(]", m.group(2))[0].strip()[:90]
            got[why] = got.get(why, 0) + 1
    return [f"{why} ({n})" if n > 1 else why for why, n in sorted(got.items(), key=lambda kv: -kv[1])]


def status_of(v):
    return {"PASS": "ok", "PASS*": "ok", "EXCEPT": "ok", "FAIL": "bad", "REVIEW": "warn", "INVALID": "warn", "NOT RUN": "idle"}.get(v, "idle")


def parse_notes(text):
    """gate-notes.txt: free text with 'Dn: ...' segments. Returns [(id, text)]."""
    out = []
    for ln in (text or "").splitlines():
        ms = list(re.finditer(r"\b(D\d+[a-z]?)\)?: ", ln))
        for k, m in enumerate(ms):
            end = ms[k + 1].start() if k + 1 < len(ms) else len(ln)
            seg = ln[m.end():end]
            seg = re.sub(r"\s+[A-Z ]{6,}\($", "", seg).strip()
            out.append((m.group(1), seg))
    return out


def plain(label):
    """Drop module.page ids, version numbers in brackets and trailing remarks from a label."""
    t = re.split(r"; |\. (?=[A-Z])", label)[0]
    t = re.sub(r"\([^)]*\)", "", t)
    t = re.sub(r"\b(?:from|in|on|at) \S*[._]\S*", "", t)
    t = re.sub(r"\b[A-Z]\w*\.\w+\b", "", t)
    t = " ".join(t.split()).rstrip(",: ")
    return (t[:1].upper() + t[1:]) if t else label


def regression_groups(heal, notes):
    """Group the real regressions by cause. Cause comes from a gate-notes.txt REGRESSION line that names the page's
    module or page stem; else from the evidence (covered click, error page); else by module."""
    causes = [(i, t) for i, t in notes if "REGRESSION" in t]
    g, order = {}, []
    for r in (heal or {}).get("rows", []):
        if r.get("class") != "real-regression":
            continue
        i, ev = r.get("id", ""), r.get("evidence", "")
        page = re.sub(r"^act-", "", i.split(":", 1)[-1])
        page = page.rsplit(".", 1)[0] if "." in page else page
        module = page.split(".")[0]
        stem = re.split(r"[._]", page.split(".")[-1])[0]
        note = next(((ni, nt) for ni, nt in causes if re.search(r"\b" + re.escape(module) + r"(_|\b)", nt) or
                     (len(stem) >= 4 and stem.lower() in nt.lower())), None)
        if note:
            sm = re.match(r"([A-Za-z][\w./]*)", note[1])
            subj = sm.group(1) if sm else module
            key, kind = re.sub(r"\W+", "-", subj), "note"
        elif re.search(r"covered by|overlay|underlay", ev):
            key, kind = "overlay", "overlay"
        elif re.search(r"does NOT say|error|blank", ev):
            key, kind = "page-error", "error"
        else:
            key, kind = "module-" + module, "module"
        e = g.get(key)
        if e is None:
            e = g[key] = {"key": key, "kind": kind, "note": note, "module": module, "pages": [], "ids": [], "ev": [], "rows": []}
            order.append(key)
        if page not in e["pages"]:
            e["pages"].append(page)
        e["ids"].append(i)
        e["ev"].append(ev)
        e["rows"].append(r)
    out = []
    for k in order:
        e = g[k]
        n = len(e["ids"])
        npg = len(e["pages"])
        places = ""
        fix = ""
        if e["kind"] == "note":
            t = e["note"][1]
            sm = re.match(r"([A-Za-z][\w./]*)", t)
            subj = sm.group(1)
            pm = re.search(r"about (\d+) (units|places|pages)", t)
            places = f"about {pm.group(1)} places" if pm else ""
            fm = re.search(r"[Rr]ework needed: (.+?)\s*(?:\(about[^)]*\))?\.?$", t)
            fix = fm.group(1) if fm else ""
            why = re.search(r"\(([^()]*)\)", t)
            e["title"] = ("Replace " if fix.lower().startswith("replace") else "Fix ") + subj
            e["short"] = subj
            e["problem"] = (f"{subj} ({why.group(1)}). " if why else f"{subj}. ") + f"{pl(npg, 'page')} that passed on the old app fail on the new one."
            e["rec_text"] = (fix[:1].upper() + fix[1:] + ".") if fix else "Fix the app: the old version passes it, so a person must see why the new one does not."
            e["effort"] = "C" if pm and int(pm.group(1)) >= 50 else "M"
        elif e["kind"] == "overlay":
            sel = sorted({m.group(1) for ev in e["ev"] for m in [re.search(r"covered by (\S+)", ev)] if m})
            e["title"] = f"Overlay blocks {pl(n, 'click')}"
            e["short"] = f"an overlay blocks {pl(n, 'click')}"
            e["problem"] = "A click lands on a layer that covers its target" + (f" ({', '.join(sel)})" if sel else "") + ". The old app passes the same click."
            e["rec_text"] = "Fix the app: find the layer that stays on top after the page loads."
            e["effort"] = "M"
        elif e["kind"] == "error":
            e["title"] = f"{pl(npg, 'page')} {'shows' if npg == 1 else 'show'} an error"
            e["short"] = "an error on the page"
            e["problem"] = "These pages work on the old app and show an error or stay blank on the new one."
            e["rec_text"] = "Fix the app: the old version passes it, so a person must see why the new one does not."
            e["effort"] = "M"
        else:
            e["title"] = f"Fix the {e['module']} pages"
            e["short"] = f"the {e['module']} pages"
            e["problem"] = short(e["ev"][0], 220) if e["ev"] else "Passes on the old app, fails on the new one."
            e["rec_text"] = "Fix the app: the old version passes it, so a person must see why the new one does not."
            e["effort"] = "M"
        e["meta"] = "Real regression · " + (places + " · " if places else "") + f"{pl(npg, 'page')} {'fails' if npg == 1 else 'fail'}"
        out.append(e)
    return out


def regression_accept(e, journeys):
    """(id suffix, {verdict: writes}, what accepting does) of one regression group. A data or log row goes to allow.txt with its own detail,
    the file the data check reads (field report CR1: Accept wrote journey:act-db.assoc.* lines nothing read, and the question came back four
    times); a journey goes to regression-decisions.txt for its own step and failure (#392). The suffix is a hash of those lines: another
    failure, a bigger loss or one more broken path is another question, and an answer given on an older page never covers it."""
    import hashlib
    w = {v: [x for x in (regaccept.write_for(r, journeys, v) for r in e["rows"]) if x] for v in ("accepted", "old-behaviour-wrong")}
    n, of = len(w["accepted"]), len(e["rows"])
    if not n:   # nothing the final check could count: only "fix" is offered, and the list says to run the user paths again
        return "", w, ""
    says = ("The final check counts it as accepted (PASS*) with your name and reason, for exactly what failed now; another failure or a bigger loss asks again."
            + (f" {of - n} of {of} have no measured failure and stay open." if n < of else ""))
    return "." + hashlib.sha256("\n".join(sorted(x["line"] for x in w["accepted"])).encode()).hexdigest()[:8], w, says


def question_hash(title, options, body):
    """A stop's question and all it says, times left out: the same hash is the same question (#392: stop:diff:1.23 came back as 1.24)."""
    import hashlib
    t = "\n".join([title] + ["|".join(o) for o in options] + [body])
    return hashlib.sha256(re.sub(r"\d{4}-\d\d-\d\d[T ][\d:.]+Z?", "<time>", t).encode()).hexdigest()[:12]


# ---- app git log ----
def app_commits(work, first="%h"):
    app = os.path.join(os.path.dirname(work), "app")
    if not os.path.exists(os.path.join(app, ".git")):
        return []
    try:
        o = subprocess.run(["git", "-C", app, "log", "--reverse", f"--format={first}|%s"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [tuple(x.split("|", 1)) for x in o.splitlines() if "|" in x]


def app_name(work):
    for d in (os.path.join(os.path.dirname(work), "app"), work):
        for p in sorted(glob.glob(os.path.join(d, "*.mpr"))):
            n = os.path.splitext(os.path.basename(p))[0]
            if n != "original":
                return n
    return "App"


# ---- time ----
def run_minutes(work):
    """Minutes per step: timing.tsv rows when present, else the gap between done markers (capped at 6 h per step)."""
    per = {}
    for ln in (rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines()[1:]:
        f = ln.split("\t")
        if len(f) >= 3:
            per[f[0]] = per.get(f[0], 0) + mins(f[1], f[2])
    prev = None
    for s in STEP_ORDER:
        t = rd(os.path.join(work, "state", s + ".done"))
        if not t:
            continue
        t = t.strip()
        if s not in per and prev:
            per[s] = min(mins(prev, t), 360) if mins(prev, t) > 0 else 0
        prev = t
    return per


def run_clock(work, run=None, stopped=None, now=None):
    """Machine, waiting and wall minutes from state/timing.tsv (runlog.timing: machine = the step rows, waiting = the gap after
    a stop for a person). A field run showed "66 h run time": every attempt plus the gaps between done markers, nights and a
    sleeping laptop included, while the machine ran a fraction of it. Live additions: the step running now counts as machine
    time, a stop nobody answered yet counts as waiting until now. None without timing rows (an older run folder)."""
    tm = runlog.timing(work)
    if not tm:
        return None
    rows = []
    for ln in (rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines():
        f = ln.split("\t")
        if len(f) == 4 and f[0] != "step":
            try:
                rows.append((runlog._ts(f[1]), runlog._ts(f[2]), int(f[3])))
            except ValueError:
                continue
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
    machine, wait = tm["machine"], tm["wait"]
    end = rows[-1][1]
    if run and run.get("since"):
        start = datetime.datetime.fromtimestamp(run["since"], datetime.timezone.utc).replace(tzinfo=None)
        machine += max(0, int((now - start).total_seconds()))
        if rows[-1][2] in runlog.STOP_RC:   # the answer that started this step closed the last stop
            wait += max(0, int((start - rows[-1][1]).total_seconds()))
        end = now
    elif stopped and rows[-1][2] in runlog.STOP_RC:
        wait += max(0, int((now - rows[-1][1]).total_seconds()))
        end = now
    wall = max(0, int((end - rows[0][0]).total_seconds()))
    return {"machine": machine / 60.0, "wait": wait / 60.0, "wall": wall / 60.0}


def clock_label(c, finished):
    """'1 h 01 machine time · 25 min waiting for you · 3 h 10 since start'; the wall part only when it differs from machine time."""
    parts = [dur(c["machine"]) + (" machine time" if finished else " machine time so far")]
    if c["wait"] >= 1:
        parts.append(dur(c["wait"]) + (" waited for you" if finished else " waiting for you"))
    if c["wall"] - c["machine"] - c["wait"] >= 1:
        parts.append(dur(c["wall"]) + (" start to end" if finished else " since start"))
    return " · ".join(parts)


# ---- the model ----
STEP_TEXT = {"fetch": "Unpacking the app", "triage": "Scanning the app: modules, local edits, Java, release notes",
             "baseline": "Building the old app, starting it on a fresh database, seeding test data",
             "basewalk": "Clicking through every page of the old app", "propose": "Writing the proposal",
             "convert": "Converting the model to the new Mendix version", "update": "Updating the Marketplace modules",
             "build": "Building the new app", "after": "Starting the new app on a copy of the old data",
             "afterwalk": "Clicking through every page of the new app", "journeys": "Running the user journeys on old and new",
             "heal": "Explaining every test difference", "apidirect": "Replaying the REST calls on old and new",
             "diff": "Comparing old and new: data, settings, logs, screens", "gate": "The final gate"}
_CMD = re.compile(r"^\+ (?:\S+=\S+ )*(?:env (?:\S+=\S+ )*)?(?:bash|zsh|python3|node|sh)?\s*(\S+)(.*)$")


def failed_step(work):
    """(step, exit) when the LAST attempt in state/timing.tsv failed (exit 1 to 9, not 2 = usage) and left no stop file;
    else None. Only the last row counts: a later row that succeeded clears it. The caller checks nothing is running."""
    last = None
    for ln in (rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines()[1:]:
        f = ln.split("\t")
        if len(f) >= 4:
            last = f
    if last and last[3].strip().isdigit() and 1 <= int(last[3]) <= 9 and int(last[3]) != 2:
        # the pipeline writes the exact rerun command of the failed step (rung 2 needs its env prefix and --work); it counts only
        # for the row that failed, never a leftover of an earlier failure
        cmd = ""
        fr = (rd(os.path.join(work, "state", "failed-rerun.txt")) or "").strip("\n").split("\t", 1)
        if len(fr) == 2 and fr[0] == last[0] and fr[1].strip():
            cmd = fr[1].strip()
        return (last[0], int(last[3]), cmd, failed_log(work, last[0]))
    return None


def failed_log(work, step):
    """The failed step's log, relative to the run folder: rung 2's work folder is <run>/rung2, so its logs are rung2/logs/X.log."""
    return ("rung2/" if os.path.basename(os.path.abspath(work)) == "rung2" else "") + f"logs/{step}.log"


def failed_say(step, code, cmd, log):
    """One sentence for the page and the brief; the plain text is the fallback when no rerun command was recorded."""
    if cmd:
        return f"Step {step} failed (exit {code}). Read {log}, fix the cause, then rerun: {cmd}"
    return f"Step {step} failed (exit {code}). Read {log}, fix the cause and rerun with --from {step}."


def running(work, now=None):
    """The step running now, from state/running (step, start epoch, pipeline pid) and the tail of its log; None when idle.
    'now' is the last script the step called and the last plain line it printed, so the page can say what happens inside a step."""
    line = (rd(os.path.join(work, "state", "running")) or "").strip().split("\t")
    if len(line) < 3 or not line[1].isdigit() or not line[2].isdigit():
        return None
    try:
        os.kill(int(line[2]), 0)
    except ProcessLookupError:
        return None   # the pipeline died without removing the file
    except OSError:
        pass
    step, since = line[0], int(line[1])
    tool, said = "", ""
    try:
        with open(os.path.join(work, "logs", step + ".log"), "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 16384))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        tail = []
    for t in reversed(tail):
        t = t.strip()
        if not tool and t.startswith("+ "):
            m = _CMD.match(t)
            if m:
                tool = os.path.basename(m.group(1))
        elif not said and t and not t.startswith(("+", "|", "at ", "goroutine")) and not set(t) <= set("■ |%.0123456789"):
            said = re.sub(r"(/[^\s/]+)+/([^\s/]+)", r"\2", t)[:140]   # paths shortened to their last part
        if tool and said:
            break
    return {"step": step, "text": STEP_TEXT.get(step, step), "since": since,
            "mins": max(0, int(((now or datetime.datetime.now().timestamp()) - since) // 60)), "tool": tool, "said": said}


def stop_regressions(secs):
    """The regressions a stop's own sections list ("  REGRESSION <role> | <kind> | <page> | <target>: old PASS 3 of 3, new not PASS ..." from a
    walk of the new app), as [(what, n)]: one entry per page, n the roles it fails for. The final check has not run at such a stop, so
    the page's broken box would say "nothing known broken" over a red stop (lane B, PSOP afterwalk). Only a line that STARTS with
    REGRESSION counts: the preamble of every stop file says "a REGRESSION is fixed" and is not one."""
    seen = {}
    for _t, _c, body in secs:
        for ln in body.splitlines():
            m = re.match(r"^\s*[-*]?\s*REGRESSION\s+(.+?)(?::\s|$)", ln)
            if not m:
                continue
            parts = [x.strip() for x in m.group(1).split(" | ")]
            what, who = (parts[2], parts[0]) if len(parts) >= 4 else (re.sub(r"\s+", " ", m.group(1))[:60], "")
            seen.setdefault(what, set()).add(who or ln)
    return [(w, len(r)) for w, r in seen.items()]


def stop_repeats(work, step, code):
    """How many stops in a row, the latest included, said the same thing (state/stops.tsv: step, exit code, a fingerprint of the stop's text
    without digits; one row per stop, written by nj_flush before the page is built). 1 = the first time, 0 = no record of this stop
    (a run from before the file, or a parked end-of-run stop): never a claim. A new cause has a new fingerprint, so it is never called stuck."""
    rows = [ln.split("\t") for ln in (rd(os.path.join(work, "state", "stops.tsv")) or "").splitlines()]
    rows = [r for r in rows if len(r) >= 3]
    if not rows or rows[-1][0] != step or rows[-1][1] != str(code):
        return 0
    n = 0
    for r in reversed(rows):
        if r[:3] != rows[-1][:3]:
            break
        n += 1
    return n


def stop_seq(work, step):
    """How many stops at this step the run has had (state/stops.tsv, one row per stop), the latest included; 0 = no record.
    A stop's items are asked as stop:<step>:<n>; a LATER stop at the same step must not reuse an earlier stop's ids (run SITS:
    stop:update:2 twice, the second stop's question read as answered by the first), so the second and later stops carry
    ".<seq>" after the id. The first stop, and a run with no record, keep the plain id."""
    rows = [ln.split("\t") for ln in (rd(os.path.join(work, "state", "stops.tsv")) or "").splitlines()]
    return sum(1 for r in rows if len(r) >= 3 and r[0] == step)


def stop_handoff(secs, meta, repeats):
    """An agent-owned stop the agent cannot close alone: (why, needs), else None. Two shapes: (1) the always-on user paths FAIL on the OLD app
    itself: the pipeline has no route past a baseline that does not pass (lane B, PMNT and LDMS basewalk), and no step the agent can
    take changes how the old app behaves; (2) the same stop came back after a rerun, so the agent's own try did not close it."""
    mine = [(s, m) for s, m in zip(secs, meta) if m["owner"] == "agent"]
    if not mine:
        return None
    for (title, _c, body), _m in mine:
        if "OLD app" not in title:
            continue
        names = [m.group(1) for m in (re.match(r"^\s*FAIL\s+(\S+)", ln) for ln in body.splitlines()) if m]
        t = re.search(r"journeys: (\d+) PASS, (\d+) FAIL(?:, (\d+) INVALID)?", body)
        if names and t:
            tot = sum(int(x or 0) for x in t.groups())
            k = len(names)
            return (f"{k} of {tot} user paths {'fails' if k == 1 else 'fail'} on the old app itself ({', '.join(names[:3])}{', ...' if k > 3 else ''})",
                    f"a person to confirm {'it is' if k == 1 else 'each is'} an old-app defect, or fix the old app")
    if repeats >= 2:
        t = re.split(r"\s*[:(]", mine[0][0][0])[0].strip()   # "mxbuild failed (exit 1, 7 ERROR at lines)" -> "mxbuild failed"
        return (f"the same stop{f' ({t})' if t else ''} has come back {repeats} times in a row",
                "a person to look at it, or a toolkit change")
    return None


def stop_meta(body):
    """The lines nj_meta writes under a stop section's heading: owner, question, recommended, option (key|label|what it does).
    A section without them is owner "" and is read as before."""
    m = re.match(r"((?:(?:owner|question|recommended|why|option|writes|unsure|signer): .*\n)+)\n?", body)
    out = {"owner": "", "question": "", "rec": "", "rec_text": "", "why": "", "unsure": "", "signer": "", "options": [], "writes": [], "body": body}
    if not m:
        return out
    out["body"] = body[m.end():]
    for ln in m.group(1).splitlines():
        k, v = ln.split(": ", 1)
        if k == "owner" and v.strip() in ("agent", "info", "person"):
            out["owner"] = v.strip()
        elif k == "question":
            out["question"] = v.strip()
        elif k == "recommended":
            out["rec"] = v.strip()
        elif k == "why":   # no recommendation exists; this is the reason it is the reader's call
            out["why"] = v.strip()
        elif k == "unsure":   # an agent section where it is not known whether a person has to answer too (buildowner.py NOTE)
            out["unsure"] = v.strip()
        elif k == "signer":   # "person", or the option keys (accept,old) only a person may pick: decisions.py person_only
            out["signer"] = v.strip()
        elif k == "writes":   # key|file|line: what answering that option writes into the work folder (decisions.py apply)
            p = [x.strip() for x in v.split("|", 2)]
            if len(p) == 3 and p[0] and re.match(r"^[\w.-]+$", p[1]) and p[2]:
                out["writes"].append(p)
        elif k == "option":
            p = [x.strip() for x in v.split("|", 2)]
            if len(p) == 3 and p[0] and p[1]:
                out["options"].append(p)
    if out["rec"]:
        out["rec_text"] = next((o[2] for o in out["options"] if o[0] == out["rec"]), "")
    return out


LINKED_WHY = ("The new versions of these modules need each other, so they are one choice. Everything listed here is stored in the app's database "
              "today and has no place in the new versions.")
LINKED_SAYS = {"update all": "The rows and values of everything on the list are dropped from every environment's database at the first start. This cannot be undone.",
               "keep all": "All of them stay as they are now, with their data. They miss the Marketplace fixes and may not run on the new Mendix version."}


UNSEEN_WHY = ("For these modules the run could only compare which widgets a page has and what they point at, or not even that. An update puts the package's "
              "screens in place, so a text, style, filter or visibility setting someone changed in the app would go without a warning.")
OWN_WHY = ("The run recorded these changes in the module, and the update replaces them; it copies only theme, JavaScript and Java files first, and changed files of those kinds are asked about again before they are replaced. It could not fully compare the module's screens "
           "either, so screen changes that are not listed here can go too.")
UNSEEN_SAYS = {"update": "The package's screens replace the app's. A text, style, filter or visibility setting changed there goes; the commit before the update still has it.",
               "keep": "Nothing in the module changes, as without an answer. It misses the Marketplace fixes and may not run on the new Mendix version; then the build stops and asks you."}
OWN_SAYS = {planloss.AGAIN: "The update replaces everything on the list. The agent then puts it back by hand, from the commit before the update.",
            "update": "Everything on the list goes and stays away. The commit before the update still has it.", "keep": UNSEEN_SAYS["keep"]}


def held_unseen(work, names):
    """A module of the question is on the keep list because nobody answered: the question stays, also after the updates have run."""
    ls = [ln.split() for ln in (rd(os.path.join(work, "step-keep.txt")) or "").splitlines() if planloss.NOBODY in ln]
    return any(w[:1] == [n] for w in ls for n in names)


LIST_MAX = 40   # more lines than this are read in the file, not on a card


def stop_list(body, where):
    """(text, list) of a person's stop section: its "- " lines whole, because the answer covers all of them; a very long list as its count and file."""
    items = [ln[2:].strip() for ln in body.splitlines() if ln.startswith("- ") and ln[2:].strip()]
    text = "\n".join(ln for ln in body.splitlines() if not ln.startswith("- "))
    if len(items) > LIST_MAX:
        items = [f"{len(items)} items, too many to show here. Read them all before you answer: {where}"]
    return text, items


LEARN_SKIP = ("README.md", "TEMPLATE.md")


def learnings_drafts(work):
    """The drafts in <work>/learnings/ that submit-learnings.sh would send: toolkit *.md at the top, brain *.md in brain/."""
    out = {}
    for sub, mode in (("", "toolkit"), ("brain", "brain")):
        d = os.path.join(work, "learnings", sub)
        out[mode] = sorted(f for f in glob.glob(os.path.join(d, "*.md")) if os.path.basename(f) not in LEARN_SKIP) if os.path.isdir(d) else []
    return out


def learnings_id(drafts):
    """learnings:<hash of the draft names and texts>: new or changed drafts are a new question, the same drafts are not asked twice."""
    import hashlib
    h = hashlib.sha256()
    for f in drafts["toolkit"] + drafts["brain"]:
        h.update(os.path.basename(f).encode() + b"\0" + (rd(f) or "").encode() + b"\0")
    return "learnings:" + h.hexdigest()[:10]


def learnings_card(work, ledger):
    """The "send learnings back" question (field report: one learning sat in learnings/ for days because the only ask was a chat
    line at a run end that never came; the gate stayed open on hand-offs). Asked whenever unsent drafts exist, at every stop and
    on the page, never blocking: optional, so it is not counted as a thing that needs you and the page can still say Ready. Send is the person's yes; decisions.py apply sends."""
    drafts = learnings_drafts(work)
    if not drafts["toolkit"] and not drafts["brain"]:
        return None
    if any(str(r.get("item", "")).startswith("learnings:") and r.get("choice") == "never" and not r.get("consumed") for r in ledger):
        return None
    dry = (rd(os.path.join(work, "learnings", ".dry-run.txt")) or "").strip()
    failed = (rd(os.path.join(work, "learnings", ".send-failed.txt")) or "").strip()
    refused = "REFUSED" in dry
    names = [os.path.basename(f) for f in drafts["toolkit"]] + ["brain/" + os.path.basename(f) for f in drafts["brain"]]
    where = " and ".join(x for x in ("a PR to the public toolkit" if drafts["toolkit"] else "",
                                       "your private brain" if drafts["brain"] else "") if x)
    problem = (f"The run drafted {pl(len(names), 'learning')} for the toolkit: {short(', '.join(names), 160)}. Read them in learnings/. "
               f"Send makes {where} after the leak checks (names, credentials, home paths).")
    if failed:
        problem = f"The last send failed: {short(failed, 200)} " + problem
    tech = [f"learnings/{n}" for n in names] + ([f"dry run: {short(dry, 300)}"] if dry else [])
    return {"id": learnings_id(drafts), "kind": "learnings", "dot": "warn", "optional": True, "step": "report",
            "title": f"Send {pl(len(names), 'learning')} back to the toolkit",
            "meta": "Optional, the run does not wait for it", "problem": problem, "tech": tech,
            "rec": "later" if refused else "send",
            "rec_text": ("The dry run refused a draft: fix the lines it names in learnings/, then send." if refused else
                         "What one run teaches, the next run gets. Nothing is sent without this yes."),
            "options": [{"key": "send", "label": "Send them", "causes": "Runs bin/submit-learnings.sh: one branch and one PR; the sent drafts leave learnings/."},
                        {"key": "later", "label": "Not now", "causes": "Asked again when the drafts change."},
                        {"key": "never", "label": "Never for this run", "causes": "Not asked again in this run; the drafts stay in learnings/."}]}


def build_model(work):
    work = os.path.abspath(work)
    P = parse_proposal(rd(os.path.join(work, "PROPOSAL.md")))
    dm = parse_decisions_md(rd(os.path.join(work, "DECISIONS.md")))
    ad_text = rd(os.path.join(work, "AGENT-DECISIONS.md")) or rd(os.path.join(os.path.dirname(work), "AGENT-DECISIONS.md"))
    import steps as stp   # bin/steps.py: the step records, the only writer of steps.jsonl
    recs, _err = stp.load(work)   # None when work/steps.jsonl is missing or damaged: then AGENT-DECISIONS.md is read as before
    AD = parse_agent_decisions(ad_text) if recs is None else {}   # with step records every agent decision is a step, so it is counted there
    gate = parse_gate(rd(os.path.join(work, "gate-summary.md")))
    heal = rj(os.path.join(work, "heal.json")) or {}
    djo = (rj(os.path.join(work, "decisions-open.json")) or {}).get("items", [])
    inv = (rj(os.path.join(work, "apimock-inventory.json")) or {}).get("endpoints", [])
    finds = (rj(os.path.join(work, "findings.json")) or {}).get("findings", [])
    ledger = rj(os.path.join(work, "decisions.json")) or []
    last = {}
    ledger = [r for r in ledger if not r.get("refused")]   # decisions.py apply: not a person's answer, so none
    for r in ledger:
        if r.get("consumed"):
            last.pop(r.get("item"), None)
        else:
            last[r.get("item")] = r
    nj = rd(os.path.join(work, "NEEDS-JUDGMENT.md")) or ""
    m = re.match(r"# NEEDS JUDGMENT: step (\w+), exit (\d+)", nj)
    stopped = (m.group(1), int(m.group(2))) if m else None
    if stopped and running(work):   # the run went on after that stop (cold test WM1: red "waits for you" bar after the approval)
        stopped = None
    failed = None if stopped or running(work) else failed_step(work)
    done ={s: bool(rd(os.path.join(work, "state", s + ".done"))) for s in STEP_ORDER}
    per = run_minutes(work)
    commits = app_commits(work)

    vm = re.search(r"(\d+(?:\.\d+)+)\s*(?:->|to)\s*(\d+(?:\.\d+)+)", P["title"] or "")
    if not vm:
        vm = re.search(r"--source (\S+) --target (\S+)", rd(os.path.join(work, "state", "cmdline.txt")) or "")
    pair = vm.groups() if vm else ()
    if not pair:   # before the proposal exists (triage done, the module plan not picked yet): the stop's own header, then triage's versions.txt
        vm = re.search(r"^source (\d+(?:\.\d+)+) -> target (\d+(?:\.\d+)+)", nj, re.M)
        pair = vm.groups() if vm else ()
    if not pair:
        vt = rd(os.path.join(work, "versions.txt")) or ""
        va = re.search(r"^app: (\d+(?:\.\d+)+)", vt, re.M)
        vs = [x for x in re.findall(r"^toolset (\d+(?:\.\d+)+):", vt, re.M) if va and x != va.group(1)]
        pair = (va.group(1), vs[-1]) if va and vs else ()
    versions = f"{pair[0]} → {pair[1]}" if pair else ""
    unknown_api = [e for e in inv if e.get("status") == "UNKNOWN"]
    mocked_api = [e for e in inv if e.get("status") == "MOCKED"]
    notes = parse_notes(rd(os.path.join(work, "gate-notes.txt")))
    rgroups = regression_groups(heal, notes)
    regs = [pg for e in rgroups for pg in e["pages"]]   # one entry per page that really regressed
    signed = P["signed"]

    # --- needs-you items ---
    items = []

    def add(it):
        it["decided"] = last.get(it["id"])
        # an approval counts only for the plan it was given on (cold test WM1: the plan changed after the approval, the
        # pipeline asked again, but the page still hid the button)
        if it["kind"] == "signoff" and it["decided"] and it["decided"].get("plan_hash") not in (None, it.get("plan_hash")):
            it["decided"] = None
        # an earlier answer only stands when a person gave it: an agent's "fix" or "repair" records what it does, it does not close the question
        person = lambda r: signer.is_person(r.get("by"), r.get("source"))
        if it["kind"] in ("regression", "data"):
            if it["decided"] and not person(it["decided"]):
                it["decided"], it["reopened"] = None, True
            fam = f"{it['kind']}:{it['group']}"   # "fix" accepts nothing, so it stands when another path of the group breaks
            was = [r for r in ledger if re.sub(r"\.[0-9a-f]{8}$", "", str(r.get("item"))) == fam and not r.get("confirms")]
            if not it["decided"] and was and was[-1].get("choice") == "fix" and person(was[-1]):
                it["decided"] = was[-1]
        if it.get("q") and not it["decided"]:   # the same stop, unchanged, after an answer that writes nothing: the answer stands, it is not asked again
            base = re.sub(r"\.\d+$", "", it["id"])
            was = [r for r in ledger if re.sub(r"\.\d+$", "", str(r.get("item"))) == base and r.get("q") == it["q"] and not r.get("confirms")]
            opt = next((o for o in it["options"] if was and o["key"] == was[-1].get("choice")), None)
            it["decided"] = was[-1] if opt and not opt.get("writes") and person(was[-1]) else None
        items.append(it)

    sumj = (rj(os.path.join(work, "e2e-after", "after", "summary.json")) or {}).get("journeys", {})
    for e in rgroups:
        sfx, acc, says = regression_accept(e, sumj)
        add({"id": f"regression:{e['key']}{sfx}", "group": e["key"], "signer": "accept,old-wrong", "kind": "regression", "dot": "bad", "title": e["title"], "step": "diff",
             "meta": e["meta"], "problem": e["problem"], "tech": e["ids"],
             "list": [regaccept.named(r, sumj) + ("" if regaccept.write_for(r, sumj, "accepted") else " | no measured failure, an answer does not cover it: run the user paths again first") for r in e["rows"]],
             "rec": "fix", "rec_text": e["rec_text"],
             "options": [{"key": "fix", "label": "Fix the app", "causes": "The row stays open until the new app passes it."},
                         {"key": "accept", "label": "Accept the change as intended", "causes": says, "writes": acc["accepted"]},
                         {"key": "old-wrong", "label": "The old behaviour was wrong", "causes": says, "writes": acc["old-behaviour-wrong"]}][:3 if sfx else 1]})
    for x in (heal or {}).get("rows", []):   # a changed data row that may be real: one row, one question, only a person can accept it
        i = regaccept.data_item(x)
        if not i:
            continue
        add({"id": i, "group": i[len("data:"):-9], "signer": "accept", "kind": "data", "dot": "bad", "title": f"Changed data: {x['check'].split('.', 2)[-1]}", "step": "diff",
             "meta": "Data differs from the old app, one row", "problem": short(x["evidence"], 300), "tech": [x["id"]], "list": [f"{x['id']}: {x['detail']}"],
             "rec": "fix", "rec_text": "Nothing explains this difference yet. Look at the values on both apps first; accept it only when you know why it is right.",
             "options": [{"key": "fix", "label": "Fix the app", "causes": "The row stays open until the new app passes it."},
                         {"key": "accept", "label": "Accept this row as intended", "writes": [regaccept.write_for(x, {}, "accepted")],
                          "causes": "The final check counts this one row as accepted (PASS*) with your name and reason, for exactly what differs now; another difference asks again. No other row is covered."}]})
    for j in djo:
        if regs and j.get("step") in ("journeys", "diff", "gate"):
            continue   # folded into the regression rows above
        wt = j.get("write_to", "")
        if re.match(r"^[\w.-]+\.txt$", wt or "") and os.path.exists(os.path.join(work, wt)):
            continue   # the file the item asks for exists: closed
        opts = []
        for o in j.get("options", []):
            op = {"key": o.get("key"), "label": o.get("label", o.get("key")), "causes": o.get("causes", "")}
            if o.get("writes"):
                op["writes"] = o["writes"]
            elif o.get("key") == "accept" and j.get("pattern") and re.search(r"(approved|allow|shot-accept)", wt or ""):
                f = wt.replace("<rung>", j.get("rung", "journeys")) if "<" in wt else wt
                op["writes"] = [{"file": f, "line": j["pattern"]}]
            opts.append(op)
        rec = j.get("recommended")
        add({"id": f"judgment:{j.get('id')}", "kind": "judgment", "dot": "bad" if j.get("severity") == "blocks" else "warn",
             "title": j.get("question", j.get("id")), "step": j.get("step", ""), "meta": f"Open since step {j.get('step', '?')}, effort {opts[0].get('effort', '') if opts else ''}".replace(", effort ", ""),
             "problem": short(j.get("what", ""), 260) + (" " + short(j.get("why_matters", ""), 160) if j.get("why_matters") else ""),
             "rec": rec, "rec_text": j.get("recommended_why", ""), "options": opts})
    # a judgment stop: each NEEDS-JUDGMENT.md section is a row, unless decisions-open.json already holds that step's items
    # (cold test WM1: basewalk stopped with exit 11 and three sections, the page said "0 your tasks" and the run sat overnight)
    stopinfo = None
    if stopped:
        rerun = (re.search(r"then rerun:\n\n {4}(.+)", nj) or [None, ""])[1]
        secs = re.findall(r"^## (.+?) \(exit (\d+)\)\n\n(.*?)(?=^## |\Z)", nj, re.M | re.S)
        meta = [stop_meta(s[2]) for s in secs]   # who each section is for (owner: agent|info|person), see nj_meta in upgrade-pipeline.sh
        stopinfo = {"step": stopped[0], "code": stopped[1], "titles": [s[0] for s in secs], "rerun": rerun,
                    "owners": [m["owner"] for m in meta], "agent_titles": [s[0] for s, m in zip(secs, meta) if m["owner"] == "agent"],
                    "regs": stop_regressions(secs), "repeats": stop_repeats(work, stopped[0], stopped[1]), "handoff": None,
                    "unsure": next((m["unsure"] for m in meta if m["unsure"]), "")}
        stopinfo["handoff"] = stop_handoff(secs, meta, stopinfo["repeats"])
        seq = stop_seq(work, stopped[0])
        sid = f".{seq}" if seq > 1 else ""   # see stop_seq
    # exit 14 / 15 (the plan awaits sign-off, or is paused): the sign-off and the P-n items are the questions, no stop rows
    # SW-7: a person section with its own question and options (the module-update-added-errors stop, the widget-drop stop) is a
    # decision the run waits on; an agent item of the same step in decisions-open.json (even a closed one) must not hide it
    step_has_items = any(j.get("step") == stopped[0] for j in djo) if stopped else False
    if stopped and stopped[1] not in (14, 15):
        for k, ((title, code, body), mt) in enumerate(zip(secs, meta), 1):
            if mt["owner"] in ("agent", "info"):
                continue   # the agent's own task or a result listing: nothing for a person to answer
            if mt["owner"] == "person" and mt["question"] and mt["options"]:
                text, its = stop_list(mt["body"], os.path.join(work, "NEEDS-JUDGMENT.md"))
                add({"id": f"stop:{stopped[0]}:{k}{sid}", "kind": "judgment", "asked": True, "q": question_hash(mt["question"], mt["options"], mt["body"]), "dot": "bad", "title": mt["question"], "step": stopped[0],
                     "meta": f"The run stopped at {stopped[0]} (exit {code}) and waits for you",
                     "problem": short(text, 400), "list": its, "signer": mt["signer"], "rec": mt["rec"], "rec_text": mt["rec_text"], "norec_why": mt["why"],
                     "options": [dict({"key": o[0], "label": o[1], "causes": o[2]}, **({"writes": [{"file": w[1], "line": w[2]} for w in mt["writes"] if w[0] == o[0]]} if any(w[0] == o[0] for w in mt["writes"]) else {})) for o in mt["options"]]})
                continue
            if step_has_items:
                continue   # a plain section: the step's items in decisions-open.json already ask it (WM1)
            add({"id": f"stop:{stopped[0]}:{k}{sid}", "kind": "judgment", "dot": "bad", "title": title, "step": stopped[0],
                 "meta": f"The run stopped at {stopped[0]} (exit {code}) and waits for you",
                 "problem": short(re.sub(r"```.*?```", "", body, flags=re.S).strip() or body.strip(), 400),
                 "rec": "rerun", "rec_text": "Decide in writing as the text says, then rerun from this step.",
                 "options": [{"key": "rerun", "label": "Decided, rerun", "causes": rerun or "Rerun the pipeline from this step."}]})
    conf = {}   # change id -> {"label","tech","commit"}; from AGENT-DECISIONS rows marked confirm and gate-notes lines that ask for a look
    for bid, d in AD.items():
        if d["confirm"]:
            conf[bid] = {"label": plain(d["title"]) or d["title"], "tech": short(d["title"] + ": " + d["choice"], 200), "commit": d["commits"][0][:7] if d["commits"] else ""}
    for nid, nt in notes:
        base = re.match(r"D\d+", nid).group(0)
        if "REGRESSION" in nt or not re.search(r"confirm|review", nt, re.I):
            continue
        c = conf.setdefault(nid if nid not in AD and base not in AD else base, {"label": "", "tech": "", "commit": ""})
        c["label"] = plain(nt)
        c["tech"] = f"{nid}: " + short(nt, 200)
    ckids = []
    covered = {d for r in (recs or []) for d in (r["proposed"].get("decisions") or [])}   # D rows a step already names
    for bid, c in sorted(conf.items(), key=lambda kv: (int(re.match(r"D(\d+)", kv[0]).group(1)), kv[0])):
        if re.match(r"D\d+", bid).group(0) in covered:
            continue   # the step holds this change, so the legacy "Changes the agent made" row does not repeat it
        ckids.append(f"confirm:{bid}")
        items.append({"id": f"confirm:{bid}", "kind": "confirm", "hidden": True, "dot": "warn", "title": c["label"], "step": "build",
                      "meta": "A change the agent made", "problem": c["tech"], "tech": [c["tech"]] + ([f"commit {c['commit']}"] if c["commit"] else []),
                      "decided": last.get(f"confirm:{bid}"), "rec": "accept", "rec_text": "Accept it if the result looks right; a rejected change goes back into the plan.",
                      "options": [{"key": "accept", "label": "Accept this change", "causes": "Stays as built."},
                                  {"key": "reject", "label": "Reject, put it back in the plan", "causes": "Listed in rejected-changes.txt for the next round.",
                                   "writes": [{"file": "rejected-changes.txt", "line": f"{bid} {short(c['label'], 60)}"}]}]})
    if ckids:
        kids = [i for i in items if i["id"] in ckids]
        nopen = sum(1 for k in kids if not k["decided"])
        items.append({"id": "confirm", "kind": "confirmgroup", "dot": "warn", "title": f"Confirm {pl(len(kids), 'change')} the agent made",
                      "meta": "Listed under Upgrade, marked confirm" if nopen else "All decided, waiting for the pipeline", "step": "build",
                      "problem": "Each change has its commit. Accept or reject one by one; a rejected one goes back into the plan.",
                      "rec": "", "rec_text": "Review them one by one.", "options": [], "children": ckids, "decided": None, "open": nopen})
    # P-n choices: pending in chat; on the page they belong to the sign-off row
    assumed = []
    import proposal
    # the items the convert is held for, from the hold's own rule, so the card and the hold never disagree; after the convert nothing is held
    held = set() if os.path.exists(os.path.join(work, "state", "convert.done")) else {h.split(" ")[0] for h, _ in proposal.open_handoffs(work)}
    given = [r for r in rj(os.path.join(work, "decisions.json")) or [] if isinstance(r, dict)]   # with the rows apply refused: the card says whose
    java_open = set()   # owner decision: Java items the sign-off accepted at the rewrite recommendation, still an open card
    for it in P["sec3"]:
        pid = it.get("id")
        if not pid:
            continue
        row = dm.get(pid)
        opts_txt = [x.strip() for x in it["sub"].get("options", "").split(" | ") if x.strip()]
        rec_txt = it["sub"].get("recommendation", "")
        opts = [{"key": "rec", "label": short(rec_txt.split(";")[0] if rec_txt else "Take the recommendation", 110), "causes": ""}]
        for n, o in enumerate(opts_txt, 1):
            if short(o, 110) != opts[0]["label"]:   # the recommended option is already the first one (WM1: "keep old version" twice)
                opts.append({"key": f"o{n}", "label": short(o, 110), "causes": ""})
        lopen, its, ask, bad = "", [], "", ""
        if pid in held or proposal.HANDOFF.search(rec_txt):   # only a person's answer counts: an agent's row never closes the question
            mine = [r for r in given if r.get("item") == pid]
            good = [r for r in mine if signer.is_person(r.get("by"), r.get("source")) and not r.get("refused")]
            last.pop(pid, None)
            if good:
                last[pid] = good[-1]
            elif mine:
                bad = mine[-1].get("by")
            elif pid in held and row and len(row) > 5 and row[5] in ("CONFIRMED", "APPROVED", "DECIDED") and not proposal.HANDOFF.search(row[2]) and not proposal.answers_handoff(row):
                bad = row[4] if not signer.is_name(row[4]) else " via ".join(proposal.said_by(row) or [row[4]])
        unseen, u = planloss.is_unseen(it["name"]), planloss.unseen_of(work, it["name"])
        own = it["name"][len(planloss.OWN):] if it["name"].startswith(planloss.OWN) else ""
        wtxt = {}   # option key -> what DECISIONS.md gets, when that is more than the owner reads
        if planloss.is_item(it["name"]):
            # the ledger keeps only the key of an answer: the key names the list, so an answer to an earlier list never becomes one to this list
            its = planloss.covers(work, it["name"])   # every element the answer gives up, whole: pending, the page and brief.py show it
            n_mod = it["name"].count(",") + 1
            ask = f"Update these {n_mod} modules together and lose the stored data listed here: {it['name'][len(planloss.NAME):]}?" if its else ""
            if own:
                ask = f"May the update of {own} replace {len(its)} {'change' if len(its) == 1 else 'changes'} made in the app?"
            elif unseen:
                ask = f"May {len(its)} module {'update' if len(its) == 1 else 'updates'} replace screen changes the run could not see?" + (" To keep only some of them, say which in chat." if len(its) > 1 else "")
            opts = opts[:1] + [o for o in opts[1:] if not o["label"].startswith(opts[0]["label"] + ";")]   # the recommendation, not twice
            for o in opts:
                if its:
                    o["causes"] = next((v for k, v in (OWN_SAYS if own else UNSEEN_SAYS if unseen else LINKED_SAYS).items() if o["label"].startswith(k) or o["label"].endswith(k)), "")
                m = re.search(r"(?:approve the loss of |\()list (\w+)", o["label"])
                o["key"] += f"-{m.group(1)}" if m else ""
                if u and o["label"].startswith("update "):   # the id is in the key and the ledger line, not in what the owner reads
                    o["key"] += f"-{u['list']}"
                    wtxt[o["key"]] = f"{o['label']} (list {u['list']})"
            if not last.get(pid) or last[pid].get("choice") not in [o["key"] for o in opts]:
                old = last.pop(pid, None)
                lopen = planloss.reopened(work, it["name"], row) if row else ""
                if old and not (row and planloss.answered(row)):
                    lopen = f"the answer of {old.get('by')} is for an earlier list"
        pick = next((o["label"] for o in opts if o["key"] == (last.get(pid) or {}).get("choice")), "")
        if pid in held and proposal.HANDOFF.search(pick):   # handed on is no answer: the convert still waits
            lopen = f"{last.pop(pid).get('by')} handed it to a named person, who has not answered yet"
        elif bad and pid in held:
            lopen = f"the answer of {bad} is not a person's"
        waits = pid in held and not last.get(pid)
        # asked though the conversion does not wait for it: without an answer these modules are kept, and the question stays as long as they are
        ran = os.path.exists(os.path.join(work, "state", "update.done"))
        uopen = bool(u) and not last.get(pid) and not planloss.explicit(it["name"], row) and (not ran or held_unseen(work, [m["name"] for m in u["modules"]]))
        for o in opts:
            o["writes"] = [{"decisions_md": {"id": pid, "name": it["name"], "kind": it["kind"], "option": wtxt.get(o["key"], o["label"])}}]
        is_assumed = bool(row and "ASSUMED" in (row[5] if len(row) > 5 else "")) or not row
        # owner decision: the Java rewrite always needs an explicit answer. A Java item whose line the sign-off wrote from the rewrite
        # recommendation (proposal.py accept_answers, javaapi.SIGNOFF_REASON) is not answered: it stays an open card, and the page's
        # answer writes a DECIDED "by NAME via page" line (decisions.py apply) that javaapi.py --approved takes
        jopen = (it["kind"].lower() == "java" and not last.get(pid) and bool(row) and len(row) > 3
                 and row[2].lower().startswith(javaapi.REWRITE_OPTION) and row[3].lower().startswith(javaapi.SIGNOFF_REASON))
        # an item the sign-off accepted at its recommendation is answered (cold test WM1: seven module cards stayed in
        # Blocked on you while DECISIONS.md held them CONFIRMED with the sign-off)
        if not jopen and not lopen and not waits and not uopen and not last.get(pid) and signed and row and len(row) > 5 and row[5] in ("CONFIRMED", "DECIDED"):
            last[pid] = {"item": pid, "choice": row[2], "by": row[4], "via": "sign-off"}
        if is_assumed and not last.get(pid) and not waits:
            assumed.append(pid)
        need = ""
        if jopen:
            java_open.add(pid)
            need = ("Needs your explicit answer: the plan was signed without answering this item, and signing alone does not approve "
                    "the Java rewrite. ")
        elif lopen:
            need = f"Needs your answer again: {lopen}. "
        if waits:
            java_open.add(pid)
        items.append({"id": pid, "kind": "plan-choice", "list": its, "ask": ask, "waits": waits, "hidden": not (jopen or lopen or waits or uopen), "keep_some": next((o["key"] for o in opts if o["label"].startswith("update all")), "") if unseen else "", "nowait": unseen, "reopened": bool(lopen), "signer": "person" if pid in held or proposal.HANDOFF.search(rec_txt) or planloss.is_item(it["name"]) else "", "dot": "warn", "title": f"{it['name']} ({it['kind']})", "step": "propose",
                      "meta": "Plan choice" + (": needs your explicit answer" if jopen else f": needs your answer again: {lopen}" if lopen else ": the conversion waits for a person's answer" if waits else (": the updates ran without your answer; after it the update step runs again" if ran else ": without your answer nothing changes there, and the build may stop later") if uopen else ""),
                      "problem": need + (OWN_WHY if own else UNSEEN_WHY if unseen else LINKED_WHY if its else short(it["sub"].get("evidence", ""), 260)),
                      "rec": "rec", "rec_text": need + short(rec_txt, 320),
                      "options": opts, "decided": last.get(pid), "assumed": is_assumed,
                      "unattended": bool(row and len(row) > 5 and "ASSUMED (unattended)" in row[5]) and not waits and not uopen,   # nobody was asked: listed for review, no card (issue 11 item 4) "effort": effort_of(rec_txt),
                      "evidence": evidence.for_item(work, it["name"], it["kind"])})
    plan_signed = bool(signed)
    if P["present"] and not plan_signed:
        # The list and the count are ONE source (DV-13): every decision the agent recorded in AGENT-DECISIONS.md (one per Dn) plus the plan
        # choices in PROPOSAL.md / DECISIONS.md that nobody answered; with step records, the steps whose approval is assumed. n is len(list).
        by_id = {i["id"]: i for i in items}
        if recs is None:
            arows = [{"id": k, "text": short(" ".join(x for x in (d["title"], d["choice"]) if x), 140)} for k, d in AD.items()]
            for pid in assumed:
                it_ = by_id.get(pid) or {}
                arows.append({"id": pid, "text": short(" ".join(x for x in ((it_.get("title") or pid) + ":", (it_.get("options") or [{}])[0].get("label")) if x), 140)})
        else:
            arows = [{"id": r["id"], "text": short(r.get("title") or r["id"], 140)} for r in recs if (r.get("approval") or {}).get("state") == "assumed" and not stp.waits_for_person(r)]
        n = len(arows)
        add({"id": "signoff", "kind": "signoff", "dot": "warn", "title": "Sign the plan",
             "meta": f"{pl(n, 'choice')} {'was' if n == 1 else 'were'} assumed by the agent" if n else "Nothing changes in the app before you approve",
             "step": "propose", "problem": "Nothing changes in the app before you approve the plan. Review it under Plan. To change one choice first, answer its question or say so in chat (decisions.py pending lists them).",
             "rec": "sign", "rec_text": "", "options": [{"key": "sign", "label": "Approve and continue"}], "plan_hash": P["hash"], "assumed_rows": arows})
    lc = learnings_card(work, ledger)
    if lc:
        add(lc)
    visible =[i for i in items if not i.get("hidden")]
    open_visible = [i for i in visible if not (i.get("decided") and i["kind"] != "signoff") and i.get("open", 1) and not i.get("optional")]
    order = {"bad": 0, "warn": 1}
    visible.sort(key=lambda i: order.get(i["dot"], 2))
    items = visible + [i for i in items if i.get("hidden")]

    # --- phases ---
    phases = []

    def phase_time(steps):
        v = [per[s] for s in steps if s in per]
        return dur(sum(v)) if v else ""

    # Find
    rows = []
    sec3 = [i for i in P["sec3"] if i.get("id")]
    rl = len([r for r in (rd(os.path.join(work, "release-impact.md")) or "").splitlines() if re.match(r"^\| \d+ \|", r)])
    mods = [i["text"] for i in P["sec2"] if i["text"].startswith("module update")]
    if mods:
        names = sorted({re.sub(r"^module update (\S+) .*", r"\1", t) for t in mods})
        rows.append([f"{pl(len(names), 'Marketplace module')} to update", short(", ".join(names), 140) + ". The toolkit updates them and keeps our own edits.", "M", "ok"])
    for it in sec3:
        row = dm.get(it["id"])
        st = "ok" if it["id"] not in java_open and (last.get(it["id"]) or (row and "CONFIRMED" in (row[5] if len(row) > 5 else ""))) else "warn"
        rows.append([f"{it['name']}", short(it["sub"].get("evidence", it["text"]), 140), effort_of(it["sub"].get("recommendation", "")), st])
    sev = {}
    for f in finds:
        sev.setdefault(f.get("severity"), {}).setdefault(f.get("catalog_id"), []).append(f)
    for s, eff in (("blocker", "C"), ("high", "M")):
        for cid, fl in sorted(sev.get(s, {}).items(), key=lambda kv: -len(kv[1])):
            rows.append([f"{len(fl)} × {cid.replace('MX11-', '').replace('-', ' ').lower()}", f"{s.capitalize()} finding in the Mendix 11 catalog: {short(fl[0].get('evidence', {}).get('text', ''), 90)}", eff, "ok"])
    low = sum(len(v) for k, d in sev.items() if k not in ("blocker", "high") for v in d.values())
    if low:
        rows.append([f"{low} low-risk notes", "Listed in the findings, no decision needed.", "S", "ok"])
    if inv:
        rows.append([f"{len(inv)} outside API calls", f"{len(mocked_api)} can be mocked, {len(unknown_api)} get their address from data or are not classified.", "M" if unknown_api else "S", "warn" if unknown_api else "ok"])
    for it in P["sec4"]:
        rows.append([short(it["text"], 70), short(" ".join(it["sub"].values()), 140), "N", "idle"])
    nfind = len(rows)
    phases.append({"id": "find", "n": "Find", "cls": "done" if done["triage"] else "", "time": phase_time(PHASES[0][2]),
                   "s": "What changes in " + (versions.split("→")[-1].strip().split(".")[0] if versions else "the new version") if done["triage"] else "Not started",
                   "title": f"Find: what {versions.split(chr(8594))[-1].strip() if versions else 'the new version'} changes for this app",
                   "intro": "The pipeline read the app and the release notes, and listed everything that breaks or needs a decision.",
                   "facts": [[str(len(finds)), "findings"], [str(rl), "release note rows"], [str(len(inv)), "outside API calls"],
                             [str(sum(1 for r in rows if r[2] == "C")), "complex items"]],
                   "cols": ["Found", "What it means", "Effort", "Status"], "rows": rows})
    # Plan
    rows = []
    for it in sec3:
        row = dm.get(it["id"])
        led = last.get(it["id"])
        opt = next((p for p in items if p["id"] == it["id"]), None)
        if led:
            lab = next((o["label"] for o in opt["options"] if o["key"] == led.get("choice")), led.get("choice"))
            what, st = f"{lab} (by {led.get('by')} via {led.get('source')})", "ok"
        else:
            what = short(row[2] if row and len(row) > 2 else it["sub"].get("recommendation", ""), 150)
            st = "ok" if row and "CONFIRMED" in (row[5] if len(row) > 5 else "") else "warn"
        rows.append([it["name"], what, effort_of(it["sub"].get("recommendation", "")), st])
    rows.append(["Sign-off", f"Signed by {signed[0]} on {signed[1]}." if signed else ("Paused by the owner." if P["paused"] else "Waiting for your name."), "N", "ok" if signed else "warn"])
    cnt = {k: sum(1 for r in rows[:-1] if r[2] == k) for k in "CMSN"}
    pcls = "done" if signed else ("wait" if done["propose"] else "")
    phases.append({"id": "plan", "n": "Plan", "cls": pcls, "time": phase_time(PHASES[1][2]),
                   "s": "Signed" if signed else ("Choices, not signed" if done["propose"] else "Not started"),
                   "title": "Plan: what we decided per topic",
                   "intro": "Every topic got options and one choice. Nothing in the app changes before a person signs.",
                   "facts": [[str(len(sec3)), "topics"], [str(cnt["C"]), "large"], [str(cnt["M"]), "medium"], [str(cnt["S"] + cnt["N"]), "small or none"]],
                   "cols": ["Topic", "Choice", "Effort", "Status"], "rows": rows})
    # Upgrade
    rows, nbuild = [], 0
    eff_by_name = {it["name"]: effort_of(it["sub"].get("recommendation", "")) for it in sec3}
    confirm_ids = {i["id"].split(":")[1]: i for i in items if i["kind"] == "confirm"}
    if done["baseline"]:
        rows.append(["Snapshot old app", "The old app is kept as it was, so every test can compare against it.", "N", "ok"])
    for h, sub in commits:
        pre, _, rest = sub.partition(": ")
        base = pre.split()[0]
        if sub == "original" or base == "build":
            nbuild += (base == "build")
            continue
        did = re.search(r"\b(D\d+)", pre + " " + rest)
        how = STEP_HOW.get(base, "")
        if base == "step":
            item, what = re.sub(r"\s*\(.*$", "", rest), how
        elif base == "convert":
            item, what = sub, how
        else:
            item, what = pre[:1].upper() + pre[1:], short(rest, 140)
        what += f" (commit {h})"
        eff = next((e for n, e in eff_by_name.items() if n and n in sub), "S")
        st = "warn" if did and did.group(1) in confirm_ids and not last.get(f"confirm:{did.group(1)}") else "ok"
        rows.append([short(item, 60), what, eff, st])
    if nbuild:
        rows.append(["Rebuilds", f"{pl(nbuild, 'regenerated build output commit')}, nothing to review.", "N", "ok"])
    nconf = sum(1 for i in confirm_ids.values() if not i["decided"])
    errs = None
    bl = next((r for r in gate["rungs"] if r["rung"] == "build"), None)
    ucls = "done" if done["build"] else ("now" if stopped and stopped[0] in ("convert", "update", "build") else "")
    phases.append({"id": "upgrade", "n": "Upgrade", "cls": ucls, "time": phase_time(PHASES[2][2]),
                   "s": ("Built" + (", 0 errors" if bl and bl["verdict"].startswith("PASS") else "")) if done["build"] else ("Stopped" if ucls == "now" else "Not started"),
                   "title": "Upgrade: how we did it",
                   "intro": "Snapshot the old app, convert, update the modules, then build and repair until there are no errors. Every change has its commit.",
                   "facts": [[str(len(commits) - 1 - nbuild if commits else 0), "changes in the app"], [str(len(mods)), "module steps"],
                             [str(sum(1 for c in commits if c[1].startswith("repair"))), "repairs"], [str(nconf), "to confirm"]],
                   "cols": ["Change", "How we did it", "Effort", "Status"], "rows": rows})
    # Test
    rows = []
    okr = [r for r in gate["rungs"] if status_of(r["verdict"]) == "ok"]
    nrr = [r for r in gate["rungs"] if r["verdict"] == "NOT RUN"]
    cl = {}
    for r in heal.get("rows", []):
        cl.setdefault(r.get("class"), []).append(r)
    note_causes = [e["short"] for e in rgroups if e["kind"] == "note"]
    all_causes = [e["short"] for e in rgroups]
    if okr:
        acc = sum(1 for r in okr if r["verdict"] == "PASS*")
        rows.append([", ".join(RUNG_NAMES.get(r["rung"], r["rung"]) for r in okr)[:70], f"All pass{f', {acc} with accepted differences' if acc else ''}.", "N", "ok"])
        for r in okr:
            why = accepted_reasons(work, r["rung"], r["detail"]) if r["verdict"] == "PASS*" else []
            if why:
                rows.append([RUNG_NAMES.get(r["rung"], r["rung"]), "Accepted, no loss: " + "; ".join(why[:3])
                             + (f"; {len(why) - 3} more in {r['rung']}.out" if len(why) > 3 else "") + ".", "N", "ok"])
    for r in gate["rungs"]:
        v = r["verdict"]
        if status_of(v) == "ok" or v == "NOT RUN":
            continue
        rows.append([RUNG_NAMES.get(r["rung"], r["rung"]), gate_sentence(r, note_causes if r["rung"] == "smoke" else all_causes, bool(cl.get("test-setup") or cl.get("no-click-path")), len(regs)),
                     "C" if v == "FAIL" and regs else "M", status_of(v)])
    if nrr:
        nm = [RUNG_NAMES.get(r["rung"], r["rung"]) for r in nrr]
        rows.append([pl(len(nrr), "check") + " not run", ", ".join([nm[0]] + [x[:1].lower() + x[1:] for x in nm[1:]]) + ": not run in this run.", "M", "idle"])
    unresolved = 0
    for c, rs in sorted(cl.items(), key=lambda kv: (kv[0] == "real-regression", kv[0])):
        acc = sum(1 for r in rs if str(r.get("result", "")).startswith("accepted"))
        lab, txt = CLASS_TEXT.get(c, (c, "Classified by the heal step."))
        if c == "real-regression":
            for e in rgroups:
                rows.append([e["title"], f"Real regression: {pl(len(e['pages']), 'page')} {'fails' if len(e['pages']) == 1 else 'fail'}"
                             + (f", {e['meta'].split(' · ')[1]}" if e["meta"].count(" · ") > 1 else "") + ". " + e["rec_text"], e["effort"], "bad"])
            continue
        st = "ok" if acc == len(rs) else "run"
        unresolved += len(rs) - acc
        rows.append([f"{lab} ({len(rs)})", txt, "S", st])
    notrun = len(nrr)
    gate_done = done["gate"]
    if regs or gate["overall"] in ("FAIL",):
        tcls = "now"
    elif gate["rungs"] and gate["overall"] == "PASS":
        tcls = "done"
    elif gate["rungs"] or any(done[s] for s in ("after", "afterwalk", "journeys", "heal", "diff")):
        tcls = "wait"
    else:
        tcls = ""
    phases.append({"id": "test", "n": "Test", "cls": tcls, "time": phase_time(PHASES[3][2]),
                   "s": (pl(len(regs), "real problem") if regs else ("Passed" if tcls == "done" else ("Open items" if tcls else "Not started"))),
                   "title": "Test: new app against the old app",
                   "intro": "Most failures are test problems, not app problems. Those are repaired by the test side; real problems are listed for you.",
                   "facts": [[str(sum(1 for r in gate["rungs"] if r["verdict"].startswith("PASS"))), "checks pass"], [str(len(regs)), "real problem" if len(regs) == 1 else "real problems"],
                             [str(unresolved), "test rows being fixed"], [str(notrun), "not run yet"]],
                   "cols": ["Check", "Result and why", "Effort", "Status"], "rows": rows})
    # Go-live
    rows = []
    if P["present"] and not signed:
        rows.append(["Sign the plan", "Your name on the choices.", "S", "warn"])
    for e in rgroups:
        rows.append([e["title"], "A real problem the tests found. " + e["meta"].replace("Real regression · ", "").capitalize() + ".", e["effort"], "bad"])
    if nconf:
        rows.append([f"Confirm {pl(nconf, 'change')}", "One by one, under Upgrade.", "S", "warn"])
    if inv and (unknown_api or any(r["rung"] == "apis" and not r["verdict"].startswith("PASS") for r in gate["rungs"])):
        rows.append(["Test real APIs", f"In the test environment{', including the ' + str(len(unknown_api)) + ' unknown calls' if unknown_api else ''}.", "M", "idle"])
    rows.append(["Deploy to test", "Then a user test by the app team.", "M", "idle"])
    phases.append({"id": "golive", "n": "Go-live", "cls": "", "time": "", "s": "Not started", "title": "Go-live: what is left",
                   "intro": "Ready when the plan is signed, the real problems are fixed and the real APIs are tested.",
                   "facts": [[str(len(rows)), "steps left"]], "cols": ["Step", "What", "Effort", "Status"], "rows": rows})

    nb = len(regs)
    nn = len(open_visible)
    if nb:
        state = ("bad", f"Not ready yet. Testing found {pl(nb, 'real problem')}, {pl(nn, 'thing')} {'needs' if nn == 1 else 'need'} you.")
    elif stopped:
        state = ("bad", f"Stopped at {stopped[0]}. {pl(nn, 'thing')} {'needs' if nn == 1 else 'need'} you before the run goes on.")
    elif failed:
        state = ("bad", failed_say(*failed))
    elif nn:
        state = ("warn", f"Waiting for you. {pl(nn, 'thing')} {'needs' if nn == 1 else 'need'} you.")
    elif gate["overall"] == "PASS":
        state = ("ok", "Ready. Nothing is open.")
    else:
        lastdone = next((s for s in reversed(STEP_ORDER) if done[s]), None)
        state = ("idle", f"In progress. Last finished step: {lastdone}." if lastdone else "Not started.")
    run = running(work)
    if run and state[0] in ("idle", "ok"):
        state = ("run", f"Running now: {run['text']} ({run['step']}).")
    total = sum(per.values())
    cost = (rj(os.path.join(work, "run-cost.json")) or {}).get("usd")
    runname = os.path.basename(os.path.dirname(work)) if os.path.basename(work) == "work" else os.path.basename(work)
    # "60 min" alone read as nothing: say what it counts, and that a run still going has more to come
    fin = gate["overall"] == "PASS" and not run
    clock = run_clock(work, run, stopped)
    tlabel = clock_label(clock, fin) if clock else ((dur(total) + (" run time" if fin else " run time so far")) if total else "")
    sub = " · ".join(x for x in [versions, runname, tlabel, f"${cost:g}" if cost else ""] if x)
    if stopped:
        sub += f" · stopped at {stopped[0]}"
    elif failed:
        sub += f" · {failed[0]} failed"
    return {"title": f"{app_name(work)} upgrade", "sub": sub, "state": {"dot": state[0], "text": state[1]}, "planHash": P["hash"],
            "signed": list(signed) if signed else None, "phases": phases, "items": items, "running": run,
            "stopped": stopinfo, "failed": {"step": failed[0], "code": failed[1], "cmd": failed[2], "log": failed[3]} if failed else None}


# --live: poll the server's status (the minutes, count and tool of the running step, in place, only while it is the step this page shows) and stamp, reload on change from the stamp this page was served with and keep the scroll place; an open drawer holds the reload until it closes
LIVE_JS = """<script>window.UPG_LIVE=true;</script><script>
(function(){var k="cockpit-scroll",s=window.UPG_STAMP||null,due=false;
try{var y=sessionStorage.getItem(k);if(y!==null){sessionStorage.removeItem(k);window.scrollTo(0,+y);}}catch(e){}
function reload(){if(window.upgKeep)window.upgKeep();try{sessionStorage.setItem(k,String(window.scrollY));}catch(e){}location.reload();}
function set(n,t){document.querySelectorAll("[data-live-"+n+"]").forEach(function(e){if(e.textContent!==t)e.textContent=t;});}
function run(r){var p=document.getElementById("prog");if(!r||r.state==="idle"||!p||p.dataset.running!==r.step)return;
set("mins",r.mins?r.mins+" min":"less than a minute");set("count",r.count?" \u00b7 "+r.count:"");set("tool",r.tool?" \u00b7 now in "+r.tool:"");}
function ask(){fetch("status",{cache:"no-store"}).then(function(r){return r.json();}).then(run).catch(function(){});}ask();setInterval(ask,3000);
setInterval(function(){var dr=document.getElementById("drawer"),qo=document.querySelector("dialog.qdlg[open]");if(due){if((!dr||dr.hidden)&&!qo)reload();return;}
fetch("stamp",{cache:"no-store"}).then(function(r){return r.text();}).then(function(t){if(s===null)s=t;else if(t!==s){due=true;if((!dr||dr.hidden)&&!qo)reload();}}).catch(function(){});},3000);})();
(function(){var root=document.documentElement,names=function(){return document.querySelectorAll("input.byname");};
document.addEventListener("input",function(e){if(!e.target.matches("input.byname"))return;var v=e.target.value;
names().forEach(function(i){if(i!==e.target)i.value=v;});try{localStorage.setItem("upg-name",v.trim());}catch(_){}});
window.upgName=function(){try{return localStorage.getItem("upg-name")||"";}catch(_){return "";}};
names().forEach(function(i){i.value=window.upgName();});
// what an answer sends as its name: nothing (the server takes the Git name), or the typed one; null = asked for it, nothing to send yet
window.upgBy=function(box){if(!root.classList.contains("askname"))return {};var i=box.querySelector("input.byname"),v=i?i.value.trim():"";
if(!v&&i)i.focus();return v?{by:v}:null;};
window.upgSaid=function(r,box){if(r.ask){root.classList.add("askname");var i=box.querySelector("input.byname");if(i)i.focus();}return "Not saved: "+r.said;};
window.upgGone="Not saved: this page has lost its server. Answer in chat.";
var hint=function(s){document.querySelectorAll(".qhint").forEach(function(h){h.textContent=s;});};
var cards=document.querySelectorAll(".qcard button[data-choice]");
cards.forEach(function(b){b.addEventListener("click",function(){
var c=b.closest(".qcard"),m=c.querySelector("[data-qmsg]"),by=window.upgBy(c),on=function(v){c.querySelectorAll("button[data-choice]").forEach(function(x){x.disabled=!v;});};
if(!by){m.textContent="Type your name first; the answer is saved with it.";return;}
on(false);m.textContent="Saving...";
fetch("decide",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.assign({item:c.dataset.item,choice:b.dataset.choice},by))})
.then(function(r){return r.json();}).then(function(r){if(r.ok){c.classList.add("done");m.textContent=r.said+". The agent picks it up within 15 seconds.";setTimeout(function(){location.reload();},1200);}
else{on(true);m.textContent=window.upgSaid(r,c);}})
.catch(function(){on(true);m.textContent=window.upgGone;});});});
fetch("who",{cache:"no-store"}).then(function(r){return r.ok?r.json():{};}).then(function(w){if(w.ask)root.classList.add("askname");
cards.forEach(function(b){b.disabled=false;});hint("Saved into the run with your "+(w.ask?"":"Git ")+"name; the agent picks it up within 15 seconds.");})
.catch(function(){hint("This page has no server behind it, so it cannot save an answer. Answer in chat.");});})();
</script>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--standalone", action="store_true", help="wrap the page content in doctype, html, head and body (a file opened directly, for example on a phone)")
    ap.add_argument("--live", action="store_true", help="with --standalone: the page polls ./stamp and reloads when the run changes it (served by cockpitserve.py)")
    a = ap.parse_args()
    if not os.path.isdir(a.work):
        print(f"cockpitpage: no work folder {a.work}", file=sys.stderr)
        return 2
    import cockpitmatrix, cockpitprogress
    model = build_model(a.work)
    matrix = cockpitmatrix.build(a.work, model)
    page = cockpitmatrix.render(model, matrix, live=a.live, progress=cockpitprogress.section(a.work, a.live, matrix["brief"]["act"]))
    if a.standalone:
        page = '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n' + page.replace("<style>", "<style>", 1).replace("\n<div class=\"wrap\">", "\n</head><body>\n<div class=\"wrap\">", 1) + (LIVE_JS + f"<script>{cockpitprogress.LIVE_JS}</script>\n" if a.live else "") + "</body></html>\n"
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, a.out)
    print(f"cockpit: {a.out} ({len(matrix['rows'])} rows, {matrix['tiles']['you']} need you)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
