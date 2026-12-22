**From:** upgrade run TCDX
**Date:** 2026-12-18
**Kind:** harvest (bin/harvest.py), scrubbed by hand
**Upgrade:** 9.24 to 10.24 to 11.12, Teamcenter Connector 3.x to 2512 to 2606
**Status:** unreviewed. Triage moves each item to its real home (BACKLOG.md, FEEDBACK.md, steps/repair.md, playbooks/, bin/) and deletes this file in the same commit.

The run wrote five harvests (11, 12, 14, 17 and 18 Dec). Each is a superset of the one before it (only line counts and
dates change), so this file is the 18 Dec harvest only. It had 486 entries; 46 were kept, 440 dropped (see the end). Seven of the
46 moved to playbooks/teamcenter-connector.md and bin/tcconnector.py (issue #384); 39 are below.
Own (custom) modules are written as `<custom module>`; Marketplace and Mendix names are kept.

---

## Fixes the agent made that the toolkit does not know

Target: a row in steps/repair.md, a playbook row, or a script.

- `vendor-access` (repair): narrow the vendor-module member grants that our own security repairs added. Inherited
  members of an owner-Both association (TcConnectorSample.startEdit) on four non-persistable specialisations in a
  `<custom module>`: ReadWrite -> ReadOnly. ReadOnly, not None: None on a non-persistable entity is CE0073. A
  `<custom module>` extension association on a vendor scheduling entity: ReadWrite -> ReadOnly; owner Default instead
  gave CE7247/CE0117 because the overview grid reads it from the vendor side. Grants the app already had on 9.24 kept,
  TcConnector itself untouched. mx check 0 after. [rung2/CHANGES.md]

## Error codes no step or playbook names

Target: a row in steps/repair.md or playbooks/teamcenter-connector.md, with the fix the run used.

- CE0073: a non-persistable entity may not have an access rule whose members are None. When a security repair sets
  member rights on a non-persistable specialisation, use the rule's own right (ReadOnly) instead of None. [APP-CHANGES.md]
- CE0115: after copydoc, the copies still name the original module in page parameter names (`Module.Page.Param`) and
  in constant references inside expressions (`Module.Constant`). The copy step must rewrite those too. [TOOLKIT-NOTES.md]
- CE0535 (observation, no fix recorded): "The weights of the columns in a row must add up to 12, but currently they add
  up to -1" at layout grid rows, 421 hits in one mx check of a scratch clone during the association-owner experiment
  (next item). Hypothesis: a tool write left layout grid column weights at the auto value; not seen in the final model.
  [rung2-repair check log]
- CE1568 (Email Connector): the navigation item that opened the old mail overview page broke after the Email Connector
  update (that page now needs an account object). Fix: point the menu item at `Email_Connector.Email_Connector_Overview`
  (the USE_ME page). [APP-CHANGES.md]

## Open items the run gives the toolkit

Target: BACKLOG.md (with a 'done when').

- trail: 143 gap(s) in 73 steps. First: S-1 (Review the stand-ins for outside calls) has no change recorded and no
  note that none was needed. 3 step(s) wait for the owner's OK. [gate-summary.md]
- trail: 217 gap(s) in 112 steps, same first gap. 7 step(s) wait for the owner's OK. (optional rung)
  [rung2/gate-summary.md]

## Recipes (.mdl) written in the run, generic part only

- File Dropper 1.4.1 uses APIs that React 19 removed and breaks on Mendix 11. Replaced by File Uploader 2.5.0 on the
  same upload page: same objects, at most 5 files per upload, 1 MB each, all file types. Attributes File Dropper used
  to fill (file type, extension) were read by no flow, so nothing else changed. [fileuploader.mdl]
- Administration 4.5.0 dropped `Administration.RetrieveTimeZones`; the account pages' time zone selector needs a
  replacement microflow (retrieve System.TimeZone sorted by RawOffset, Description) in an own Administration_Ext.
  [admext_tz.mdl]
- CE2729 after TcConnector update: add the module role TcConnector.User to the Administrator user role.
  [admin_tcuser.mdl]
- DeepLink replacement on Mendix 11 (DeepLink module no longer used): a microflow with a `url` per old deep link,
  executable by Guest, as a thin wrapper. Signed in: it calls the app's original handler. Signed out: it shows a login
  page whose button carries the link path back, through SSO (SAML20 `/SSO/?cont=` carries the path in RelayState and
  redirects after the IdP login) or through `login.html?c=`. The handler itself runs without entity access, as it did
  under DeepLink's system context, so revoke every role's direct access to it (Guest held the module roles that allowed
  it). [r218_wrappers.mdl, r218b_revoke.mdl, resume-proposal.mdl]

## Scripts written in the run, worth a bin/ script

Not a copy of any toolkit file. Each would need a catch and a pass control before it lands in bin/.

- accesscheck.py `<app.mpr> [Module ...]`: per entity access rule, the members Studio Pro's Update security would add
  or drop.
- admext_retarget.py: point the Administration_Ext copies at each other, the navigation at the Ext overview, and the
  overview columns at the System dates.
- copydoc_xver.py: copydoc across Mendix versions. A Marketplace step ran on 10.24 before the 11 convert, so the only
  baseline was the old version; copying a page with an old data grid across 10.24 -> 11.12 passed mx check. Worth an
  explicit `--cross-version` flag with that caveat.
- drop_charts13.py: drop the Charts 1.x-3.x widgets from the Atlas UI resources building blocks and pages.
- dumpunit.py `<app.mpr> Module.Doc [needle]`: print a unit's BSON as JSON, or only the subtrees whose $Type contains
  the needle.
- final_locals.py: repair row 10, javac "cannot assign a value to final variable" on Mendix 10 Java action parameters.
- inherit_access.py: CE0066 after a vendor update adds members to a generalisation. Compare each own specialisation's
  rule with its nearest vendor ancestor's rule (the vendor rule is up to date); a model-only computation of expected
  members missed owner-Both cross associations.
- javafix_r2.py: javac repairs in own Java for Mendix 11 API removals and TcConnector 2606 proxy class renames.
- layout_replay.py `<mpr> [--apply]`: replay the app's own edit of `Atlas_Core.Atlas_Default` that the Atlas_Core 4
  update put back to stock.
- modchanged.py `OLD.mpr NEW.mpr`: list modules whose units differ (guard: a vendor module that must never change).
- opmap_2606.py `<app dir> [--apply]`: point the app's own operation mapping files (resources/OperationMapping) at the
  TcConnector 2606 names (by hand today: playbooks/teamcenter-connector.md, runtime table).
- owner_default.py: move recreated owner-Both associations to owner Default where the connector side never reads them
  (the 13 and 7 split is in playbooks/teamcenter-connector.md; an apply mode in vendor_access.py is issue #384 item 4).
- pageprobe.js `<url> <user> <outdir> <Module.Page> [...]`: sign in, open each page with mx.ui.openForm, report errors
  and entity metadata.
- popup_layout_r2.py `<mpr> [--apply]`: move pages off `DeepLink.ModalPopupLayout` onto `Atlas_Core.PopupLayout`
  before the DeepLink module goes.
- r2_leftovers.py: leftovers after Administration 4.5.0 / Atlas 4.8 (selector source microflow to the
  Administration_Ext copy, and similar).
- repoint_names.py: rewrite a qualified name, and its uses inside expressions and XPath, in the app's own units only.
- set_excluded.py `<app.mpr> Module.Doc [...] [--apply]`: set Excluded=true on documents.
- signout_probe.js `<url> <user> <shotdir> [path]`: sign in, click the sign-out menu item, report where the page lands.
- tc2606_dupes.py: repairs CE0069 after TcConnector 2606 (`bin/tcconnector.py` only reports it, as CLASH).
- tc2606_retarget.py: point the app at TcConnector 2606: the 8 SOA entities renamed with a leading underscore, the
  renamed associations, `workflowRootTask` -> `workflowTask`.
- topbar_logo.py `<mpr> [--apply]`: put the 10.24 top bar back in `Atlas_Core.Atlas_Default` after the Atlas_Core 4
  update replaced it.
- vendor_grants_r2021.py: the `vendor-access` fix at the top of this file, as a script.

## Harvester issues seen in this harvest (toolkit-bug)

Target: bin/harvest.py, with a control.

- 389 of the 471 "scripts and recipes" entries were files Studio Pro generates (javascriptsource actions, theme and
  themesource native JS) inside model copies the run kept (a convert test folder, an app copy). The harvest should skip
  those trees.
- CE6478 ("Too many errors. Only displaying the first N") was listed as an error code no step names. It is mx check's
  truncation notice, not an error.
- Three error-code rows (CE0105, CE0535, CE6478) cited an earlier harvest file as their first source and quoted that
  file's own line, so each harvest re-reads its predecessors. The harvest should skip its own output folder.
- Every daily harvest repeated the previous one with higher counts; a new harvest could write only what is new.

## What was dropped (440 of 486 entries)

- 389 generated Studio Pro files (see above).
- 1 error code: CE6478 (truncation notice, see above).
- 37 of 47 .mdl recipes: copies of the app's own microflows, pages and navigation (login, sign-out, deep link
  handlers, batch wrappers, a scheduler extension) with no lesson beyond those already above.
- 13 of 35 tools: 6 ad-hoc BSON dump helpers with no description, 2 one-off browser scripts, 2 scripts for one
  `<custom module>` overview grid, 1 grid repair tied to one `<custom module>`, a wrapper around the toolkit smoke
  walker, and a local network watcher.
