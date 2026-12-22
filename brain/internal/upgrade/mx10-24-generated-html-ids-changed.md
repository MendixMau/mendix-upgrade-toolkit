---
title: Mx10.24 changed generated widget HTML IDs, breaking ID-based CSS and test selectors
topic: upgrade
domain: [ux-ui, testing]
kind: pitfall
applies_to: mendix-general
versions: "Mx10.24"
keywords: ["Mx10.24 widget ID changes", "mxui_widget ID format", "CSS selector broken", "test selector broken", "widget HTML ID", "Playwright selector", "Selenium selector", "CSS #mxui_", "generated widget IDs", "widget ID prefix", "numeric suffix removed", "layout widget prefix"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: reviewed
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 10.24.4 (breaking): 'Removed numeric ID parts; added l/p prefixes. Example: 89.PCP.MyApps_Overview.snippetCall4 now p.PCP.MyApps_Overview.snippetCall4.'; 11.2.0: same change.", why: "", duplicate_of: "mx11-client-html-id-prefix"}
---
**Symptom**
- CSS rules or Playwright/Selenium tests that target IDs like `#mxui_widget_TextBox_1_2` stop matching.

**Root cause**
- Per the source, 10.24 removed the numeric suffix (`mxui_widget_TextBox_1_2` → `mxui_widget_TextBox`).
- It also added an `l` prefix for layout widgets and a `p` prefix for page widgets.

**Fix**
- Search custom SCSS, JS and tests for `#mxui_` / `#widget_`.
- Never target Mendix-generated HTML IDs in CSS or tests. They change across versions and even across page renders.

**Status**
- Described only in an upgrade triage checklist. The sources contain no release note or field verification.
