---
title: "Mx11: Support was dropped for PostgreSQL 13 and MariaDB 10.6"
topic: upgrade
keywords: ["PostgreSQL 13 dropped", "MariaDB 10.6 dropped", "database version support", "Mendix 11.13.0", "database upgrade", "unsupported database version", "PostgreSQL unsupported", "MariaDB unsupported", "database compatibility", "MX11-DB-VERSION-SUPPORT-DROPPED"]
domain: [upgrade, data-modeling]
kind: pitfall
applies_to: mendix-general
versions: "11.13.0 and later"
layer: field
sources:
  - {title: "Studio Pro 11.13 release notes", url: "https://docs.mendix.com/releasenotes/studio-pro/11.13/", date: "2026-09-15"}
  - {title: "Mendix field experience (internal sources not published)"}
confidentiality: public
status: wrong
review: {by: "Claude Opus 5.5 agent, for MendixMau", kind: "agent", date: "2026-12-11", checked_against: "sp-changes 11.10.0 'Starting Mendix 11.12, support dropped for PostgreSQL 13 and MariaDB 10.6'; 11.12.1, 11.6.8, 10.24.23, 9.24.44 'Dropped support for PostgreSQL 13 and MariaDB 10.6'; 11.13.0 'Support dropped for PostgreSQL 13'", why: "Applies-from is too late: the note says 11.13.0, but support was already dropped in 11.12.1 (announced in 11.10.0 for 11.12), in MTS 11.6.8, in 10.24.23 and in 9.24.44; the 11.13.0 row only repeats it for PostgreSQL 13."}

---
**What changes:** Support was dropped for PostgreSQL 13 and MariaDB 10.6. Category: platform or configuration change. Severity in the catalog: high.

**Applies:** from Mendix 11.13.0 on. Affects: project.

**Status:** will break (catalog: certain).

**How to find it:** manual review (cannot be detected automatically); detection confidence high.

**Fix:** Check the database engine version behind every environment and upgrade PostgreSQL past 13 or MariaDB past 10.6 before moving to 11.13.

**False positives:** The database server version is a deployment property, not something the project model records, so it has to be checked per environment by hand.

**Source quotes:**

- "We dropped support for the following database versions that are no longer supported by the vendors:" ([Studio Pro 11.13 release notes](https://docs.mendix.com/releasenotes/studio-pro/11.13/))
