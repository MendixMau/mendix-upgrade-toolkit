#!/usr/bin/env python3
"""Find the company brain: the folder whose baseline/versions holds the Studio Pro version tables.

Order: $UPG_BRAIN, then UPG_BRAIN= in ~/.config/upgrade-toolkit/local.env, then the first ~/Mendix/*-brain folder with
version tables (a folder ending in -test only when nothing else has tables), then the brain this repo ships
(<repo>/brain, else the old name <repo>/company-brain-test/brain, found from this file's own location; GF-10; UPG_BRAIN_SHIPPED=0 skips it). Prints the path, or nothing and exit 1.

Old path, one release only: an UPG_BRAIN or local.env entry that ends in company-brain-test/brain and has no tables is read as
the renamed <same repo>/brain when that has tables, with a note on stderr to update the setting (env.sh files written by
setup-container.sh before the rename carry the old path). Drop OLD_NAME and this fallback in the release after the rename.

`--describe` prints one line, always exit 0, for triage and the gate summary (DV-3): `brain: <path> (from UPG_BRAIN|local.env|tools
folder|shipped toolkit brain)`, or `brain: none found (looked: ...) - set UPG_BRAIN=<path>`. The search order is unchanged; this only says what it found.
`--describe --to VERSION[,VERSION]`, at the start of a run, adds, per version, a line starting `brain: OLD` when the tables do not reach the target, and a line starting
`toolkit: OLD` when this clone does not hold the newest commit of its main branch (GH-429: a run on an 11.18.0 app read a brain that ended at 11.16.1,
43 commits behind; main had the rows). It asks the clone's own remote with git ls-remote, changes nothing, and says nothing when there is no git or no answer; UPG_TOOLKIT_CHECK=0 leaves the question out.

Cold test WM1: the default was the literal text ~/Mendix/<company>-brain, which never matches a folder, so the
release-note check never ran unless a person had set UPG_BRAIN.
"""
import glob
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path


# GF-10: the brain this repo ships (SETUP.md says so); upgrade-toolkit/bin/brainpath.py -> <repo>/brain.
# The old name <repo>/company-brain-test/brain stays a candidate for one release, for checkouts that still hold it.
_REPO = Path(__file__).resolve().parent.parent.parent
OLD_NAME = os.path.join("company-brain-test", "brain")
SHIPPED_CANDIDATES = [str(_REPO / "brain"), str(_REPO / OLD_NAME)]
SHIPPED = SHIPPED_CANDIDATES[0]


def has_tables(d):
    return bool(glob.glob(os.path.join(d, "baseline", "versions", "studio-pro-upgrade-*.md")))


def shipped():
    """The shipped brain folder that holds version tables, or None. Read only: nothing writes into it."""
    for c in SHIPPED_CANDIDATES:
        if has_tables(c):
            return c
    return None


def renamed(d):
    """The renamed brain for an old <repo>/company-brain-test/brain path that has no tables, else None (one release only)."""
    p = os.path.normpath(os.path.expanduser(d))
    if not p.endswith(os.sep + OLD_NAME):
        return None
    new = os.path.join(os.path.dirname(os.path.dirname(p)), "brain")
    return new if has_tables(new) else None


def from_local_env():
    p = Path.home() / ".config" / "upgrade-toolkit" / "local.env"
    try:
        for line in p.read_text().splitlines():
            line = line.strip()
            if line.startswith("UPG_BRAIN="):
                return os.path.expanduser(line.split("=", 1)[1].strip().strip("'\""))
    except OSError:
        pass
    return None


def find():
    """(path, how) of the brain, or (None, why not)."""
    for how, d in (("UPG_BRAIN", os.environ.get("UPG_BRAIN")), ("local.env", from_local_env())):
        if d:
            if has_tables(d):
                return d, how
            new = renamed(d)
            if new:
                print(f"brainpath: {how} points at the old path {d}; using {new} (update {how} to it, the old path stops working next release)",
                      file=sys.stderr)
                return new, how
            return None, f"{how} points at {d}, which has no baseline/versions tables"
    cands = sorted(c for c in glob.glob(str(Path.home() / "Mendix" / "*-brain*")) if os.path.isdir(c) and has_tables(c))
    cands.sort(key=lambda c: c.endswith("-test"))
    if cands:
        return cands[0], "found under ~/Mendix"
    sh = shipped() if os.environ.get("UPG_BRAIN_SHIPPED") != "0" else None
    if sh:
        return sh, "shipped in this repo"
    return None, "no folder under ~/Mendix holds brain version tables (set UPG_BRAIN, or UPG_BRAIN= in ~/.config/upgrade-toolkit/local.env)"


