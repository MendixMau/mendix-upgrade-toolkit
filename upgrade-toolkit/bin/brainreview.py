#!/usr/bin/env python3
"""brainreview.py: mark a brain field note reviewed, wrong, stale or unverifiable, with who, when and what it was checked against.

Why (brain coverage research, 2026-12-11, research/brain-coverage.md): all 113 notes under brain/internal/ were
`status: draft-unreviewed` and nothing said how a note leaves that state. A note a person (or an agent for a person)
checked against its cited source now says so in its own frontmatter; a wrong note is marked, never deleted, so the
next reader sees why it was wrong and the search (brainnotes.py) tags it at every stop.

A review writes two lines in the note's frontmatter and leaves the body alone:
  status: reviewed | wrong | stale | unverifiable | draft-unreviewed
  review: {by: "...", kind: person|agent, date: "YYYY-MM-DD", checked_against: "...", why: "...", duplicate_of: "..."}
  reviewed      the core claim matches the source (quote the row in --against)
  wrong         a source contradicts it (--why says what; the note stays, marked)
  stale         it was right, a later release changed it (--why names the newer row)
  unverifiable  checked, but only an internal or field source carries it (--against says what was looked for)
  draft         back to draft-unreviewed (the review line is removed)
A second review replaces the first; git history keeps the old one.

  brainreview.py mark NOTE --verdict V --by WHO [--agent] [--date D] --against SRC [--why W] [--duplicate-of SLUG]
  brainreview.py apply FILE.tsv --by WHO [--agent] [--date D]     columns: slug verdict duplicate_of evidence note
                                                                 (verdict solid = reviewed; one mark per row)
  brainreview.py status [--json]                                   counts per status, the wrong / stale / duplicate notes
  brainreview.py check                                             every note has a known status, and every reviewed,
                                                                 wrong, stale or unverifiable one a complete review line
NOTE is a slug (file name without .md, searched under internal/) or a path. --brain DIR on every command, else the brain
brainpath.py finds. Exit: 0 done (check: clean), 1 check found problems, 2 refused (unknown note or verdict, missing
--by/--against/--why, no brain). Writes only the notes it marks.
"""
import argparse, datetime, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
STATUSES = ("draft-unreviewed", "reviewed", "wrong", "stale", "unverifiable")
VERDICTS = {"reviewed": "reviewed", "solid": "reviewed", "wrong": "wrong", "stale": "stale",
            "unverifiable": "unverifiable", "draft": "draft-unreviewed", "draft-unreviewed": "draft-unreviewed"}
REVIEW_KEYS = ("by", "kind", "date", "checked_against", "why", "duplicate_of")


def brain_dir(arg):
    if arg:
        return arg
    try:
        import brainpath
        return brainpath.find()[0]
    except Exception:
        return None


def notes(brain):
    out = {}
    for root, _, files in os.walk(os.path.join(brain, "internal")):
        for f in sorted(files):
            if f.endswith(".md") and f not in ("INDEX.md", "INTERNAL-ONLY.md"):
                out[f[:-3]] = os.path.join(root, f)
    return out


def split(text):
    """(frontmatter lines, body) or (None, text) when the note has no frontmatter."""
    if not text.startswith("---"):
        return None, text
    j = text.find("\n---", 3)
    if j < 0:
        return None, text
    return text[3:j].strip("\n").split("\n"), text[j + 1:]


def q(v):
    return '"' + str(v).replace("\\", "/").replace('"', "'").replace("\n", " ").strip() + '"'


def parse_review(line):
    """{key: value} of a `review: {k: "v", ...}` line."""
    return {m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
            for m in re.finditer(r'(\w+):\s*(?:"([^"]*)"|([\w.-]+))', line.split(":", 1)[1])}


def read(path):
    fm, _ = split(open(path, encoding="utf-8").read())
    st = rv = None
    for ln in fm or []:
        if re.match(r"^status:", ln):
            st = ln.split(":", 1)[1].strip().strip("'\"")
        elif re.match(r"^review:", ln):
            rv = parse_review(ln)
    return st, rv


