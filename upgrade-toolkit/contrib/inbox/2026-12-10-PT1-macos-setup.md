---
title: "macOS setup: Python, Docker and Playwright gaps"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/setup-container.sh, controls"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["setup", "macOS", "PEP 668", "venv", "playwright", "node", "colima"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: macos-setup
---

# macOS setup: Python, Docker and Playwright gaps

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run A/B setup logs and session notes
**Proposed target:** bin/setup-container.sh, controls/run-controls.sh

---

## Summary

On macOS, `setup-container.sh` (the toolkit's setup script) leaves several gaps in Python, Docker and Playwright that each cost
manual work.

## What happened

- **Python:**
  - pip is blocked on Homebrew Python (PEP 668), so a virtual environment (venv) is needed.
  - Setup pip-installs antlr4-tools but does not put the venv on PATH. So `make grammar` in the mxcli build fails with
    "ANTLR4 not found".
  - The controls call bare `python3` (about 2,200 calls), not `UPG_PYTHON`.
  - 0cd97bf fixes the pipeline (it puts UPG_PYTHON first on PATH), but not setup or the controls.
- **Docker:**
  - Setup does not install Docker or Colima.
  - A leftover Docker Desktop entry (`credsStore: desktop` in ~/.docker/config.json) breaks image pulls, and setup does not
    detect it.
- **Playwright** (the browser automation that walks the journeys):
  - `npx playwright install` hangs under Node 26; Node 22 works.
  - Setup neither checks the Node version nor honours `PW_EXECUTABLE` (since #292 it only names it in a note).
  - It re-ran the install on every Mac rerun, and the unpack could stall at 100% (issue #247). Both are fixed by PR #292
    (ac13a9d), merged after 0cd97bf: setup skips a cached build and bounds the download. Not yet proven on a Mac (FEEDBACK
    AGO1-SETUP-3).
- **Colima and /tmp (hypothesis):** in run B, a model check on an app copy under /tmp failed in stepcheck-run.sh with
  `System.IO.FileNotFoundException`. Colima mounts only the home folder by default, which we think is the cause; we did not
  retry from a path under $HOME.
- **Shell setup:** about 5 exports are needed in each new terminal (Node, Mendix PAT, DOCKER_HOST, venv PATH, UPG_PYTHON),
  and there is no Keychain lookup for MENDIX_PAT. Since c283e26 (GH-282) a relaunch reuses DOCKER_HOST and UPG_PYTHON; a new
  terminal still needs the exports.

## Evidence

- run B: "Makefile:44: *** ANTLR4 not found"
- run A setup.log: Playwright install error; setup2.log: stall at 100%
- RUN-LEDGER (run A): D1 venv, D2 credsStore, D3 Chromium installed by hand
- Because the controls call bare `python3`, they need pymongo on the first `python3` on PATH, whatever UPG_PYTHON says.
  A venv under a folder with a space is also dropped from PATH without a message; see the controls-path-space-silent
  draft.

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** Playwright cache and stall fixed by #292 (see above). Not fixed: antlr4-tools PATH
  (setup-container.sh:271), bare python3 in the controls, Docker/Colima install, credsStore, Node version check, Keychain
  lookup, the /tmp mount. Pending FEEDBACK CR1-21 documents Node 22, the venv and the Colima context in SETUP.md (docs only).

## Root cause

Setup says it prepares "a fresh Linux container … or laptop", but its steps assume the Linux container. On macOS, Python
packaging, Docker, Node and mounts are not covered.

## Impact

Manual setup work on every Mac, done differently by every user.
