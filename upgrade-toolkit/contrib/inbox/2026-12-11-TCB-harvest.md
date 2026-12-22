**From:** upgrade run TCB
**Date:** 2026-12-11
**Kind:** harvest (bin/harvest.py)
**Status:** unreviewed. Triage moves each item to its real home (BACKLOG.md, FEEDBACK.md, steps/repair.md, playbooks/, bin/) and deletes this file in the same commit.

---

## Fixes the agent made that the toolkit does not know

Made by hand in the run; no toolkit file names their terms. Target: a row in steps/repair.md, a playbook row, or a script.

- `absentmods` (repair): install CommunityCommons 11.5.2 and Encryption 11.1.3: TcConnector 2512.1.4 calls them (absentmods NEEDS, P-9/P-10) [CHANGES.md; brain has no note (drafted for the brain)]
- `editroute-XASSOC` (replay): replay: TcConnector (10 TcConnectorSample associations into TcConnector, from the original model, original GUIDs restored) [CHANGES.md; brain has no note (drafted for the brain)]
- `tc-playbook-section2` (2x) (repair): TcConnector 2512 repairs by hand (work/hand/*.mdl): own ShowLoginPage_Tc2512 + GetStatusofConfiguration ports, MyUserLogin/MyAdminLogin/StartupMicroflow/InformationPage repointed, TcConnector.BOMLine_ModelDocument + CreateBomWindowInput_ModelDocument re-created with original GUIDs (local edit of TcConnector), 5 dead Viewer3D_TC admin documents dropped; DataWidgets 3.11.11 installed (Data grid 2, missing_deps row 4); pass 2 after the first start: 2512 RetrieveTeamcenterConifgurationByName throws when no configuration is active (3.x returned empty) -> error handler in ShowLoginPage_Tc2512; MyAdminLogin -> own port of 3.x ExecuteAdminLogin (NAV_AdminHomePage in place of the removed AdminHomePage) [CHANGES.md; brain has no note (drafted for the brain)]
- `javac-viewer3d-util` (repair): Viewer3D_TC 4.0.0 imports viewer3d.shared.utils.Util (3D Viewer 4.x+); the app's Viewer3D 2.3.1 has the same class at viewer3d.actions.controller.Util; 3D Viewer 6.x/7.x packages answer HTTP 404 (licensed). One-line local edit of Viewer3D_TC Java [CHANGES.md; brain has no note (drafted for the brain)]

## Known to the toolkit, still done by hand

The toolkit has a recipe or an open item; the agent did the work. One more run that asks for a script.

- `repair-row-7-8` (repair): CE0066: parent-side member access for the 10 replayed associations (mxcli grant) and child-side/inherited member entries on 4 specializations of TcConnector entities (direct BSON, work/hand/restore_child_member_access.py: mxcli refuses them, update security says up to date); CE2729: Atlas_Core.Administrator/User and TcConnector.User mapped to the Administrator user role [known: playbooks/teamcenter-connector.md]

## Error codes no step or playbook names

Target: a row in steps/repair.md or playbooks/, with the fix the run used.

- CE0073 (6 line(s), first in check-hand3.log; brain has no note (drafted for the brain)): `[error] [CE0073] "Non-persistable entity 'Entity 'Viewer3D_TC.VariantRule'' contains access rules restricting members to have no access rights, which is not allowed" at Access rule of entity 'Viewer3D`

## Open items the run gives the toolkit

Target: BACKLOG.md (with a 'done when').

- trail: 62 gap(s) in 35 steps. First: S-1 (Review the stand-ins for outside calls) has no change recorded and no note that none was needed. 30 step(s) wait for the owner's OK. (optional rung) [gate-summary.md]

## Scripts and recipes written in the run

Not a copy of any toolkit file. A generic one becomes a bin/ script with a catch and a pass control; an app-specific one stays in the run.

- hand/ce0066-grant-star.mdl (7 lines): grant create, delete, read *, write * on entity TcConnectorSample.ChangeItemRevision to TcConnectorSample.Administrator, TcConnectorSample.User;
- hand/ce0066-grant.mdl (7 lines): grant create, delete, read *, write * on entity TcConnectorSample.ChangeItemRevision to TcConnectorSample.Administrator, TcConnectorSample.User;
- hand/ce0066-members-parent.mdl (7 lines): grant read (ContainerForBOMWindow_BOMWindow), write (ContainerForBOMWindow_BOMWindow) on entity TcConnectorSample.ContainerForBOMWindow to TcConnectorSample.Adm
- hand/ce0066-members.mdl (11 lines): grant read (startEdit), write (startEdit) on entity TcConnectorSample.ChangeItemRevision to TcConnectorSample.Administrator, TcConnectorSample.User;
- hand/ce0066-revoke.mdl (7 lines): revoke all on entity TcConnectorSample.ChangeItemRevision from TcConnectorSample.Administrator, TcConnectorSample.User;
- hand/drop-viewer3d-dead-admin.mdl (7 lines): Viewer3D_TC 4.0.0 admin-login documents that call TcConnector elements 2512 removed (HomePage, CreateBlankHomePage, ExecuteAdminLogin, ShowLoginPage, SSOEnabled
- hand/fix-expand-fms.mdl (82 lines): TcConnector 2512 FMSClient throws "Unable to connect to FMS server because the FMS URL is empty." before the expand call
- hand/fix-tcsample-2512-pass2.mdl (97 lines): second pass after the first start of the 10.24 app (work/tc10): 2512 RetrieveTeamcenterConifgurationByName throws when no
- hand/fix-tcsample-2512.mdl (100 lines): TcConnectorSample on TcConnector 2512.1.4 (playbooks/teamcenter-connector.md section 2, rows "Missing microflow or page")
- hand/microflow_TcConnectorSample.CreateConfiguredBOMWindowAndRetriveBOMLineList.mdl (96 lines): create or modify microflow TcConnectorSample.CreateConfiguredBOMWindowAndRetriveBOMLineList (
- hand/microflow_TcConnectorSample.ExpandOneLevelAndDisplayTreeView.mdl (78 lines): create or modify microflow TcConnectorSample.ExpandOneLevelAndDisplayTreeView (
- hand/nanoflow_TcConnectorSample.DisplayModel.mdl (28 lines): create or modify nanoflow TcConnectorSample.DisplayModel (
- hand/page_TcConnectorSample.InformationPage.mdl (134 lines): create or modify page TcConnectorSample.InformationPage folder 'Pages/InfoPages' (
- hand/page_TcConnectorSample.ShowStructurePage.mdl (21 lines): create or modify page TcConnectorSample.ShowStructurePage folder 'Pages/ResultPages' (
- hand/restore-tc-modeldocument-assocs.mdl (5 lines): create or modify association TcConnector.BOMLine_ModelDocument
- hand/restore_child_member_access.py (118 lines): restore_child_member_access.py APP.mpr ORIGINAL.mpr ASSOC ENTITY [ENTITY...]
- hand/roles-admin.mdl (3 lines): modroles gave Atlas_Core roles only to User (that role holds System.Administrator in the sample); Administrator needs them for Atlas_Core.DS_Account_CurrentUser
- hand/set_downloadfiles_false.py (24 lines): Edits the model WITHOUT mxcli (direct BSON): TcConnectorSample.ExpandOneLevelAndDisplayTreeView, the ExpandPSOneLevel2