def mark(path, verdict, by, kind, date, against, why, dup):
    text = open(path, encoding="utf-8").read()
    fm, body = split(text)
    if fm is None:
        raise ValueError(f"{path}: no frontmatter")
    tail = "\n" * (len(text[3:text.find("\n---", 3)]) - len(text[3:text.find("\n---", 3)].rstrip("\n")))  # blank lines kept
    # status stays where it was (a review is a two-line diff); a note without one gets it at the end
    fm = [ln for ln in fm if not re.match(r"^review:", ln)]
    at = next((i for i, ln in enumerate(fm) if re.match(r"^status:", ln)), len(fm))
    fm[at:at + 1] = [f"status: {verdict}"]
    if verdict != "draft-unreviewed":
        r = {"by": by, "kind": kind, "date": date, "checked_against": against, "why": why or "", "duplicate_of": dup or ""}
        fm.insert(at + 1, "review: {" + ", ".join(f"{k}: {q(r[k])}" for k in REVIEW_KEYS if r[k] or k == "why") + "}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("---\n" + "\n".join(fm) + tail + "\n" + body)


def refuse(msg):
    print(f"brainreview: {msg}", file=sys.stderr)
    return 2


def one(brain, note, verdict, by, kind, date, against, why, dup):
    """None when marked, else the refusal text."""
    v = VERDICTS.get((verdict or "").strip().lower())
    if (verdict or "").strip().lower() == "duplicate":
        return f"{note}: duplicate is no verdict: give the content verdict and --duplicate-of"
    if not v:
        return f"unknown verdict {verdict!r} (use {', '.join(sorted(set(VERDICTS)))})"
    ns = notes(brain)
    path = note if os.path.isfile(note) else ns.get(re.sub(r"\.md$", "", os.path.basename(note)))
    if not path:
        return f"no note {note} under {brain}/internal"
    if v != "draft-unreviewed":
        if not (by or "").strip():
            return "--by is required: who reviewed it"
        if not (against or "").strip():
            return f"{note}: --against is required: the source row or page it was checked against"
        if v in ("wrong", "stale") and not (why or "").strip():
            return f"{note}: --why is required for {v}: what the source says instead"
    if dup and dup not in ns:
        return f"{note}: --duplicate-of {dup}: no such note"
    mark(path, v, by, kind, date, against, why, dup)
    print(f"marked {v}: {os.path.relpath(path, os.path.join(brain, 'internal'))}")
    return None


def collect(brain):
    rows = []
    for slug, p in sorted(notes(brain).items()):
        st, rv = read(p)
        rows.append({"slug": slug, "path": os.path.relpath(p, os.path.join(brain, "internal")), "status": st, "review": rv or {}})
    return rows


def problems(rows):
    out = []
    for r in rows:
        st, rv = r["status"], r["review"]
        if st not in STATUSES:
            out.append(f"{r['path']}: status {st!r} is not one of {', '.join(STATUSES)}")
            continue
        if st == "draft-unreviewed":
            if rv:
                out.append(f"{r['path']}: draft-unreviewed but has a review line")
            continue
        miss = [k for k in ("by", "kind", "date", "checked_against") if not rv.get(k)]
        if st in ("wrong", "stale") and not rv.get("why"):
            miss.append("why")
        if miss:
            out.append(f"{r['path']}: {st} without review {', '.join(miss)}")
        if rv.get("date") and not re.match(r"^\d{4}-\d{2}-\d{2}$", rv["date"]):
            out.append(f"{r['path']}: review date {rv['date']!r} is not YYYY-MM-DD")
        if rv.get("kind") and rv["kind"] not in ("person", "agent"):
            out.append(f"{r['path']}: review kind {rv['kind']!r} is not person or agent")
    known = {r["slug"] for r in rows}
    for r in rows:
        d = r["review"].get("duplicate_of")
        if d and d not in known:
            out.append(f"{r['path']}: duplicate_of {d}: no such note")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["mark", "apply", "status", "check"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("--verdict"); ap.add_argument("--by"); ap.add_argument("--agent", action="store_true")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--against"); ap.add_argument("--why"); ap.add_argument("--duplicate-of", dest="dup")
    ap.add_argument("--brain"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    brain = brain_dir(a.brain)
    if not brain or not os.path.isdir(os.path.join(brain, "internal")):
        return refuse(f"no brain with an internal/ folder ({brain or 'none found'})")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", a.date):
        return refuse(f"--date {a.date!r} is not YYYY-MM-DD")
    kind = "agent" if a.agent else "person"
    if a.cmd == "mark":
        if not a.target:
            return refuse("mark needs a note")
        err = one(brain, a.target, a.verdict, a.by, kind, a.date, a.against, a.why, a.dup)
        return refuse(err) if err else 0
    if a.cmd == "apply":
        if not a.target or not os.path.isfile(a.target):
            return refuse(f"apply needs a TSV file ({a.target})")
        errs, n = [], 0
        for ln in open(a.target, encoding="utf-8"):
            f = ln.rstrip("\n").split("\t")
            if not f[0].strip() or f[0] == "slug" or f[0].startswith("#"):
                continue
            f += [""] * (5 - len(f))
            slug, verdict, dup, evidence, why = (x.strip() for x in f[:5])
            err = one(brain, slug, verdict, a.by, kind, a.date, evidence, why, dup)
            if err:
                errs.append(err)
            else:
                n += 1
        for e in errs:
            print(f"brainreview: {e}", file=sys.stderr)
        print(f"applied {n} review(s), {len(errs)} refused")
        return 2 if errs else 0
    rows = collect(brain)
    if a.cmd == "check":
        p = problems(rows)
        for x in p:
            print(f"REVIEW {x}")
        print(f"brainreview check: {len(rows)} notes, {len(p)} problem(s)")
        return 1 if p else 0
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    other = len(rows) - sum(counts.values())
    if a.json:
        print(json.dumps({"brain": brain, "notes": len(rows), "counts": counts, "rows": rows}, indent=1))
        return 0
    by_kind = {k: sum(1 for r in rows if r["review"].get("kind") == k) for k in ("person", "agent")}
    print(f"brain notes: {len(rows)} under {brain}/internal: " + ", ".join(f"{counts[s]} {s}" for s in STATUSES)
          + (f", {other} other" if other else "") + f" (reviews by a person {by_kind['person']}, by an agent {by_kind['agent']})")
    for s in ("wrong", "stale"):
        for r in rows:
            if r["status"] == s:
                print(f"  {s.upper():6} {r['path']} - {r['review'].get('why', '')}")
    for r in rows:
        if r["review"].get("duplicate_of"):
            print(f"  DUP    {r['path']} - same as {r['review']['duplicate_of']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
