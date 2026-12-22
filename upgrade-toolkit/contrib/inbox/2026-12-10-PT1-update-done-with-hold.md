---
title: "A module that cannot run on the target is kept without asking, and update is marked done"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/cloud/upgrade-pipeline.sh (update, build), stepupdate idcheck"
versions: "10.24 to 11.12.9"
keywords: ["update", "HOLD", "idcheck", "CE4271", "rerun", "approved.txt"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: update-done-with-hold
---

# A module that cannot run on the target is kept without asking, and update is marked done

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B update.log: `KEPT: WorkflowCommons stays at the installed version (idcheck REVIEW …)`, `ROUTE WorkflowCommons HOLD`, update exit 0; build exit 10 with CE4271; rerun line `--from build`
**Proposed target:** bin/cloud/upgrade-pipeline.sh (update step), bin/stepupdate.sh

---

## Summary

The update step kept WorkflowCommons at its old version on its own, because the new version removes data. Nobody was asked
at that point. The step still exited 0 and wrote `update.done`, although the old version cannot run on the target Mendix version. The build
then failed, and the stop pointed to the wrong step to rerun.

## What happened

1. **Automatic hold.** The WorkflowCommons 3.12.1 → 4.10.0 update removes 2 associations and 4 attributes. Idcheck (the
   toolkit's check for entity and attribute identity changes) classed this as a REVIEW: "persistence loss or removal: accept
   it in approved.txt with a reason, or keep". Stepupdate reverted the module to 3.12.1.
2. **No question asked.** The update step exited 0 and wrote `update.done`. No stop or decision card at the update step
   asked the owner to accept the removals or keep the module. (A propose-time card, P-10 "R22 WorkflowCommons assignee
   migration and Atlas 4 coupling", chose a migration approach but did not cover these removals.)
3. **Build failed.** WorkflowCommons 3.12.1 is not compatible with Mendix 11 (CE4271), so keeping it was never a valid end
   state for this upgrade.
4. **Owner accepted the removals.** After the build failure the owner accepted the 6 removals in approved.txt (reason: the
   update is required for Mendix 11; the old sandbox copy holds 5 helper rows and 0 workflows).
5. **Wrong rerun step.** The stop's rerun line said `--from build`; the fix needed `--from update`. The first update rerun
   stopped once on new model errors from WorkflowCommons 4.10.0 (CE1613); the next one committed WorkflowCommons 4.10.0
   (idcheck PASS).

## Evidence

- update.log: `KEPT: WorkflowCommons stays at the installed version (idcheck REVIEW (persistence loss or removal: accept it in approved.txt with a reason, or keep) …); tree reverted`
- update.log: `ROUTE WorkflowCommons HOLD: idcheck finding still used or not a removal: REMOVED association WorkflowCommons.UserTaskView_Assignee, …`
- state/timing.tsv: update exit 0, then build exit 10
- build: `Version '3.12.1' of the module 'WorkflowCommons' is not compatible with this Mendix version` (CE4271)
- Rerun line printed by the stop: `upgrade-pipeline.sh … --from build`
- App history after the rerun: `step: WorkflowCommons 4.10.0 (stepupdate, idcheck PASS)`

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; stepupdate.sh:262 (KEPT) unchanged. The wrong rerun step is tracked as pending
  BACKLOG #188 (CR1-18), and the rewind forced by approving removals afterwards as pending BACKLOG #183 (CR1-12). The core
  point, a kept version that cannot run on the target marked done without asking, has no tracking entry.

## Root cause

An idcheck REVIEW is resolved by keeping the module, and the update step treats a kept module as finished, even when the kept
version is incompatible with the target. The REVIEW only becomes a question once the build fails. The rerun hint names the
step that failed (build), not the step that has to redo the work (update).

## Impact

A build that is bound to fail, a data-loss decision that reaches the owner only after that failure, and a rerun from the wrong
step.
