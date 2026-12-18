---
title: "Doctor and setup docs: missing checks and mismatches"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/doctor.sh, bin/toolcheck.sh, SETUP.md, README.md"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["doctor", "SETUP.md", "README", "node", "sass"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: doctor-and-docs
---

# Doctor and setup docs: missing checks and mismatches

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** doctor.sh, toolcheck.sh, SETUP.md, README.md at both commits
**Proposed target:** bin/doctor.sh, SETUP.md, README.md

---

## Summary

The doctor (the toolkit's environment check) misses some prerequisites. The setup docs leave out versions and tools and
contradict each other in places.

## What happened

- **Doctor:**
  - It checks that node exists but not its version.
  - It has no sass check.
  - It only warns on a busy port 8080/8090 (deliberately, for resumed runs), while runapp.py exits 3 on the same thing.
- **SETUP.md and README:**
  - They name no minimum Node or Python version (the 0cd97bf README only says `brew install bash python@3.12 node`). Only
    the doctor and toolcheck hints give one: "node 20+" and "python 3.10 or newer".
  - Java, Go and sass are missing from the "What you need" table.
  - GNU tools: SETUP.md's table lists `brew install bash coreutils gnu-sed`, and the 0cd97bf README only "advises"
    `coreutils gnu-sed` (the d50cf16 README does not mention them). Neither names the gnubin PATH or GNU grep that the
    controls need.
- **Dangling references** to a `pipeline/` folder that is not in the repo: SETUP.md (`pipeline/`, `pipeline/README.md`) and
  SETUP-PROMPT.md (`pipeline/`).
- **README quick start** runs `setup-container.sh` with no arguments, but SETUP.md requires `<run> <old> <new>`.

## Evidence

- doctor.sh:169–171 (node presence only); no sass check in doctor.sh
- toolcheck.sh:35–39 (port warning); runapp.py `ports` exits 3
- SETUP.md "What you need" table (lines 10–19)

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; doctor.sh, toolcheck.sh, README.md and SETUP-PROMPT.md are unchanged, and the line
  references above still hold. No tracking entry found.

## Root cause

The docs and the doctor have not kept up with the tools the pipeline actually uses.

## Impact

Users find missing tools by failing midway through a run instead of at setup.
