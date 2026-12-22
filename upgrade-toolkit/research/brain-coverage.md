# Brain coverage: what the shipped brain knows, how sure it is, and where it is blind

2026-12-11. Research for the brain review pass and the coverage card (GH-233, backlog 167). Sources: the shipped brain
(`brain/internal/upgrade/`, `brain/baseline/versions/`), `releasenotes/sp-changes.jsonl` (8100 Studio Pro release-note
rows), the module inventories of the real runs in this repo (`examples/fsm`, `research/batch-templates`,
`research/pr-rerun`), FEEDBACK.md, playbooks, and a few cited docs.mendix.com pages. No customer data.

## In short

| question | answer |
|---|---|
| Field notes | 113, all `draft-unreviewed` before this pass. Now every note has a status: **88 reviewed, 3 wrong, 5 stale, 17 unverifiable**; 2 of the reviewed are duplicates of another note. The pass was made by an agent and is marked `kind: "agent"` in each note; a person's review replaces it. |
| Modules with no rows | **122** of 412 tables (not 120: two module names contain a `\|`, which a naive count splits). Only 3 of them show up in a real app here; 83 have a single version, so there is nothing to upgrade between. |
| The gap that matters | Modules real apps use that have **no table at all**: ValidationFeedback (content 110282), Logging (159), DemoUserSwitcher (120303) in the FSM app. And tables that end before the target: Data Widgets (3.11.7 < 3.11.8), Atlas Core (4.5.0 < 4.5.1 and 4.6.0), Native Mobile Resources (12.5.0 < 12.6.0). |
| SAP | 13 SAP components have tables; no field note, no playbook, no checker. The rows give version floors and a few breaking and migration steps. The playbook stub is a follow-up (issue draft below). |
| Built | `bin/brainreview.py` (review pass), `bin/braincover.py` (coverage card, wired into triage as `brain-coverage.md`), brainnotes.py tags wrong and stale notes at stops. |

## 1. Field notes (brain/internal/upgrade)

Method: each note's core claim and `versions:` were checked against `sp-changes.jsonl`, the module tables and, when
neither carried it, the cited docs page (10 to 11 and 9 to 10 upgrade guides, the React client page, the Mendix SSO, OIDC,
SAML and Agent Editor pages, the Docker buildpack repository, the npm registry). Verdicts: reviewed (source text found
and matching), wrong (a source contradicts it), stale (right once, a later release changed it), unverifiable (only a
field source carries it). The per-note verdicts and evidence are in [brain-review-batch1.tsv](brain-review-batch1.tsv),
applied with `brainreview.py apply`.

| status | notes | of which |
|---|---|---|
| reviewed | 88 | 72 of 82 mx11-*, 16 of 31 others; 2 duplicates (below) |
| wrong | 3 | all mx11-* |
| stale | 5 | 3 mx11-*, 2 others |
| unverifiable | 17 | 3 mx11-*, 14 others (Mx7 and Mx8 procedures, Studio Pro and git workarounds, policy notes) |

**Wrong** (kept, marked; brainnotes.py tags them at every stop):
- `mx11-db-version-support-dropped`: says from 11.13.0; support for PostgreSQL 13 and MariaDB 10.6 was already dropped in
  11.12.1 (announced in 11.10.0), MTS 11.6.8, 10.24.23 and 9.24.44.
- `mx11-model-show-home-page`: the 11.0.0 change is right, the fix points the wrong way: the upgrade guide names a
  microflow without entity access that calls ShowHomePage, not the microflows ShowHomePage calls.
- `mx11-marketplace-module-advisories`: Mendix SSO's replacement is the OIDC SSO module (or local credentials), not SAML
  or LDAP; the dates, Deep Link and Atlas parts match.

**Stale**:
- `mx11-java-version-21`: Java 21 is required for 11.0 to 11.13; 11.14.0 adds Java 25 and recommends it.
- `mx11-model-offline-autonumber-restricted`: the 11.7.0 error became a warning in 11.12.2 and 11.13.0.
- `mx11-storage-s3-sdk-v2`: since 11.6.2 a missing S3 region logs a critical warning instead of stopping the start.
- `agents-kit-2-agent-editor-provider-limit`: Agent Editor 2.1.0 added Azure AI Foundry; plain OpenAI is still not
  supported.
