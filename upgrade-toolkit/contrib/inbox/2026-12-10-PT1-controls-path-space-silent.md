---
title: "make fast silently drops PATH entries with a space, so a venv there fails as a missing bson module"
topic: upgrade
kind: toolkit-bug
applies_to: "controls/run-controls.sh"
versions: "not upgrade-specific"
keywords: ["make fast", "controls", "PATH", "space", "venv", "bson", "pymongo"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: controls-path-space-silent
---

# make fast silently drops PATH entries with a space, so a venv there fails as a missing bson module

**From:** PT1, a colleague's Mac (Apple Silicon, macOS 26.7.3, toolkit a3801df), running the self-test to compare with runs A and B.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** not upgrade-specific
**Field evidence:** run-controls.sh:121 (checked at 0cd97bf); colleague's run: `ModuleNotFoundError: No module named 'bson'` from controls/lib/mkmodel.py:55, then the same venv under /tmp: `controls: 4491 passed, 30 failed, 57 skipped`
**Proposed target:** controls/run-controls.sh:121 (print each dropped entry; stop with a clear message when it held the first python3)

---

## Summary

The toolkit's self-test, `make fast` (controls/run-controls.sh), removes every PATH entry that contains a space and says
nothing about it. A user whose Python virtual environment (venv) with pymongo (which provides the `bson` module) sits
under such a folder, which is common on macOS (`~/Library/Application Support/...`), gets `No module named 'bson'` from
the system python3 and no hint why.

## What happened

- The controls call bare `python3` (about 2,300 calls), not UPG_PYTHON, so the venv has to be first on PATH.
- On a colleague's Mac the venv was
  `/Users/<user>/Library/Application Support/Claude-3p/scratch-workspaces/<session>/upg-venv` (Python 3.14.3,
  pymongo 4.20.3, bcrypt 5.1.0). It was put first on PATH, and run-controls.sh:121 removed it again:
  `PATH=$(printf '%s' "$PATH" | tr ':' '\n' | grep -v ' ' | paste -sd: -); export PATH`
- Bare `python3` then fell through to Homebrew's `/opt/homebrew/bin/python3`, without pymongo, and the run stopped at once:
  `File ".../controls/lib/mkmodel.py", line 55: import bson` / `ModuleNotFoundError: No module named 'bson'`.
- The same venv rebuilt at `/tmp/upg-venv` ran to the end.
- Nothing in the output points at line 121, so finding the cause took a second run.

## Evidence

- run-controls.sh:119-121, with its own comment: "a PATH entry with a space (VS Code's `Application Support/
  .../copilot-chat/debugCommand`) split it, and 11 controls failed exit 127 on a healthy toolkit (2026-11-17)".
- The colleague's error output above and the passing rerun from /tmp.

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; run-controls.sh:119-121 unchanged. FEEDBACK AM-C1-8 (closed) names "a PATH
  entry with a space" but not the silent drop of a venv.

## Root cause

The filter is a deliberate fix: controls prepend stubs with an unquoted `env PATH=$X:$PATH`, which a space splits. But it
drops entries without a message, including the one the user put there on purpose.

## Impact

A healthy setup looks broken, and the error (a missing Python module) points away from the cause.
