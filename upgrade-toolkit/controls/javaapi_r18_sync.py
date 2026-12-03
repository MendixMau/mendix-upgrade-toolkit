"""Control: replacements.tsv R18 and the R18 rows of java-api.tsv name the same removed Java APIs.

Why: R18 (replacement_check.py) decides HIT or clear for the row; javaapi.py reads the same Java call by call and the proposal
closes the row as "checked: not used in this app" when javaapi.py finds no call site. When R18 learned new terms (#189, #258)
and java-api.tsv did not, R18 said HIT on an app where javaapi.py said "checked: not used". This compares the two on the probes
in controls/fixtures/javaapi/r18-probes.tsv (one Java line per API):
  - every top-level alternative of R18's java: regex matches at least one probe (a new R18 term needs a probe);
  - on every probe, R18 matches  <=>  some java-api.tsv R18 row matches, except rows declared "beyond-R18:" in java-api.tsv's
    header comment, which R18 must then NOT match (a row R18 never flags, read only by javaapi.py);
  - every java-api.tsv R18 row matches at least one probe (a new row needs a probe).

  javaapi_r18_sync.py [--replacements playbooks/replacements.tsv] [--table playbooks/java-api.tsv] [--probes FILE]
Exit 0 = in step, 1 = drift (each listed), 2 = a table could not be read."""
import argparse, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TK = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(TK, "bin"))
import javaapi  # noqa: E402
import replacement_check  # noqa: E402


def top_alternatives(rx):
    """The top-level |-alternatives of a regex (outside groups and character classes)."""
    out, cur, depth, i, cls = [], "", 0, 0, False
    while i < len(rx):
        c = rx[i]
        if c == "\\":
            cur += rx[i:i + 2]; i += 2; continue
        if cls:
            cls = c != "]"
        elif c == "[":
            cls = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "|" and depth == 0:
            out.append(cur); cur = ""; i += 1; continue
        cur += c; i += 1
    return out + [cur]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replacements", default=os.path.join(TK, "playbooks", "replacements.tsv"))
    ap.add_argument("--table", default=os.path.join(TK, "playbooks", "java-api.tsv"))
    ap.add_argument("--probes", default=os.path.join(HERE, "fixtures", "javaapi", "r18-probes.tsv"))
    a = ap.parse_args()
    try:
        r18 = [r for r in replacement_check.read_table(a.replacements) if r["id"] == "R18"]
        rows = [r for r in javaapi.read_table(a.table) if r["row"] == "R18"]
        beyond = set()
        for ln in open(a.table, encoding="utf-8"):
            m = re.search(r"beyond-R18:\s*(.*)$", ln) if ln.startswith("#") else None
            beyond |= set(m.group(1).split()) if m else set()
        probes = [ln.rstrip("\n").split("\t", 1) for ln in open(a.probes, encoding="utf-8") if ln.strip() and not ln.startswith("#")]
    except (OSError, ValueError, replacement_check.TableError) as e:
        print(f"javaapi_r18_sync: cannot read a table: {e}")
        return 2
    if len(r18) != 1:
        print("javaapi_r18_sync: replacements.tsv has no R18 row")
        return 2
    java = [arg for ands in r18[0]["ast"] for neg, kind, own, arg in ands if kind == "java" and not neg]
    other = [f"{kind}:{arg}" for ands in r18[0]["ast"] for neg, kind, own, arg in ands if kind != "java"]
    alts = [x for rx in java for x in top_alternatives(rx)]
    bad = []
    for alt in alts:
        if not any(re.search(alt, p) for _, p in probes):
            bad.append(f"R18-NO-PROBE /{alt}/: add a probe line to {os.path.basename(a.probes)} and a java-api.tsv row")
    used = set()
    for pid, p in probes:
        clean = javaapi.blank_comments(p)
        rhit = any(re.search(rx, p) for rx in java)
        jhit = [r["id"] for r in rows if r["rx"].search(clean)]
        used |= set(jhit)
        inside = [j for j in jhit if j not in beyond]
        if rhit and not inside:
            bad.append(f"R18-ONLY {pid}: R18 says HIT, javaapi.py would say 'checked: not used' ({p.strip()})")
        elif inside and not rhit:
            bad.append(f"JAVAAPI-ONLY {pid}: {' '.join(inside)} match, R18 does not ({p.strip()}); add the term to R18 or declare the row beyond-R18")
        elif rhit and [j for j in jhit if j in beyond]:
            bad.append(f"BEYOND-BUT-FLAGGED {pid}: {' '.join(j for j in jhit if j in beyond)} is declared beyond-R18 but R18 matches ({p.strip()})")
    for r in rows:
        if r["id"] not in used:
            bad.append(f"ROW-NO-PROBE {r['id']}: no probe line matches its find; add one to {os.path.basename(a.probes)}")
    print(f"javaapi_r18_sync: R18 {len(alts)} Java alternatives ({', '.join(other) or 'no other clauses'} not Java source), "
          f"java-api.tsv {len(rows)} R18 rows ({len(beyond)} beyond R18: {' '.join(sorted(beyond)) or '-'}), {len(probes)} probes: "
          + ("in step" if not bad else f"{len(bad)} drift"))
    for b in bad:
        print(b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
