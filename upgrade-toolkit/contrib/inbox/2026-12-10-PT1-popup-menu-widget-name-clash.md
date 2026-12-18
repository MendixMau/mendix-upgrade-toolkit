---
title: "Journeys click the wrong widget when a pop-up menu item shares a name with a page widget"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/journey-verbs.js, bin/gen_journeys.py"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["topmost", "pop-up menu", "widget name", "sign-out", "journeys"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: popup-menu-widget-name-clash
---

# Journeys click the wrong widget when a pop-up menu item shares a name with a page widget

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** run A and run B basewalk: the generated sign-out journey FAILed on the old app; the screenshot showed the page still open with a page button focused
**Proposed target:** bin/journey-verbs.js topmost(), bin/gen_journeys.py, controls/journey_verbs_control.js

---

## Summary

When a pop-up menu item and a page button share a widget name, the journey engine always clicks the page button. The generated
sign-out journey clicked a button whose microflow is classed `delete` instead of Logout. The brief then blamed the old app.

## What happened

- Mendix only requires widget names to be unique within one document (page, layout or snippet), so Studio Pro allows this:
  - in a **snippet** used by the layout (the design-system top-right menu): an action button inside a Pop-up menu, named
    `actionButton2`, that signs out;
  - on the **page** itself (the Administrator home page): an action button named `actionButton2` that calls a microflow.
- At runtime the snippet is rendered into the same page (page → layout `_Default` → `_Master` → snippet). The menu's items
  only exist in the browser while the menu is open, so at the moment of the click there are two elements with the class
  `mx-name-actionButton2`. The engine finds widgets by that class alone.
- The generated sign-out journey (both runs) only clicks `actionButton2`; it does not open the pop-up menu first. With the
  menu closed, the page button is the only element with that name, so the click lands on it.
- The page's `actionButton2` has a microflow that the toolkit's `action_inventory` classes as
  `delete`. It ran on a throwaway copy of the database.
- A hand-written journey (both runs) that first opened the pop-up menu and then clicked `actionButton2` still hit the page
  button: with the menu open, two elements carry `mx-name-actionButton2` and `topmost()` picks the page one.
- In both runs the brief asked "a person to confirm it is an old-app defect", but the old app was fine; the engine picked the
  wrong element.

## Evidence

- Model (catalog query on the old app): `actionButton2` in snippet `Mx_Design_System.SNIP_top_right_menu` is a
  `Forms$SignOutClientAction`; `actionButton2` on the Administrator home page is a `Forms$MicroflowAction`.
- Generated journey actions (both runs): `{"do": "click", "widget": "actionButton2", "settleMs": 5000, "label": "Sign out"}`,
  with no menu step.
- Hand-written journey actions (both runs): `{"do": "menu", "widget": "pop_upMenu1"}, {"do": "click", "widget": "actionButton2"}`
- Run A notes made at the time: the failure screenshot (`sign-out-step1-NOT-REACHED.png`, since overwritten by later passing
  runs) showed the page still open with the page button focused.
- With the `topmost()` change (an open pop-up menu's item wins), the hand-written sign-out journey (open the menu, then
  click) PASSes in both runs.
- Brief text (both runs): "1 of 8 user paths fails on the old app itself (sign-out). It needs: a person to confirm it is an
  old-app defect" (from cockpitpage.py:537).

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; journey-verbs.js `topmost` and gen_journeys.py `signout_journey` are
  unchanged. Earlier fixes in this area: FEEDBACK PR-F8 and E6-8; this case escapes them.

## Root cause

Two parts. The generated sign-out step has no `menu` step when the sign-out button sits in a pop-up menu inside a layout
snippet, so the menu is never opened. And `topmost()` in journey-verbs.js picks, among elements with the same name, the shown
one nested in the most `.mx-placeholder` elements (`pageWidget()`). A pop-up menu appears to render outside every placeholder
(hypothesis; consistent with the `topmost()` patch fixing it), so the page widget always wins.
`click` has no way to target by caption, icon or CSS selector instead.

## Impact

Sign-out (and any action in a pop-up menu whose name clashes) cannot be walked, the gate shows a false baseline defect, and a
generated journey can trigger a destructive action. We worked around it with a local patch to `topmost()` (both runs) and, in
run A, to `gen_journeys.py` so that the generated sign-out is skipped when a hand-written journey closes it.
