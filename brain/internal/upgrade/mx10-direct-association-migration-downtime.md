---
title: Switching to direct association storage runs startup migrations and extends downtime
topic: upgrade
domain: [data-modeling, performance]
kind: pitfall
applies_to: mendix-general
versions: "Mx10+ (association storage option)"
keywords: ["direct associations", "association storage", "startup migration downtime", "store IDs on parent", "SQL joins", "association table migration", "long deployment downtime", "reusable module association change", "Mx10 new features", "batch migration"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: reviewed
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 10.21.0: 'Optional direct association storage for one-to-many and one-to-one associations in same table as parent. Opt-in feature with potential data migration time.'; 10.21.0: 'Do not use direct associations in modules designed for import to avoid conflicts with importing apps.'", why: ""}
---
**Symptom**
- Deployment takes much longer than usual after association storage is changed to direct.

**Root cause**
- Mx10 can store child object IDs on the parent for some association types instead of a separate table.
- The data migration runs during startup, so the app is down while it runs.

**Fix**
- Migrate associations gradually in several batches, not in one big bang.
- For modules exported to other apps, tell their users clearly, so an unexpected long migration does not surprise them.
- Adopt this in a separate epic, not in the version upgrade itself.

**Status**
- Guidance from a Mx9 → Mx10 field guide. No measured downtime is given.
