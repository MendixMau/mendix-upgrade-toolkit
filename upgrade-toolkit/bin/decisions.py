#!/usr/bin/env python3
"""decisions.py: the single decision ledger of an upgrade run, <work>/decisions.json (a list of rows, history kept).

  decisions.py add     --work W --item ID --choice KEY --by NAME --source chat|page [--reason TEXT]
  decisions.py import  --work W --json FILE [--names FILE]
  decisions.py apply   --work W
  decisions.py pending --work W [--json]
  decisions.py summary --work W          the plan in plain words, to show before a person signs in chat
  decisions.py add     --work W --item signoff --choice sign --by NAME --source chat --plan CODE --said "WORDS THE PERSON TYPED"

Row: {item, choice, by, at, source: page|chat, reason?, plan_hash? (sign-off only), said?, shown? (sign-off in chat only)}. The last row per item wins; older rows stay.
An answer on an item that is no longer open but was answered before (a stop the chat answer already closed while the page still
showed it, TCR-15) is not "unknown": the same choice is kept as a confirmation row (confirms, consumed), another one is refused
with who answered first. One other choice is taken: a person's "fix" (or "repair") on an accepted regression or data row takes the accept back;
apply removes its lines and the next final check shows the regression again.
Two paths write the same ledger: the cockpit page buttons (the orchestrating session exports the artifact db and runs `import`;
rows are source page) and the chat ("approve batch 1": the session runs `add --source chat`). Item ids and options come from
cockpitpage.build_model(), the same list the page shows (`pending` prints it). An accept of a data row needs its full id
(data:<check>.<hash>): the hash says which values the person saw. A "fix" may name it as data:<check>.

apply turns the ledger into what the pipeline already reads, every line ending in "by NAME via page|chat: reason" and tagged
[item:ID] so a rerun replaces it instead of adding it again (idempotent):
  - an option's "writes": {file, line} lines into approved.txt, allow.txt, log-allow.txt, shot-accept.txt, regression-decisions.txt,
    rejected-changes.txt, ... in W;  {decisions_md: ...} replaces the P-n line of DECISIONS.md (the module plan answers);
  - the sign-off: PROPOSAL.md section 6 gets `Signed-off: NAME date`;
  - a "send" answer on the learnings card (learnings:<hash>) runs submit-learnings.sh on <work>/learnings once (send_learnings).

SIGN-OFF RULE. Only the person signs; the agent records it. Two ways, both tied to the plan the person saw (its hash, and in chat also its text; a changed plan
clears the sign-off):
  - the cockpit page: `import` carries the row from the page's signoffs collection. A row whose name is still an opaque viewer id
    (u_...) is not written: give import --names FILE ({"u_...": "Name"}).
  - the chat (owner decision): show `summary`, then the person types "I sign, NAME". `add --item signoff` refuses (exit 2) without the
    plan code the summary ends with, without the person's own words (--said: only the name, "I sign" and words like "yes" or "the plan";
    "go ahead" is no signature), in an unattended or auto run, and while a question that needs a person's own answer is open. A chat row
    never comes in through import.
apply writes the `Signed-off:` line from such a row only, with that row's name.

STEPS. A row whose item is a step id (S-n), or the P-n alias of a step in <work>/steps.jsonl, also writes that step's approval
through steps.py (the same person, the same source): choice approve or reject for a step id, any option key of the item for a
P-n (approved). The ledger row wins over an older approval and never over a newer one; running import again adds nothing.
A sign-off is never a step approval here: proposal.py approves the steps that nobody answered on its own.

Exit: 0 ok, 2 usage or refused input.
"""
import argparse, contextlib, datetime, fnmatch, hashlib, io, json, os, re, subprocess, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cockpitpage  # noqa: E402
import javaapi  # noqa: E402  the Java rewrite needs an explicit answer
import regaccept  # noqa: E402  the file an accepted regression is written to
import planloss  # noqa: E402  approvals that follow the answer on linked module updates
import signer  # noqa: E402  who counts as a person (one rule, also for cockpitserve.py and targetpick.py)
import steps  # noqa: E402  step records: a ledger row for a step writes that step's approval

LEDGER = "decisions.json"
BIN = os.path.dirname(os.path.abspath(__file__))


def die(msg, code=2):
    print(f"decisions: {msg}", file=sys.stderr)
    sys.exit(code)


