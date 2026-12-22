#!/usr/bin/env python3
"""targetpick.py: the target Mendix version, a question at triage (SKILL.md rule LTS-1, steps/triage.md item 2).

Two LTS lines are valid final rungs: 11.18 (latest LTS, released 2026-12-18) and 11.12 (the previous LTS, at its newest
patch). The recommendation comes from evidence, never from habit:
  - 11.12 when the app uses client-certificate authentication (REST, OData, web services): the 11.17.0 to 11.18.0 notes carry
    the known issue "the client certificate is not sent; do not upgrade until a fixed version is released"
    (playbooks/patch-windows.tsv PW8), when a module the app needs is not ready for 11.18, or when customer policy says so
    (--hold REASON);
  - 11.18 otherwise, and always for a source already on 11.13 to 11.17 (those apps used to be parked; 11.12 would be a
    downgrade). Such a source with client certificates is told to stay where it is until a fixed 11.18 patch.

  targetpick.py --source V [--app DIR|MPR] [--client-cert yes|no] [--hold REASON]          print the recommendation and the question
  targetpick.py ... --work W --mode auto                                                    and record it ASSUMED (step + DECISIONS.md)
  targetpick.py ... --work W --mode attended [--answer 11.18|11.12|stay --by NAME]          without --answer: the question, exit 13;
                                                                                            with it: record the person's answer CONFIRMED
  targetpick.py --detect --app DIR|MPR|ZIP [--work W]                                       only the client-certificate check: the CLIENT-CERT
                                                                                            line and its evidence, exit 0 (upgrade-pipeline.sh,
                                                                                            before the patch-window check; it records nothing)

Client-certificate use (the cheapest reliable signs; none seen is "not seen", never "not used": an environment can still set
ClientCertificateUsages in its own runtime settings, so the question says so):
  - model: a call action's HTTP configuration (Microflows$HttpConfiguration, the REST call and web service call actions)
    whose ClientCertificate identifier is not empty (an empty string is the default, read from a captured 10.24 model);
  - model: a runtime custom setting named ClientCertificates, ClientCertificatePasswords or ClientCertificateUsages
    (the documented Mendix runtime setting names) in a configuration;
  - javasource: a .java file (proxies left out) that names ClientCertificate. On its own this is "possible", never "yes": the
    Marketplace External Database Connector names it in its stock Java (for JDBC) in every app that holds it. It recommends
    11.18 with an "ask the owner" caveat, and does not refuse a target.
--client-cert yes|no overrides what the model says (the owner knows the environments). The record names both: what was found
and what the owner said. --detect --work W honours that answer only when it is CONFIRMED by a person in the newest ledger row of
the target question, and a "no" only while every certificate identifier and setting now in the model was shown to the owner then.

Records (decide.md): a step (steps.py, topic target:mendix-version) plus one DECISIONS.md line
`S-n | target: Mendix version | version | <choice> | <reason> | <who> | ASSUMED|CONFIRMED | closes by: triage item 2`.
Auto mode: approval assumed by the agent (a person's later answer replaces it). Attended mode: the answer goes through
decisions.py add (ledger row and step approval together). Then pick the patch: `mxversion.py --pick <line> --available ...`
with `--uses client-certificate` when the app uses client certificates.

An unknown state (no app given, no single .mpr, an unreadable model) is never "not used": the recommendation says the check
did not run, and auto mode records nothing and exits 2 (an unattended run never takes 11.18 on a check that did not run; pass
a readable --app or the owner's --client-cert). "Not seen" in auto mode is recorded with its residual risk: a certificate set
only in an environment's runtime settings is invisible to the check.

Exit: 0 ok, 2 bad input or (auto) client-certificate use unknown, 13 attended mode with no answer yet (ask, then rerun with --answer).
"""
import argparse, glob, json, os, re, subprocess, sys, tempfile, zipfile, zlib

BIN = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BIN)

