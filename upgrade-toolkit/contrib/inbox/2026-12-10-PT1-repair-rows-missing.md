---
title: "Error codes with no (or a mismatched) repair row: CE0174/CE6770, CE1613 in a page template, CE1571"
topic: upgrade
kind: error-code
applies_to: "steps/repair.md"
versions: "10.24 to 11.12.9"
keywords: ["CE0174", "CE6770", "CE1613", "CE1571", "repair"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: repair-rows-missing
---

# Error codes with no (or a mismatched) repair row: CE0174/CE6770, CE1613 in a page template, CE1571

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** error-code
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B check logs and session log; the run's own harvest draft flagged CE0174 (23 lines) as named by no step
**Proposed target:** steps/repair.md

---

## Summary

Four model errors after the 10 → 11 convert had no matching row in steps/repair.md, the toolkit's table of known fixes, or a row
that does not fit this case. Two of them were left for Studio Pro.

## What happened

1. **CE0174, then CE6770 (view entity OQL).** A view entity's OQL query uses an attribute named `Key`, which the Mendix 11 OQL
   parser rejects unquoted (CE0174). Quoting it (`"Key"`) clears CE0174. Then CE6770 ("View Entity is out of sync with the
   OQL Query.") follows. The agent could not clear it with mxcli and left it for Studio Pro. The quoting edit was not kept (it was
   reverted after CE6770 appeared), so the committed app and the final check log still show CE0174. No repair row names
   either code.
2. **CE1613 in a design-system page template.** After a module major update (WorkflowCommons 3.12.1 → 4.10.0), a page template
   in the design-system module references a microflow and a nanoflow that the update removed. Repair rows 13, 22, 28 and 38
   cover own pages, microflows, layouts and images, not page templates. The agent deleted the template unit by hand, because
   mxcli cannot drop a page template.
3. **CE1571 on an own page (empty parameter mapping after convert).** Repair row 23 covers the case, but it is worded for an
   11.x update, not a 10 → 11 convert. It has no fixer script; it describes a hand patch of the unit. The agent's hand patch
   was blocked by Claude Code, so CE1571 stayed open.

## Evidence

- check log: `Codes:    1 CE1571;   1 CE0174;`
- CE0174 text: the `'Key'` part of the query is incomplete or incorrect.
- CE1613 errors name the missing microflow `WorkflowCommons.DS_WorkflowSelectionHelper` and nanoflow
  `WorkflowCommons.ACT_WorkflowSelectionHelper_Select`, in a Mx_Design_System page template.
- The run's own harvest draft (bin/harvest.py): "CE0174 … brain has no note".

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; steps/repair.md only gained rows 39 and 40 (CE1707, Java API). Pending CR1-19
  closes CE6770 as an mxcli bug, with the workaround "change only the OQL text, restore the unit" in its report only; that
  workaround could become a repair row. The CE1571 row is tracked as BACKLOG #90.

## Root cause

The repair table has no rows for these cases yet.

## Impact

The run stopped at build (exit 10) with 2 errors left for Studio Pro (the OQL view entity and CE1571). A raw unit delete was needed for CE1613.
