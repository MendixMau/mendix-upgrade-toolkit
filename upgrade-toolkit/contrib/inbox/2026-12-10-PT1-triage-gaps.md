---
title: "Triage: unchecked absent modules, unreadable modules kept, side effects only noted"
topic: upgrade
kind: toolkit-bug
applies_to: "triage (absentmods, localedits, modplan, stepupdate PLAN-ORDER)"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["triage", "absentmods", "modplan", "kept modules", "plan-pre"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: triage-gaps
---

# Triage: unchecked absent modules, unreadable modules kept, side effects only noted

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run B absentmods.out, kept.txt; run A stepupdate-pre-convert.out, modplan output
**Proposed target:** bin/absentmods.py, bin/modplan.py, bin/stepupdate.sh, bin/planorder.py, steps/triage.md

---

## Summary

Triage (the step that inspects the app and plans the module updates) left several module questions open or only noted them.
They came back later as stops or as silent risks.

## What happened

1. **Missing packages not fetched.** absentmods (it checks whether a planned module update calls modules the app does not
   have) reported NOT CHECKED for 3 planned updates, because their packages were not in the local package cache ("nothing was
   downloaded here"). It does not download them, so those 3 updates were never checked.
2. **Unreadable modules kept.** 3 modules were kept on their old version because their elements "could not be read", so the
   toolkit could not show they were unedited.
3. **Modules with no public versions.** For 3 modules, mxcli listed no versions ("delisted or not public"). modplan (it writes
   the module plan) refuses to write the plan without `--allow-unresolved`. Its message only says "fix the cause, or
   --allow-unresolved …", without naming a cause or fix for modules that have no public versions.
4. **Side effects only noted.** An update of the Administration module drops 8 associations that are owned by kept modules.
   This is printed as a `PLAN-ORDER: NOTE`, not raised as a decision (both runs).
5. **10.x → 11 plan split found late.** Mendix 11 imports no package built before Studio Pro 10.21, so a 10.x → 11 module
   plan has to be split into updates before and after convert. In run A this only surfaced as a stop (exit 13), although
   steps/triage.md documents it at both commits. Mostly addressed since (BACKLOG #160).

## Evidence

- run B absentmods.out: 3 × NOT CHECKED "…nothing was downloaded here"
- run B kept.txt: 3 modules "elements could not be read, module not shown unedited"
- run A and run B stepupdate-pre-convert.out: `PLAN-ORDER: NOTE` (5 + 2 + 1 associations)
- run A pipeline log: triage stop, exit 13

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** items 1 to 4 not fixed (absentmods.py:10, stepupdate.sh:508, modplan.py:61/:326,
  stepupdate.sh:202). Related: FEEDBACK GM-12 and SW-3 (item 1), PV-2 (item 4). Item 5 is mostly addressed: BACKLOG #160 is
  "Mostly done" (a3801df keeps the sign-off); the pipeline stop is still F13 (triage.md:46).

## Root cause

Unknown per item. In each case triage reports the condition but does not resolve it or turn it into a decision.

## Impact

Extra stops later in the run, and module risks that nobody explicitly accepts.
