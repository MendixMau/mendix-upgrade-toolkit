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
Every "Needs you" row has a stable id (P-n, signoff, confirm:Dn, regression:<page>, judgment:<id>). The same items are returned by
build_model() for decisions.py, so the page buttons and the chat path share one list.

The page records decisions through the artifact db capability (claude.use("db"), claude.use("user")); with db null it is read only.
Output is page content only (title, style, markup, script), no doctype/html/head/body.
Exit: 0 written, 2 usage.
"""
import argparse, datetime, glob, html, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evidence  # noqa: E402  (what exactly sits behind a plan item)
import javaapi  # noqa: E402  (owner decision: the Java rewrite needs an explicit answer)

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


# cockpit plain decisions (owner review 2026-12-11): the class and owner sub-lines proposal.py writes before an item's evidence
QUESTION_CLASSES = ("FACT", "ASK", "PERSON")     # asked, in this order on the page
PLAIN_KEYS = ("ask", "act", "going_on", "we_do", "users_notice", "risk_plain", "catch", "later", "later_step", "plain")


def plain_of(sub):
    """The owner fields of one PROPOSAL.md item ({} for an item written before them): the texts, and `means` as
    [(answer key, label, meaning)] where the key is o<n> (the n-th option, the page's option key) or new (an answer of its own)."""
    if not sub.get("class"):
        return {}
    out = {k: sub.get(k, "") for k in PLAIN_KEYS}
    out["means"] = []
    for x in (sub.get("means") or "").split(" | "):
        m = re.match(r"^\[(o\d+|new)\] (.+?) = (.+)$", x.strip())
        if m:
            out["means"].append((m.group(1), m.group(2), m.group(3)))
    return out


AGENTISH = re.compile(r"^(?:agent|toolkit|claude|ai)\b", re.I)


def by_person(row):
    """A DECISIONS.md line a person answered (proposal.answers_handoff, by_hand): CONFIRMED, APPROVED or DECIDED, by a signer that is a
    name (not empty, -, agent or toolkit, nor "agent (...)"). Owner review C: FSM P-27 was answered (DECIDED) and still listed as open."""
    return bool(row) and len(row) > 5 and row[5].strip().upper() in ("CONFIRMED", "APPROVED", "DECIDED") \
        and row[4].strip().lower() not in ("", "-", "agent", "toolkit") and not AGENTISH.match(row[4].strip())


def by_agent(row):
    """A DECIDED or CONFIRMED line an agent wrote ("agent (lab run ...)"): the toolkit's assumption, never "your answer" (owner review 2)."""
    return bool(row) and len(row) > 5 and row[5].strip().upper() in ("CONFIRMED", "APPROVED", "DECIDED") and bool(AGENTISH.match(row[4].strip()))


# the stepcheck stop (stepcheck.py --fields: "Updating M to V breaks the model: n new error(s) (CE.. xn) ..."), in the owner's words; the
# raw question, codes and file names stay in its Details fold (owner review 2: "CE6087", "breaks the model")
AUTO_REPAIR = {"CE6087": "renamed design properties", "CE0463": "widget settings"}   # stepcheck.AUTO_REPAIR, in the owner's words
STEPCHECK_Q = re.compile(r"^Updating (\S+?)(?: to (\S+))? breaks the model: (\d+) new error")


def stepcheck_plain(i):
    m = STEPCHECK_Q.match(i.get("title") or "")
    if not m:
        return None
    mod, ver, n = m.group(1), m.group(2) or "its new version", int(m.group(3))
    codes = set(re.findall(r"\b(CE\d{4}) x\d+", i.get("title") or ""))
    if codes and codes <= set(AUTO_REPAIR):   # the build's own repair rows fix every new error: updating is the logical answer (owner review 3)
        return {"ask": f"Update {mod} and let the build repair it?", "rec": "accept",
                "going_on": f"The new version of {mod} ({ver}) needs {n} small change{'s' if n != 1 else ''} in your app "
                            f"({', '.join(sorted(AUTO_REPAIR[c] for c in codes))}). The build makes {'it' if n == 1 else 'them'} itself.",
                "we_do": f"Update {mod} to {ver}; the build makes the change and checks the app, so the plan's own version line holds.",
                "users_notice": "The look may shift slightly where the renamed settings are used; the page walk compares every page before go-live.",
                "act": f"Update {mod} and let the build repair it", "means": [],
                "labels": {"keep": f"Keep {mod} as it is", "accept": f"Update {mod} and let the build repair it",
                           "hand": "Stop, a developer looks first"},
                "says": {"keep": "No change now; modules that need the newer version wait.", "accept": "The build makes the change itself.",
                         "hand": "The run stays stopped; nothing else changes."}}
    return {"ask": f"Update {mod} now, or keep it for later?",
            "going_on": f"The new version of {mod} ({ver}) does not fit your app as it is: {n} part{'s' if n != 1 else ''} of the app "
                        f"would need a repair before the app builds again. Nothing has changed yet: the update was undone.",
            "we_do": f"Keep {mod} at the version you have now; the upgrade goes on without this update, and we report what needs the newer {mod}.",
            "users_notice": f"Nothing now. Keeping {mod} keeps today's look; updating it later may change the look slightly.",
            "act": f"Keep {mod} as it is", "means": [],
            "labels": {"keep": f"Keep {mod} as it is", "accept": f"Update {mod} and repair the app in the build",
                       "hand": "Stop, a developer looks first"},
            "says": {"keep": "The upgrade goes on with the version you have.", "accept": "The repair is part of the build step.",
                     "hand": "The run stays stopped; nothing else changes."}}


def subjects(i):
    """What an item is about: the widget packages its evidence names (by base name) and the modules ("module X"); for the page's
    one-line-per-decision list (owner review 3: only exact repeats are merged) and the person tasks a decided item waits for."""
    ev = (i.get("tech") or {}).get("evidence") or ""
    pk = re.findall(r"widgets/([\w.]+?)\.mpk", ev) + re.findall(r"([A-Za-z]\w*)\\?\.widget\b", ev)
    out = {"pkg:" + x.split(".")[-1].lower() for x in pk if x.lower() not in ("mendix", "com", "custom", "web")}
    return out | {"mod:" + x.lower() for x in re.findall(r"\bmodule (\w+)", ev)}


def decided_groups(model):
    """The "What we decided for you" lines: one per ASSUME_* plan item (only exact repeats of the same sentence share a line),
    minus those that go with an open question or wait for a person task (shown there). Returns (visible, invisible, {id: [items]}).
    One source for the lines and every "decided" count (brief, sign-off pop-up, terminal)."""
    its = [i for i in model["items"] if i.get("assume") and not i.get("later")]
    hosts = [i for i in model["items"] if i.get("cls") and not i.get("assume") and not i.get("later") and not i.get("decided")]
    goes = {}
    for i in list(its):
        h = next((h for h in hosts if subjects(h) & subjects(i)), None)
        if h:
            goes.setdefault(h["id"], []).append(i)
            its.remove(i)
    groups, seen = [], {}
    for i in its:
        k = (i.get("plain") or {}).get("we_do", "")
        if k and k in seen:
            seen[k].append(i)
        else:
            seen[k] = [i]
            groups.append(seen[k])
    vis = [g for g in groups if any(x["cls"] == "ASSUME_VISIBLE" for x in g)]
    return vis, [g for g in groups if g not in vis], goes


def decided_count(model):
    vis, inv, _g = decided_groups(model)
    return len(vis) + len(inv) + len(model.get("decided_extra") or [])


def open_list(model, answered=()):
    """The questions still open: the one list the page (Open questions), the chat (`decisions.py pending`) and the terminal brief
    (brief.py) all count (DV-13). answered: ids the ledger holds. A classed plan item that is no question (notq: decided, later, a
    person task that holds nothing) is never in it."""
    return [i for i in model["items"] if i["id"] not in answered and not i.get("decided") and i["kind"] != "confirmgroup"
            and not i.get("notq")]   # the group row is only a page heading; its changes are the items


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
            e = g[key] = {"key": key, "kind": kind, "note": note, "module": module, "pages": [], "ids": [], "ev": []}
            order.append(key)
        if page not in e["pages"]:
            e["pages"].append(page)
        e["ids"].append(i)
        e["ev"].append(ev)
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


# ---- app git log ----
def app_commits(work):
    app = os.path.join(os.path.dirname(work), "app")
    if not os.path.exists(os.path.join(app, ".git")):
        return []
    try:
        o = subprocess.run(["git", "-C", app, "log", "--reverse", "--format=%h|%s"], capture_output=True, text=True, timeout=30).stdout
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


# what a parked section means for the owner, by its title (the pipeline's own words stay in the Details fold); unknown titles fall back
PARKED_PLAIN = [
    (r"journeys are not all PASS on the OLD app", "Some test paths already fail on the old app",
     "A few of the user paths the tests follow do not work on today's app either, so they cannot show a difference.",
     "Let the agent repair or drop those test paths", "Accept: test without them"),
    (r"gate\.sh: open", "Some final checks are still open",
     "The final comparison of the old and the new app found differences nobody has judged yet: something that works on the old app "
     "and fails on the new one, and screens that changed.", "Let the agent fix the difference and show you the screens", "Accept them as they are"),
    (r"release_impact.*open rows", "Release-note lines still need a judgment",
     "Some lines in the release notes of the new versions have not been judged for your app yet.", "Let the agent judge them", "Accept them unjudged"),
    (r"NOT RUN by the pipeline", "Some checks must be done by hand",
     "A few checks cannot run automatically; someone has to do them once and note the result.", "Let the agent do them with you", "Skip them, with a reason"),
    (r"except kept modules", "A module was kept at its old version",
     "One module was not updated because its update may remove stored data. It stays as it is until that is checked.",
     "Let the agent check the data and update it", "Keep it at the old version"),
    (r"except held replays", "Some of your own changes were not carried over",
     "Some changes your team made inside a standard module could not be copied onto its new version automatically.",
     "Let the agent copy them over by hand", "Accept losing them"),
    (r"Smoke walk on the OLD app", "The quick click-through of the old app did not finish",
     "The first quick click-through of today's app did not complete, so it cannot be compared with the new app yet.",
     "Let the agent repair the click-through", "Accept: test without it"),
    (r"update-widgets would drop", "A widget setting would be lost",
     "Updating a widget would drop a setting saved on one of your screens.", "Update the module that ships the widget first", "Accept losing the setting"),
]


def parked_items(work):
    """The items Interview mode auto parked (parked/<step>.md, one per park marker), as page items: plain title and meaning
    (PARKED_PLAIN), two action buttons, the pipeline's own text in the Details fold. Counted with the open questions."""
    out, d = [], os.path.join(work, "parked")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        t = rd(os.path.join(d, f)) or ""
        chunks = re.split(r"^<!-- park exit \d+ step \w+ -->\s*$", t, flags=re.M)
        for n, c in enumerate(chunks, 1):
            title = next((x for x in re.findall(r"^## (.+?) \(exit \d+\)$", c, re.M) if not x.startswith("Decision")), "")
            if not title:
                continue
            hit = next((r for r in PARKED_PLAIN if re.search(r[0], title, re.I)), None)
            ask, go, fix, acc = (hit[1:] if hit else ("A check the run set aside", "The run met something it could not judge alone and went on "
                                                      "without it; the Details say what.", "Let the agent handle it", "Accept it as it is"))
            step = f[:-3]
            out.append({"id": f"park:{step}:{n}", "kind": "parked", "dot": "warn", "title": ask, "step": step, "hidden": True,
                        "meta": "Set aside while the run went on", "problem": go, "rec": "fix", "rec_text": fix,
                        "plain": {"ask": ask, "going_on": go, "we_do": fix + ".", "act": fix, "means": []},
                        "tech": {"evidence": re.sub(r"\s+", " ", c).strip()[:1200], "options": "", "recommendation": "", "kind": "set aside", "name": title},
                        "options": [{"key": "fix", "label": fix, "plain": fix, "causes": "The agent does it in its next round."},
                                    {"key": "accept", "label": acc, "plain": acc, "causes": "Recorded with your name."}]})
    return out


def stop_meta(body):
    """The lines nj_meta writes under a stop section's heading: owner, question, recommended, option (key|label|what it does).
    A section without them is owner "" and is read as before."""
    m = re.match(r"((?:(?:owner|question|recommended|why|option|writes): .*\n)+)\n?", body)
    out = {"owner": "", "question": "", "rec": "", "rec_text": "", "why": "", "options": [], "writes": [], "body": body}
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
        items.append(it)

    for e in rgroups:
        add({"id": f"regression:{e['key']}", "kind": "regression", "dot": "bad", "title": e["title"], "step": "diff",
             "meta": e["meta"], "problem": e["problem"], "tech": e["ids"],
             "rec": "fix", "rec_text": e["rec_text"],
             "options": [{"key": "fix", "label": "Fix the app", "causes": "The row stays open until the new app passes it."},
                         {"key": "accept", "label": "Accept the change as intended", "causes": "Recorded in regression-decisions.txt with your name and reason.",
                          "writes": [{"file": "regression-decisions.txt", "line": f"journey:act-{pg}.* accepted"} for pg in e["pages"]]},
                         {"key": "old-wrong", "label": "The old behaviour was wrong", "causes": "Recorded in regression-decisions.txt with your name and reason.",
                          "writes": [{"file": "regression-decisions.txt", "line": f"journey:act-{pg}.* old-behaviour-wrong"} for pg in e["pages"]]}]})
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
                    "regs": stop_regressions(secs), "repeats": stop_repeats(work, stopped[0], stopped[1]), "handoff": None}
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
                add({"id": f"stop:{stopped[0]}:{k}{sid}", "kind": "judgment", "asked": True, "dot": "bad", "title": mt["question"], "step": stopped[0],
                     "meta": f"The run stopped at {stopped[0]} (exit {code}) and waits for you",
                     "problem": short(mt["body"], 400), "rec": mt["rec"], "rec_text": mt["rec_text"], "norec_why": mt["why"],
                     "options": [dict({"key": o[0], "label": o[1], "causes": o[2]}, **({"writes": [{"file": w[1], "line": w[2]} for w in mt["writes"] if w[0] == o[0]]} if any(w[0] == o[0] for w in mt["writes"]) else {})) for o in mt["options"]]})
                sp = stepcheck_plain(items[-1])
                if sp:   # the owner's words on the card and its buttons; the item itself (ids, writes) is unchanged
                    it_ = items[-1]
                    for o in it_["options"]:
                        o["plain"], o["causes"] = sp["labels"].get(o["key"], o["label"]), sp["says"].get(o["key"], o["causes"])
                    if sp.get("rec"):
                        it_["rec"] = sp["rec"]
                    it_.update(plain=sp, tech={"evidence": it_["title"] + " " + mt["body"], "options": " | ".join(o["label"] for o in it_["options"]),
                                               "recommendation": mt["rec"], "kind": "run stop", "name": title})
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
    # parked items (Interview mode auto set them aside and went on): on the page in plain words, counted with the questions (owner review
    # 3: "6 parked items" pointed at a file in the work folder); only for a plan with owner wording, an older page keeps its card
    if any(x.get("sub", {}).get("class") for x in P["sec3"]):
        for x in parked_items(work):
            add(x)
    # P-n choices: pending in chat; on the page they belong to the sign-off row
    assumed = []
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
        cls = (it["sub"].get("class") or "").strip().upper()
        plo = plain_of(it["sub"])
        if plo:
            # the owner's words on the buttons; the label stays the option text DECISIONS.md records (the hand-off hold and
            # javaapi read it). An option the recommendation already covers (deduplicated above) takes the rec key.
            keys = {o["key"] for o in opts}
            opts[0]["plain"] = plo.get("act") or re.split(r"[;,.]", plo.get("we_do") or "")[0].strip() or "Take the recommendation"
            opts[0]["causes"] = plo.get("we_do", "")
            for n, (k, lab, say) in enumerate(plo["means"], 1):
                o = next((x for x in opts if x["key"] == (k if k in keys else "rec")), None) if k != "new" else None
                if o is None:
                    opts.append({"key": f"p{n}", "label": short(lab, 110), "causes": say, "plain": lab})
                elif o["key"] != "rec":
                    o["plain"], o["causes"] = lab, say
        for o in opts:
            o["writes"] = [{"decisions_md": {"id": pid, "name": it["name"], "kind": it["kind"], "option": o["label"]}}]
        is_assumed = bool(row and "ASSUMED" in (row[5] if len(row) > 5 else "")) or not row
        # owner decision: the Java rewrite always needs an explicit answer. A Java item whose line the sign-off wrote from the rewrite
        # recommendation (proposal.py accept_answers, javaapi.SIGNOFF_REASON) is not answered: it stays an open card, and the page's
        # answer writes a DECIDED "by NAME via page" line (decisions.py apply) that javaapi.py --approved takes
        jopen = (it["kind"].lower() == "java" and not last.get(pid) and bool(row) and len(row) > 3
                 and row[2].lower().startswith(javaapi.REWRITE_OPTION) and row[3].lower().startswith(javaapi.SIGNOFF_REASON))
        # an item the sign-off accepted at its recommendation is answered (cold test WM1: seven module cards stayed in
        # Blocked on you while DECISIONS.md held them CONFIRMED with the sign-off)
        if not jopen and not last.get(pid) and signed and row and len(row) > 5 and row[5] in ("CONFIRMED", "DECIDED"):
            last[pid] = {"item": pid, "choice": row[2], "by": row[4], "via": "sign-off"}
        if plo and not jopen and not last.get(pid) and by_person(row):
            last[pid] = {"item": pid, "choice": row[2], "by": row[4], "via": "DECISIONS.md"}
        agent_ans = row[2] if plo and not last.get(pid) and by_agent(row) else None
        if plo and last.get(pid) and AGENTISH.match(str(last[pid].get("by") or "")):
            agent_ans = last.pop(pid).get("choice")   # an agent's answer in the ledger: assumed by the toolkit, for the owner to confirm
        if is_assumed and not last.get(pid):
            assumed.append(pid)
        need = ""
        if jopen:
            java_open.add(pid)
            need = ("Needs your explicit answer: the plan was signed without answering this item, and signing alone does not approve "
                    "the Java rewrite. ")
        items.append({"id": pid, "kind": "plan-choice", "hidden": not jopen, "dot": "warn", "title": f"{it['name']} ({it['kind']})", "step": "propose",
                      "meta": "Plan choice" + (": needs your explicit answer" if jopen else ""), "problem": need + short(it["sub"].get("evidence", ""), 260),
                      "rec": "rec", "rec_text": need + short(rec_txt, 320),
                      "options": opts, "decided": last.get(pid), "assumed": is_assumed,
                      "unattended": bool(row and len(row) > 5 and "ASSUMED (unattended)" in row[5]),   # nobody was asked: listed for review, no card (issue 11 item 4) "effort": effort_of(rec_txt),
                      "evidence": evidence.for_item(work, it["name"], it["kind"])})
        if plo:
            # a classed item: ASK, FACT and PERSON are questions even in an unattended run (the unattended answer is the preselect, and
            # the convert holds on a hand-off anyway); ASSUME_* is decided for the owner, listed, never a question (one count, DV-13)
            # not a question (notq): decided (ASSUME), later (contradicts the module plan), or a person task that holds nothing (no
            # hand-off waits, or an agent already answered it: it is listed for confirmation)
            holds = bool(re.search(r"hand to a named person", rec_txt, re.I)) and not agent_ans
            notq = cls.startswith("ASSUME") or bool(plo.get("later")) or cls == "PERSON"   # a person task is listed for a person (review 3)
            items[-1].update(cls=cls, plain=plo, assume=cls.startswith("ASSUME") and not plo.get("later"), notq=notq, later=plo.get("later") or "",
                             agent_answer=agent_ans, holds=holds, unattended=False,
                             tech={"evidence": it["sub"].get("evidence", ""), "options": it["sub"].get("options", ""),
                                   "recommendation": rec_txt, "kind": it["kind"], "name": it["name"]})
    model_people = [{"title": x.get("text", ""), "plain": plain_of(x["sub"]), "detail": x["sub"].get("note", "")}
                    for x in P["sec4"] if plain_of(x.get("sub") or {})]
    plan_signed = bool(signed)
    if P["present"] and not plan_signed:
        # The list and the count are ONE source (DV-13): every decision the agent recorded in AGENT-DECISIONS.md (one per Dn) plus the plan
        # choices in PROPOSAL.md / DECISIONS.md that nobody answered; with step records, the steps whose approval is assumed. n is len(list).
        by_id = {i["id"]: i for i in items}
        if recs is None:
            arows = [{"id": k, "text": short(" ".join(x for x in (d["title"], d["choice"]) if x), 140)} for k, d in AD.items()]
            for pid in assumed:
                it_ = by_id.get(pid) or {}
                if it_.get("plain") and not it_.get("assume"):
                    continue   # asked, later or a person task: not "assumed by the agent"
                if it_.get("plain"):   # a classed item in the owner's words, without its id and row labels (rule 3)
                    arows.append({"id": pid, "plain": True, "text": short(it_["plain"].get("we_do") or it_["plain"].get("ask") or pid, 140)})
                    continue
                arows.append({"id": pid, "text": short(" ".join(x for x in ((it_.get("title") or pid) + ":", (it_.get("options") or [{}])[0].get("label")) if x), 140)})
        else:
            arows = [{"id": r["id"], "text": short(r.get("title") or r["id"], 140)} if not (by_id.get(r.get("alias")) or {}).get("plain") else
                     {"id": r["id"], "plain": True, "alias": r["alias"], "text": short(by_id[r["alias"]]["plain"].get("we_do") or by_id[r["alias"]]["plain"].get("ask") or r["id"], 140)}
                     for r in recs if (r.get("approval") or {}).get("state") == "assumed"
                     and ((by_id.get(r.get("alias")) or {}).get("assume") or not (by_id.get(r.get("alias")) or {}).get("plain"))
                     and not (P["sec3"] and any(x.get("sub", {}).get("class") for x in P["sec3"]) and (r.get("topic") or "").startswith("person:"))]   # a classed plan item's step in the owner's words (rule 3); only the decided ones
        n = len(arows)
        add({"id": "signoff", "kind": "signoff", "dot": "warn", "title": "Sign the plan",
             "meta": f"{pl(n, 'choice')} {'was' if n == 1 else 'were'} assumed by the agent" if n else "Nothing changes in the app before you approve",
             "step": "propose", "problem": "Nothing changes in the app before you approve the plan. Review it under Plan. To change one choice first, answer its question or say so in chat (decisions.py pending lists them).",
             "rec": "sign", "rec_text": "", "options": [{"key": "sign", "label": "Approve and continue"}], "plan_hash": P["hash"], "assumed_rows": arows})
    visible = [i for i in items if not i.get("hidden")]
    open_visible = [i for i in visible if not (i.get("decided") and i["kind"] != "signoff") and i.get("open", 1)]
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
    tlabel = (dur(total) + (" run time" if gate["overall"] == "PASS" and not run else " run time so far")) if total else ""
    sub = " · ".join(x for x in [versions, runname, tlabel, f"${cost:g}" if cost else ""] if x)
    if stopped:
        sub += f" · stopped at {stopped[0]}"
    elif failed:
        sub += f" · {failed[0]} failed"
    model = {"title": f"{app_name(work)} upgrade", "sub": sub, "state": {"dot": state[0], "text": state[1]}, "planHash": P["hash"],
            "signed": list(signed) if signed else None, "phases": phases, "items": items, "running": run,
            "stopped": stopinfo, "failed": {"step": failed[0], "code": failed[1], "cmd": failed[2], "log": failed[3]} if failed else None,
            "people": model_people,
            # the module updates of section 2 by module, for a person task that a module update waits for (owner review 3: encryption keys)
            "plan_updates": {m.group(1).lower(): f"{m.group(1)} {m.group(2)} to {m.group(3)}" for x in P["sec2"]
                             for m in [re.match(r"module update (\S+) (\S+) -> (\S+)", x.get("text", ""))] if m},
            # what was decided for the owner beyond the classed plan items (routine steps the agent took): listed with them, one count
            "decided_extra": [r for r in ((next((i for i in items if i["kind"] == "signoff"), {}) or {}).get("assumed_rows") or [])
                              if not r.get("plain") and not str(r.get("id", "")).startswith("P-")] if any(i.get("cls") for i in items) else []}
    if model["decided_extra"] or any(i.get("cls") for i in items):   # the sign-off's count is the decided lines (owner review 3: 19 vs 22)
        n_ = decided_count(model)
        for so_ in [i for i in items if i["kind"] == "signoff"]:
            so_["meta"] = f"{pl(n_, 'decision')} made for you, listed under What we decided for you" if n_ else so_["meta"]
    return model


