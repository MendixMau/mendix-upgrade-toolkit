#!/usr/bin/env python3
"""heldreplays.py: which changes of the app are still missing after the module updates (replay-held.txt), and which of them are closed.

  heldreplays.py setagain --work W [--app A]   keep the "<Module> set-again: <every change>" lines of W/replay-held.txt right: one for each module
                                               that was updated after a person answered "update and set the changes again afterwards" (planloss.py)
  heldreplays.py open --work W [--app A]       print the lines nobody closed, with the reason; exit 0 none, 3 some
  heldreplays.py closed --work W [--app A]     print the closed ones and what closed them
  heldreplays.py renew --work W --module M     a new update of M starts: its acks so far were about an earlier one and move to
                                               W/replay-held-ack-earlier.txt, so they close nothing of this update

A line is closed in W/replay-held-ack.txt, per module: an ack that names another module closes nothing.
  <Module> exit ... / <Module> held: ...   any line that starts with the module's name, with a reason (upgrade-pipeline.sh writes these lines)
  <Module> set-again: ...                  "<Module> set again in commit <sha>": a commit of the app after the module's update that changes the model or
                                           its files, and whose message names the module; no commit of the toolkit but "replay: <Module>". Or a
                                           person's word: "<Module> may go, by NAME via chat". An agent's "may go" closes nothing.
"""
import argparse, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signer  # noqa: E402

HELD, ACK = "replay-held.txt", "replay-held-ack.txt"
PROOF = ("The run checked only that this commit changed the app after the update, not that every change on the list is back. "
         "Check them in the app.")
SAY = "'{0} set again in commit <sha>' (its message must name {0}; a commit the toolkit made does not count, except 'replay: {0}'), or a person's word: '{0} may go, by NAME via chat'"
APPFILES = re.compile(r"\.mpr$|^mprcontents/|(^|/)(theme|themesource|javascriptsource|javasource|widgets|userlib|vendorlib)/")


