---
title: "mxcli cannot drop a page template; setting a parameter mapping is unsafe"
topic: upgrade
kind: toolkit-bug
applies_to: "mxcli"
versions: "10.24 to 11.12.9"
keywords: ["mxcli", "page template", "parameter mapping", "raw edit"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: mxcli-gaps
---

# mxcli cannot drop a page template; setting a parameter mapping is unsafe

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B: `DROP PAGE TEMPLATE …` parse error; repair.md row 23 says `mxcli alter page` is NOT safe for a nanoflow action mapping (FM-4)
**Proposed target:** mxcli

---

## Summary

Two repairs the run needed have no safe mxcli command: deleting a page template, and setting a parameter mapping on a page.
The agent fell back to editing the model file by hand, the riskiest kind of change in a run.

## What happened

- **Page template:** mxcli has no statement to drop a page template. The agent deleted the unit by hand: a raw sqlite delete
  of its Unit row in the .mpr, plus its .mxunit file, after a backup tag.
- **Parameter mapping:**
  - repair.md row 23 (CE1571 "on a nanoflow button (or other flow call)") says `mxcli alter page` is NOT safe for a
    nanoflow action mapping (FM-4: it writes broken mappings and a stale hash) and says to patch the unit instead. The run's
    call was a microflow button; the agent followed the row and did not try `alter page`, so whether it is unsafe for this
    exact case was not tested.
  - copy_mappings.py copies a mapping from a reference page (a publisher's newer build of the same page); its `--scan`
    lists only calls to flows outside the model. For an own page calling an own flow there is no reference page, so it does
    not apply.
  - The agent's hand patch of the page unit was blocked by Claude Code's auto-mode permission classifier. The error was left
    for Studio Pro.

## Evidence

- `DROP PAGE TEMPLATE …` → parse error (run B)
- `DROP PAGE TEMPLATE Mx_Design_System.<template>` → `Parse error: line 1:35 no viable alternative at input 'Mx_Design_System.'` (run B)
- steps/repair.md row 23: `mxcli alter page` for a nanoflow action mapping "is NOT safe here (FM-4)"

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed. The page-template gap is an mxcli limitation, not tracked on main; pending CR1-20
  closes it as "mxcli is upstream", so that part belongs with mendixlabs/mxcli. The unsafe `alter page` mapping is tracked
  as BACKLOG #90 (toolkit unit patch until mxcli is fixed).

## Root cause

The mxcli statements for these two edits do not exist or are not reliable.

## Impact

Raw edits of the model file, and one error left for Studio Pro after the unit patch was blocked.
