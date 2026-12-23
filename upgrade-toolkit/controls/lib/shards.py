#!/usr/bin/env python3
"""Split run-controls.sh over CI runners, and check that the parts together are the whole.

  shards.py range K/N SUITE     the first and last line of shard K, one line "FROM TO"
  shards.py check DIR N SUITE   DIR holds the N record files (run-controls.sh --ran); exit 1 when a control is lost, ran
                                twice or failed, when a shard did not finish, or when a name in SUITE has no result
  shards.py weights DIR SUITE   a new shard-weights.tsv from one whole run on one machine: run-controls.sh --fast
                                --shard 1/1 --ran DIR/1 (CI runners differ by up to 1.7 times, so not from a CI run of N parts)

A shard is a run of whole sections ("# --- " headings) in file order, because controls inside a section build on each
other's files. A section whose controls also read what controls of the section above wrote has a line "# shard: goes with
the section above" right over its heading: never cut there. Setup code needs no such line, it runs in every shard.
Shard K runs all setup code up to its last line and only its own controls, then stops, so later shards pay more setup
than early ones and get fewer controls.

What `check` proves, and what not:
  1. The last shard walks the whole file and records every control it meets, its own or not. Each of those ran exactly once.
  2. That walk does not meet a control behind a condition that is false in it, for instance because a control of another
     shard writes the file it looks for. So every name written out after ctl or skip in SUITE must have a result too, or
     be in shard-not-in-ci.tsv with the reason why it never runs in CI. A line there that is no longer true is red.
  3. NOT proved: a control behind such a condition whose name comes from a loop or a variable. `check` prints how many
     places in SUITE do that.
A new control belongs to the shard of its section. A new section needs no weight: it is estimated from its controls."""
import collections, os, re, sys

WEIGHTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shard-weights.tsv")
NOT_IN_CI = os.path.join(os.path.dirname(WEIGHTS), "shard-not-in-ci.tsv")
TOGETHER = "# shard: goes with the section above"
SLOWEST = 15        # controls named in the summary of a run
# a ctl or skip call: at the start of a command, maybe after VAR=value, and its first argument.
# Every line that is no comment counts, also inside a here-document: a parser that skips those can lose real controls
# (a <<'PY' in a quoted string that closes with PY" never seems to end). Text that only looks like a call
# can give a false red.
CALL = re.compile(r"""(?:^|[;&|({]|\b(?:then|else|do)\b)\s*(?:\w+=\S*\s+)*(?:ctl|skip) +("[^"]*"|'[^']*'|[^\s;]+)""")
HINT = f"""  A control that is red or has no result here and is fine without --shard mostly needs a file that a control in another
  section writes; that section ran on another runner. Then do one of these:
    - the section right above writes it: put the line '{TOGETHER}' right over this section's heading
    - otherwise: make the file in setup code, outside ctl
  See "Controls and the CI parts" in CONTRIBUTING.md."""
PER_CONTROL = 0.2   # seconds, for a section without a recorded weight (the average over the suite)


def die(msg):
    print("shards: " + msg, file=sys.stderr)
    sys.exit(2)