def describe():
    """The one visibility line (DV-3): which brain was found and by which source, or that none was and where it looked."""
    path, how = find()
    if path:
        src = how if how in ("UPG_BRAIN", "local.env") else ("shipped toolkit brain" if how == "shipped in this repo" else "tools folder")
        return f"brain: {path} (from {src})"
    env, loc = os.environ.get("UPG_BRAIN"), from_local_env()
    looked = [f"UPG_BRAIN {env + ' has no baseline/versions tables' if env else 'unset'}",
              f"local.env {loc + ' has no baseline/versions tables' if loc else 'no entry'}",
              "~/Mendix/*-brain none", "this repo none"]
    return "brain: none found (looked: " + ", ".join(looked) + ") - set UPG_BRAIN=<path>"


def table_age(brain, to):
    """The `brain: OLD` line when the tables hold no row at or above the target in its own minor line (11.18 for 11.18.0), else None."""
    want = tuple(int(x) for x in re.findall(r"\d+", to)[:3])
    if len(want) < 2:
        return None
    want += (0,) * (3 - len(want))
    try:
        text = Path(brain, "baseline", "versions", f"studio-pro-upgrade-{want[0]}.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    try:   # a patch without a row an upgrader must know is in the records only; never the toolkit's own records for another brain
        text += Path(brain).resolve().parent.joinpath("releasenotes", "sp-changes.jsonl").read_text(encoding="utf-8")
    except OSError:
        pass
    rows = {tuple(map(int, m)) for m in re.findall(r'(?:^\| |"version": ")(\d+)\.(\d+)\.(\d+)', text, re.M)}
    line = [r for r in rows if r[:2] == want[:2]]
    if line and max(line) >= want:
        return None
    ends = max(line or [r for r in rows if r < want], default=None)
    return (f"brain: OLD for this run: it holds nothing on Studio Pro {'.'.join(map(str, want))}"
            + (f" (the last one before it is {'.'.join(map(str, ends))})" if ends else "")
            + ". Read the release notes above that on docs.mendix.com/releasenotes/studio-pro/, or update the brain before the run")


def clone_age(root=_REPO):
    """The `toolkit: OLD` line when the clone does not hold the newest commit of its remote's main branch, else None. Reads only."""
    def git(*a):
        r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
                           start_new_session=True,   # ssh asks for a passphrase on /dev/tty itself: without a terminal it cannot
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        return r.returncode, r.stdout.strip()
    if os.environ.get("UPG_TOOLKIT_CHECK") == "0":
        return None
    try:
        if Path(git("rev-parse", "--show-toplevel")[1] or os.devnull).resolve() != Path(root).resolve():
            return None   # a copy without its own .git, for example inside somebody else's repository
        rc, out = git("ls-remote", "origin", "refs/heads/main")
        sha = out.split()[0] if rc == 0 and out else ""
        if not sha or git("merge-base", "--is-ancestor", sha, "HEAD")[0] == 0:
            return None
        rc, n = git("rev-list", "--count", f"HEAD..{sha}")   # only when the commit was already fetched
    except (OSError, subprocess.SubprocessError):
        return None
    return (f"toolkit: OLD: this clone is {n + ' commit(s) ' if rc == 0 else ''}behind main, and so is the brain it ships. "
            f"Before the run starts: git -C {shlex.quote(str(root))} pull --ff-only origin main. Never update in the middle of a run")


def main(argv):
    if "--describe" in argv:
        print(describe())
        to = argv[argv.index("--to") + 1] if "--to" in argv[:-1] else None
        path = find()[0] if to else None
        for line in [table_age(path, t) for t in to.split(",") if path] + [clone_age()] if to else ():
            if line:
                print(line)
        sys.exit(0)
    path, how = find()
    if path:
        print(path)
        sys.exit(0)
    print(how, file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