- `community-commons-pdfbox3-userlib-mismatch`: the PDFBox 3 move holds; the pinned jar versions are superseded by
  Community Commons 11.5.0 and 11.5.1.

**Duplicates** (content holds, `duplicate_of` set): `mx11-file-orphans-block-start` = `mx11-data-legacy-file-docs-blocked`;
`mx10-24-generated-html-ids-changed` = `mx11-client-html-id-prefix` (the change shipped in 10.24.4 and 11.2.0; the
10.24 note's "no release note" is wrong). Not duplicates, though they overlap: the two DB-version notes (different
databases), the two Java 21 notes (different claims), `mx9-to-mx10-upgrade-procedure` and `mx8-to-mx9-phased-upgrade`,
`userlib-cleanup-on-module-update` and `community-commons-pdfbox3-userlib-mismatch`.

**Reviewed, but a small edit is due** (the note's core holds; a detail does not; not edited in this pass):
`mx11-java-version-21-deprecated` (its fix says Java 21 through Mendix 11), `mx11-java-email-module` (11.0.0 already
said "no longer supported"), `mx11-rest-published-json` (generic Accept headers only), `mx11-platform-intel-mac`,
`mx11-platform-dotnet-10-required`, `mx11-data-strict-mode-offline-xpath`, `mx11-client-date-format-change` (earlier
patch releases carry the same change), `mx9-to-mx10-upgrade-procedure` (MPRv2 conversion from 10.22.0; the LoginAction
claim is confirmed), `mx10-direct-association-migration-downtime` (versions 10.21+), `mx10-to-mx11-upgrade-procedure`
(Document Templates are deprecated, not removed), `saml-encryption-per-config-since-3-5` (3.5.0 moved keypair and
keystore configuration per IdP; no "encryption checkbox" in the row), `expected-differences-old-vs-new-compare`
(derivation from 11.6.7).

## 2. Modules with no upgrade rows

122 of the 412 module tables in `brain/baseline/versions/modules-index.md` have `upgrade rows` 0. Every one has a version
table and no change table. Why, from the tables (the raw `module-changes.jsonl` is not in the repo, so for a module with
several versions the repo cannot say whether its notes were empty or not extracted):

| reason | modules | read as |
|---|---|---|
| A: one version only | 83 | nothing to upgrade between |
| B: deprecated, several versions | 13 | no upgrade rows extracted |
| C: Solution, Industry Template or Service, several versions | 7 | apps, not modules updated in place |
| D: supported Module or Widget, several versions | 19 | most likely missing data (Fieldset 9 versions, Option Selector 5, Image Cropper, Time Input, QSM, SimpleRulesEngine, TabPageSelector, ...) |

Ranked by real-app use (installed in an app or run in this repo first, then mentions in FEEDBACK, playbooks and research;
synthetic fixtures not counted; name clashes removed: Atlas Extension vs MES_Atlas_Extension, FileDropper_Widget vs the
FileDropper the apps ship, the Advanced Audit Trail Solution vs its Core and UI modules):

| rank | module | apps | mentions | versions | why 0 rows |
|---|---|---|---|---|---|
| 1 | Language Selector | 5 | 27 | 7 | B |
| 2 | File Type Checker | 1 (FSM: a leftover tika jar its Java still imports) | 2 | 3 | B |
| 3 | Scheduling | 1 (PSOP; probable, not proven) | 2 | 1 | A |
| 4 | Email Connector migration utility | 0 (planned route in AGO1) | 4 | 3 | D |
| 5 | Simple Checkbox Set Selector | 0 (replacement row R26) | 2 | 4 | B |
| 6 | Bizzomate Number Input [deprecated] | 0 | 1 | 9 | B |
| 7 | Bizzomate React Select | 0 | 1 | 5 | B |
| 8 | Fix document names | 0 | 1 | 3 | B |
| 9 | Aelion - DTAP Environment information | 0 | 1 | 2 | B |
| 10 | ListenListviewSetter | 0 | 1 | 2 | B |
| 11 | Native Status bar | 0 | 1 | 2 | B |
| 12 | PrintClass | 0 | 1 | 2 | B |
| 13 | TS MultiFormatScanner (QR & Barcodes) | 0 | 1 | 2 | B |
| 14 | Vibe Transcribe | 0 | 1 | 2 | B |
| 15 | FileDropper_Widget | 0 | 1 | 1 | A |
| 16 | Hybrid Mobile Actions | 0 | 1 | 1 | A |
| 17 | MxValidator | 0 | 1 | 1 | A |
| 18 | Native parallax scroll view | 0 | 1 | 1 | A |
| 19 | Number to Vietnamese text | 0 | 1 | 1 | A |
| 20 | Pull To Refresh | 0 | 1 | 1 | A |

The ranking carries signal to about rank 5; ranks 8 to 20 are one line each in the left-out list of
`playbooks/deprecated-components.md`. 119 of the 122 have no install evidence, 93 no evidence at all.

**The 122 are not where the brain is blind.** `braincover.py` over every real module inventory in this repo:

| inventory | modules | known | partly | unknown |
|---|---|---|---|---|
| FSM 9.24 to 10.24 (jumps + installed) | 16 | 12 | 1 (Data Widgets table ends at 3.11.7, target 3.11.8) | 3: ValidationFeedback, Logging, DemoUserSwitcher (no table at all) |
| FSM 10.24 to 11.12 (jumps only, no content ids) | 10 | 4 | 3 (Data Widgets, Atlas Core 4.5.0 < 4.6.0, Native Mobile Resources 12.5.0 < 12.6.0) | 3: ValidationFeedback, Logging, BizzomateScheduler (found by content id 208890 when it is given) |
| CMPL, COLLAB, Purchase Request (plan and plan-pre) | 2, 11, 4, 4 | all | 0 | 0 |
| DOCGEN (plan, plan-pre) | 3, 2 | 4 | 1 (Atlas Core 4.5.0 < 4.5.1) | 0 |

So the first data work is: add tables for ValidationFeedback, Logging and DemoUserSwitcher; refresh Data Widgets, Atlas
Core and Native Mobile Resources; then re-extract the 19 "D" modules. Module names that differ from the Marketplace name
(SAPODataConnector, XSUAAConnector, BapiConnector, BizzomateScheduler) are found only by content id; a plan line without
one reads UNKNOWN in both `release_impact.py` and the card.

## 3. SAP

What exists: 13 SAP component tables (OData Connector 74525, BAPI 119810, XSUAA 78091, Event Mesh 217434, Model Creator
119968, OData Query Builder 110732, SAP Logging 110219, SAP Blank App 91947, Fiori Web Starter 116366, Horizon Native
Starter 214601, Horizon Native UI Resources 210026, Fiori theme 116359, Supply Chain Mobility 118346). `bin/odataconn.py`
is a library (no CLI): it counts references into connector modules whose name contains "odata", and
`release_impact.py --facts-from-mpr` writes it as `odata_consumed_connector` so consumed-OData Studio Pro rows stay open
for SAPODataConnector apps (T3F-11). FEEDBACK APPD-23 and APPD-31 and `playbooks/10-to-11.md` row 12 (a kept
SAPODataConnector failing javac on 11) are the field traces. No field note, no playbook, no SAP item in triage step 12.
`model-creator-for-sap-integrations.md` has one version (1.0.0, min Mendix 8.18.10) and no rows.

The playbook stub did not fit this PR next to (a) and (b); it is drafted as a follow-up issue:

> **SAP connectors playbook (stub from release notes only)**
>
> Add `playbooks/sap-connectors.md` in the shape of `teamcenter-connector.md` (version matrix, symptom rows, triage
> checklist, "Not proved"), with only rows the brain's tables carry, each cited by module file and version. Facts
> checked against the tables on 2026-12-11:
> - Mendix 10.21.0 is the floor of the current major of the Platform SAP connectors: OData Connector 7.0.0 "Upgrade to
>   Mx 10.21." (requirement), XSUAA 4.0.0 "Upgraded to Mx10.21, requiring Mendix 10.21.0 or higher", Event Mesh 2.0.0
>   "Minimum Mendix version requirement increased to 10.21.0"; BAPI 3.x, SAP Logging 3.x, Horizon UI 2.0.0 and Fiori
>   theme 4.x have the same floor in their version tables.
> - None has a Mendix 11 floor; OData Connector 7.1.5: "Removed deprecated dependencies to ensure compatibility with
>   Mendix 11." (removal). The SAP Blank App 6.0.0 needs 11.12.3.
> - Last 9.24 lines: OData 6.0.6 "Released on Mx v9.24.33." (min 9.24.33), BAPI 2.1.0, XSUAA 3.2.0, Event Mesh 1.1.0,
>   Logging 2.1.0, Fiori theme 3.2.0; later 9.x patches exist (OData 6.1.3, BAPI 2.1.2, XSUAA 3.2.1).
> - Duplicate jars by hand: OData 6.0.2 (security) "Please remove duplicate jars from your project after taking latest
>   release."; BAPI 2.0.4 (migration-step) "Remove duplicate old jars from userlib folder after this update."; BAPI 1.2.4
>   likewise. Route to `steps/repair.md` jardedupe.
> - BAPI 2.0.0 (requirement): "bapi-service component is required to use RFC Destination."
> - XSUAA 2.1.1 (breaking): "Unlinked from MendixSSO module"; 2.1.0 (removal): "Remove dependency over Administration
>   module".
> - SAP Logging 1.0.1 (breaking): "Enumeration LogLevels replaced with constant SapLogLevel; RegisterSubscriber LogLevel
>   input parameter now String". OData Connector 3.6.0 (breaking): cookies and CSRF tokens follow the Mendix session.
> - Studio Pro 11.12.5 (breaking) and 11.15.0 (removal): the SAP HANA JDBC driver is no longer shipped with the runtime
>   (a database fact, already `playbooks/10-to-11.md`).
> - Known gaps to write as UNVERIFIED or leave out: whether Studio Pro's consumed-OData security rows (DTD rejection,
>   9.24.44 and 11.12.1) reach the connector's own HTTP client; APPD-31 names OData Connector 7.1.7, the table ends at
>   7.1.6.
>
> Done when: the playbook cites every row above, triage step 12 routes SAP apps to it, SKILL.md lists it, and the
> module-name gap is closed (a plan line `SAPODataConnector ...` without a content id finds `odata-connector-for-sap-solutions`)
> or named as backlog. No guidance without a row; a field report on a real SAP upgrade is what makes it more than a stub.

