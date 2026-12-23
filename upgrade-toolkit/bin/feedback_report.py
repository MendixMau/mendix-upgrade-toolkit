#!/usr/bin/env python3
"""feedback_report.py: at the end of every run, harvest what it taught and write FEEDBACK-REPORT.md, no LLM.

The pipeline calls this from its exit trap, so a run that stops (an environment fault, a judgment stop, a crash) leaves
the same report as one that passes. Before this, bin/harvest.py only ran when a person remembered steps/report.md 3c.

  <work>/learnings/              harvest.py drafts (toolkit; brain drafts in learnings/brain/ when UPG_BRAIN is set)
  <work>/FEEDBACK-REPORT.md      where the run stopped and why, the drafts, and how to send both back: the learnings
                                 by PR (submit-learnings.sh), a toolkit bug as a GitHub issue with a summary to paste

The issue summary holds metadata only (versions, step, exit code, the headings of NEEDS-JUDGMENT.md), never log text,
and goes through the same denylist as harvest.py; a hit leaves the summary out and says so.

The report also holds a prefilled issue link (issues/new?title=&body=&labels=field-report, URL-encoded, at most URL_MAX
characters; a longer summary is cut and says so) and stdout carries it as one line, "Hit something? <url>". A denylist hit
writes no link and says so. The agent shows the summary and the link in chat and asks before filing (SKILL.md).

usage: feedback_report.py --work DIR --exit N [--step STEP] [--code CODE] [--source V] [--target V]
Never fails the run: exit 0 always, except 2 for a bad call. UPG_HARVEST=0 skips the harvest (the report still comes).
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse

B = pathlib.Path(__file__).resolve().parent
TK = B.parent

MEANING = {
    0: "gate PASS, nothing left for a person",
    2: "usage or version-path error",
    3: "missing tool or setup, or an mxcli of another version (an environment fault, not the app)",
    4: "a fixed step failed unexpectedly (likely a toolkit or environment bug: worth an issue)",
    10: "mx check / build / start errors after the upgrade: repair needed",
    11: "journeys INVALID or FAIL on the old or the new app",
    12: "diff or gate items need a comparison by a person",
    13: "a module plan or a module decision is missing",
    14: "the upgrade proposal awaits sign-off",
    15: "the owner paused the run",
    143: "stopped from outside while this step ran (a kill, or its terminal or session ended): the step is not done, rerun the same command",
}


def deny_pattern():
    out = subprocess.run(["bash", "-c", f'. "{B}/private_names.sh" >/dev/null 2>&1; printf %s "${{DENY:-}}"'],
                         capture_output=True, text=True)
    return out.stdout.strip()


def toolkit_rev():
    r = subprocess.run(["git", "-C", str(TK), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


DEFAULT_REPO = "MendixMau/mendix-upgrade-toolkit"  # when the checkout has no GitHub origin


def issues_url():
    r = subprocess.run(["git", "-C", str(TK), "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.match(r"(?:https://|git@)github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", r.stdout.strip())
    return f"https://github.com/{m.group(1) if m else DEFAULT_REPO}/issues/new"


URL_MAX = 6000


def issue_link(base, title, text):
    """Prefilled new-issue URL for TEXT, at most URL_MAX characters: the summary is cut (and says so) until it fits."""
    if not base.startswith("https://"):
        return ""
    def build(body):
        q = urllib.parse.urlencode({"title": title, "body": body, "labels": "field-report"}, quote_via=urllib.parse.quote)
        return f"{base}?{q}"
    body = "Summary from FEEDBACK-REPORT.md (read for customer, host and person names before sending):\n\n```\n" + text + "\n```\n"
    url = build(body)
    cut = "\n```\n\n(summary cut to fit the link; the full text is in FEEDBACK-REPORT.md)\n"
    while len(url) > URL_MAX and len(text) > 40:
        text = text[: int(len(text) * 0.8)]
        body = "Summary from FEEDBACK-REPORT.md (read for customer, host and person names before sending):\n\n```\n" + text + cut
        url = build(body)
    return url if len(url) <= URL_MAX else ""


def main():
    ap = argparse.ArgumentParser(usage=__doc__.split("usage: ")[1].split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--exit", type=int, required=True)
    ap.add_argument("--step", default="")
    ap.add_argument("--code", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--target", default="")
    a = ap.parse_args()
    work = pathlib.Path(a.work)
    if not work.is_dir():
        print(f"feedback_report: no work folder {work}", file=sys.stderr)
        return 2

    learn = work / "learnings"
    if os.environ.get("UPG_HARVEST", "1") == "0":
        harvest = "skipped (UPG_HARVEST=0)"
    elif not a.code:
        harvest = "skipped: no app code name (set UPG_APP_CODE, or write it to state/app-code, then run bin/harvest.py)"
    else:
        cmd = [sys.executable, "-I", str(B / "harvest.py"), "--work", str(work), "--code", a.code, "--inbox", str(learn)]
        if os.environ.get("UPG_BRAIN"):
            cmd += ["--to", "both", "--brain-inbox", str(learn / "brain")]
        else:
            cmd += ["--to", "toolkit"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        harvest = next((l for l in lines if l.startswith("harvest:")), lines[-1] if lines else f"harvest.py exit {r.returncode}")
        if r.returncode == 1:
            harvest += " (denylist hit: that place was not written)"
    drafts = sorted(p.relative_to(work) for p in learn.rglob("*.md")) if learn.is_dir() else []
    tk = [d for d in drafts if d.parts[:2] != ("learnings", "brain")]
    dry = ""
    if tk:   # the leak checks now, so the cockpit's learnings card shows what Send would do before anyone presses it
        script = os.environ.get("UPG_LEARNINGS_SUBMIT") or str(B / "submit-learnings.sh")
        r = subprocess.run(["bash", script, "toolkit", "--inbox", str(learn), "--dry-run"], capture_output=True, text=True)
        dry = (r.stdout + r.stderr).strip() + f"\nexit {r.returncode}"
        (learn / ".dry-run.txt").write_text(dry + "\n")

    meaning = MEANING.get(a.exit, "unexpected failure (no exit code of the pipeline legend): worth an issue")
    nj = work / "NEEDS-JUDGMENT.md"
    heads = [l.strip() for l in nj.read_text(errors="replace").splitlines() if l.startswith("## ")][:12] if nj.is_file() else []
    issue = [f"toolkit {toolkit_rev()}", f"upgrade {a.source or '?'} -> {a.target or '?'}",
             f"stopped at step: {a.step or 'end of run'}", f"exit {a.exit}: {meaning}"]
    if heads:
        issue += ["needs judgment:"] + [f"  {h[3:]}" for h in heads]
    issue_text = "\n".join(issue)
    deny = deny_pattern()
    title = f"Field report: exit {a.exit} at {a.step or 'end of run'} (toolkit {toolkit_rev()})"
    if deny and re.search(deny, issue_text + "\n" + title, re.I):
        issue_text = "(left out: it matches the private denylist; write the issue by hand)"
        link = ""
    else:
        link = issue_link(issues_url(), title, issue_text)

    rel_learn = "learnings"
    out = [
        "# Feedback report",
        "",
        f"Exit {a.exit} at {a.step or 'the end of the run'}: {meaning}.",
        "",
        "## What the run taught",
        "",
        f"{harvest}",
        "",
    ]
    out += [f"- `{d}`" for d in drafts] or ["No drafts."]
    out += [
        "",
        "## Send it back",
        "",
        f"1. **Learnings.** Read each draft in `{rel_learn}/`, then press Send on the cockpit card \"Send ... back to the toolkit\" (or say so",
        f"   in chat). By hand: `bin/submit-learnings.sh toolkit --inbox {rel_learn} --dry-run`,",
        "   then without `--dry-run`: one branch, one PR to the public toolkit (no write access: it forks for you with `gh`, or",
        "   prints the manual steps). Brain drafts (`learnings/brain/`) go with `bin/submit-learnings.sh brain --inbox learnings/brain`:",
        "   to your private brain; internal drafts stay there. Public sharing needs `--public` and files you reviewed and marked `confidentiality: public`.",
        f"2. **A toolkit bug** (exit 3 or 4 that is not your machine, a wrong verdict, a crash): open {issues_url()}",
        "   and paste the summary below. Read it first: no customer, app, host or person names.",
        "",
    ]
    if dry:
        out += ["Dry run of the send, now:", "", "```", dry, "```", ""]
    out += [
        "## Summary for an issue",
        "",
        "```",
        issue_text,
        "```",
        "",
    ]
    if link:
        out += ["## Prefilled issue link", "", "Open it, read the text for names, then submit:", "", link, ""]
    else:
        out += ["## Prefilled issue link", "", "None: the summary was left out (private denylist) or the link could not be built. Write the issue by hand.", ""]
    (work / "FEEDBACK-REPORT.md").write_text("\n".join(out))
    print(f"feedback: {work / 'FEEDBACK-REPORT.md'} ({len(drafts)} draft(s))")
    print(f"Hit something? {link}" if link else "feedback: no issue link (the summary matches the private denylist, or it is too long to cut); write the issue by hand")
    # the last lines the person sees: where to send it (the public toolkit takes every user's learnings; exit codes unchanged)
    if a.exit in (3, 4) or a.exit not in MEANING:
        print(f"toolkit bug? the issue summary is in {work / 'FEEDBACK-REPORT.md'} (section 'Summary for an issue'): read it for names, then paste it into {issues_url()}")
    if drafts:   # a hint alone was never acted on (field report): the card asks, and the agent asks in chat at every stop (SKILL.md)
        print(f"{len(drafts)} learnings drafted, not sent: the cockpit asks 'Send them back' (decisions.py pending --work {work} lists it;"
              f" by hand: bin/submit-learnings.sh {'toolkit' if tk else 'brain'} --inbox {learn if tk else learn / 'brain'} --dry-run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
