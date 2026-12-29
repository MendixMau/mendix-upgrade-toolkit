#!/usr/bin/env python3
"""refresh_modules.py: bring the brain's Marketplace module tables up to date, without rebuilding them (GH-429).

  refresh_modules.py gaps [CID ...]    per module table: the versions the Marketplace has and the table does not (no CID = every table)
  refresh_modules.py fetch CID ...     adds those versions to module-changes-new.jsonl and prints their release notes to read
  refresh_modules.py apply             writes the records of module-changes-new.jsonl into the tables

Between fetch and apply somebody reads the notes and adds one record per bullet to module-changes-new.jsonl:
  {"record": "change", "content_id": 117187, "version": "4.8.0", "change_type": "fix", "upgrade_relevant": false, "affected": [...],
   "text": "...", "replaced_by": "", "source": "https://marketplace.mendix.com/link/component/117187"}
The rules are those of extract_sp.py (SYSTEM); change_type may also be migration-step. A version whose notes say nothing gets "no_notes": true
on its version record. apply refuses when a version has neither, so no version enters a table unread.

apply changes modules/<slug>.md, the same section of modules-compat.md, the line in modules-index.md and the counts in SUMMARY.md. Existing rows
stay as they are, a second apply changes nothing, and nothing is written when one record or table is wrong. The Studio Pro counts in SUMMARY.md
come from matrix/SUMMARY.md when build_matrix.py was run.
gaps and fetch ask marketplace-api.mendix.com through upgrade-toolkit/bin/marketplace.py and need MENDIX_PAT.
--versions-dir DIR and --records FILE replace the brain's own (tests). Exit: 0, 1 = gaps found, 2 = refused, 3 = network.
"""
import argparse, html, json, re, sys
from pathlib import Path

from build_matrix import UPG, esc, load, vkey

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TYPES = UPG + ("fix", "improvement", "feature", "security")
VHEAD = "| version | published | min Mendix |\n|---|---|---|\n"
CHEAD = "| version | type | change | affected | replaced by |\n|---|---|---|---|---|\n"
LINK = "https://marketplace.mendix.com/link/component/"


class Refused(Exception):
    pass


class Table:
    """One modules/<slug>.md: head (title to the marketplace link), version rows, the line for older versions, change rows."""
    def __init__(self, path):
        self.path, t = path, path.read_text(encoding="utf-8")
        m = re.match(r"# (.*) \(Marketplace component (\d+)\)\n", t)
        if not m or VHEAD not in t:
            raise Refused(f"{path.name}: not a module table")
        self.name, self.cid = m.group(1), int(m.group(2))
        self.head, rest = t.split(VHEAD, 1)
        vers, _, ch = rest.partition("\n" + CHEAD)
        rows = vers.splitlines()
        self.older = [r for r in rows if r.startswith("| … ")]
        self.vers = [r for r in rows if r and r not in self.older]
        self.changes = ch.splitlines()
        if self.text() != t:
            raise Refused(f"{path.name}: has lines this script would lose")

    def body(self):
        return VHEAD + "".join(r + "\n" for r in self.vers + self.older) + (
            "\n" + CHEAD + "".join(r + "\n" for r in self.changes) if self.changes else "")

    def text(self):
        return self.head + self.body()

    def section(self):
        """The same table as it stands in modules-compat.md."""
        return f'## {esc(self.name)} <a id="{self.cid}"></a>\n' + self.head.rstrip("\n").rsplit("\n", 1)[-1] + "\n\n" + self.body()

    def cells(self, i):
        return [r.split("|")[i].strip() for r in self.vers]

    def total(self):
        return len(self.vers) + sum(int(re.search(r"\d+", r).group()) for r in self.older)

    def missing(self, api):
        """Versions of the Marketplace the table neither lists nor can count under 'older versions'."""
        have, newest, low = set(self.cells(1)), max(self.cells(2)), min(map(vkey, self.cells(1)))
        return [v for v in api if v["versionNumber"] not in have
                and (not self.older or v["publicationDate"][:10] > newest or vkey(v["versionNumber"]) > low)]


def tables(d, cids=()):
    out = {}
    for p in sorted((d / "modules").glob("*.md")):
        m = re.search(r"\(Marketplace component (\d+)\)", p.read_text(encoding="utf-8").split("\n", 1)[0])
        if m and (not cids or int(m.group(1)) in cids):
            out[int(m.group(1))] = Table(p)
    lost = set(cids) - set(out)
    if lost:
        raise Refused("no table in the brain for content id " + ", ".join(map(str, sorted(lost))))
    return out