def load(work):
    p = os.path.join(work, LEDGER)
    try:
        d = json.load(open(p, encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError:
        die(f"{p} is not valid JSON", 2)
    if not isinstance(d, list):
        die(f"{p} must be a list", 2)
    return d


def save(work, rows):
    p = os.path.join(work, LEDGER)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, p)


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


PERSON_FILES = ("approved.txt", "accept-unsaved.txt", "accept-drop.txt", "regression-decisions.txt")   # stored data, or the app's own changes, that go for good; something that worked and does not any more


def person_only(it, choice):
    """Only a person may give this answer: the stop says so (signer: person, or the option's key), or the option writes one of PERSON_FILES."""
    opt = next((o for o in it.get("options") or [] if o["key"] == choice), {})
    return "person" == it.get("signer") or choice in str(it.get("signer") or "").split(",") or any(w.get("file") in PERSON_FILES for w in opt.get("writes") or [])


def lastmap(rows):
    out = {}
    for r in rows:
        if r.get("refused"):   # an answer apply refused: the question is still open
            continue
        if r.get("item") and r["item"] != "signoff":
            if r.get("consumed"):
                out.pop(r["item"], None)   # a stop's answer the run already acted on: the next stop with the same id is a new question
            else:
                out[r["item"]] = r
    return out


def answered_before(rows, item):
    """The last real answer of an item (consumed or not; a confirmation row never counts), else None."""
    return next((r for r in reversed(rows) if r.get("item") == item and not r.get("confirms")), None)


ACCEPT_FILES = (regaccept.FILE, "allow.txt")   # what accepting a regression writes
ACCEPTS = ("accept", "old", "old-wrong")


def when(at):
    """A ledger or page time as a number to compare, or None when it is missing or unreadable."""
    try:
        t = datetime.datetime.fromisoformat(str(at).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).timestamp()


def family(item):
    """A regression or data card without the hash of its failures: "fix" stands for the whole card (cockpitpage.py)."""
    return re.sub(r"\.[0-9a-f]{8}$", "", item) if str(item).startswith(("regression:", "data:")) else item


def later(at, p):
    """Is a page click (at) later than the answer p? A chat answer is stored in whole seconds: in the same second the chat answer stands."""
    t, last = when(at), when(p.get("at"))
    return t is not None and (last is None or (int(t) if p.get("source") == "chat" else t) > last)


def person_row(r):
    return signer.is_person(r.get("by"), r.get("source"))


def quote(r):
    return f"'{r.get('choice')}' by {r.get('by')} via {r.get('source')} ({r.get('at')})"


def agent_after_person(rows, item, by, source):
    """Why an agent's answer does not count, or "": it never replaces a person's answer that still stands."""
    p = next((r for r in reversed(rows) if r.get("item") == item and not r.get("confirms") and not r.get("refused") and person_row(r)), None)
    return f"a person answered, {quote(p)}, and an agent never replaces that" if p and not p.get("consumed") and not signer.is_person(by, source) else ""


def older_answer(rows, item, at, by):
    """Why an answer from the page's export does not count, or "": the export holds every click ever made, and one that is not later than
    the last real answer never replaces it; without a usable time it never beats a person's. A person's click is compared with the last
    answer of a person only: an agent's answer never beats it, whatever the time."""
    why = agent_after_person(rows, item, by, "page")
    if why:
        return why
    person = signer.is_person(by, "page")
    p = next((r for r in reversed(rows) if (r.get("item") == item or r.get("choice") == "fix" and family(r.get("item")) == family(item))
              and not r.get("confirms") and not r.get("refused") and (not person or person_row(r))), None)
    if not p or later(at, p):
        return ""
    if when(at) is None:
        return f"it has no usable time, and the last answer is {quote(p)}" if person_row(p) else ""
    if when(p.get("at")) is not None and int(when(at)) == int(when(p.get("at"))) and p.get("source") == "chat":
        return f"given in the same second as the answer in chat, {quote(p)}: the chat answer stands"
    return f"not later than the last answer, {quote(p)}"


def replaced_agent(w, rows, item, it, choice, by, source, keep=None):
    """What to say when a person's answer replaces an agent's, with what the run already did on the agent's answer; else ""."""
    p = answered_before(rows, item)
    if not p or p.get("refused") or person_row(p) or not signer.is_person(by, source):
        return ""
    since, done, step = when(p.get("at")) or 0, "", ""
    if p.get("consumed"):
        step = (item.split(":") + [""])[1] if item.startswith("stop:") else ""
        done = "the run already went on with the agent's answer"
    elif (it or {}).get("kind") == "plan-choice":
        names = {n.strip() for o in it["options"] for wr in o.get("writes") or [] if "decisions_md" in wr
                 for n in wr["decisions_md"]["name"].rpartition(": ")[2].split(",")}
        log = cockpitpage.app_commits(w, "%ct")
        made = [s for t, s in log if int(t) > since and re.match(r"step: (\S+) ", s) and s.split()[1] in names]
        mark = next((s for s in ("convert", "update") if os.path.exists(os.path.join(w, "state", s + ".done")) and os.path.getmtime(os.path.join(w, "state", s + ".done")) >= since + 1), "")   # an answer is stored in whole seconds
        if made:   # an update made before the conversion belongs to the convert step
            subj = [s for _, s in log]
            step = "convert" if any(s.startswith("convert ") for s in subj[subj.index(made[0]):]) else "update"
            done = "the update was already made (" + ", ".join(" ".join(s.split()[1:3]) for s in made) + ")"
        elif mark:
            step = mark
            done = f"the {mark} step already ran with the agent's answer"
    return f"{item}: replaces the agent's answer {quote(p)}" + ("" if not done else f"; {done}, and this answer is the same" if (choice, keep) == (p.get("choice"), p.get("keep")) else
        f". ATTENTION: {done}; this answer alone does not change the app. If the app must follow it, tag a backup first "
        f"(git tag backup/<name>), then rewind the app to before the {step or 'same'} step and rerun{' --from ' + step if step else ' that step'}")


def fix_beats_older_accept(w, rows, items):
    """The stop and the card write the same line. A person's "fix" on an open card removes the lines an older answer elsewhere wrote for it."""
    n, last = 0, lastmap(rows)
    pos = lambda r: (when(r.get("at")) or 0, next(i for i, x in enumerate(rows) if x is r))
    for item, it in items.items():
        r = last.get(item)
        if it["kind"] not in ("regression", "data") or not r or r.get("choice") != "fix" or not signer.is_person(r.get("by"), r.get("source")):
            continue
        mine = {(wr["file"], wr["line"]) for o in it["options"] for wr in o.get("writes") or []}
        for f in ACCEPT_FILES:
            p = os.path.join(w, f)
            old = read_lines(p) or []
            drop = []
            for x in old:
                t = regaccept.TAG.search(x)
                a = answered_before(rows, t.group(1)) if t else None
                if a and (f, x.partition(" # ")[0]) in mine and pos(a) < pos(r):
                    drop.append(x)
            for tag in {regaccept.TAG.search(x).group(0) for x in drop}:
                n += set_tagged(p, tag, *[x for x in old if tag in x and x not in drop])
    return n


def still_covers(pats, lines):
    """The allow.txt lines that still accept one of the rows whose own accept lines (pats) were removed."""
    out = []
    for pat in pats:
        check, _, det = pat.partition(" ")
        det, pin = regaccept.unpin(det)
        det = re.sub(r"\[([*?\[])\]", r"\1", det)
        for x in lines:
            c, _, d = x.partition(" # ")[0].strip().partition(" ")
            d, other = regaccept.unpin(d.strip())
            if other and other != pin:   # accepts other values
                continue
            if x.strip() and not x.startswith("#") and x not in out and fnmatch.fnmatch(check, c) and (not d.strip() or fnmatch.fnmatch(det, d.strip())):
                out.append(x)
    return out


def takes_back(w, p, item, choice, by, source, at=None):
    """A person's "fix" after this item's accept (p) of a regression that is closed by it now. `at`: when a page answer was given, so an
    older click in the page's export, or one without a usable time, never undoes a newer accept."""
    return (choice in ("fix", "repair") and p.get("choice") in ACCEPTS and signer.is_person(by, source) and (at is None or later(at, p))
            and any(f"[item:{item}]" in x for f in ACCEPT_FILES for x in read_lines(os.path.join(w, f)) or []))


def take_back(w, rows):
    """Do every take-back once: remove the item's accept lines, and the same accept given through another question (the card and the stop
    write the same line); that other answer is consumed, so it is not written back. Returns (file changes, notes)."""
    n, notes = 0, []
    for r in rows:
        if not r.get("takes_back") or r.get("done"):
            continue
        others, still = set(), []
        for f in ACCEPT_FILES:
            p = os.path.join(w, f)
            old = read_lines(p) or []
            pats = {x.partition(" # ")[0] for x in old if f"[item:{r['item']}]" in x}
            gone = [x for x in old if x.partition(" # ")[0] in pats and (regaccept.TAG.search(x) or [""])[0]]
            others |= {regaccept.TAG.search(x).group(1) for x in gone} - {r["item"]}
            for tag in {regaccept.TAG.search(x).group(0) for x in gone}:
                n += set_tagged(p, tag, *[x for x in old if tag in x and x not in gone])
            if f == "allow.txt":
                still = still_covers(pats, [x for x in old if x not in gone])
        r["done"] = True
        r["consumed"] = r["item"].startswith("stop:")
        for x in rows:
            if x.get("item") in others and x.get("choice") in ACCEPTS:
                x["consumed"] = True
        for x in still:
            notes.append(f"{r['item']}: this line in allow.txt still accepts the same row, remove it too: {x[:200]}")
        notes.append(f"{r['item']}: accept taken back by {r['by']}; its lines are removed, the next final check shows the regression again")
    return n, notes


def late_answer(rows, item, choice, by, source, w=None, at=None, reason=None):
    """TCR-15: an answer on an item that is no longer open (the stop closed: the agent recorded it from chat and the run resumed)
    while the page still showed it. The same choice is kept as a confirmation row (consumed, so it re-asks and re-writes nothing);
    another choice is refused, naming who answered first. Returns (row or None, message), or None when the item was never answered."""
    p = answered_before(rows, item)
    if not p:
        return None
    first = f"{item} was already answered by {p.get('by')} via {p.get('source')} ({p.get('choice')}, {p.get('at')}) and that stop is closed"
    if w and takes_back(w, p, item, choice, by, source, at):
        row = {"item": item, "choice": choice, "by": clean(by), "at": at if when(at) is not None else now(), "source": source, "takes_back": True,
               **({"reason": clean(str(reason))[:200]} if reason else {}), **({"q": p["q"]} if p.get("q") else {})}
        return row, f"{item} = {choice} by {clean(by)} via {source}: takes back the accept by {p.get('by')}; run apply, then the diff step"
    if p.get("takes_back") and choice in ACCEPTS:
        return None, f"not saved: {p.get('by')} took the accept of {item} back ({p.get('at')}) and the final check has not run since: run the diff step first, then answer the question it asks"
    if choice != p.get("choice"):
        went = " (the run already went on with the agent's answer)" if signer.is_person(by, source) and not person_row(p) else ""
        same = ", in the same second" if when(at) is not None and when(p.get("at")) is not None and int(when(at)) == int(when(p.get("at"))) else ""
        return None, f"not saved: {first}; your answer '{choice}'{f' ({at}{same})' if same else ''} differs, ask the agent to change it{went}"
    row = {"item": item, "choice": choice, "by": clean(by), "at": at if when(at) is not None else now(), "source": source, "consumed": True, "confirms": True}
    return row, f"{first}; your answer is the same and is kept as a confirmation"


def clean(s):
    return " ".join(str(s).split())


STEP_CHOICES = ("approve", "reject")


def sid_of(w, ref):
    """The S-n id of a step id or P-n alias in this run's steps.jsonl, else None."""
    return steps.resolve(w, ref) if os.path.exists(steps.path_of(w)) else None


def step_item(w, item, choice):
    """The S-n id when `item` is a step id (or alias) and `choice` is approve or reject, else None."""
    sid = sid_of(w, item)
    return sid if sid and choice in STEP_CHOICES else None


def sync_steps(w, rows):
    """Write the approval of every step that the last ledger row of an item names; skip what is already written."""
    n = 0
    for item, r in sorted(lastmap(rows).items()):
        sid = sid_of(w, item)
        if not sid:
            continue
        state = "rejected" if r.get("choice") == "reject" else "approved"
        cur = steps.approval_of(w, sid)
        if cur and cur.get("ledger_at") == r["at"] and cur["state"] == state:
            continue
        if cur and cur["state"] != "assumed" and signer.is_name(cur.get("by")) and not person_row(r):
            continue   # an agent's answer never replaces a person's, also not a later one (#406)
        # by name alone: a person's approval can stand there from the sign-off or DECISIONS.md, not only from chat or page
        if cur and cur["state"] != "assumed" and (signer.is_name(cur.get("by")) or not person_row(r)) and r["at"] < (cur.get("ledger_at") or cur["at"]):
            continue   # a newer answer from another route stays; an assumption never does, nor an agent's against a person's
        steps.set_approval(w, sid, state, r["by"], r["source"], ledger_at=r["at"], item=item, **({"reason": r["reason"]} if r.get("reason") else {}))
        n += 1
    return n


def data_id(w, model, item):
    """The full id behind data:<check>: the row's open question, or else the last one answered for it. For a "fix"; an accept with it is refused (cmd_add)."""
    ids = [i["id"] for i in model["items"] if i["kind"] == "data" and i["tech"] == [item]]
    if not ids:
        ids = [r["item"] for r in load(w) if family(r.get("item")) == regaccept.data_family(item[len("data:"):]) and r["item"] != family(r["item"])][-1:]
    return ids[0] if len(ids) == 1 else item


NO_NAME = set("hereby plan upgrade not nothing never if unless when but except".split())   # no person's name holds one of these, nor a digit
NO_NAME_ALONE = NO_NAME | set("yes ok okay the this and go no ahead sure fine good approved agreed i sign".split())   # "Ok Min" is a name, "go ahead" is not
SIGN_WORDS = set("yes ok okay hereby the this upgrade plan and".split())   # what may stand beside "I sign" and the name


def words(s):
    return re.findall(r"\w+", unicodedata.normalize("NFKC", str(s or "")).casefold())


def signs(by, said):
    """Are these typed words a signature of `by`? The whole name, "I sign", and nothing that could be a condition or a question."""
    name, left = words(by), words(said)
    if not name or NO_NAME & set(name) or NO_NAME_ALONE >= set(name) or re.search(r"\d", str(by)):
        return False
    bare = "".join(c for c in unicodedata.normalize("NFC", str(said)) if c == "\ufe0f" or unicodedata.category(c)[0] != "M")   # the vowel signs of Hindi, Thai and others are letters here
    if re.search(r"[^\w\s.,;:!·()'\"`´‘’“”‐-―-]", bare):   # a question mark in any script, an emoji
        return False
    for part in (name, ["i", "sign"]):
        i = next((n for n in range(len(left)) if left[n:n + len(part)] == part), None)
        if i is None and part[0] == "i" and left[:3] == ["i", ",", "sign"]:   # "I, NAME, sign"
            left[:3] = [","]
            continue
        if i is None:
            return False
        left[i:i + len(part)] = [","]   # a mark, so that words around it never join
    return all(x in SIGN_WORDS or x == "," for x in left)


def alone(w):
    """The interview mode when nobody is in the chat (unattended or auto), else "". The same two places upgrade-pipeline.sh reads."""
    line = next((m.group(1) for x in read_lines(os.path.join(w, "interview-mode.txt")) or [] for m in [re.match(r"(?i)^Interview mode:\s*(unattended|auto)", x)] if m), "")
    env = os.environ.get("UPG_INTERVIEW_MODE", "")
    return (line or (env if env in ("unattended", "auto") else "")).lower()


def plan_questions(w, model):
    """(own, rest, given): the open plan questions that need a person's own answer, those that signing answers with their
    recommendation, and those answered already, each as (item, answer in full, who)."""
    own, rest, given = [], [], []
    last, md = lastmap(load(w)), cockpitpage.parse_decisions_md(cockpitpage.rd(os.path.join(w, "DECISIONS.md")))
    still = {i["id"] for i in open_items(w, model)}
    for i in model["items"]:
        if i["kind"] != "plan-choice":
            continue
        rewrite = bool(i["options"]) and i["options"][0]["label"].lower().startswith(javaapi.REWRITE_OPTION)   # the Java rewrite: always an explicit answer
        row = md.get(i["id"]) or []
        if i["id"] in still and (not i.get("hidden") or (i.get("assumed") and (i.get("nowait") or rewrite))):
            own.append(i)
        elif i["id"] in last and i["id"] not in still:
            r = last[i["id"]]
            given.append((i, next((o["label"] for o in i["options"] if o["key"] == r.get("choice")), str(r.get("choice"))), str(r.get("by"))))
        elif len(row) > 5 and not i.get("assumed"):   # DECISIONS.md holds the answer
            given.append((i, row[2], row[4] if row[4] not in ("", "-") else "DECISIONS.md, no name"))
        else:
            rest.append(i)
    return own, rest, given


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


def plan_shown(P, model):
    """A hash over what the person signs: the plan inputs and every item of sections 2, 3 and 4 as written (not the answer lines, which the toolkit fills in)."""
    return digest([model["planHash"], P["title"]] + [[i["text"], {k: v for k, v in i["sub"].items() if k != "answer"}] for k in ("sec2", "sec3", "sec4") for i in P[k]])


def plan_code(w, P, model):
    """The code the summary ends with: the plan as shown and the answers given so far. "" without a plan to sign."""
    if not model["planHash"]:
        return ""
    return digest([plan_shown(P, model), [[i["id"], cockpitpage.short(t, 110), who] for i, t, who in plan_questions(w, model)[2]]])[:8]


def cmd_sign(a):
    """The chat route of the sign-off (SIGN-OFF RULE)."""
    w, by = a.work, clean(a.by)
    how = f"Show the person `decisions.py summary --work {w}`, then let them type: I sign, <first and last name>. Or they sign with the page button"
    if a.source != "chat":
        die("a page sign-off comes in through import, it is not added here", 2)
    if a.choice != "sign":
        die(f"'{a.choice}' is not an option of signoff: sign")
    if not a.plan or not a.said:
        die(f"not signed: a sign-off in chat needs --plan CODE (the summary ends with it) and --said with the words the person typed. {how}", 2)
    if alone(w):
        die(f"not signed: this run is {alone(w)}, so nobody is in the chat to sign. The person signs with the page button, or writes section 6 of PROPOSAL.md", 2)
    if not signer.is_person(by, a.source):
        die(f"not signed: '{by}' is not a person's name. {signer.HOWTO}", 2)
    if not signs(by, a.said):
        die(f"not signed: \"{clean(a.said)}\" is not a signature of {by}. The person types it, nothing else added: I sign, {by}. An answer like \"go ahead\" does not sign, and a condition is an answer to a question first", 2)
    model = cockpitpage.build_model(w)
    P = cockpitpage.parse_proposal(cockpitpage.rd(os.path.join(w, "PROPOSAL.md")))
    if not P["present"] or not model["planHash"]:
        die("not signed: there is no plan to sign (no PROPOSAL.md, or one without its inputs-hash line: rerun the propose step)", 2)
    if P["signed"]:
        die(f"already signed by {P['signed'][0]} on {P['signed'][1]}", 2)
    if P["paused"]:
        die("not signed: the plan is PAUSED by the owner (they remove the Status line first)", 2)
    own = plan_questions(w, model)[0]
    if own:
        die("not signed: " + ("this question needs" if len(own) == 1 else "these questions need") + " the person's own answer first: "
            + "; ".join(f"{i['id']} {i.get('ask') or i['title']}" for i in own) + f". Then show the summary again (decisions.py summary --work {w})", 2)
    code, shown = plan_code(w, P, model), plan_shown(P, model)
    if a.plan.lower() != code:
        die(f"not signed: {a.plan} is not the code of the plan as it is now. It changed, or the code was mistyped. {how}", 2)
    rows = load(w)
    if any(r.get("item") == "signoff" and r.get("plan_hash") == model["planHash"] and signed_row(r, shown) for r in rows):
        print("decisions: this plan is already signed in the ledger; rerun the pipeline")
        return 0
    rows.append({"item": "signoff", "choice": "sign", "by": by, "at": now(), "source": "chat", "plan_hash": model["planHash"], "shown": shown, "said": clean(a.said)})
    save(w, rows)
    print(f"decisions: the plan is signed by {by} in chat (plan {code}); rerun the pipeline to go on")
    return 0


def signed_row(r, shown):
    """Is a ledger row a sign-off that counts: from the page, or from the chat with the words that sign and for the plan text as it is now?"""
    return r.get("source") == "page" or (r.get("source") == "chat" and r.get("shown") == shown and signer.is_person(r.get("by"), "chat") and signs(r.get("by"), r.get("said")))


def cmd_summary(a):
    """The plan in plain words. The code to sign with is printed only when nothing needs the person's own answer any more."""
    w = a.work
    model = cockpitpage.build_model(w)
    P = cockpitpage.parse_proposal(cockpitpage.rd(os.path.join(w, "PROPOSAL.md")))
    if not P["present"]:
        die("no PROPOSAL.md yet: there is no plan to sign", 2)
    own, rest, given = plan_questions(w, model)
    sub = {i.get("id"): i["sub"] for i in P["sec3"]}
    title = lambda i: i.get("ask") or i["title"]
    def advice(i):   # the recommendation in full, and its risk on a line of its own: a signer reads both
        rec, _, risk = sub.get(i["id"], {}).get("recommendation", "").partition("; risk: ")
        rec = re.sub(r"^follow replacements\.tsv row \w+: ", "", re.sub(r"\s*\[RA-[^\]]*\]", "", rec))
        return rec or i["title"], risk
    def show(i, head=""):
        rec, risk = advice(i)
        print(f"  {i['id']}  {title(i)}: {rec}" if not head else f"  {i['id']}  {title(i)}\n      {head}{rec}")
        if risk:
            print(f"      risk: {risk}{'…' if len(risk) >= 80 else ''}")   # the plan cuts a risk at 80 characters
        for x in i.get("list") or []:
            print(f"      - {x}")
    print("The upgrade plan" + (": " + P["title"].split(":", 1)[1].strip().replace("->", "to") if ":" in P["title"] else ""))
    print("Nothing in the app changes before a person signs.")
    warn = re.search(r"(?m)^\*\*Read this before you sign:.*$", cockpitpage.rd(os.path.join(w, "PROPOSAL.md")) or "")
    if warn:
        print("\n" + warn.group(0).replace("**", ""))
    if own:
        print(f"\nFirst: {len(own)} {'question needs' if len(own) == 1 else 'questions need'} your own answer")
        for i in own:
            show(i, "we advise: ")
    if rest:
        print(f"\nSigning also accepts {'this recommendation' if len(rest) == 1 else f'these {len(rest)} recommendations'}. Say which one you want to change:")
        for i in rest:
            show(i)
    if given:
        print("\nAlready answered:")
        for i, text, who in given:
            print(f"  {i['id']}  {title(i)}: {text} (by {who})")
    seen = {i["id"] for i in model["items"]} | {sid_of(w, i["id"]) for i in model["items"]}
    chose = [r for i in model["items"] if i["kind"] == "signoff" for r in i.get("assumed_rows") or [] if r["id"] not in seen]
    if chose:
        print("\nThe AI already chose, on its own:")
        for r in chose:
            print(f"  {r['id']}  {r['text']}")
    for key, head in (("sec2", "The toolkit does by itself:"), ("sec4", "A person still has to do:")):
        if P[key]:
            print(f"\n{head}")
            for i in P[key]:
                print(f"  - {i['text'].replace('->', 'to')}")
    if P["signed"]:
        print(f"\nAlready signed by {P['signed'][0]} on {P['signed'][1]}.")
    elif P["paused"]:
        print("\nThe plan is PAUSED by the owner; nobody signs it now.")
    elif not model["planHash"]:
        print("\nThis plan has no inputs-hash line, so nobody can sign it here: rerun the propose step.")
    elif own:
        print(f"\nAnswer {'that question' if len(own) == 1 else 'those questions'} first. Then this summary comes back and you can sign.")
    elif alone(w):
        print(f"\nThis run is {alone(w)}: sign with the page button, or in section 6 of PROPOSAL.md.")
    else:
        print("\nTo sign, type: I sign, <your first and last name>")
        print(f"(for the agent, after the person typed it: decisions.py add --work {w} --item signoff --choice sign --by NAME --source chat --plan {plan_code(w, P, model)} --said \"THEIR WORDS\")")
    return 0


def cmd_add(a):
    w = a.work
    if a.item == "signoff":
        return cmd_sign(a)
    model = cockpitpage.build_model(w)
    if a.item.startswith("data:") and not any(i["id"] == a.item for i in model["items"]):
        full = data_id(w, model, a.item)
        if full != a.item and a.choice in ACCEPTS:   # the values can be others than the person was asked about: a yes names the row it read
            now_ = next((o["writes"][0]["line"] for i in model["items"] if i["id"] == full for o in i["options"] if o["key"] == "accept"), "")
            die(f"not saved: an accept needs the full id that `pending` prints, '{a.item}' does not say which values the person saw. "
                + (f"The row now: {now_}\n(@ and 8 characters stand for the values on both apps: others there mean other values.)\nFull id: {full}\nShow the person this row again and add the accept with that id only when they say yes to it" if now_
                   else f"No question is open for it (last answered: {full})"), 2)
        a.item = full
    it = next((i for i in model["items"] if i["id"] == a.item), None)
    if not it and step_item(w, a.item, a.choice):
        it = {"options": [{"key": c} for c in STEP_CHOICES]}
    if not it:
        if sid_of(w, a.item):
            die(f"'{a.item}' is a step: the choice is approve or reject, not '{a.choice}'")
        rows = load(w)
        late = late_answer(rows, a.item, a.choice, a.by, a.source, w, reason=a.reason) if clean(a.by) else None
        if late:
            row, msg = late
            if not row:
                die(msg)
            rows.append(row)
            save(w, rows)
            print(f"decisions: {msg}")
            return 0
        at_stop = sorted({m.group(1) for f in ACCEPT_FILES for x in read_lines(os.path.join(w, f)) or [] for m in [regaccept.TAG.search(x)] if m and m.group(1).startswith("stop:")})
        if a.item.startswith("regression:") and a.choice == "fix" and at_stop:
            die(f"'{a.item}' is not open and was not answered on its own card. Regressions were accepted at {', '.join(at_stop)}: a \"fix\" on that id takes that whole answer back")
        die(f"unknown item '{a.item}' (decisions.py pending lists the ids)")
    keys = [o["key"] for o in it["options"]]
    if a.choice not in keys:
        die(f"'{a.choice}' is not an option of {a.item}: {', '.join(keys)}")
    by = clean(a.by)
    if not by:
        die("--by NAME is required")
    if person_only(it, a.choice) and not signer.is_person(by, a.source):
        die(f"not saved: {a.item} needs a person's own answer, not '{by}' via {a.source}. Leave the question open until a named person "
            f"answers it (an unattended run too, steps/decide.md): {signer.HOWTO}", 2)
    rows = load(w)
    why = agent_after_person(rows, a.item, by, a.source)
    if why:
        die(f"not saved: {a.item}: {why}. A person changes it: --by NAME", 2)
    note = replaced_agent(w, rows, a.item, it, a.choice, by, a.source, [x for x in re.split(r"[,\s]+", a.keep or "") if x] or None)
    row = {"item": a.item, "choice": a.choice, "by": by, "at": now(), "source": a.source}
    if a.keep:   # the modules a person named to keep, checked against the list the question is about
        row["keep"] = [x for x in re.split(r"[,\s]+", a.keep) if x]
        try:
            planloss.keep_some(next((o.get("label", "") for o in it["options"] if o["key"] == a.choice), ""), row["keep"], w)
        except ValueError as e:
            die(f"not saved: {e}", 2)
    if a.reason:
        row["reason"] = clean(a.reason)
    if it.get("q"):
        row["q"] = it["q"]   # which question this answers: the same stop unchanged is not asked again (cockpitpage.py)
    rows.append(row)
    save(w, rows)
    sync_steps(w, rows)
    print(f"decisions: {a.item} = {a.choice}{' keeping ' + ', '.join(row['keep']) if a.keep else ''} by {by} via {a.source}")
    if note:
        print(f"decisions: {note}")
    return 0


def cmd_import(a):
    w = a.work
    try:
        data = json.load(open(a.json, encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"cannot read {a.json}: {e}")
    names = {}
    if a.names:
        try:
            names = json.load(open(a.names, encoding="utf-8"))
        except (OSError, ValueError) as e:
            die(f"cannot read {a.names}: {e}")
    if isinstance(data, list):
        decs, sigs = data, []
    else:
        decs, sigs = data.get("decisions", []), data.get("signoffs", [])
    model = cockpitpage.build_model(w)
    known = {i["id"]: i for i in model["items"]}
    rows = load(w)
    seen = {(r.get("item"), r.get("choice"), r.get("by"), r.get("at")) for r in rows}
    added = skipped = 0
    for d in decs:
        item = d.get("item") or d.get("id")
        if item == "signoff":
            sigs = list(sigs) + [d]
            continue
        by = names.get(d.get("by"), d.get("by"))
        keys = [o["key"] for o in known[item]["options"]] if item in known else list(STEP_CHOICES) if step_item(w, item, d.get("choice")) else []
        late = late_answer(rows, item, d.get("choice"), by, "page", w, d.get("at") or "", d.get("reason")) if not keys and by else None
        if late:
            row, msg = late
            print(f"decisions: {msg}", file=sys.stderr if not row else sys.stdout)
            # the export is the whole page database: an answer already kept as a confirmation is said again, not added again
            if row and any(r.get("confirms") and (r.get("item"), r.get("choice"), r.get("by"), r.get("source")) == (item, row["choice"], row["by"], "page") for r in rows):
                continue
            if row:
                rows.append(row)
                added += 1
            else:
                skipped += 1
            continue
        if d.get("choice") not in keys or not by:
            print(f"decisions: skipped row for '{item}': unknown item, option or name", file=sys.stderr)
            skipped += 1
            continue
        if item in known and person_only(known[item], d["choice"]) and not signer.is_person(by, "page"):
            print(f"decisions: skipped row for '{item}': it needs a person's own answer, not '{clean(by)}': {signer.HOWTO}", file=sys.stderr)
            skipped += 1
            continue
        row = {"item": item, "choice": d["choice"], "by": clean(by), "at": d.get("at") or now(), "source": "page"}
        if d.get("reason"):
            row["reason"] = clean(str(d["reason"]))[:200]
        if (known.get(item) or {}).get("q"):
            row["q"] = known[item]["q"]
        k = (row["item"], row["choice"], row["by"], row["at"])
        if k in seen:
            continue
        old = older_answer(rows, item, d.get("at"), by)
        if old:
            print(f"decisions: skipped '{d['choice']}' by {clean(by)}{' (' + clean(d['at']) + ')' if d.get('at') else ''} for '{item}': {old}", file=sys.stderr)
            skipped += 1
            continue
        note = replaced_agent(w, rows, item, known.get(item), d["choice"], by, "page")
        if note:
            print(f"decisions: {clean(by)}'s answer '{d['choice']}' for {note}")
        seen.add(k)
        rows.append(row)
        added += 1
    for s in sigs:
        if s.get("source", "page") != "page":
            print("decisions: skipped a sign-off row that is not source page", file=sys.stderr)
            skipped += 1
            continue
        uid = s.get("id") or s.get("by") or ""
        by = names.get(s.get("by") or uid, s.get("by") or uid)
        plan = s.get("plan") or s.get("plan_hash") or ""
        if not by or not plan:
            print("decisions: skipped a sign-off row without name or plan hash", file=sys.stderr)
            skipped += 1
            continue
        row = {"item": "signoff", "choice": "sign", "by": clean(by), "at": s.get("at") or now(), "source": "page", "plan_hash": plan}
        k = ("signoff", "sign", row["by"], row["at"])
        if k in seen:
            continue
        seen.add(k)
        rows.append(row)
        added += 1
    save(w, rows)
    sync_steps(w, rows)
    print(f"decisions: imported {added} row(s), skipped {skipped}")
    return 0


# ---- apply ----
def send_learnings(w, rows, items):
    """A "send" answer on the current learnings card (cockpitpage.learnings_card) sends the drafts with submit-learnings.sh, once:
    sent drafts leave learnings/, so the card goes. A failed send marks the answer consumed and writes learnings/.send-failed.txt,
    so the card asks again and says why. Every try is appended to learnings/.send.log. UPG_LEARNINGS_SUBMIT replaces the script
    (controls)."""
    lid = next((i for i in items if i.startswith("learnings:")), None)
    if not lid or (lastmap(rows).get(lid) or {}).get("choice") != "send":
        return None
    learn = os.path.join(w, "learnings")
    drafts = cockpitpage.learnings_drafts(w)
    script = os.environ.get("UPG_LEARNINGS_SUBMIT") or os.path.join(BIN, "submit-learnings.sh")
    log, bad = [], []
    for mode, inbox in (("toolkit", learn), ("brain", os.path.join(learn, "brain"))):
        if not drafts[mode]:
            continue
        try:
            r = subprocess.run(["bash", script, mode, "--inbox", inbox], capture_output=True, text=True, timeout=600)
            said, rc = (r.stdout + r.stderr).strip(), r.returncode
        except subprocess.TimeoutExpired:
            said, rc = "no answer after 10 minutes", 124
        log.append(f"[{now()}] submit-learnings.sh {mode} --inbox {inbox}: exit {rc}\n{said}\n")
        if rc != 0:
            bad.append(f"{mode}: exit {rc}, {(said.splitlines() or [''])[-1][:160]}")
    with open(os.path.join(learn, ".send.log"), "a", encoding="utf-8") as f:
        f.write("".join(log))
    failed = os.path.join(learn, ".send-failed.txt")
    if bad:
        with open(failed, "w", encoding="utf-8") as f:
            f.write("; ".join(bad) + " (learnings/.send.log)\n")
        for r in rows:
            if r.get("item") == lid:
                r["consumed"] = True
        save(w, rows)
        return f"{lid}: send failed ({'; '.join(bad)}); the card asks again"
    if os.path.exists(failed):
        os.remove(failed)
    return f"{lid}: sent (learnings/.send.log)"


def read_lines(p):
    try:
        return open(p, encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return None


def write_lines(p, lines):
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))


def set_tagged(path, tag, *lines):
    """Remove every line carrying tag, then append `lines` (none = only remove). Rewrites the file only when it changes."""
    old = read_lines(path)
    base = [x for x in (old or []) if tag not in x]
    new = base + list(lines)
    if old is None and not new:
        return False
    if old == new:
        return False
    if old and not new and not base:
        os.remove(path)   # every line was this answer's: an existence-based file (widgetdrop-ack.txt) must go with it
        return True
    write_lines(path, new)
    return True


def apply_signoff(w, rows, model):
    sigs = [r for r in rows if r.get("item") == "signoff"]
    if not sigs:
        return "no sign-off row"
    pp = os.path.join(w, "PROPOSAL.md")
    lines = read_lines(pp)
    if lines is None:
        return "no PROPOSAL.md"
    cur = model["planHash"]
    shown = plan_shown(cockpitpage.parse_proposal("\n".join(lines)), model)
    i = next((n for n, x in enumerate(lines) if x.startswith("## 6.")), None)
    if cur and any(r.get("plan_hash") == cur for r in sigs) and any(cockpitpage.SIGNED.match(x) for x in lines[i or 0:]):
        return "already signed"
    ok = [r for r in sigs if signed_row(r, shown) and r.get("plan_hash") == cur and cur]
    if not ok:
        return "sign-off ignored: not a signature, or the plan changed since (show the new plan and sign again)"
    r = ok[-1]
    if re.match(r"^u_\S+$", r["by"]):
        return f"sign-off not written: '{r['by']}' is a viewer id, not a name (import --names FILE maps it)"
    if i is None:
        return "PROPOSAL.md has no section 6"
    sec = lines[i:]
    if any(x.startswith("Status: PAUSED") for x in sec):
        return "PAUSED by the owner: sign-off not written (remove the Status line first)"
    line = f"Signed-off: {r['by']} {r['at'][:10]}"
    j = next((n for n in range(i, len(lines)) if lines[n].strip() == "Status: open"), None)
    if j is None:
        lines.append(line)
    else:
        lines[j] = line
    write_lines(pp, lines)
    return f"Signed-off line written for {r['by']} ({r['source']} sign-off, plan {cur[:8]})"


def apply_decisions_md(w, op, tag_by):
    p = os.path.join(w, "DECISIONS.md")
    lines = read_lines(p) or []
    pid = op["id"]
    k = next((n for n, x in enumerate(lines) if re.match(rf"^{re.escape(pid)}\s*\|", x)), None)
    closes = "closes by: the rung that measures it passes (steps/decide.md)"
    if k is not None:
        m = re.search(r"\| (closes by: .*)$", lines[k])
        closes = m.group(1) if m else closes
    new = f"{pid} | {op['name']} | {op['kind']} | {op['option']} | {tag_by} | {tag_by.split(' via ')[0].replace('by ', '', 1)} | DECIDED | {closes}"
    if k is not None and lines[k] == new:
        return False
    if k is None:
        lines.append(new)
    else:
        lines[k] = new
    write_lines(p, lines)
    return True


def cmd_apply(a):
    w = a.work
    rows = load(w)
    model = cockpitpage.build_model(w)
    items = {i["id"]: i for i in model["items"]}
    changed, notes = 0, []
    for r in rows:   # a ledger row written around `add`: never applied, and the question stays open
        it = items.get(r.get("item"))
        if it and not r.get("consumed") and person_only(it, r.get("choice")) and not signer.is_person(r.get("by"), r.get("source")):
            r["refused"] = True
            notes.append(f"{r['item']}: REFUSED, '{r.get('by')}' is not a person; nothing written, the question stays open")
            for f in {wr["file"] for o in it["options"] for wr in o.get("writes") or [] if "file" in wr}:
                changed += set_tagged(os.path.join(w, f), f"[item:{r['item']}] by {r.get('by')} via")   # what an older version wrote for it
    back, said = take_back(w, rows)
    changed += back
    notes += said
    if said or any(r.get("refused") for r in rows):
        save(w, rows)
    for item, r in sorted(lastmap(rows).items()):
        it = items.get(item)
        if not it and sid_of(w, item):
            notes.append(f"{item}: a step, its approval is in steps.jsonl; nothing to write for the pipeline")
            continue
        if not it and r.get("done"):
            continue
        if not it:
            notes.append(f"{item}: not an open item of this run, skipped")
            continue
        opt = next((o for o in it["options"] if o["key"] == r.get("choice")), None)
        if not opt:
            notes.append(f"{item}: option '{r.get('choice')}' no longer exists, skipped")
            continue
        tag = f"[item:{item}]"
        reason = r.get("reason") or opt["label"]
        by = f"by {r['by']} via {r['source']}: {reason}"
        wrote = {}   # file -> its lines: one answer can need several in one file (each stored element an update removes)
        for wr in opt.get("writes", []):
            if "decisions_md" in wr:
                op = wr["decisions_md"]
                if r.get("keep"):
                    try:
                        op = dict(op, option=planloss.keep_some(op["option"], r["keep"], w))
                    except ValueError as e:
                        notes.append(f"{item}: not applied, {e}")
                        continue
                changed += apply_decisions_md(w, op, by)
            else:
                wrote.setdefault(wr["file"], []).append(f"{wr['line']} # {tag} {by}")
        for f, lines in wrote.items():
            changed += set_tagged(os.path.join(w, f), tag, *lines)
        for o in it["options"]:   # a changed answer removes what the earlier answer wrote
            for wr in o.get("writes", []):
                if "file" in wr and wr["file"] not in wrote:
                    changed += set_tagged(os.path.join(w, wr["file"]), tag)
        if not opt.get("writes"):
            notes.append(f"{item}: recorded ({opt['label']}), nothing to write for the pipeline")
    changed += fix_beats_older_accept(w, rows, items)
    # a stop's answer is acted on once: the run reads what it wrote. A later pipeline stop at the same step now carries ".<seq>" (cockpitpage.stop_seq: stop:update:1.2),
    # so "consumed" only covers re-asking the same id (an in-flight run's second stop, or the same stop rewritten)
    lm = lastmap(rows)
    done = [i for i in lm if i.startswith("stop:") and i in items and any(o["key"] == lm[i].get("choice") for o in items[i]["options"])]
    if done:
        for r in rows:
            if r.get("item") in done and not r.get("consumed"):
                r["consumed"] = True
        save(w, rows)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):   # an answer changed or withdrawn here takes its approvals back now, not at the next update pass
        planloss.apply(w)
    said = out.getvalue().splitlines()
    notes += said
    changed += sum(n.startswith(("APPLIED", "TAKEN BACK")) for n in said)
    sent = send_learnings(w, rows, items)
    if sent:
        notes.append(sent)
    s = apply_signoff(w, rows, model)
    if s != "no sign-off row":
        notes.append(f"sign-off: {s}")
        changed += s.startswith("Signed-off line written")
    for n in notes:
        print(f"decisions: {n}")
    print(f"decisions: apply done, {changed} file change(s)")
    return 0