## 4. Issue #233 and what this PR does for it

#233 (backlog 167, size M): a company brain should layer over the shipped tables (its rows win, the shipped tables fill
the rest) instead of replacing them; a module in neither becomes one "Toolkit gaps" line instead of a "Not covered" row a
person must read; the report names the brain it used. Field proof on one app with a company brain.

This PR does the reporting half: `braincover.py` takes `--brain` more than once, the first brain with a table wins and the
card says which (control `braincover-company-brain-layer-pass`), it names each brain on top, and it ends with a "Toolkit
gaps" list. `release_impact.py` itself still reads one brain; layering its rows is the remaining part of backlog 167.

## 5. What was built, and what is left

Built: `bin/brainreview.py` (mark, apply, status, check), the first review pass over all 113 notes, `bin/braincover.py`
(the coverage card), its triage wiring (`brain_coverage` in `upgrade-pipeline.sh`, writes `$W/brain-coverage.md` after
the release impact, a note and never a stop), brainnotes.py tags at stops, controls `brainreview-*`, `braincover-*`,
`brainnotes-stop-wrong-tagged-catch`, `brainnotes-stop-reviewed-untagged-pass`, `pipeline-brain-coverage-*`.

Left:
1. A person's review of the agent pass, starting with the 3 wrong and 5 stale notes, then fixing their text (the notes
   were marked, not edited).
2. The small edits listed under section 1.
3. Data: tables for ValidationFeedback, Logging, DemoUserSwitcher; refresh Data Widgets, Atlas Core, Native Mobile
   Resources; re-extract the 19 "D" modules.
4. Module-name aliases for apps whose module name is not the Marketplace name (SAP connectors, BizzomateScheduler).
5. The SAP playbook stub (issue draft above).
6. `release_impact.py` layering over several brains (rest of backlog 167); the cockpit and proposal do not show the card yet.
