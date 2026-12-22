---
title: "make fast fails 26–35 controls on an Apple Silicon Mac with a Colima Rosetta profile"
topic: upgrade
kind: toolkit-bug
applies_to: "controls/run-controls.sh, bin/dockerhost.sh"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["make fast", "controls", "macOS", "colima", "rosetta"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: macos-make-fast
---

# make fast fails 26–35 controls on an Apple Silicon Mac with a Colima Rosetta profile

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run A make-fast3.log: 4353 passed, 26 failed; run B: about 35 failed; SETUP-PROMPT.md says a red control means stop
**Proposed target:** controls/run-controls.sh, bin/dockerhost.sh

---

## Summary

The toolkit's self-test, `make fast`, failed 26 controls (run A) to about 35 (run B) on an Apple Silicon Mac. Most failures
come from the tests picking up the Mac's real Colima VM instead of their stand-in Docker. It happens on a Mac with a Colima profile
that has `rosetta: true`. A second Mac (a colleague's, toolkit a3801df, macOS 26.7.3, the same Colima `upgrade` profile with
`rosetta: true` but stopped, docker context `default`, BSD grep/sed) failed 30 controls: no dockerhost-gf6 failures, but
11 pipeline-*, bt8 ×3, bt2 and bt10 failed, the same split as run B with Colima stopped. proposal-gm20 ×4, fr6 ×3,
replacements-r4 and `dockerhost-not-arm-mac-quiet-pass` failed on both Macs. In run B, stopping Colima
cleared most dockerhost-* failures, but the pipeline-*, bt8 and bt2 controls still failed: the docker context still pointed at
the Colima socket, and dockerhost.sh does not check that the VM is running. With the context moved away, the pipeline refused
to start (exit 2, no Rosetta VM), so those controls failed either way. The setup
instructions say to stop on any red control, so the strict flow cannot be followed on a Mac in that state.

## What happened

- **Main cause (16 of 26 in run A):** the controls run dockerhost.sh with a fake HOME, but dockerhost.sh also scans the real
  login home (by design: "a run with its own HOME (the cold test) still uses the machine's colima"). It checks DOCKER_HOST and the docker
  context first, then any profile there with `rosetta: true` and a `docker.sock` path (it does not check that the VM is
  running), and uses that VM instead of the tests' stand-in Docker. The
  test machine had a running Colima profile with `vmType: vz` and `rosetta: true`. Failing controls:
  - `dockerhost-gf6-*` ×13
  - `dockerhost-gf7-context-back-catch`
  - `dockerhost-not-arm-mac-quiet-pass`
  - `setup-gf6-docker-step-stops-catch`
- **Other failures in run A:**
  - proposal-gm20 ×4 (expected `P-n~stale-merged` lines missing)
  - fr6 quote-in-path ×3. In run B they also failed with GNU sed on PATH; the output has `it\'s` where `it's` is
    expected. Cause unknown.
  - `bt10-pipeline-baseline-gate-catch`
  - `buildout-baseline-step-adds-exclude-catch`
  - `replacements-r4-card-three-items-catch` (uses `grep -P`, which BSD grep lacks)
- **Run B:** about 35 failures, including 11 pipeline-* controls (nj, plan-pre, modplan, update-misfit, auto; put down to the
  same Colima detection), bt8 ×2, bt2 ×1, and a pycompat failure from a broken pyenv shim. Exact names were not captured.
- **Environment leak:** sourcing the run's env.sh before `make fast` makes it worse: 93 failures in run A, 57 in run B.

## Evidence

- run A make-fast3.log: `4353 passed, 26 failed`, with the full failed list.
- SETUP-PROMPT.md:58: "A red control means the toolkit is broken: stop and report it, do not upgrade with it".

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed: bin/dockerhost.sh is unchanged; 22f93b8 (#289) touched the fr6 controls but not the
  `it\'s` output; proposal-gm20 controls unchanged (FEEDBACK GM-20 still open, partly). FEEDBACK AM-C1-8 ("macOS make
  fast failures are harness portability") is closed, but these failures remain.

## Root cause

The controls are not isolated from the host: dockerhost.sh reads the real login home (a running Colima profile) even under
the controls' fake HOME, and the controls inherit PATH and tools (BSD grep). The fr6 and other non-Colima causes are unknown;
they may depend on the tools on PATH.

## Impact

On a Mac with the recommended Colima + Rosetta VM running (the state setup itself asks for), the self-test is not green, so a
user following the setup prompt strictly cannot start an upgrade. A user who carries on cannot tell real toolkit faults from
host noise.
