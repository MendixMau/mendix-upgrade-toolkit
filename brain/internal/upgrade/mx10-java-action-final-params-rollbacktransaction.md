---
title: Mx10 Java compile errors from final action parameters and removed rollbackTransAction
topic: upgrade
domain: [integration, delivery-process]
kind: pitfall
applies_to: mendix-general
versions: "Mx9 -> Mx10"
keywords: ["cannot assign final variable", "final action parameters", "rollbackTransAction", "rollbackTransaction", "Java compile errors", "Mx10 upgrade", "Community Commons", "Object Handling", "IContext method", "cannot find symbol"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: reviewed
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 10.0.0: 'Fields in Java actions now generated as final fields.'; 9.5.0: 'Renamed IContext.rollbackTransAction to rollbackTransaction; deprecated'; 10.0.0: 'Removed deprecated rollbackTransAction() method from public IContext interface. Use rollbackTransaction instead.'", why: ""}
---
**Symptom**
- After converting to Mx10, Java fails to compile with:
  - `cannot assign a value to final variable`;
  - `cannot find symbol: method rollbackTransAction()`.
- Typically seen in old Community Commons and Object Handling versions.

**Root cause**
- Mx10 generates Java action parameters as `final`. Old code reassigns them.
- `IContext.rollbackTransAction()` is gone. Use `rollbackTransaction()`.

**Fix**
- Update Community Commons and Object Handling to the latest versions.
- In custom Java, copy parameters into local variables before changing them.
- Rename calls to `rollbackTransaction()`.

**Status**
- Workaround: update the Marketplace modules and adjust custom Java as above. Listed as a known Mx9 → Mx10 breaking change in an upgrade triage checklist. No specific field run or version pair is recorded.