# --live: poll the server's status (the "Running now" bar, in place) and stamp, reload on change and keep the scroll place; an open drawer holds the reload until it closes
LIVE_JS = """<script>window.UPG_LIVE=true;</script><script>
(function(){var k="cockpit-scroll",s=null,due=false;
try{var y=sessionStorage.getItem(k);if(y!==null){sessionStorage.removeItem(k);window.scrollTo(0,+y);}}catch(e){}
function reload(){try{sessionStorage.setItem(k,String(window.scrollY));}catch(e){}location.reload();}
function run(r){var b=document.getElementById("nowrun");if(!b)return;if(!r||r.state==="idle"){b.hidden=true;return;}
var w=[r.mins?r.mins+" min":"just started"];if(r.tool)w.push("now in "+r.tool);if(r.said)w.push(r.said);
b.querySelector("b").textContent="Running now: "+r.text+" ("+r.step+")";b.querySelector("small").textContent=w.join(" \u00b7 ");b.hidden=false;}
setInterval(function(){fetch("status",{cache:"no-store"}).then(function(r){return r.json();}).then(run).catch(function(){});},3000);
setInterval(function(){var dr=document.getElementById("drawer"),qo=document.querySelector("dialog.qdlg[open]");if(due){if((!dr||dr.hidden)&&!qo)reload();return;}
fetch("stamp",{cache:"no-store"}).then(function(r){return r.text();}).then(function(t){if(s===null)s=t;else if(t!==s){due=true;if((!dr||dr.hidden)&&!qo)reload();}}).catch(function(){});},3000);})();
(function(){document.querySelectorAll(".resolve").forEach(function(r){r.addEventListener("click",function(){var d=document.getElementById(r.dataset.q);if(d&&d.showModal&&!d.open)d.showModal();});});
document.querySelectorAll(".qclose").forEach(function(c){c.addEventListener("click",function(){c.closest("dialog").close();});});
document.querySelectorAll(".qcard button[data-choice]").forEach(function(b){b.disabled=false;b.addEventListener("click",function(){
var c=b.closest(".qcard"),m=c.querySelector("[data-qmsg]");c.querySelectorAll("button[data-choice]").forEach(function(x){x.disabled=true;});m.textContent="Saving...";
fetch("decide",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({item:c.dataset.item,choice:b.dataset.choice})})
.then(function(r){return r.json();}).then(function(r){if(r.ok){c.classList.add("done");m.textContent=r.said+". The agent picks it up within 15 seconds.";setTimeout(function(){location.reload();},1200);}
else{c.querySelectorAll("button[data-choice]").forEach(function(x){x.disabled=false;});m.textContent="Not saved: "+r.said;}})
.catch(function(e){c.querySelectorAll("button[data-choice]").forEach(function(x){x.disabled=false;});m.textContent="Not saved: "+e;});});});
document.querySelectorAll(".qhint").forEach(function(h){h.textContent="Saved into the run with your Git name; the agent picks it up within 15 seconds.";});})();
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
    import cockpitmatrix
    model = build_model(a.work)
    matrix = cockpitmatrix.build(a.work, model)
    page = cockpitmatrix.render(model, matrix)
    if a.standalone:
        page = '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n' + page.replace("<style>", "<style>", 1).replace("\n<div class=\"wrap\">", "\n</head><body>\n<div class=\"wrap\">", 1) + (LIVE_JS if a.live else "") + "</body></html>\n"
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, a.out)
    print(f"cockpit: {a.out} ({len(matrix['rows'])} rows, {matrix['tiles']['you']} need you)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