def rd(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def git(app, *args):
    r = subprocess.run(["git", "-C", app, *args], capture_output=True, text=True, errors="replace")
    return r.stdout if r.returncode == 0 else None


def app_dir(work, app=None):
    d = app or "".join(rd(os.path.join(work, "state", "app-dir"))[:1]).strip()
    # a copied work folder: the app folder is the sibling of work/ with the same name
    return d if os.path.isdir(d) else os.path.join(os.path.dirname(os.path.abspath(work)), os.path.basename(d or "app"))


def update_commit(app, mod, work):
    """The run's last stepupdate commit of the module, or None: it was not updated. The run starts at the commit baseline stored (a second
    rung has its own; an "original" or rung-start commit that is there marks it too)."""
    start = next((s for f in ("rung-start-rev", "original-rev") for s in rd(os.path.join(work, "state", f))[:1]), "").strip()
    since = [start + "..HEAD"] if start and git(app, "merge-base", "--is-ancestor", start, "HEAD") is not None else []
    for x in (git(app, "log", "--format=%H%x00%s%x00%b%x01", *since) or "").split("\x01"):
        sha, _, rest = x.strip("\n").partition("\0")
        subject, _, body = rest.partition("\0")
        if re.match(rf"step: {re.escape(mod)} \S+ \(stepupdate", subject):
            return sha
        if re.search(r"^Upgrade-Change: config (run|rung)-start$", body, re.M):
            return None   # what is older belongs to an earlier upgrade
    return None


def setagain(work, app):
    import planloss
    f = os.path.join(work, HELD)
    old = rd(f)
    answers = planloss.answers_of(work)
    new = list(old)
    for u in (planloss.load(work) or {}).get("unseen") or []:
        name, m = planloss.unseen_name(u), u["modules"][0]
        d = answers.get(name)
        if not name.startswith(planloss.OWN) or not planloss.explicit(name, d) or planloss.outdated(work, name, d[2]):
            continue   # a line of an earlier answer stays
        again = planloss.AGAIN in d[2]
        if again and not update_commit(app, m["name"], work) or not again and not d[2].startswith("update "):
            continue
        new = [ln for ln in new if not ln.startswith(m["name"] + " set-again: ")]
        if again:
            new.append(f"{m['name']} set-again: {'; '.join(m['changes'])}")
    if sorted(new) != sorted(old):
        if new:
            with open(f, "w", encoding="utf-8") as o:
                o.write("".join(ln + "\n" for ln in new))
        else:
            os.remove(f)
    return [ln for ln in new if " set-again: " in ln]


def commit_problem(app, mod, sha, work):
    """Why this commit does not show that the module's changes were set again, or ""."""
    full = (git(app, "rev-parse", "--verify", "-q", sha + "^{commit}") or "").strip()
    if not full or git(app, "merge-base", "--is-ancestor", full, "HEAD") is None:
        return f"commit {sha} is not in the app's history"
    up = update_commit(app, mod, work)
    if not up or up == full or git(app, "merge-base", "--is-ancestor", up, full) is None:
        return f"commit {sha} is not after the update of {mod}"
    msg, word = git(app, "log", "-1", "--format=%B", full) or "", rf"(?<!\w){re.escape(mod)}(?!\w)"
    if re.search(r"^Changed-By: toolkit\s*$", msg, re.M) and not re.match(rf"replay: {word}", msg):
        return f"commit {sha} was made by the toolkit, not to set these changes again"
    if not re.search(word, msg):
        return f"the message of commit {sha} does not name {mod}"
    if not any(APPFILES.search(x) for x in (git(app, "show", "--format=", "--name-only", full) or "").splitlines()):
        return f"commit {sha} changes nothing in the model or the app's files"
    return ""


def ack(ln):
    """(module, what is said) of a line of replay-held-ack.txt: a list, a table or plain lines; None for anything else."""
    m = re.match(r"[\s\-*`>|]*(?:\d+[.)]\s+)?[*`]*([^\s:,;|`*]+)[\s:,|`*]*(.*)", ln)
    return (m.group(1).rstrip("."), m.group(2)) if m and not ln.lstrip().startswith("#") else None


def renew(work, mod):
    f, lines = os.path.join(work, ACK), rd(os.path.join(work, ACK))
    old = [ln for ln in lines if (ack(ln) or ("",))[0] == mod]
    if old:
        with open(os.path.join(work, "replay-held-ack-earlier.txt"), "a", encoding="utf-8") as o:
            o.write("".join(ln + "\n" for ln in old))
        with open(f, "w", encoding="utf-8") as o:
            o.write("".join(ln + "\n" for ln in lines if ln not in old))
    return old


def judged(work, app=None):
    """[(line, closed by, why it is open)] of replay-held.txt."""
    app, out, acks = app_dir(work, app), [], {}
    there = os.path.exists(os.path.join(work, ACK))
    for ln in rd(os.path.join(work, ACK)):
        if a := ack(ln):
            acks.setdefault(a[0], []).append((ln.strip(), a[1]))
    for ln in rd(os.path.join(work, HELD)):
        if not ln.strip():
            continue
        mod, mine = ln.split()[0], acks.get(ln.split()[0], [])
        if not mine:
            why = f"{ACK} has no line that starts with {mod}" + (" (an ack counts for the module it names only)" if there else "")
            out.append((ln, "", why))
        elif not ln.startswith(mod + " set-again: "):
            out.append((ln, mine[-1][0], ""))
        else:
            why = f"{ACK} names neither a commit nor a person's word"
            for a, says in mine:
                # the exact words, at the start: "not set again yet, see commit X" says nothing was done
                sha = re.match(r"set again in commit[\s`'\"]+([0-9a-f]{7,40})\b", says, re.I)
                said = re.search(r"(?:^|[;,.]\s*|\band )(?:they |the changes |the rest )?may go\b(?:.*?\bby (.+?) via (\S+?)(?=[:;,.]|\s|$))?", says)
                bad = commit_problem(app, mod, sha.group(1).lower(), work) if sha else None
                person = said and said.group(1) and signer.is_person(*said.groups())
                if said and bad != "":   # either closes it: the commit, or the person's word
                    bad = "" if person else (f"only a person can say the changes may go, not '{said.group(1)}' via {said.group(2)}" if said.group(1)
                                             else "'may go' needs the person's name")
                if bad == "":
                    out.append((ln, a if person else f"{a}\n    {PROOF}", ""))
                    break
                why = bad or why
            else:
                out.append((ln, "", why))
    return out


def open_lines(work, app=None):
    return [(ln, why) for ln, _by, why in judged(work, app) if why]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("setagain", "open", "closed", "renew"))
    ap.add_argument("--work", required=True); ap.add_argument("--app"); ap.add_argument("--module")
    a = ap.parse_args()
    if a.cmd == "renew":
        if not a.module:
            ap.error("renew needs --module")
        print("\n".join(renew(a.work, a.module)))
        return 0
    if a.cmd == "setagain":
        print("\n".join(setagain(a.work, app_dir(a.work, a.app))))
        return 0
    if a.cmd == "closed":
        print("\n".join(f"{ln}\n    closed by: {by}" for ln, by, why in judged(a.work, a.app) if not why))
        return 0
    rows = open_lines(a.work, a.app)
    for ln, why in rows:
        print(f"{ln}\n    open: {why}" + (f"; close it with {SAY.format(ln.split()[0])}" if " set-again: " in ln else ""))
    return 3 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