def sections(suite):
    """[(first line, heading, number of ctl lines)]; section 1 also holds everything above its heading."""
    out, prev = [], ""
    with open(suite, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if prev.startswith(TOGETHER) and not line.startswith("# --- "):
                die(f"line {n - 1}: '{TOGETHER}' belongs right over a section heading")
            if line.startswith("# --- ") and not (out and prev.startswith(TOGETHER)):
                out.append([n if out else 1, line[6:].strip(" -\n"), 0])
            elif out and re.match(r"\s*ctl ", line):
                out[-1][2] += 1
            prev = line
    return out


def written(suite):
    """({name: line} of every ctl or skip with its name written out, number of places where the name holds a variable)"""
    names, variable = {}, 0
    with open(suite, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.lstrip().startswith("#"):
                continue
            for m in CALL.finditer(line):
                name = m[1].strip("\"'")
                if "$" in name:
                    variable += 1
                else:
                    names.setdefault(name, n)
    return names, variable


def no_result(suite, have, broken):
    """(red lines, summary line): names written in SUITE without a result, against shard-not-in-ci.tsv. With a BROKEN shard
    (no record, or not finished) every control of it has none, so those names are not listed."""
    names, variable = written(suite)
    listed, bad = {}, []
    if os.path.exists(NOT_IN_CI):
        with open(NOT_IN_CI, encoding="utf-8") as f:
            for line in f:
                if line.strip() and not line.startswith("#"):
                    name, _, why = line.rstrip("\n").partition("\t")
                    listed[name] = why.strip()
    f = os.path.basename(NOT_IN_CI)
    for name, line in names.items():
        if not broken and name not in have and name not in listed:
            bad.append(f"NO RESULT {name} (line {line}): it did not run and was not skipped. If it can never run in CI "
                       f"(field evidence, a Mac, a database), add '{name}<TAB>why' to controls/{f}; if it should, see below")
    for name, why in listed.items():
        if name not in names:
            bad.append(f"STALE {name}: in controls/{f}, but run-controls.sh has no such name: remove that line")
        elif name in have:
            bad.append(f"STALE {name}: in controls/{f}, but it has a result in this run: remove that line")
        elif not why:
            bad.append(f"NO REASON {name}: its line in controls/{f} needs a tab and why it never runs in CI")
    return bad, (f"names written in the file: {sum(n in have for n in names)} of {len(names)} have a result, "
                 f"{sum(n in names and n not in have for n in listed)} are listed as never run in CI; not checked: names made by a loop or "
                 f"a variable, {variable} places"
                 + ("; names without a result are not listed, as a shard is missing or did not finish" if broken else ""))


def weights(path):
    w = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip() and not line.startswith("#"):
                    ctl, setup, head = line.rstrip("\n").split("\t")
                    w[head] = (float(ctl), float(setup))
    return w


def cut(secs, n, w):
    """[(from line, to line)] of the n shards (to line 0 = the end of the file): the split with the smallest slowest shard."""
    if n > len(secs):
        die(f"{n} shards, but the suite has {len(secs)} sections")
    cost = [w.get(h, (c * PER_CONTROL, 0.0)) for _, h, c in secs]
    cs, su = [0.0], [0.0]   # running totals of control and setup seconds
    for c, s in cost:
        cs.append(cs[-1] + c); su.append(su[-1] + s)
    # best[j] = (slowest shard, cuts) with the first j sections in k shards
    best = {0: (0.0, [0])}
    for k in range(1, n + 1):
        nxt = {}
        for j in [len(secs)] if k == n else range(k, len(secs) - (n - k) + 1):
            nxt[j] = min((max(b, cs[j] - cs[i] + su[j]), cuts + [j]) for i, (b, cuts) in best.items() if i < j)
        best = nxt
    cuts = best[len(secs)][1]
    return [(secs[a][0], secs[b][0] - 1 if b < len(secs) else 0) for a, b in zip(cuts, cuts[1:])]


def spec(text):
    m = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text)
    if not m or int(m[1]) > int(m[2]):
        die(f"--shard needs K/N with K from 1 to N, got '{text}'")
    return int(m[1]), int(m[2])


def read(directory):
    """{K: record}; one record file per shard, written by run-controls.sh --ran."""
    recs = []
    for name in sorted(os.listdir(directory)):
        r = {"file": name, "head": None, "rows": [], "end": False}
        with open(os.path.join(directory, name), encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if p[0] == "shard":
                    r["head"] = p[1:]
                elif p[0] == "end":
                    r["end"] = True
                else:
                    r["rows"].append((p[0], p[1], int(p[2]), float(p[3].replace(",", ".")), float(p[4].replace(",", "."))))
        recs.append(r)
    return recs


def check(directory, n, suite):
    secs, bad = sections(suite), []
    want = cut(secs, n, weights(WEIGHTS))
    by = collections.defaultdict(list)
    for r in read(directory):
        by[r["head"][0] if r["head"] else "?"].append(r)
    ran, walk, broken = [], [], False
    for k in range(1, n + 1):
        rs = by.pop(f"{k}/{n}", [])
        if len(rs) != 1:
            bad.append(f"shard {k}/{n}: {len(rs)} record files, want 1")
            broken = True
            continue
        r = rs[0]
        if [int(x) for x in r["head"][1:]] != list(want[k - 1]):
            bad.append(f"shard {k}/{n}: ran lines {'-'.join(r['head'][1:])}, want {want[k - 1][0]}-{want[k - 1][1]}")
        if not r["end"]:
            bad.append(f"shard {k}/{n}: stopped before the end of its lines")
            broken = True
        ran += [x for x in r["rows"] if x[0] != "other"]
        if k == n:
            walk = [x[1] for x in r["rows"]]
    bad += [f"{r['file']}: not a record of shard 1..{n}" for rs in by.values() for r in rs]
    have, all_ = collections.Counter(x[1] for x in ran), collections.Counter(walk)
    bad += [f"LOST {c}: in the suite, ran in no shard" for c in sorted(all_ - have)]
    bad += [f"EXTRA {c}: ran more often than the last shard met it" for c in sorted(have - all_)]
    v = collections.Counter(x[0] for x in ran)
    bad += [f"FAIL {x[1]}" for x in ran if x[0] == "FAIL"]
    if not walk:
        bad.append("no control at all")
    unseen, summary = no_result(suite, have, broken)
    bad += unseen
    print(f"controls: {sum((all_ & have).values())} of {sum(all_.values())} that the last shard met ran exactly once over {n} shards "
          f"({v['ok']} passed, {v['FAIL']} failed, {v['SKIP']} skipped), {len(secs)} sections")
    print(summary)
    for b in bad:
        print("  " + b)
    if unseen or v["FAIL"]:
        print(HINT)
    times = sorted(((x[4] - x[3], x[1]) for x in ran), reverse=True)   # for the reader: no limit, never red
    print(f"test time: {sum(t for t, _ in times):.0f} s over all shards, setup code not counted; the {min(SLOWEST, len(times))} slowest:")
    for t, c in times[:SLOWEST]:
        print(f"  {t:6.1f} s  {c}")
    return 1 if bad else 0


def new_weights(directory, suite):
    secs = sections(suite)
    def head(line):
        return [h for first, h, _ in secs if first <= line][-1]
    ctl, setup = collections.Counter(), collections.Counter()
    recs = read(directory)
    if len(recs) != 1 or recs[0]["head"][0] != "1/1" or not recs[0]["end"]:
        die(f"{directory} must hold the record of one finished --shard 1/1 run")
    prev = None
    for r in recs:
        for _, _, line, start, end in r["rows"]:
            ctl[head(line)] += end - start
            if prev is not None:
                setup[head(line)] += start - prev
            prev = end
    print("# Seconds per section of run-controls.sh on a CI runner: its controls, its setup code, its heading. They only decide how\n"
          "# even the shards are; a missing or old row never loses a control. New table: run-controls.sh --fast --shard 1/1\n"
          "# --ran DIR/1, then lib/shards.py weights DIR run-controls.sh.")
    for _, h, _ in secs:
        print(f"{ctl[h]:.1f}\t{setup[h]:.1f}\t{h}")
    return 0


def main(a):
    if len(a) == 3 and a[0] == "range":
        k, n = spec(a[1])
        print(*cut(sections(a[2]), n, weights(WEIGHTS))[k - 1])
        return 0
    if len(a) == 4 and a[0] == "check" and os.path.isdir(a[1]) and a[2].isdigit() and int(a[2]) > 0:
        return check(a[1], int(a[2]), a[3])
    if len(a) == 3 and a[0] == "weights" and os.path.isdir(a[1]):
        return new_weights(a[1], a[2])
    die("usage: shards.py range K/N SUITE | check DIR N SUITE | weights DIR SUITE")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