def open_items(w, model=None):
    """The questions still open: the one list the page, the chat (`pending`) and the terminal brief (brief.py) all show."""
    model = model or cockpitpage.build_model(w)
    last = lastmap(load(w))
    # the page asks only what is neither in the ledger nor already decided by the signed plan (i["decided"]); chat asks the same list
    return [i for i in model["items"] if (i["id"] not in last or i.get("reopened")) and not i.get("decided") and i["kind"] != "confirmgroup"]   # the group row is only a page heading; its changes are the items


def cmd_pending(a):
    w = a.work
    open_items_ = open_items(w)
    if a.json:
        print(json.dumps([{k: i[k] for k in ("id", "kind", "title", "meta", "rec", "options", "list") if k in i} for i in open_items_], indent=1))
        return 0
    open_items_.sort(key=lambda i: bool(i.get("unattended")))   # the ones that need a person first
    own = sum(1 for i in open_items_ if i.get("unattended"))
    print(f"open items ({len(open_items_)}):" + (f" {len(open_items_) - own} need you, {own} the AI chose on its own (review is optional)" if own else ""))
    for i in open_items_:
        print(f"\n{i['id']}  {i['title']}")
        print(f"    {i['meta']}")
        for x in i.get("list") or []:   # everything one answer covers
            print(f"      - {x}")
        if i["kind"] == "signoff":
            print(f"    ask this last: show `decisions.py summary --work {w}`, then the person types: I sign, <first and last name> (or signs with the page button)")
            continue
        for o in sorted(i["options"], key=lambda o: o["key"] != i["rec"]):   # the recommended option first
            print(f"    {o['key']}{' (recommended)' if o['key'] == i['rec'] else ''}: {o['label']}")
        choice = i["rec"] or "<" + "|".join(o["key"] for o in i["options"]) + ">"   # a stop with no recommended option: name the keys, never a blank --choice (run DVS)
        if i.get("keep_some"):
            print(f"    keep only some: decisions.py add --work {w} --item {i['id']} --choice {i['keep_some']} --keep A,B --by NAME --source chat")
        # a plan choice's recommended key is the placeholder "rec": the line must also say WHAT is recommended (run SITS)
        said = next((o["label"] for o in i["options"] if o["key"] == i["rec"]), "") if i["rec"] else ""
        print(f"    chat: decisions.py add --work {w} --item {i['id']} --choice {choice} --by NAME --source chat" + (f"   # {i['rec']} = {said}" if said and i["rec"] == "rec" else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("add", "import", "apply", "pending", "summary"):
        s = sub.add_parser(n)
        s.add_argument("--work", required=True)
        if n == "add":
            s.add_argument("--item", required=True)
            s.add_argument("--choice", required=True)
            s.add_argument("--by", required=True)
            s.add_argument("--source", required=True, choices=["chat", "page"])
            s.add_argument("--reason")
            s.add_argument("--plan", help="sign-off in chat: the plan code the summary ends with")
            s.add_argument("--said", help="sign-off in chat: the words the person typed, unchanged")
            s.add_argument("--keep", help="with the update option of the question about screens that could not be fully compared: the modules to keep, A,B")
        if n == "import":
            s.add_argument("--json", required=True)
            s.add_argument("--names")
        if n == "pending":
            s.add_argument("--json", action="store_true")
    a = ap.parse_args()
    a.work = os.path.abspath(a.work)
    if not os.path.isdir(a.work):
        die(f"no work folder {a.work}")
    return {"add": cmd_add, "import": cmd_import, "apply": cmd_apply, "pending": cmd_pending, "summary": cmd_summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
