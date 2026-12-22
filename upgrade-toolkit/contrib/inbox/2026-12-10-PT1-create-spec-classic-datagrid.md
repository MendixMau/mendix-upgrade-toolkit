---
title: "Create-spec: a classic Data grid's New button is invisible to mxcli"
topic: upgrade
kind: pitfall
applies_to: "create-spec, mxcli describe, action_inventory.py"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["create-spec", "Data grid", "action_inventory"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: create-spec-classic-datagrid
---

# Create-spec: a classic Data grid's New button is invisible to mxcli

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** pitfall
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run A: RUN-LEDGER F7 (New button in a classic Data grid not found via mxcli or the catalog, needed action_inventory.py); run B: `Forms$DataGrid (grid10) -- NOT re-executable` in DESCRIBE PAGE, with columns but no buttons listed; action_inventory.py found `actionButton1 New`
**Proposed target:** steps/journeys.md (create-spec)

---

## Summary

To write the create-spec, the agent needed the name of a "New" button inside a classic Data grid. mxcli does not show that
button, so it was only found with `action_inventory.py`.

## What happened

- **create-spec.json** tells the toolkit how a role creates and saves one record, for the create-save journey.
- `mxcli describe page` shows a classic Data grid as "NOT re-executable". In run B it lists the grid's data source and
  columns, and says "its columns, search fields and buttons are addressable by name", but lists none of the buttons. In run A
  it listed nothing inside the grid.
- The agent could not find the New button until it ran `action_inventory.py`, which listed `actionButton1 New`.

## Evidence

- `Forms$DataGrid (grid10) -- NOT re-executable: mxcli cannot author this widget` (DESCRIBE PAGE)
- action_inventory.py: `….actionButton1 New` on the account overview page

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed. The mxcli half is tracked as BACKLOG #137 (mendixlabs/mxcli#1807, "no
  control-bar buttons") and FEEDBACK GM-40. The missing pointer in journeys.md (create-spec section, :127) is new; related:
  FEEDBACK WK-3 and E6-9.

## Root cause

mxcli's DESCRIBE PAGE does not list the buttons inside a classic Data grid, even though its own comment says they are
addressable by name.

## Impact

Time lost on create-spec. Steps/journeys.md does not point to action_inventory.py for this case.
