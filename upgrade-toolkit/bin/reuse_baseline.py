#!/usr/bin/env python3
"""Rung 2's baseline from rung 1's after-pass, when nothing changed in between (backlog 146).

    reuse_baseline.py stamp AFTER_WORK --mda NEW_MDA --seed FROZEN_DB [--standin 0|1]
    reuse_baseline.py seed PRIOR_AFTER_WORK GEN_DIR BEFORE_WORK --mda OLD_MDA --seed SEED_DB [--standin 0|1] [--prior-gen DIR]

FSM field report: rung 2 walked every journey on its old app ("before-picked"), about half of a 5-6 h step, while that
old app is rung 1's new app, started on a copy of the same frozen database, and rung 1 had just walked the same
journeys on it (its "after" pass). Walking them again proves nothing new.

stamp (rung 1, after the after-pass): writes AFTER_WORK/reuse-stamp.json: sha256 of the .mda the after-pass ran on, the
frozen database it was copied from, the stand-in flag and the sha256 of run_journeys.py. A later rebuild of the new app
(heal) changes the .mda, so the stamp no longer matches and nothing is reused.

seed (rung 2, before the before-picked pass): when the stamp matches (the same .mda bytes, rung 2 seeded from that same
database, the same stand-in flag and journey runner), every journey whose file is byte for byte the one rung 1 walked
(GEN_DIR/journeys/<role>/<id>.journey.json against PRIOR_GEN, default PRIOR_AFTER_WORK/../journeys) and that rung 1
walked to a PASS or FAIL keeps that verdict, its effects and its screenshots. BEFORE_WORK/before-picked/summary.json is
written with them ("reused_from" names the source and the count) and the journey set of GEN_DIR, so the new app's
--compare pins this rung's set. The rest is listed one per line ("walk: <id> (<why>)") for run_journeys --resume.

A journey not walked in rung 1 (INVALID, SKIPPED, deferred by a cap, app down, blocked by its entry step) is walked
again. When a journey that needs data on the way (a second, third or destructive pass, run_journeys.data_waves) must
be walked, nothing is reused: its rows come from the first-pass journeys on the same database, and a reused journey
never ran on this one.

Exit: 0 = every journey reused, the old app need not start; 1 = some reused, walk the rest with --resume; 3 = nothing
reused (the reason is printed; the pass runs as before); 2 = usage error.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_journeys as rj  # noqa: E402

STAMP = "reuse-stamp.json"
REUSED = ("PASS", "FAIL")
NOT_WALKED = ("app_down", "deferred", "blocked_by_entry")
RJ = Path(rj.__file__)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def stamp_of(mda, seed, standin):
    return {"mda_sha256": sha(mda), "seed": seed, "standin": bool(int(standin)), "runner_sha256": sha(RJ)}


def journey_files(gen_dir):
    """{relative path under <gen>/journeys: (id, file)} of every generated journey file."""
    j = Path(gen_dir) / "journeys"
    return {str(f.relative_to(j)): (rj.read_journey(f)["id"], f) for f in sorted(j.glob("*/*.journey.json"))} if j.is_dir() else {}


def needs_data(f):
    d = rj.read_journey(f)
    return bool(d.get("_path_needs") or d.get("_destructive") or rj.destructive_scope(d))


def cmd_stamp(a):
    out = Path(a.work)
    if not (out / "after" / "summary.json").is_file():
        print(f"reuse_baseline: no {out / 'after' / 'summary.json'}: no stamp", file=sys.stderr)
        return 3
    (out / STAMP).write_text(json.dumps(stamp_of(a.mda, a.seed, a.standin), indent=1) + "\n")
    print(f"stamp: {out / STAMP}")
    return 0


def nothing(why):
    print(f"reuse: none ({why}); the old app walks every journey")
    return 3


def cmd_seed(a):
    prior = Path(a.prior)
    psum, pst = prior / "after" / "summary.json", prior / STAMP
    if not psum.is_file():
        return nothing(f"no prior after-pass at {psum}")
    if not pst.is_file():
        return nothing(f"the prior after-pass has no {STAMP}")
    want = json.loads(pst.read_text())
    have = stamp_of(a.mda, a.seed, a.standin)
    diff = [k for k in ("mda_sha256", "seed", "standin", "runner_sha256") if want.get(k) != have[k]]
    if diff:
        why = {"mda_sha256": "the old app is not the .mda the prior after-pass ran on",
               "seed": f"seeded from {a.seed}, the prior after-pass from {want.get('seed')}",
               "standin": "the stand-in setting differs", "runner_sha256": "the journey runner changed"}
        return nothing("; ".join(why[k] for k in diff))
    prior_sum = json.loads(psum.read_text())
    pj = prior_sum.get("journeys", {})
    old = journey_files(a.prior_gen or prior.parent / "journeys")
    reuse, walk = {}, []
    for rel, (jid, f) in journey_files(a.gen_dir).items():
        s, o = pj.get(jid), old.get(rel)
        if o is None or o[1].read_bytes() != f.read_bytes():
            why = "new or changed journey"
        elif not s or s.get("verdict") not in REUSED or any(s.get(k) for k in NOT_WALKED):
            why = f"not walked to PASS or FAIL in the prior rung ({(s or {}).get('verdict', 'absent')})"
        else:
            reuse[jid] = s
            continue
        walk.append((jid, why, f))
    if not reuse:
        return nothing("no journey of this set was walked in the prior rung as it is now")
    dw = [jid for jid, _, f in walk if needs_data(f)]
    if dw:
        return nothing(f"{len(dw)} journey(s) that need data must be walked ({', '.join(dw[:3])}"
                       f"{', ...' if len(dw) > 3 else ''}): their rows come from the first pass on the same database")
    out = Path(a.before) / "before-picked"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    journeys = {}
    for jid, s in reuse.items():
        journeys[jid] = {k: v for k, v in s.items() if k not in ("compare", "screen", "effect")}
        journeys[jid]["reused"] = "after"
    shots = 0
    for d in sorted((prior / "after").glob("shots-*")):
        for p in sorted(d.iterdir()):
            m = rj.SHOT.match(f"{d.name}/{p.name}")
            if m and m.group(1) in reuse:
                (out / d.name).mkdir(exist_ok=True)
                shutil.copy2(p, out / d.name / p.name)
                shots += 1
    summary = {"label": "before-picked", "port": prior_sum.get("port"), "login_path": prior_sum.get("login_path"),
               "engine_patches": prior_sum.get("engine_patches"), "data_backend": prior_sum.get("data_backend"),
               "journey_set": rj.journey_set(a.gen_dir), "roles": prior_sum.get("roles", {}), "journeys": journeys,
               "reused_from": {"summary": str(psum.resolve()), "journeys": len(reuse), "walk": len(walk), "shots": shots}}
    if prior_sum.get("park"):
        summary["park"] = prior_sum["park"]
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"reuse: {len(reuse)} journeys from {psum} ({shots} screenshots); walk: {len(walk)}")
    for jid, why, _ in walk:
        print(f"walk: {jid} ({why})")
    return 1 if walk else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stamp")
    s.add_argument("work")
    p = sub.add_parser("seed")
    p.add_argument("prior")
    p.add_argument("gen_dir")
    p.add_argument("before")
    p.add_argument("--prior-gen")
    for x in (s, p):
        x.add_argument("--mda", required=True)
        x.add_argument("--seed", required=True)
        x.add_argument("--standin", default="0", choices=("0", "1"))
    a = ap.parse_args()
    if not Path(a.mda).is_file():
        ap.error(f"--mda {a.mda}: no such file")
    return cmd_stamp(a) if a.cmd == "stamp" else cmd_seed(a)


if __name__ == "__main__":
    sys.exit(main())
