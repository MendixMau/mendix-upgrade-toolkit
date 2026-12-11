---
title: "Mx11: DynamicValue types for web file/image properties are deprecated, removal planned for Mendix 12"
topic: upgrade
keywords: ["DynamicValue deprecated", "DynamicValue types", "web file property", "web image property", "MX11-CLIENT-DYNAMICVALUE-DEPRECATED", "Mendix 12 removal", "widget deprecation", "DynamicValue migration", "file image properties", "widget properties deprecated"]
domain: [upgrade, ux-ui]
kind: pitfall
applies_to: mendix-general
versions: "11.9.0 and later"
layer: field
sources:
  - {title: "Studio Pro 11.9 release notes", url: "https://docs.mendix.com/releasenotes/studio-pro/11.9/", date: "2026-09-19"}
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: reviewed
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 11.9.0: 'DynamicValue types for web file and web image properties deprecated; will remove in Mendix 12.'", why: ""}

---
**What changes:** DynamicValue types for web file/image properties are deprecated, removal planned for Mendix 12. Category: deprecation. Severity in the catalog: low.

**Applies:** from Mendix 11.9.0 on. Affects: widget.

**Status:** will break (catalog: certain).

**How to find it:** manual review (cannot be detected automatically); detection confidence medium.

**Fix:** Not yet a break in 11.x -- plan a move off DynamicValue-typed web file/image widget properties before Mendix 12.

**Source quotes:**

- "We deprecated `DynamicValue` types for web file and web image properties, and will remove those types in Mendix 12" ([Studio Pro 11.9 release notes](https://docs.mendix.com/releasenotes/studio-pro/11.9/))