LATEST, PREVIOUS = "11.18", "11.12"   # the two LTS lines a run may end on (LTS-1); update when the next LTS ships
TOPIC = "target:mendix-version"
NOT_SEEN = "not seen in the model or javasource (an environment can still set ClientCertificateUsages: ask)"
CONFIG_NAMES = ("ClientCertificates", "ClientCertificatePasswords", "ClientCertificateUsages")


def mm(v):
    m = re.match(r"^(\d+)\.(\d+)", v or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def find_mpr(app):
    if app.endswith(".mpr"):
        return app
    got = glob.glob(os.path.join(app, "*.mpr"))
    return got[0] if len(got) == 1 else None


def unpack_model(path, to):
    """The model of a project package (zip, mpk): the .mpr nearest the top (as the pipeline's fetch picks it), its
    mprcontents/ and javasource/. Returns the .mpr path, or None when the package holds no single nearest one."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        mprs = sorted((n for n in names if n.endswith(".mpr")), key=lambda n: n.count("/"))
        mprs = [n for n in mprs if n.count("/") == mprs[0].count("/")]
        if len(mprs) != 1:
            return None
        pre = mprs[0][:mprs[0].rfind("/") + 1]
        for n in names:
            if n.startswith(pre + "mprcontents/") or (n.startswith(pre + "javasource/") and n.endswith(".java")):
                z.extract(n, to)
        return z.extract(mprs[0], to)


class Possible(str):
    """The answer when only javasource names ClientCertificate: the files, as text."""


def client_cert(app):
    """(model evidence, javasource files, problem or None). app: a project folder, an .mpr or a project package (zip, mpk)."""
    if not (os.path.isfile(app) and not app.endswith(".mpr")):
        return model_cert(app)
    try:
        with tempfile.TemporaryDirectory() as d:
            mpr = unpack_model(app, d)
            return model_cert(mpr) if mpr else ([], [], "no single model file in the package")
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError) as e:   # RuntimeError: encrypted
        return [], [], f"the package could not be read ({type(e).__name__})"


def model_cert(app):
    """(model evidence, javasource files, problem or None). Raw BSON bytes: the reader needs no bson module and works on MPR v1 and v2."""
    from mprunits import unit_rows
    mpr = find_mpr(app)
    if not mpr or not os.path.exists(mpr):
        return [], [], "no single model file in the app folder"
    ev, java, calls, names = {}, [], {}, {}   # ev: key -> evidence line
    try:
        rows = unit_rows(mpr)
    except Exception as e:   # an unreadable model is said, never read as "no client certificate"
        return [], [], f"the model could not be read ({type(e).__name__})"
    empty = sum(1 for _, _, blob in rows if not blob)   # 0 in every healthy model: an MPR v2 lost (part of) its mprcontents/
    for _, _, blob in rows:
        if not blob:
            continue
        for m in re.finditer(rb"\x02ClientCertificate\x00", blob):
            n = int.from_bytes(blob[m.end():m.end() + 4], "little")
            if n > 1:
                val = blob[m.end() + 4:m.end() + 3 + n].decode("utf-8", "replace")
                calls[val] = calls.get(val, 0) + 1
        for nm in CONFIG_NAMES:
            raw = nm.encode() + b"\x00"
            for m in re.finditer(re.escape(raw), blob):
                if blob[m.start() - 4:m.start()] == len(raw).to_bytes(4, "little"):   # a string value, not a key
                    names[nm] = names.get(nm, 0) + 1
    for val, n in sorted(calls.items()):
        ev["identifier " + " ".join(val.split())] = (f"model: {n} call action(s) use client certificate identifier '{val}'")
    for nm, n in sorted(names.items()):
        ev[f"setting {nm}"] = f"model: runtime setting {nm} in {n} place(s)"
    js = os.path.join(os.path.dirname(os.path.abspath(mpr)), "javasource")
    if os.path.isdir(js):
        for f in sorted(glob.glob(os.path.join(js, "**", "*.java"), recursive=True)):
            if "proxies" in os.path.relpath(f, js).split(os.sep):
                continue
            try:
                if re.search(r"ClientCertificate", open(f, encoding="utf-8", errors="replace").read()):
                    java.append(os.path.relpath(f, os.path.dirname(js)))
            except OSError:
                pass
    if not ev and (empty or not rows):   # what was read shows nothing, but not everything was read
        return [], java, f"{empty} of {len(rows)} model documents have no readable content"
    return ev, java, None


def cert_state(ev, java, problem):
    """(the CLIENT-CERT text, cert for recommend(), the evidence lines)."""
    lines = list(dict(ev).values()) + [f"javasource: {f} names ClientCertificate" for f in java]
    if ev:
        return "yes", True, lines
    if problem:
        return f"unknown: {problem}", problem, lines
    if java:
        files = ", ".join(java[:5]) + (f" and {len(java) - 5} more" if len(java) > 5 else "")
        return f"possible: only javasource names it ({files})", Possible(files), lines
    return NOT_SEEN, False, lines


SAID = re.compile(r"^target \S+; client certificates: the owner said (yes|no); .*; certs: (\[.*\])$")


def owner_answer(work):
    """(yes|no, the certificate keys shown to the owner, name) from the newest ledger row of the target question, or None. Fails
    closed: a newest row that is no approval, not a person's (signer.py) or says nothing on client certificates is no answer,
    whatever an older row says. Only decisions.json is read: record() writes it for a person's answer, never for an ASSUMED one."""
    import steps
    from signer import is_person
    if os.path.basename(os.path.abspath(work)) == "rung2":   # the pipeline's second rung: the answer is in the run's own folder
        work = os.path.dirname(os.path.abspath(work))
    try:
        with open(os.path.join(work, "decisions.json"), encoding="utf-8") as f:
            rows = json.load(f)
        ids = {i for r in steps.fold(steps.events(work)) if r["topic"] == TOPIC for i in (r["id"], r.get("alias")) if i}
        r = [x for x in rows if x.get("item") in ids][-1]
        m = SAID.match(str(r.get("reason", "")))
        if not m or r.get("choice") != "approve" or not is_person(r.get("by"), r.get("source")):
            return None
        return m.group(1), set(json.loads(m.group(2))), r["by"]
    except (OSError, ValueError, IndexError, AttributeError, TypeError, KeyError, SystemExit):
        return None


def recommend(src, cert, hold, said=""):
    """(choice, reason, options). choice is LATEST, PREVIOUS or 'stay'; options are (key, text). cert: True, False (not seen)
    a Possible (only javasource names it) or a string (unknown: why the check did not run); neither reads as "no client
    certificates". said: what the owner answered, in which case nothing is claimed about what was seen."""
    s = mm(src)
    lat, prev = mm(LATEST), mm(PREVIOUS)
    if s >= lat:
        return LATEST, f"the source {src} is on {LATEST} or later already: take the newest {LATEST} patch, never downgrade", [
            (LATEST, f"{LATEST} at its newest patch")]
    if s > prev:   # 11.13 to 11.17: formerly parked; 11.12 would be a downgrade
        opts = [(LATEST, f"{LATEST} (latest LTS)"), ("stay", f"stay on {src} for now (the run ends with a report, no convert)")]
        if cert is True:
            own = {(11, 15): "11.16.0 fixes it, 11.17.0 to 11.18.0 have it again", (11, 17): "11.17.0 to 11.18.0"}.get(s)
            own = f"; the source {src} itself already has this known issue ({own})" if own else ""
            return "stay", (f"the app uses client certificates and {LATEST}.0 does not send them (known issue, no fixed version "
                            f"yet){own}; {PREVIOUS} would be a downgrade from {src}: stay until a fixed {LATEST} patch"), opts
        if hold:
            return "stay", f"{hold}; {PREVIOUS} would be a downgrade from {src}", opts
        return LATEST, f"the source {src} is on a non-LTS 11.x above {PREVIOUS}: the next LTS is {LATEST}{unknown_tail(cert)}", opts
    opts = [(LATEST, f"{LATEST} (latest LTS)"), (PREVIOUS, f"{PREVIOUS} at its newest patch (previous LTS)")]
    if cert is True:
        return PREVIOUS, (f"the app uses client certificates and {LATEST}.0 does not send them (known issue: do not upgrade "
                          f"until a fixed version; also on 11.17); {PREVIOUS} at its newest patch has the fix"), opts
    if hold:
        return PREVIOUS, hold, opts
    if cert is False and not said:
        return LATEST, (f"no client certificates seen in the model or javasource and no reason to hold: {LATEST} is the latest LTS "
                        "(residual risk: a certificate set only in an environment's runtime settings is not visible to this check)"), opts
    return LATEST, f"{LATEST} is the latest LTS and no reason to hold was given{unknown_tail(cert)}", opts


def unknown_tail(cert):
    if isinstance(cert, Possible):
        return (f"; client-certificate use is POSSIBLE (only javasource names it: {cert}): {LATEST}.0 does not send client "
                "certificates, so ask the owner before taking it")
    return (f"; client-certificate use NOT checked ({cert}): {LATEST}.0 does not send client certificates, so ask before "
            f"taking it") if isinstance(cert, str) else ""


def run(cmd):
    p = subprocess.run([sys.executable, *cmd], capture_output=True, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout + p.stderr)
        sys.exit(2)
    return p.stdout


def say_of(choice, src):
    return f"Stay on Mendix {src} for now." if choice == "stay" else f"Upgrade to Mendix {choice} at its newest patch."


def record(work, src, rec, reason, opts, choice, by, state, said="", certs=()):
    import steps
    sid = steps.find_topic(work, TOPIC) if os.path.exists(os.path.join(work, "steps.jsonl")) else None
    keys = [k for k, _ in opts]
    # the step's text is plain words (steps.py refuses a file name): the files and identifiers stay in DECISIONS.md and the ledger
    plain = re.sub(r"javasource/[^,)]+(, javasource/[^,)]+)*", "Java files", reason.replace(said, said.split(";")[0]) if said else reason)
    if not sid:
        out = run([os.path.join(BIN, "steps.py"), "propose", "--work", work, "--new", "--topic", TOPIC,
                   "--title", "Target Mendix version", "--found", f"The app is on Mendix {src}. {plain[0].upper()}{plain[1:]}.",
                   "--say", say_of(choice, src), "--why", f"Recommended: {say_of(rec, src)}",
                   *sum([["--option", t] for _, t in opts], []), "--recommend", str(keys.index(rec))])
        sid = out.split()[0]
    elif state == "ASSUMED":
        print(f"targetpick: {sid} already holds the target question; nothing added")
        return sid
    else:
        run([os.path.join(BIN, "steps.py"), "propose", "--work", work, "--id", sid, "--say", say_of(choice, src)])
    if state == "CONFIRMED":
        run([os.path.join(BIN, "decisions.py"), "add", "--work", work, "--item", sid, "--choice", "approve", "--by", by,
             "--source", "chat", "--reason", f"target {choice}" + (f"; {said}; certs: {json.dumps(sorted(certs))}" if said else "")])
    why = reason if choice == rec else f"the person chose it over the recommendation ({reason})"
    cell = lambda t: str(t).replace("|", "/")   # a free-text --hold or name must not split the pipe row
    line = f"{sid} | target: Mendix version | version | {cell(choice)} | {cell(why)} | {cell(by)} | {state} | closes by: triage item 2\n"
    with open(os.path.join(work, "DECISIONS.md"), "a", encoding="utf-8") as f:
        f.write(line)
    print(f"DECISION {line.rstrip()}")
    return sid


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", help="the app's current Mendix version (mxversion.py app/)")
    ap.add_argument("--detect", action="store_true", help="only report client-certificate use of --app")
    ap.add_argument("--app", help="the app folder or .mpr: read for client-certificate use")
    ap.add_argument("--client-cert", choices=("yes", "no"), help="the owner's answer; overrides what the model shows")
    ap.add_argument("--hold", help=f"a reason to stay on {PREVIOUS}: a module not ready for {LATEST}, customer policy")
    ap.add_argument("--work")
    ap.add_argument("--mode", choices=("auto", "attended"), help="Interview mode (auto = unattended)")
    ap.add_argument("--answer", help=f"attended: the person's answer ({LATEST}, {PREVIOUS} or stay)")
    ap.add_argument("--by", default="agent")
    a = ap.parse_args()
    if a.detect:
        if not a.app:
            ap.error("--detect needs --app")
        found = client_cert(a.app)
        text, cert, lines = cert_state(*found)
        owner = owner_answer(a.work) if a.work else None
        if owner and owner[0] == "yes":
            text, lines = "yes", lines + [f"owner: {owner[2]} answered yes (CONFIRMED)"]
        elif owner and set(found[0]) - owner[1]:
            lines.append(f"owner: {owner[2]} answered no, but newer evidence was not shown then ({', '.join(sorted(set(found[0]) - owner[1]))}): ask again")
        elif owner:
            text = f"no: the owner's CONFIRMED answer ({owner[2]}); found: {text}"
        print(f"CLIENT-CERT {text}")
        for e in lines:
            print(f"  {e}")
        return 0
    if not a.source:
        ap.error("--source is required")
    s = mm(a.source)
    if not s or s[0] not in (9, 10, 11):
        print(f"targetpick: --source {a.source!r} is not a 9.x, 10.x or 11.x version", file=sys.stderr); return 2
    print(f"SOURCE {a.source}")
    seen = client_cert(a.app) if a.app else ({}, [], "no app folder given")
    text, cert, lines = cert_state(*seen)
    said = ""
    if a.client_cert:
        found = f"yes ({'; '.join(lines)})" if cert is True else text
        said = f"client certificates: the owner said {a.client_cert}; found: {found}"
        cert = a.client_cert == "yes"
        text = f"{a.client_cert} (the owner's answer); found: {found}"
    print(f"CLIENT-CERT {text}")
    for e in lines:
        print(f"  {e}")
    rec, reason, opts = recommend(a.source, cert, a.hold, said)
    if said:
        reason += f"; {said}"
    print(f"RECOMMEND {rec}: {reason}")
    print("QUESTION Which Mendix version should this upgrade end on?")
    for n, (k, t) in enumerate(opts, 1):
        print(f"  {n}. {t}{' (recommended)' if k == rec else ''}")
    print(f"  {len(opts) + 1}. something else")
    if rec != "stay":
        print(f"NEXT mxversion.py --pick {rec} --available <patches with notes>{' --uses client-certificate' if cert is True else ''}")
    if not a.work:
        return 0
    if not a.mode:
        print("targetpick: --work needs --mode auto|attended", file=sys.stderr); return 2
    os.makedirs(a.work, exist_ok=True)
    if a.mode == "auto":
        if isinstance(cert, str) and not isinstance(cert, Possible):   # an unattended run never takes 11.18 on a check that did not run
            print(f"targetpick: client-certificate use unknown ({cert}): nothing recorded. Pass a readable --app, or "
                  "--client-cert yes|no from the owner", file=sys.stderr)
            return 2
        record(a.work, a.source, rec, reason, opts, rec, "agent", "ASSUMED")
        print(f"TARGET {rec} ASSUMED (Interview mode auto: the recommendation, a person's answer replaces it)")
        return 0
    if not a.answer:
        print("ASK the person (AskUserQuestion, or the numbered list), end the turn, then rerun with --answer and --by")
        return 13
    if a.answer not in [k for k, _ in opts]:
        print(f"targetpick: --answer {a.answer!r} is not an option: {', '.join(k for k, _ in opts)}", file=sys.stderr); return 2
    from signer import is_person
    if not is_person(a.by, "chat") or a.by.lstrip().startswith("<"):   # "<name>": the printed command pasted as it is
        print(f"targetpick: --answer needs --by NAME, the person who answered, not {a.by!r}", file=sys.stderr); return 2
    record(a.work, a.source, rec, reason, opts, a.answer, a.by, "CONFIRMED", said, seen[0])
    print(f"TARGET {a.answer} CONFIRMED by {a.by}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
