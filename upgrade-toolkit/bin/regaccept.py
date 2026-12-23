#!/usr/bin/env python3
"""regaccept.py: a regression a person accepted in writing. The one rule for the writer (cockpitpage.py, heal.py writes) and the readers
(run_journeys.py --accept, heal.py finalize, the gate's list): import it, do not copy it.

  regaccept.py list GATE_DIR    every accepted regression by name (journeys.out, diff.md), for gate-summary.md and SUMMARY.md

A line of <work>/regression-decisions.txt accepts ONE journey for ONE failure:
  journey:<journey id> step<n> fail:<12 hex> accepted|old-behaviour-wrong # [item:<id>] by NAME via chat|page: reason
fail: is a hash of the role and every failing check (names and messages; run-specific times and ids masked), so the same journey failing at another
step or with another message is a new question. A line without a person's name (signer.py), or the older wide form
"journey:act-<page>.* accepted", accepts nothing and is named. Only a journey that PASSed on the old app and FAILs on the new one can be
accepted: INVALID or not walked never becomes a pass (#392: 32 accepted journeys stayed regressions, nothing read the file).
A lost data row is accepted in allow.txt, with the row's own detail (data_line), so a bigger loss stays FAIL. A changed data row that may be real
(heal.py likely-real) too, one question per row (data_item); its line ends in " @<8 hex>" (diff.py pin) when the detail does not show the values. A person or an agent can also write
allow.txt lines by hand (start noise needs that): those count, and the list says when a line carries no person's name."""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signer  # noqa: E402