def plain(notes):
    t = re.sub(r"<li[^>]*>", "\n- ", re.sub(r"\r", "", notes or ""))
    return re.sub(r"\n\s*\n+", "\n", html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</?(?:br|p|h\d|ul|ol)\b[^>]*>", "\n", t)))).strip()


def ask(todo):
    sys.path.insert(0, str(ROOT / "upgrade-toolkit" / "bin"))
    import marketplace
    for cid, t in todo.items():
        try:
            yield t, t.missing(marketplace.versions(cid))
        except marketplace.Stop as e:
            print(f"refresh_modules.py: {t.name}: {e}", file=sys.stderr)
            sys.exit(e.code if e.code in (2, 3) else 3)


def check(recs, known):
    changes = {(r["content_id"], r["version"]) for r in recs if r.get("record") == "change"}
    vers = [(r["content_id"], r["version"]) for r in recs if r.get("record") == "version"]
    versions = set(vers)
    if len(vers) != len(versions):
        raise Refused("two version records for " + ", ".join(sorted({f"{c} {v}" for c, v in vers if vers.count((c, v)) > 1})))
    for n, r in enumerate(recs, 1):
        key, where = (r["content_id"], r["version"]), f"record {n} ({r['content_id']} {r['version']})"
        if r.get("record") == "version":
            if key not in changes and not r.get("no_notes"):
                raise Refused(f"{where}: no change record and no no_notes: read its release notes first")
        elif r.get("record") != "change" or r.get("change_type") not in TYPES or not r.get("text") or not isinstance(r.get("upgrade_relevant"), bool):
            raise Refused(f"{where}: a change record needs change_type ({', '.join(TYPES)}), upgrade_relevant and text")
        elif not str(r.get("source", "")).startswith(f"{LINK}{r['content_id']}"):
            raise Refused(f"{where}: source is not the module's Marketplace link")
        elif key not in versions and r["version"] not in known[r["content_id"]].cells(1):
            raise Refused(f"{where}: no version record, and the table does not list this version")


def apply(d, recs):
    tabs = tables(d, {r["content_id"] for r in recs})
    check(recs, tabs)
    compat, index, summary = ((d / f).read_text(encoding="utf-8") for f in ("modules-compat.md", "modules-index.md", "SUMMARY.md"))
    done, records = [], 0
    for cid, t in tabs.items():
        old, line = t.section(), re.compile(r"^(\| \[[^\n]*\]\(modules/%s\) \|[^|\n]*\|[^|\n]*)\|.*$" % re.escape(t.path.name), re.M)
        if compat.count(old) != 1 or len(line.findall(index)) != 1:
            raise Refused(f"{t.path.name}: modules-compat.md or modules-index.md does not hold the same table")
        mine = [r for r in recs if r["content_id"] == cid]
        listed = set(t.cells(1))
        new = [r for r in mine if r["record"] == "version" and r["version"] not in listed]
        fresh = {r["version"] for r in new}
        records += sum(r["version"] in fresh for r in mine)
        t.vers = sorted(t.vers + [f"| {r['version']} | {r['published']} | {r.get('min_mendix') or '?'} |" for r in new],
                        key=lambda x: vkey(x.split("|")[1]), reverse=True)
        rows = [f"| {r['version']} | {r['change_type']} | {esc(r['text'])} | {esc(', '.join(r.get('affected') or []))} | {esc(r.get('replaced_by'))} |"
                for r in mine if r["record"] == "change" and (r["change_type"] in UPG or r["upgrade_relevant"])]
        rows = [x for x in rows if x not in t.changes]
        t.changes = sorted(rows + t.changes, key=lambda x: vkey(x.split("|")[1]), reverse=True)
        compat = compat.replace(old, t.section())
        index = line.sub(lambda m: f"{m.group(1)}| {t.cells(1)[0]} | {t.cells(3)[0]} | {t.total()} | {len(t.changes)} |", index)
        done.append(f"{t.name}: {len(new)} version(s), {len(rows)} upgrade row(s) added, newest {t.cells(1)[0]}")
    nums = re.findall(r"\| (\d+) \| (\d+) \|$", index, re.M)
    summary = re.sub(r"(module records: )(\d+)", lambda m: m.group(1) + str(int(m.group(2)) + records), summary)
    summary = re.sub(r"^- Modules: .*$", f"- Modules: {len(nums)} items, {sum(int(a) for a, _ in nums)} versions, {sum(int(b) for _, b in nums)} upgrade rows",
                     summary, flags=re.M)
    sp = HERE / "matrix" / "SUMMARY.md"
    for pat in (r"^Studio Pro change records: \d+", r"^- Studio Pro 9: .*$", r"^- Studio Pro 10: .*$", r"^- Studio Pro 11: .*$") if sp.exists() else ():
        m = re.search(pat, sp.read_text(encoding="utf-8"), re.M)
        if m:
            summary = re.sub(pat, lambda _: m.group(), summary, flags=re.M)
    for p, s in [(t.path, t.text()) for t in tabs.values()] + [(d / "modules-compat.md", compat), (d / "modules-index.md", index), (d / "SUMMARY.md", summary)]:
        p.write_text(s, encoding="utf-8", newline="\n")
    print("\n".join(done))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("gaps", "fetch", "apply")); ap.add_argument("cid", nargs="*", type=int)
    ap.add_argument("--versions-dir", type=Path, default=ROOT / "brain" / "baseline" / "versions")
    ap.add_argument("--records", type=Path, default=HERE / "module-changes-new.jsonl")
    a = ap.parse_args()
    if a.what == "apply":
        return apply(a.versions_dir, load(a.records)) or 0
    if a.what == "fetch" and not a.cid:
        ap.error("fetch needs the content ids")
    behind = 0
    known = {(r["content_id"], r["version"]) for r in load(a.records)}
    for t, new in ask(tables(a.versions_dir, set(a.cid))):
        behind += bool(new)
        if new:
            print(f"{t.name} ({t.cid}): table ends at {t.cells(1)[0]}, {len(new)} version(s) missing: {', '.join(v['versionNumber'] for v in new)}")
        for v in new if a.what == "fetch" else ():
            if (t.cid, v["versionNumber"]) not in known:
                with a.records.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"record": "version", "content_id": t.cid, "module": t.name, "version": v["versionNumber"],
                                        "published": v["publicationDate"][:10], "min_mendix": v["minSupportedMendixVersion"]}, ensure_ascii=False) + "\n")
            print(f"--- {t.name} {v['versionNumber']}\n{plain(v['releaseNotes']) or '(no release notes)'}\n")
    print(f"{behind} module table(s) behind the Marketplace")
    return int(behind > 0 and a.what == "gaps")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Refused, KeyError, ValueError) as e:
        e = e if isinstance(e, Refused) else f"a record is not readable or misses a field ({type(e).__name__}: {e})"
        print(f"refresh_modules.py: refused, nothing written: {e}", file=sys.stderr)
        sys.exit(2)
