---
title: Xcode duplicate symbols linker error after upgrading to 9.24
topic: upgrade
domain: [native-mobile]
kind: pitfall
applies_to: mendix-general
versions: "Mx9.24+ native (Native Template 7)"
keywords: ["duplicate symbols linker error", "Xcode build fails", "duplicate symbols architecture", "Linker command failed exit code 1", "DEAD_CODE_STRIPPING", "9.24 upgrade native", "React Native 0.70", "Native Template 7"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: unverifiable
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 9.24.0: 'Updated React Native to v0.70.7 and React to v18.2.0. After upgrading to 9.24, must use Native Template v7.0.0'. No row on duplicate symbols or DEAD_CODE_STRIPPING.", why: "Context (RN 0.70.7, NT 7) confirmed; the symptom and the DEAD_CODE_STRIPPING workaround are field-only."}
---
**Symptom**
- The native iOS build fails with `duplicate symbols for architecture x86_64` / `Linker command failed with exit code 1`.

**Root cause**
- Not stated. It appeared with the 9.24 upgrade (React Native 0.70, Native Template 7).

**Fix**
- In Xcode, set `DEAD_CODE_STRIPPING = YES` on the `nativeTemplate` target for all three build types.
- Debug matters because local builds always use Debug unless you archive an .ipa.

**Status**
- Workaround (from one field write-up). Root cause and permanent fix unknown.

**Release notes**
- 9.24.0: React Native 0.70.7; Native Template 7.0.0 required (https://docs.mendix.com/releasenotes/studio-pro/9.24/#9240)