FILE = "regression-decisions.txt"
KEY = re.compile(r"^journey:(\S+) step(\d+|-) fail:([0-9a-f]{12}) (accepted|old-behaviour-wrong)$")
BY = re.compile(r"(?:^|\s)by (.+?) via (\w+): (.+)$")
TAG = re.compile(r"\[item:([^\]]+)\]")
PIN = re.compile(r" @([0-9a-f]{8})$")
START = re.compile(r" \(also (?:changes|differs) between two old starts.*$")   # what the restart control adds to a row that stays FAIL
OWNER = re.compile(r"\(by ([^,()]+), source (chat|page)\)")   # how an approved.txt line names who approved a removal
NOISE = re.compile(r"\(accepted: (?:start noise|platform|test harness):")   # the heal step's own allow lines: no regression
VOLATILE = ((re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d[:.]\d\d(?:[:.]\d\d)?(?:[.,]\d+)?Z?"), "<time>"),
            (re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"), "<guid>"))


def digest(msgs, role=""):
    """The hash of ALL failing checks. summary.json keeps the first 6 messages, so run_journeys.py stores this one (not_pass_fp) when there are more."""
    t = "\n".join([str(role or "")] + list(msgs))
    for rx, to in VOLATILE:
        t = rx.sub(to, t)
    return hashlib.sha256(t.encode()).hexdigest()[:12]


def stored(failed, role):
    """The summary.json fields of a journey's failing checks: the first 6 messages, and from 6 on how many there are and the hash of all."""
    return {"not_pass": failed[:6], **({"not_pass_n": len(failed), "not_pass_fp": digest(failed, role)} if len(failed) >= 6 else {})}


def failure(journeys, jid):
    """(step, hash) of how a journey FAILs on the new app, or None when that was not measured (not a FAIL, the app was down, no message)."""
    s = journeys.get(jid) or {}
    if s.get("verdict") != "FAIL":
        return None
    c = journeys.get(s["closed_by"]) or {} if s.get("closed_by") else s   # a plan row takes the failure of the journey that closed it
    msgs = c.get("not_pass") or []
    if c.get("verdict") != "FAIL" or c.get("app_down") or s.get("app_down") or not msgs:
        return None
    step = next((w.get("n") for w in c.get("windows") or [] if not w.get("ok")), None)
    fp = c.get("not_pass_fp")
    if not fp and len(msgs) >= 6:   # a run from before not_pass_fp: there can be failures it did not store, so nothing can be accepted unseen
        return None
    return (str(step) if isinstance(step, int) else "-"), fp or digest(msgs, c.get("role"))


def named(row, journeys):
    """One open heal.json row for the question that accepts it: its id and what failed, and how many checks in all."""
    s = journeys.get(row.get("id", "").partition(":")[2]) or {}
    c = journeys.get(s["closed_by"]) or {} if s.get("closed_by") else s
    n = c.get("not_pass_n")
    return f"{row.get('id')}: {row.get('detail') or row.get('evidence', '')}" + (f" ({n} failing checks in all)" if n and n > 6 else "")


def journey_line(journeys, jid, verdict):
    """The line (without its reason) that accepts this journey's failure, or None when there is no measured failure to accept."""
    f = failure(journeys, jid)
    return f"journey:{jid} step{f[0]} fail:{f[1]} {verdict}" if f and not re.search(r"\s", jid) else None


def data_line(check, detail):
    """The allow.txt line (without its reason) for one data or log row: its whole detail, wildcards escaped, never the check alone."""
    esc = "".join("[" + ch + "]" if ch in "*?[" else "?" if ch in "#\r\n" else ch for ch in (detail or "").strip())
    return f"{check} {esc}" if check and esc else None


def unpin(pat):
    """(an accept line without its pin, the pin or None)."""
    m = PIN.search(pat)
    return (pat[:m.start()], m.group(1)) if m else (pat, None)


def data_family(check):
    return "data:" + re.sub(r"[^A-Za-z0-9_.-]", "-", check)


def data_item(row):
    """The question id of one likely-real data row, or None when it holds nothing a person can accept (not measured, or no detail). One row, one
    question. The id ends in a hash of the accept line: another failure of the same check is another question."""
    w = write_for(row, {}, "accepted") if row.get("class") == "likely-real" and row.get("id", "").startswith("data:") and row.get("detail") else None
    return f"{data_family(row['check'])}.{hashlib.sha256(w['line'].encode()).hexdigest()[:8]}" if w else None


def write_for(row, journeys, verdict):
    """{"file", "line"} that accepts one open heal.json row (a journey, or a data / log row with its detail), or None when nothing can."""
    i = row.get("id", "")
    if i.startswith("journey:"):
        ln, f = journey_line(journeys, i[len("journey:"):], verdict), FILE
    else:
        old = re.match(r"(.*): rows or columns of the old data are missing", row.get("evidence", ""))   # a heal.json from before `detail`
        det = row.get("detail") or (old.group(1) if old else "")
        ln, f = data_line(row.get("check") or i.partition(":")[2], det), "allow.txt"
        ln += f" @{row['pin']}" if ln and row.get("pin") else ""
    return {"file": f, "line": ln} if ln else None


def read(path):
    """({(journey, step, hash): (verdict, name, reason)}, [why a line accepts nothing, ...])."""
    ok, bad = {}, []
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return ok, bad
    for n, ln in enumerate(lines, 1):
        if not ln.strip() or ln.startswith("#"):
            continue
        pat, _, why = ln.partition(" # ")
        m, b = KEY.match(pat.strip()), BY.search(why.strip())
        at = f"{os.path.basename(path)}:{n}"
        if not m:
            bad.append(f"{at}: names no journey with its step and failure ({pat.strip()[:80]}); an older answer for a whole page: answer the question again")
        elif not b or not signer.is_person(b.group(1), b.group(2)):
            bad.append(f"{at}: {m.group(1)} was not accepted by a person ({b.group(1) + ' via ' + b.group(2) if b else 'no name'})")
        else:
            t = TAG.search(why)
            ok[m.group(1, 2, 3)] = (m.group(4), b.group(1), b.group(3), t.group(1) if t else "")
    return ok, bad


def match(ok, journeys, jid):
    """(verdict, name, reason, item) when a person accepted exactly this failure of this journey, else None."""
    f = failure(journeys, jid)
    return ok.get((jid,) + f) if f else None


def text(hit):
    return f"{'the old behaviour was wrong' if hit[0] == 'old-behaviour-wrong' else 'accepted as intended'}, by {hit[1]}: {hit[2]}" + (f" [item:{hit[3]}]" if hit[3] else "")


def quiet(s):
    """Verdict words in lower case: the gate counts them in the rung's output, and a quoted old failure is not an open one."""
    return re.sub(r"\b(FAIL|INVALID|REVIEW|REGRESSIONS?)\b", lambda m: m.group(0).lower(), s)


def lost(check, detail):
    """A data row that says something of the old app is not there any more, or is broken: data, a REST operation, a new error."""
    d = detail.split(" (accepted: ")[0]
    if check == "log.new_error" or d.startswith(("contract lost", "JSON shape changed", "endpoint not probed")) or re.match(r"status 2\d\d -> (?!2)", d):
        return True
    n = re.search(r"(\d+)\s*->\s*(\d+)", d)
    return bool(re.search(r"\b(?:gone|lost|dropped)\b|not in after", d) or (n and int(n.group(2)) < int(n.group(1))))


def listed(gate_dir):
    """Every accepted regression the gate counted, by name: the journeys rung's ACCEPTED lines and the data rung's accepted losses."""
    out = []
    for f, rx in (("journeys.out", re.compile(r"^  ACCEPTED +(\S+) +(.*)$")), ("diff.md", re.compile(r"^- PASS\* (\S+): (.*\(accepted: .*)$"))):
        try:
            lines = open(os.path.join(gate_dir, f), encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        on = f != "diff.md"
        for ln in lines:
            on = on or ln.startswith("## All rows")
            m = rx.match(ln) if on else None
            if not m:
                continue
            if f != "diff.md":   # run_journeys.py accepts only a line with a person's name
                out.append(f"journey {m.group(1)}: {m.group(2).strip()}")
            elif not NOISE.search(ln) and (lost(m.group(1), m.group(2)) or re.search(r"\[item:(?:regression|data|stop):", ln)):
                why = m.group(2).split("(accepted: ", 1)[1]
                b = BY.search(why.rstrip(")")) or OWNER.search(why)   # an approved removal: approved.txt says "(by NAME, source chat)"
                who = "" if b and signer.is_person(b.group(1), b.group(2)) else " | no person's name on this accept"
                out.append(f"data {m.group(1)}: {m.group(2).strip()}{who}")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "list":
        sys.exit("usage: regaccept.py list GATE_DIR")
    rows = listed(sys.argv[2])
    if rows:
        no = sum(r.endswith("no person's name on this accept") for r in rows)
        print(f"Accepted regressions ({len(rows)}): these worked on the old app and do not on the new one, or are gone; "
              + (f"{len(rows) - no} accepted by a person, {no} by an allow.txt line without a person's name:" if no else "a person accepted each in writing:"))
        print("\n".join("- " + quiet(r) for r in rows))
