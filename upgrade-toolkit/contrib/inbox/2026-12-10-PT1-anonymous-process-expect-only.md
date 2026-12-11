---
title: "A process leg with only an expect step is INVALID; a read-only guest process with no menu item to open needs a dummy click"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/process_journeys.py"
versions: "10.24 to 11.12.9"
keywords: ["process", "anonymous", "expect text", "no step that acts"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: anonymous-process-expect-only
---

# A process leg with only an expect step is INVALID; a read-only guest process with no menu item to open needs a dummy click

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B: `INVALID P01 leg 1 (Anonymous) has no step that acts`
**Proposed target:** bin/process_journeys.py

---

## Summary

A process step list that only checks text on a page is rejected as INVALID. A read-only guest process, "open the home page,
check it renders", therefore needed a pointless click to be accepted.

## What happened

- **Processes and legs:** a process is a key-user flow written in processes.md. process_journeys.py compiles each leg (the
  part one role does) into a journey.
- **The rule:** `leg_journey` rejects any leg without an acting step. `expect text` is not a step of its own; it only adds a
  text check to the last step. An `Open "<menu item>"` step does count as acting.
- **Where it bites:** the rule applies to every role, but it hits read-only processes that open no menu item. The natural
  guest process "start on the home page, check it renders" is one of those.
- **Workaround:** a dummy click (on the header logo) was added. The compiler then accepted the leg (`1 confirmed, 1
  compiled, 0 invalid`). It did not clear the basewalk stop, for a separate reason: basewalk does not compile processes
  (reported separately).

## Evidence

- `INVALID P01 leg 1 (Anonymous) has no step that acts` (run B)
- process_journeys.py `leg_journey`: `raise Invalid(f"leg {li} ({lg['role']}) has no step that acts")` when the leg has no ops

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; process_journeys.py `leg_journey` (:537-540) unchanged. No tracking entry
  found.

## Root cause

The compiler requires at least one acting operation per leg, and it does not count landing on the start page as one.

## Impact

Read-only processes, typical for guest roles, need an artificial click. That makes the process less true to what the user does.
