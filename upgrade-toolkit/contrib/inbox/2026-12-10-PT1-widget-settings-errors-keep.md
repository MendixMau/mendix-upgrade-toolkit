---
title: "Keep is recommended for module updates that only add CE0462/CE0463 widget errors"
topic: upgrade
kind: pitfall
applies_to: "stepupdate, convert, update-widgets repair"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["CE0463", "CE0462", "keep", "update-widgets", "DataWidgets"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: widget-settings-errors-keep
---

# Keep is recommended for module updates that only add CE0462/CE0463 widget errors

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** pitfall
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run A convert: `DataWidgets 3.11.10: 191 new error(s) (CE0463 x191)` … `recommended: keep`; run B build.log: `CE0463: 97 -> 0  GONE`, later `60 -> 0 GONE`
**Proposed target:** steps/upgrade.md, steps/repair.md

---

## Summary

When a module update adds only widget errors (CE0463 or CE0462), the toolkit undoes the update and recommends keeping the old
module version. The toolkit's own update-widgets repair, which runs later at build, cleared all CE0463 errors in one pass.
Keeping the old versions caused extra stops later and leaves the upgrade half done.

## What happened

- **How module updates work:** during convert and update, the toolkit updates Marketplace modules one at a time and runs the
  Mendix model check after each one. If the update adds new errors, the toolkit undoes it and asks the owner what to do, with
  a recommendation.
- **The error codes:**
  - CE0463: a widget's definition changed in the new module version, so the settings saved on the app's pages no longer
    match it. The widget still exists; the saved settings are out of date.
  - CE0462: a widget used on a page can no longer be found.
- **The recommendation:** for updates that added only these errors, the toolkit recommended keep (`recommended: keep`,
  option "Keep <module> at the installed version").
  Examples:
  - DataWidgets 3.11.10: CE0463 ×191, in both runs.
  - Run B only: OQL (CE0462 ×1, CE0463 ×7) and NativeMobileResources (CE0463 ×2).
- **The owner's rule:** in run B the owner followed the recommendation and set a standing rule to keep such modules.
- **What happened at build:** the update-widgets repair (it refreshes the saved widget settings on pages to the new
  definitions) cleared CE0463 in one pass each time: 97 → 0, then 60 → 0. Each time it reset 2 widget values to their new
  defaults, which someone has to check. Those errors came from modules that *were* updated. So it is a **hypothesis** that
  the kept modules' errors would have cleared the same way; we did not test it.

## Evidence

- `DataWidgets 3.11.10: 191 new error(s) (CE0463 x191)` … `recommended: keep` (run A, NEEDS-JUDGMENT.md)
- `CE0463: 97 -> 0  GONE` and `CE0463: 60 -> 0  GONE` (run B, build.log; both times the widget-values check reported 2 values reset)

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed. Pending FEEDBACK CR1-10 and a BACKLOG "Decisions needed" entry ("default to
  accept when a fixed repair row clears the only new codes?") cover the recommendation; CR1-10 also notes that Atlas_Core
  was recommended accept, so the recommendation differs per module. This draft can serve as extra evidence for CR1-10.

## Root cause

Unknown. The recommendation treats these errors like any other model error. It does not take into account that a later step
of the same run repairs CE0463 in bulk.

## Impact

Keeping looks like the safe choice but costs more later. In run B it caused:
- a widget-skew stop: a widget (Feedback 3.4.0 → 3.6.2) was updated while its kept module (NativeMobileResources) stayed old,
  and the owner had to acknowledge the mismatch;
- an extra decision card (P-34: "kept module DataWidgets styles platform widgets"), asking whether the old module's styling
  still fits the new platform widgets;
- a kept-dependency REVIEW: the new WorkflowCommons 4.10.0 depends on the kept DataWidgets 3.3.0.

It also leaves old widget versions in the upgraded app, so part of the upgrade still has to be done later.
