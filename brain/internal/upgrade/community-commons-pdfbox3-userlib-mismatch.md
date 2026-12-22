---
title: Community Commons update needs PDFBox 3.x and commons-io 2.12+ JARs in userlib
topic: upgrade
domain: [integration, devops-cloud]
kind: pitfall
applies_to: mendix-general
versions: "Mx9 -> Mx10 with userlib (not managed dependencies)"
keywords: ["Community Commons upgrade", "PDFBox 3.x", "commons-io 2.12", "userlib JARs", "pdfbox-2.0.24", "pdfbox-3.0.3", "fontbox", "commons-io 2.11.0", "cannot be converted to List", "RandomAccessRead InputStream", "BOMInputStream builder", "Mx9 Mx10 upgrade"]
layer: field
sources:
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: stale
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "modules/community-commons.md 11.5.0: 'Upgraded pdfbox to 3.0.6', 'Added the pdfbox-io 3.0.6 dependency', 'Upgraded commons-io to 2.21.0'; 11.5.1: 'Upgraded pdfbox to 3.0.7'; 10.4.2 (Mx9 line): 'Upgraded pdfbox to 2.0.36'; 10.0.2: 'Included a migration file for the Java dependencies for Studio Pro 10 compatibility'.", why: "Core fact (newer CC on PDFBox 3.x, pdfbox-io new, commons-io newer) confirmed, but the pinned JARs (pdfbox/fontbox/pdfbox-io 3.0.3, commons-io 2.16.1) are superseded by CC 11.5.0/11.5.1. Baseline shows no PDFBox 3 row before 11.5.0 and the Mx9-compatible 10.x line stays on PDFBox 2.0.x. Overlaps userlib-cleanup-on-module-update (step 3 cites this note) but not a duplicate."}
---
**Symptom**
- Compile errors after updating Community Commons:
  - `List<RandomAccessRead> cannot be converted to List<InputStream>`;
  - `cannot find symbol: method builder()` on `BOMInputStream`.

**Root cause**
- The newer Community Commons uses the PDFBox 3.x and commons-io 2.12+ APIs.
- `userlib` still held `pdfbox-2.0.24`, `fontbox-2.0.24` and `commons-io-2.11.0`.
- Per the triage skill, Marketplace module upgrades in Studio Pro replace the Java source but do not update the JARs in `userlib`.

**Fix**
- Remove `pdfbox-2.0.24.jar` and `fontbox-2.0.24.jar`. Add `pdfbox-3.0.3.jar` and `fontbox-3.0.3.jar`.
- Add `pdfbox-io-3.0.3.jar`, which is new in 3.x.
- Replace commons-io with `2.16.1`.
- Add `.RequiredLib` markers (content `CommunityCommons`) and delete the stale ones.
- Better long term: [[userlib-to-managed-dependencies]].

**Status**
- Workaround: the fix steps come from an upgrade triage checklist. No source confirms them.
- In one later Mx10.24 -> Mx11.9.1 upgrade, PDFBox 3.0.3 and commons-io 2.16.1 were already in `userlib` from the Mx10 upgrade.
