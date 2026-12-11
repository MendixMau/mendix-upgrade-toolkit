# Upgrade proposal: 10.24.26.1 -> 11.12.6

<!-- proposal inputs-hash: 0000000000000000000000000000000000000000000000000000000000000000 -->

## 1. Summary

- From 10.24.26.1 to 11.12.6. App size: not measured.

## 2. Done by the toolkit

- module update Plainmod 0.9.0 -> 1.0.0 (before the convert)
- module update Encryption 9.0.1 -> 10.0.0 (before the convert)

## 3. Needs your decision before we start

- [P-1] data: BLOCKER: pre-5.12 file documents in each environment's database
  - class: FACT
  - ask: Could your databases hold very old files?
  - going_on: Mendix 11 does not start while a database holds a file stored the old way.
  - we_do: Someone who can read your databases runs one short read-only count; the conversion waits.
  - means: [o1] Data began on 5.12 or later = go ahead | [o3] Pause the upgrade = nothing changes
  - users_notice: Nothing, unless an old file is there.
  - risk_plain: The app does not start on Mendix 11 in that environment.
  - evidence: the model has 2 entities that hold files (GM-42 select count(*) from "system$filedocument")
  - options: the app's data was first created on Mendix 5.12 or later: the convert goes ahead | I cannot read an environment's database: hand to a named person; the convert waits for their answer | pause the upgrade
  - recommendation: I cannot read an environment's database: hand to a named person; the convert waits for their answer; effort M; risk: the app does not start
  - answer: not yet
