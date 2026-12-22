#!/usr/bin/env python3
"""regaccept.py: a regression a person accepted in writing. The one rule for the writer (cockpitpage.py, heal.py writes) and the readers
(run_journeys.py --accept, heal.py finalize, the gate's list): import it, do not copy it.

  regaccept.py list GATE_DIR    every accepted regression by name (journeys.out, diff.md), for gate-summary.md and SUMMARY.md

A line of <work>/regression-decisions.txt accepts ONE journey for ONE failure:
  journey:<journey id> step<n> fail:<12 hex> accepted|old-behaviour-wrong # [item:<id>] by NAME via chat|page: reason
fail: is a hash of the failing checks (their names and messages; run-specific times and ids masked), so the same journey failing at another
step or with another message is a new question. A line without a person's name (signer.py), or the older wide form
"journey:act-<page>.* accepted", accepts nothing and is named. Only a journey that PASSed on the old app and FAILs on the new one can be
accepted: INVALID or not walked never becomes a pass (#392: 32 accepted journeys stayed regressions, nothing read the file).
A lost data row is accepted in allow.txt, with the row's own detail (data_line), so a bigger loss stays FAIL."""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signer  # noqa: E402

FILE = "regression-decisions.txt"
KEY = re.compile(r"^journey:(\S+) step(\d+|-) fail:([0-9a-f]{12}) (accepted|old-behaviour-wrong)$")
BY = re.compile(r"(?:^|\s)by (.+?) via (\w+): (.+)$")
VOLATILE = ((re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d[:.]\d\d(?:[:.]\d\d)?(?:[.,]\d+)?Z?"), "<time>"),
            (re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"), "<guid>"),
            (re.compile(r"\b\d+(?:\.\d+)? ?(?:ms|seconds|s)\b"), "<duration>"))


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
    t = "\n".join(msgs) + (f"\n{c['not_pass_n']} in all" if c.get("not_pass_n") else "")
    for rx, to in VOLATILE:
        t = rx.sub(to, t)
    return (str(step) if isinstance(step, int) else "-"), hashlib.sha256(t.encode()).hexdigest()[:12]


def journey_line(journeys, jid, verdict):
    """The line (without its reason) that accepts this journey's failure, or None when there is no measured failure to accept."""
    f = failure(journeys, jid)
    return f"journey:{jid} step{f[0]} fail:{f[1]} {verdict}" if f and not re.search(r"\s", jid) else None


def data_line(check, detail):
    """The allow.txt line (without its reason) for one data or log row: its whole detail, wildcards escaped, never the check alone."""
    esc = "".join("[" + ch + "]" if ch in "*?[" else "?" if ch in "#\r\n" else ch for ch in (detail or "").strip())
    return f"{check} {esc}" if check and esc else None


def write_for(row, journeys, verdict):
    """{"file", "line"} that accepts one open heal.json row (a journey, or a data / log row with its detail), or None when nothing can."""
    i = row.get("id", "")
    if i.startswith("journey:"):
        ln, f = journey_line(journeys, i[len("journey:"):], verdict), FILE
    else:
        old = re.match(r"(.*): rows or columns of the old data are missing", row.get("evidence", ""))   # a heal.json from before `detail`
        det = row.get("detail") or (old.group(1) if old else "")
        ln, f = data_line(row.get("check") or i.partition(":")[2], det), "allow.txt"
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
            ok[m.group(1, 2, 3)] = (m.group(4), b.group(1), b.group(3))
    return ok, bad


def match(ok, journeys, jid):
    """(verdict, name, reason) when a person accepted exactly this failure of this journey, else None."""
    f = failure(journeys, jid)
    return ok.get((jid,) + f) if f else None


def text(hit):
    return f"{'the old behaviour was wrong' if hit[0] == 'old-behaviour-wrong' else 'accepted as intended'}, by {hit[1]}: {hit[2]}"


def quiet(s):
    """Verdict words in lower case: the gate counts them in the rung's output, and a quoted old failure is not an open one."""
    return re.sub(r"\b(FAIL|INVALID|REVIEW|REGRESSIONS?)\b", lambda m: m.group(0).lower(), s)


def lost(detail):
    """A data row that says something of the old data is not there any more."""
    d = detail.split(" (accepted: ")[0]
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
            if m and (f != "diff.md" or lost(m.group(2)) or "[item:regression:" in ln or "[item:stop:" in ln):
                out.append(f"{'journey' if f != 'diff.md' else 'data'} {m.group(1)}: {m.group(2).strip()}")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "list":
        sys.exit("usage: regaccept.py list GATE_DIR")
    rows = listed(sys.argv[2])
    if rows:
        print(f"Accepted regressions ({len(rows)}): these worked on the old app and do not on the new one, or are gone; a person accepted each in writing:")
        print("\n".join("- " + quiet(r) for r in rows))
