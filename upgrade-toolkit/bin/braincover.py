#!/usr/bin/env python3
"""braincover.py: the coverage card. Which of an app's Marketplace modules the brain knows, partly knows or does not know.

Why (brain coverage research, 2026-12-11, research/brain-coverage.md; GH-233, backlog 167): 120 of the 412 module
tables in the shipped brain have no release-note rows, and release_impact.py says only "UNKNOWN" for a module with no
table. Nobody could see, before the run, how much of an app the brain can actually speak for.

Per module, from the plan's jump (or the installed version alone):
  KNOWN    a brain table with release-note rows, and the table lists versions up to the target
  PARTLY   a brain table, but: it has no release-note rows (versions only), or its newest version is older than the
           target, or the plan gives no version; the card says which
  UNKNOWN  no brain table (name, content id and --slug all failed): a toolkit gap, one line under "Toolkit gaps"
It also counts the rows of the jump (all types, and the upgrade types release_impact.py opens by default) and the
field notes under internal/ that name the module, with their review status (brainreview.py): a note marked wrong or
stale is counted apart.

  braincover.py --plan module-jumps.txt [--installed modules-installed.txt] [--to VER] [--md OUT] [--brain DIR ...]
  --plan       release_impact.py's plan forms: `<Module> <installed> -> <target> [cid] [slug]`, or plan.txt's
               `<cid> <version> <Module>`
  --installed  `<Module> <version> [cid]` per line (triage's modules-installed.txt): modules not on the plan are kept
               ones, judged at their installed version
  --brain      repeatable; the first brain with a table for the module wins and the card names it (a company brain
               over the shipped one, GH-233). Default: the brain brainpath.py finds, then the shipped brain
               (not with UPG_BRAIN_SHIPPED=0).
  --slug Module=slug  for a module neither name nor content id finds
Exit 0 every module KNOWN, 1 any PARTLY or UNKNOWN (the card is written), 2 refused (no brain, no plan, unreadable).
Read only; writes only --md.
"""
import argparse, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from release_impact import Brain, MODULE_DEFAULT_TYPES, cmpv, read_plan, squash, tables, vt  # noqa: E402

LEVELS = ("KNOWN", "PARTLY", "UNKNOWN")


def default_brains():
    out = []
    try:
        import brainpath
        shipped = brainpath.shipped() if os.environ.get("UPG_BRAIN_SHIPPED", "1") != "0" else None
        for d in (brainpath.find()[0], shipped):
            if d and os.path.realpath(d) not in [os.path.realpath(x) for x in out]:
                out.append(d)
    except Exception:
        pass
    return out


def read_installed(p):
    out = []
    for line in open(p, encoding="utf-8"):
        f = line.split("#", 1)[0].split()
        if len(f) >= 2 and vt(f[1]):
            out.append({"module": f[0], "old": f[1], "new": None, "cid": f[2] if len(f) > 2 and f[2].isdigit() else None,
                        "slug": None, "kept": True})
    return out


def table_facts(path):
    """(versions listed, release-note rows [(version, type)]) of a brain module file."""
    versions, rows = [], []
    for head, body in tables(open(path, encoding="utf-8", errors="replace").read()):
        if "version" not in head:
            continue
        ix = {h: i for i, h in enumerate(head)}
        for r in body:
            v = vt(r[ix["version"]]) if ix["version"] < len(r) else None
            if not v:
                continue
            if "change" in head:
                rows.append((v, (r[ix["type"]] if "type" in ix and ix["type"] < len(r) else "").lower()))
            else:
                versions.append(v)
    return versions, rows


def load_notes(brain):
    """[(slug, squashed title+keywords, status)] of the field notes under internal/."""
    out = []
    for root, _, files in os.walk(os.path.join(brain, "internal")):
        for f in sorted(files):
            if not f.endswith(".md") or f in ("INDEX.md", "INTERNAL-ONLY.md"):
                continue
            t = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
            fm = t[3:t.find("\n---", 3)] if t.startswith("---") else ""
            title = (re.search(r"^title:\s*(.+)$", fm, re.M) or [None, ""])[1]
            kw = (re.search(r"^keywords:\s*(.+)$", fm, re.M) or [None, ""])[1]
            st = (re.search(r"^status:\s*(\S+)", fm, re.M) or [None, "draft-unreviewed"])[1].strip("'\"")
            out.append((f[:-3], squash(title + " " + kw), st))
    return out


