---
title: Mx10 Dart Sass rejects LibSass-era mixed-unit arithmetic (CE6093)
topic: upgrade
domain: [ux-ui]
kind: pitfall
applies_to: mendix-general
versions: "Mx9 -> Mx10+"
keywords: ["CE6093", "Dart Sass", "LibSass", "mixed-unit arithmetic", "SCSS compilation error", "calc()", "division operator", "upgrade Mx9 Mx10", "Sass variables", "math.div()"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: unverifiable
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "Grepped sp-changes for Sass/LibSass/Dart/compiler/SCSS; fetched docs release notes 9.18, 9.21, 9.24, 10.0, 10.6, 10.12, 10.18, 10.24 and refguide10/upgrading-from-9-to-10: no mention of a LibSass -> Dart Sass switch.", why: "The compiler switch and CE6093 link are not in any public row found."}
---
**Symptom**
- CE6093 SCSS compilation error after converting to Mx10.

**Root cause**
- Mx10 moved from LibSass to Dart Sass, which is stricter:
  - mixed-unit math without `calc()` fails, e.g. `$font-size-default + 2px` where the variable is in `rem`;
  - the `/` division operator (`58px / 2`) is deprecated.

**Fix**
- Wrap the expression in `calc()` and interpolate variables with `#{}`:
```scss
// before
height: 3 * $font-size-default + 2 * $spacing-small;
// after
height: calc(3 * #{$font-size-default} + 2 * #{$spacing-small});
```
- For division, pre-compute (`58px / 2` → `29px`) or use `math.div()`.
- Pay special attention to custom module SCSS written for LibSass.

**Status**
- Workaround: rewrite the SCSS for Dart Sass as shown above. An upgrade triage checklist lists this as a known Mx9 → Mx10 breaking change.
