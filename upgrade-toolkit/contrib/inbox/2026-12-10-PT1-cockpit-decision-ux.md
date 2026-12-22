---
title: "Cockpit and decision UX: stale items, CLI mismatch, answers only applied on rerun"
topic: upgrade
kind: toolkit-bug
applies_to: "cockpit (cockpitpage.py, cockpitmatrix.py, cockpitcheck.py), decisions.py"
versions: "10.24 to 11.12.9"
keywords: ["cockpit", "decisions", "sign-off", "rerun", "brief"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: cockpit-decision-ux
---

# Cockpit and decision UX: stale items, CLI mismatch, answers only applied on rerun

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B cockpit-check.txt (the toolkit's own consistency check of the cockpit page) and session log; quotes below
**Proposed target:** bin/cockpitpage.py, bin/cockpitmatrix.py, bin/decisions.py

---

## Summary

The cockpit page (the toolkit's web page where the owner answers decisions and signs the plan) showed stale or contradictory
status several times. In two cases the toolkit's own checker, cockpitcheck.py, flagged the problem, and the page did not change.
Answers only take effect after a rerun, and the page does not say so, so the owner thought the run had hung.

## What happened

Item IDs: S-n are status items, P-n are plan decision cards.

1. **Status stays "Needs your OK" after sign-off.** Item S-1 ("Review the stand-ins for outside calls") kept saying "Needs your
   OK" after the plan was signed, until the end of the run (fixed after 0cd97bf by f792ea2, GH-294: it now shows "Assumed,
   not asked"). S-43 to S-45 did the same until P-34 to P-36 were answered.
   cockpitcheck.py flagged this as `wait-no-ask` (a card says it waits for you but nothing asks you anything).
2. **Decision cards without evidence.** Three theme cards (P-34 to P-36: "kept module DataWidgets / UnitTesting /
   WorkflowCommons styles platform widgets") asked the owner to decide, but showed no affected widget, file or finding.
   cockpitcheck.py flagged them as `ask-no-evidence`, and the page still asked.
3. **Page and command line disagree on what is open.** At propose the page said "2 items to decide" while
   `decisions.py pending` listed 0. At convert the page said "2 need you" while pending listed 1.
4. **Answers only apply on the next rerun.** After answering, the page keeps saying "waiting for you". There is no rerun
   button, and the rerun command only appears in the technical "for the agent" part of the stop panel. The owner twice
   reported the run as stuck or hanging while it was only waiting for a rerun.
5. **Single-path items count as decisions.** 20 items were open at propose (19 plus the sign-off). 10 of them had only one
   real path.
6. **The update rerun asks about the run's own commits.** It asks whether to rewind or keep "replay commits already in the
   app", but those commits came from the run's own earlier update pass.
7. **The brief contradicts itself.** "Nothing waits for you" appears next to "It needs: a person to confirm …". The final
   cockpit shows "Nothing for you to answer" next to "1 need you".

## Evidence

- `wait-no-ask S-1 (Review the stand-ins for outside calls): says "Needs your OK" but the plan is signed and nothing asks for it`
- `ask-no-evidence P-34 (kept module DataWidgets styles platform widgets (theme)): the card asks a person to decide but shows no element, file or finding` (same for P-35, P-36)
- `stop:update:2.3  The update rerun finds replay commits already in the app. What should we do?` (options: `rewind: Rewind the app to the convert commit`, `keep: Keep the replays`)
- Owner, in chat: "it seems stuck on that"; "The interface seems to be hanging again, I can't answer the questions"

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** item 1's S-1 part is fixed (f792ea2, GH-294). Items 1b and 2 to 6 are not fixed; item 3 is
  covered in part by FEEDBACK SW-7 (exit-13 stops are not decision items). For item 7, 8d0dfb3 now leaves optional cards out
  of the brief, but the contradiction reported here is not addressed.

## Root cause

Unknown per item. Hypothesis for items 1 and 3: the page and decisions.py do not read the same state. Item 2: the theme cards
are raised with no element attached, although cockpitcheck.py flags exactly that. Item 4 is by design (answers are read at the
next rerun), but the page does not say so.

## Impact

The owner cannot trust what the page says needs them, makes decisions without evidence, and waits on a run that is not running.