- [P-2] page: R4 Deep Link module
  - class: ASK
  - ask: Keep links in emails and bookmarks working?
  - act: Replace with built-in page links
  - going_on: Your app uses the Deep Link module for links into the app.
  - we_do: Replace Deep Link with built-in page links. Medium effort.
  - means: [new] Keep the Deep Link module for now = links work as today
  - users_notice: Links people already have must keep opening the same screen.
  - risk_plain: A careless move breaks every existing link.
  - evidence: replacements.md row R4 HIT: module DeepLink 9.0.5 (Marketplace)
  - options: page URLs and microflow URLs (replacements.tsv row R4)
  - recommendation: follow replacements.tsv row R4: page URLs and microflow URLs; effort M; risk: the deep-link configuration is DATABASE rows (T6: new GUIDs lost all deep li
  - answer: not yet
- [P-3] module: PDFReader
  - class: PERSON
  - ask: Who replaces the PDFReader module?
  - going_on: No version of PDFReader fits the new Mendix.
  - we_do: Hand it to a developer you name; the conversion waits for their answer.
  - evidence: stranded (no version fits the target): only 1.0.0 exists (stranded.md)
  - options: update to the latest version and carry the edits over | keep old version for now (a reason and an end date) | hand to a named person
  - recommendation: hand to a named person (no version fits; port, replace or remove); effort L; risk: behaviour of local edits is lost on update
  - answer: not yet
- [P-4] widget: R11 Data grid 1 / Data Widgets 2 to Data Widgets 3
  - class: ASSUME_VISIBLE
  - ask: Move lists and grids to Data Widgets 3
  - we_do: We move them to Data Widgets 3 and re-check every list screen.
  - means: [new] Stay on Data Widgets 2 = no change now
  - users_notice: Lists and filters look slightly different on Ticket_Overview (Tickets).
  - catch: The screen check after the build compares every walked list screen with the old app.
  - evidence: replacements.md row R11 HIT: module DataWidgets 2.5.6 (Marketplace) is <3.0.0
  - options: Data grid 2, Gallery and filter widgets of Data Widgets 3.x (replacements.tsv row R11)
  - recommendation: follow replacements.tsv row R11: Data grid 2, Gallery and filter widgets of Data Widgets 3.x; effort S; risk: look and filter behaviour
  - answer: not yet
- [P-5] check: Logging: release notes not read
  - class: ASSUME_INVISIBLE
  - ask: Read the Logging release notes
  - we_do: We read the Logging release notes (1.9.0 -> 2.3.0) before the update and note what affects the app.
  - evidence: release-impact.md lists Logging (1.9.0 -> 2.3.0) under Not covered: UNKNOWN
  - options: read the release notes of every version in the range | add a brain file for the module, then rerun triage | hand to a named person
  - recommendation: read the release notes of Logging for 1.9.0 -> 2.3.0, or add a brain file for it; effort S; risk: a breaking change in the module is only found at the build or the test
  - answer: not yet
- [P-6] module: R3 MendixSSO module
  - class: ASK
  - ask: How should people sign in, long term?
  - going_on: Your app signs people in with the Mendix SSO module.
  - we_do: Keep today's sign-in for this upgrade.
  - means: [o2] Move to your company's sign-in service = medium to large work
  - evidence: replacements.md row R3 HIT: module MendixSSO 4.1.0 (Marketplace)
  - options: keep the module (S, until it leaves the Marketplace) | OIDC SSO with the IdP (M-L)
  - recommendation: OIDC with the IdP once the IdP decision is made; keep until then. [RA-16, idea, playbooks/rearchitecture.md]; effort L; risk: user-data migration
  - answer: not yet

- [P-7] theme: R7 Atlas 3 theme (SASS variables) to Atlas Core 4 (CSS variables)
  - class: ASSUME_VISIBLE
  - ask: Move the app's look to Atlas 4
  - we_do: We move the theme to Atlas 4 and compare every walked screen with the old app.
  - later: needs Atlas_Core 4.0.0 or newer; this upgrade installs Atlas_Core 3.22.1
  - evidence: replacements.md row R7 HIT: module Atlas_Core 3.8.1 (Marketplace) is <4.0.0
  - options: Atlas Core 4.x with CSS variables (replacements.tsv row R7)
  - recommendation: follow replacements.tsv row R7: Atlas Core 4.x with CSS variables; effort M; risk: look, not data
  - answer: not yet
- [P-8] widget: R26 Deprecated Dojo-era Mendix web widgets: Microflow Timer
  - class: ASSUME_VISIBLE
  - ask: Replace old-engine standard widgets
  - we_do: We swap the timer for the Events widget.
  - means: [new] Keep it for now = it stops working with Mendix 12
  - users_notice: The timer is rebuilt on Home (Shop).
  - evidence: replacements.md row R26 HIT: widget /(MicroflowTimer\.widget\.MicroflowTimer)/ on Shop.Home (own)
  - options: Microflow Timer: Events widget (replacements.tsv row R26)
  - recommendation: follow replacements.tsv row R26: Microflow Timer: Events widget; effort M; risk: a Dojo widget dies with Dojo in 12
  - answer: not yet
- [P-9] widget: R38 A widget package that calls mx.logger and is used on a page
  - class: ASSUME_VISIBLE
  - ask: Fix widgets that call the removed logger?
  - we_do: For each logging widget that is not replaced anyway: take a newer version.
  - catch: The page walk clicks through every page of the new app and compares it with the old app before go-live.
  - evidence: replacements.md row R38 HIT: widgets/MicroflowTimer.mpk 4.0.3 runs /mx.logger/ in its JavaScript and widget MicroflowTimer.widget.MicroflowTimer is used 1 time(s) on Shop.Home (own)
  - options: newer widget version without mx.logger (S) | local shim (S) | stay on 10.24 (S)
  - recommendation: newer version if R38 clears it; else the shim. [RA-11, proven, playbooks/rearchitecture.md]; effort S; risk: breaks at runtime only
  - answer: not yet
- [P-10] module: R14 Encryption module key, prefix and cipher changes
  - class: PERSON
  - ask: Who manages the encryption keys of your environments?
  - we_do: Please set the current encryption key as the legacy key and a new key in every environment, and tell us when it is done.
  - evidence: replacements.md row R14 HIT: module Encryption 9.0.1 (Marketplace)
  - options: same module, newer major; LegacyEncryptionKey for old values (replacements.tsv row R14)
  - recommendation: follow replacements.tsv row R14: same module, newer major; effort S; risk: HIGH data risk
  - answer: not yet

- [P-11] module: R3 MendixSSO module
  - class: ASSUME_INVISIBLE
  - ask: How should people sign in, long term?
  - we_do: Keep today's sign-in for this upgrade.
  - means: [o3] Another sign-in system your IT already runs = medium work
  - users_notice: Nothing now; the sign-in screen changes when you move.
  - later_step: Move to your company's own sign-in service once IT has chosen it (large work).
  - evidence: replacements.md row R3 HIT: module MendixSSO 4.1.0 (Marketplace)
  - options: keep the module (S) | OIDC SSO with the IdP (M-L) | SAML / LDAP / local credentials (M)
  - recommendation: OIDC with the IdP once the IdP decision is made; keep until then. [RA-16, idea, playbooks/rearchitecture.md]; effort L; risk: user-data migration
  - answer: not yet

## 4. Needs a person anyway

- go-live actions (deployment, data migration window, rollback decision)
  - class: PERSON
  - ask: Who plans the go-live?
  - we_do: Name the person who plans the deployment, the data migration window and the decision to roll back.
  - outside the toolkit

## 5. Human effort

- decision touchpoints: 6

## 6. Sign-off

Status: open