def judge(entry, brains, slugs):
    name = entry["module"]
    hit = None
    for bi, (root, br, _) in enumerate(brains):
        slug, how = br.find(name, entry.get("cid"), entry.get("slug") or slugs.get(name))
        if slug:
            hit = (bi, root, br, slug, how)
            break
    old, new = entry.get("old"), entry.get("new")
    target = vt(new or old or "") if (new or old) else None
    r = {"module": name, "old": old, "new": new, "kept": entry.get("kept", False), "brain": None, "slug": None,
         "how": None, "rows": 0, "window": 0, "window_up": 0, "newest": None, "notes": [], "why": []}
    if not hit:
        r["level"] = "UNKNOWN"
        r["why"].append("no brain table" + (f" (content id {entry['cid']})" if entry.get("cid") else "")
                        + ": add the module's release notes to the brain, or give --slug Module=slug")
        return r
    bi, root, br, slug, how = hit
    r.update(brain=bi, slug=slug, how=how, title=br.mods[slug]["title"])
    versions, rows = table_facts(br.mods[slug]["path"])
    r["rows"] = len(rows)
    allv = versions + [v for v, _ in rows]
    newest = max(allv, key=lambda v: v + (0,) * (6 - len(v))) if allv else None
    r["newest"] = ".".join(map(str, newest)) if newest else None
    lo, hi = vt(old) if old else None, vt(new) if new else None
    if lo and hi:
        inwin = [(v, t) for v, t in rows if cmpv(v, lo) > 0 and cmpv(v, hi) <= 0]
        r["window"] = len(inwin)
        r["window_up"] = sum(1 for _, t in inwin if t in MODULE_DEFAULT_TYPES)
    if not rows:
        r["why"].append(f"versions only, no release-note rows in modules/{slug}.md")
    if not target:
        r["why"].append("no version on the plan line")
    elif newest and cmpv(target, newest) > 0:
        r["why"].append(f"table ends at {r['newest']}, older than {new or old}: refresh the brain's table")
    r["level"] = "PARTLY" if r["why"] else "KNOWN"
    keys = {k for k in (squash(name), squash(r["title"])) if len(k) >= 3}
    r["notes"] = [(s, st) for s, text, st in brains[bi][2] if any(k in text for k in keys)]
    return r


def card(res, brains, to):
    n = {lv: sum(1 for r in res if r["level"] == lv) for lv in LEVELS}
    line = (f"brain coverage: {len(res)} modules: {n['KNOWN']} known, {n['PARTLY']} partly, {n['UNKNOWN']} unknown"
            + (f" (target {to})" if to else ""))
    out = ["# Brain coverage", "",
           "What the brain can say about this app's Marketplace modules before the run (braincover.py). KNOWN: a table "
           "with release-note rows up to the target. PARTLY: a table that cannot cover the jump (reason given). UNKNOWN: "
           "no table, a toolkit gap: read that module's release notes by hand.", ""]
    for i, (root, _, _) in enumerate(brains):
        out.append(f"Brain {i + 1}: {root}")
    out += ["", line, "", "| module | jump | level | brain table | rows in jump (upgrade types) | rows in table | "
            "table ends at | field notes | why |", "|---|---|---|---|---|---|---|---|---|"]
    order = {lv: i for i, lv in enumerate(LEVELS)}
    for r in sorted(res, key=lambda r: (-order[r["level"]], r["module"].lower())):
        jump = f"{r['old']} (kept)" if r["kept"] else f"{r['old'] or '?'} -> {r['new'] or '?'}"
        tab = (f"modules/{r['slug']}.md" + (f" (brain {r['brain'] + 1})" if len(brains) > 1 else "")) if r["slug"] else "-"
        win = "-" if r["kept"] or not r["slug"] else f"{r['window']} ({r['window_up']})"
        bad = [s for s, st in r["notes"] if st in ("wrong", "stale")]
        good = sum(1 for _, st in r["notes"] if st == "reviewed")
        nt = (f"{len(r['notes'])} ({good} reviewed" + (f", {len(bad)} wrong or stale: {', '.join(bad)}" if bad else "") + ")"
              ) if r["notes"] else "0"
        out.append(f"| {r['module']} | {jump} | {r['level']} | {tab} | {win} | {r['rows'] if r['slug'] else '-'} | "
                   f"{r['newest'] or '-'} | {nt} | {'; '.join(r['why'])} |")
    gaps = [r for r in res if r["level"] == "UNKNOWN"]
    out += ["", f"## Toolkit gaps ({len(gaps)})", ""]
    out += [f"- {r['module']}: {r['why'][0]}" for r in gaps] or ["none: every module has a brain table"]
    return line, out, gaps


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan"); ap.add_argument("--installed"); ap.add_argument("--to")
    ap.add_argument("--brain", action="append"); ap.add_argument("--slug", action="append", default=[])
    ap.add_argument("--md")
    a = ap.parse_args()
    roots = a.brain or default_brains()
    roots = [d for d in roots if os.path.isdir(os.path.join(d, "baseline", "versions", "modules"))]
    if not roots:
        print(f"braincover: no brain module tables (looked: {', '.join(a.brain or default_brains()) or 'none found'})",
              file=sys.stderr)
        return 2
    if not a.plan and not a.installed:
        print("braincover: give --plan and/or --installed", file=sys.stderr)
        return 2
    entries, seen = [], set()
    try:
        for e in read_plan(a.plan) if a.plan else []:
            if e.get("bad"):
                print(f"braincover: {a.plan} line {e['line']}: not a plan line: {e['module']}", file=sys.stderr)
                return 2
            entries.append(e); seen.add(e["module"])
        byname = {e["module"]: e for e in entries}
        for e in read_installed(a.installed) if a.installed else []:
            if e["module"] not in seen:
                entries.append(e)
            elif not byname[e["module"]].get("cid"):
                byname[e["module"]]["cid"] = e["cid"]   # a jump line has no content id; the installed list has it
    except OSError as x:
        print(f"braincover: {x}", file=sys.stderr)
        return 2
    slugs = dict(s.split("=", 1) for s in a.slug if "=" in s)
    brains = [(d, Brain(d), load_notes(d)) for d in roots]
    res = [judge(e, brains, slugs) for e in entries]
    line, out, gaps = card(res, brains, a.to)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    print(line)
    for r in res:
        if r["level"] != "KNOWN":
            print(f"{r['level']:7} {r['module']}: {'; '.join(r['why'])}")
    return 0 if all(r["level"] == "KNOWN" for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
