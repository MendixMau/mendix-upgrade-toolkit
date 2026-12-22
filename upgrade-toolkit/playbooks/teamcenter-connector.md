# Playbook: Teamcenter connector (TcConnector) on a 9 to 10 or 10 to 11 upgrade

Source: one field report of an app moved from Mendix 9.24 with TcConnector 3.5.0 to Mendix 10.24.8 with TcConnector
2512.1.1 (Java 21), talking to a Teamcenter X (cloud) server at release 2506. Everything below is UNVERIFIED beyond
that one app unless a row names the connector's own release notes (brain `teamcenter-connector.md`). Route: triage
step 12 ([steps/triage.md](../steps/triage.md)) records the connector version; read this file when it says TcConnector
and the target is Mendix 10 or 11. The Mendix update itself is [9-to-10](9-to-10.md); this file is what the connector adds.
Rows that say "packages" were read from the published packages 3.7.0, 2406.3.1, 2506.0.1, 2512.0.0 to 2512.1.4 and
2606.0.0 to 2606.1.1 on 2026-12-22; "upgrade page" is Mendix's own
[Upgrading from 2512.1.x to 2606.1.x](https://docs.mendix.com/appstore/industry/teamcenter-connector/upgrading-to-unified-teamcenter-connector/),
which has the replacement of every deprecated microflow and Java action. Read it before a 2606 step.

## 1. Which change caused what (version matrix)

A symptom has four possible parents. Ask for all four before blaming one; the field report could not separate them.

| Layer | Old side | New side | Evidence | Unknown |
|---|---|---|---|---|
| Mendix | 9.24.x | 10.24.8 (the minimum of connector 2406.3.1 to 2512.x) | release notes | none |
| TcConnector | 3.5.0 (3.7.0 needs 9.24.41) | 2512.1.1 (2512.x: 10.24.8; 2606.0.x: 11.12.1; 2606.1.x: 11.12.4) | brain notes | which 2512 patch holds each fix below |
| Java | 11 (Mendix 9) | 21 (Mendix 10) | repair row 0 | exact builds |
| Teamcenter server | not stated (one remark: release 14.2, where FMS needed no authentication) | Teamcenter X 2506 (login response `2506.0006`) | login response | whether the server changed together with the Mendix upgrade |

Connector floor rules that decide the order (brain notes): release note 2412.0.0 says the connector is not supported
with Teamcenter X 2412 and lower, so ask both the connector version and the Teamcenter X server release; and 2512.0.0
and later need the module jars in `vendorlib` (managed dependencies, on the main line from 2506.0.0 and in the 2406.3.1
backport; not in 2412.0.0 or 2412.225.0) with the old `userlib` jars removed first (2406.3.1 migration step). Section 3
item 2 lists the floors as triage questions. The server version is a separate question per
environment: development, test and production can differ, so ask at triage which release each one runs.

## 2. Problems in order of the phase they appear

Cause column: M Mendix, C connector, S Teamcenter server, J Java. "Detect" says what shows it without running the app.

### Studio Pro load and consistency errors after "replace existing module"

| Symptom | Cause | Fix | Detect |
|---|---|---|---|
| Consistency error on an app entity: an association from an own entity to a connector entity is missing | C: replacing the module drops own associations into it | Re-create each association (only the missing ones) | `mx check` after the replace; compare associations on the old model with `mxcli` before the replace |
| Errors in expressions or microflows on connector attributes (`DatasetUID` became `datasetUID`, `imanfileUID` became `imanFileID`) | C 2512: attribute names changed | Rename in the app's expressions. The old spellings are the field report's and are unconfirmed: 3.7.0 has neither attribute, `datasetUID` and `imanFileID` are there in 2406.3.0 to 2606.1.1 (packages) | `mx check` names each; grep the app's microflows for the old spelling; `bin/tcconnector.py` lists each removed attribute with the call site, and a same-type candidate as a guess (static; synthetic-fixture proof only) |
| Missing microflow or page: `ShowLoginPage`, `UserLogin`, `LoginToMultipleTeamcenters`, `AdminLogin`, `AdminHomePage`, `LoginPage_SSO`, `SSO_CreateRedirectURL`, `SSO_RegisterRequestHandlers` | C 2512.0.0: removed or renamed (`NAV_UserLogin`, `NAV_UserLoginMultipleActive`, `NAV_AdminHomePage`, `LoginPage_SSOLogin`; SSO redirect now handled by a snippet on that page) | Point callers at the replacement; where the old logic differed, export the old microflow from Mendix 9 and import it into Mendix 10 (right click, "Export document to file", then "Import document from file"), then align its tail | `mx check` (CE0106-class missing reference); `bin/tcconnector.py` lists each removed microflow and page with its call site, and the replacement when the release notes name one (static; synthetic-fixture proof only) |
| `SSOEnabled`, `SSORedirectURL` gone from the session or configuration entity | C 2512: replaced by an `AuthenticationType` attribute | Change the conditions that read them | `mx check`; `bin/tcconnector.py` (static; synthetic-fixture proof only) |
| An app-defined entity or relation the old connector lacked (the app invented it) now exists in the connector | C: shipped in 2512 | Use the connector's, change the microflow parameter type, delete the own entity | name clash errors; list own entities that specialise connector ones; `bin/tcconnector.py` lists the own entities that specialise connector ones and the BO mapping entries that no longer resolve (reads the string bare and as quoted literals inside expressions; a mapping assembled from pieces at run time is not seen; static; synthetic-fixture proof only) |
| CE0069 "Duplicate member name": an own specialisation has an attribute or association whose name the connector now has too | C. A member is an attribute, or an association the entity owns (the parent end; with owner Both the child end too). From 3.x to 2512: `release_status_list`. The association is in 3.7.0 as well, but there only `ReleaseStatus` owns it; from 2406 it is owner Both, so every own `WorkspaceObject` specialisation inherits it. It is the same in 2512 and 2606 (packages), so 2606 adds no second clash. From 2606.0.0: `BOMLine_BOMLine_Parent` and `BOMLine_BOMLine_Children` on `BOMLine` (TeamcenterToolkit's own `BOMLine` has them too). From 2606.1.0, among others: `fnd0Status` on `EPMTask`, `actionableObject` on `PerformActionInput`; not in 2606.0.x (packages; clashes seen with `mx check` 11.18.0) | Drop the own member where the inherited one does the same job, else rename it (a prefix) and point its uses at the new name; for a renamed attribute see the runtime row on `__` names below | `bin/tcconnector.py` lists each one as CLASH before the update, attributes and associations; `mx check` after it |
| CE0032 and CE0109 in the app's own login flows: `Credentials.LastError` is gone and `Login` returns nothing | C 2606.0.0: the `Login` and `LoginSSO` Java actions no longer return a Boolean, they throw on failure, and both moved to the internal folder; `LastError` was removed and `descrimator` is now `discriminator` (packages, upgrade page). In 2512 `Login` still returns a Boolean | Call the `Login` microflow and add an error handler that shows the error, in EVERY own login flow; stop reading a login result (CE0109); drop the writes to `LastError` and the change activities that leaves empty (CE0032). `Logout` went the other way: in 2606 it returns false on failure and does not throw, so an error handler on it no longer runs: check the returned value | `mx check` finds the removed names, never the missing error handler: list own flows that call `Login` or `ExecuteLogin`, and run a journey with a wrong password |
| Every call of `RULE_TeamcenterConfiguration_IsLoggedIn` is in error | C 2606: it takes the configuration name (a String), not the object; optional in 2606.0.0, required from 2606.0.1 (upgrade page) | Pass the configuration name | `mx check` |
| Widget version errors, security errors, missing marketplace widget | M | `mx update-widgets`, `mxcli update security`, install the widget: [repair](../steps/repair.md) rows 4, 5, 7 | covered |
| New connector properties or relations not ticked in the app's user role | C | Tick them (access rules); the error stays until you do | covered by repair row 7, partly |
| 2606 on Mendix 11: hundreds of CE1613 on `HandleServiceErrors`, `ShowPartialErrors`, `AreMultipleTcConfigActive`, `RetrieveTcSessionBasedOnConfigName`, `ExecuteLogout` and the Java actions `CreateBOMWindows2`, `ExpandPSOneLevel`, `GetWorkflowTemplates` | C 2606: deprecated (sunset 2028-06) and excluded from the module | Copy each one into an own module (`TcConnector_Ext`, role mapped to the app's user roles) with `bin/repair/copydoc.py --to TcConnector_Ext`, un-exclude the copies, point the app's calls at them; copy the Java source with its package changed. Two field runs 2026-12-12: 256 errors to 10 on the sample, the same method on a customer app | `mx check` after the step; the 2606 documents carry a "DEPRECATED: SUNSET DATE" annotation |
| A copied deprecated flow fails with CE0104/CE0105 on `TeamcenterConfiguration_GetSingleActive`. Two wordings, same cause: "Call microflow activity is unreachable" and "Call microflow activity cannot be the last object of a flow" | C 2606: the deprecated flows carry the new call unwired beside the old body; `mxcli describe` hides it, so re-executing the MDL changes nothing | Delete the unwired call object from the copy (no incoming flow) | `mx check` names the activity, not the flow: search own modules for the call |
| CE1613 on `CreateBomWindowInput`, `GetItemFromIdInput`, `WhereUsedInput` and the other SOA input/response entities, and on `CreateBomWindowInput_CreateBomWindowResponse` | C 2606.0.0: twelve entities got a leading underscore: `CreateBomWindowInput`, `CreateBomWindowResponse`, `ExpandPSOneLevelResponse`, `GetItemFromIdInput`, `GetItemFromIdResponse`, `GetWorkflowTemplatesInput`, `ItemRevisionOutput`, `RevisionIDs`, `SessionUser`, `TcServerInfo`, `WhereUsedInput`, `WhereUsedResponseInfo`. The release notes list 13 because they count the association; its new name in the packages is `_CreateBomWindowInput__CreateBomWindowResponse` (two underscores in the middle; the upgrade page prints one). Every 2512 package (2512.0.0 to 2512.1.4) still has all of them under the old names, so a 2512 step does not need them re-created | Retarget the names in own modules only, also in own operation mapping files (runtime table) | `mx check`; `bin/tcconnector.py` |
| CE1613 on `workflowRootTask`, `GetAllTasksInput` or `process` | C 2606.1.0 removed them; 2606.0.x still has them (packages) | `workflowTask` in place of `workflowRootTask`; pass the `EPMJob` to the `GetAllTasks` microflow. Drop grants on `workflowRootTask` rather than renaming them. `task` still works but is deprecated: use `actionableObject` with `PerformAction3` | `mx check`; `bin/tcconnector.py` |
| Own associations into connector entities gone after the step (12 on the sample) | C: the replace drops them, as on 2512 | Recreate from the pre-step model with the renamed targets, then `restore_guid.py` so the data stays, and restore their member grants, which go with them; set owner Default (same GUID, direction and table) where only the own side reads them, keep owner Both (Read grant in the connector) where an expression or data view reads from the connector side, or CE0117/CE8812 follow | `mx check`; the field run lost 15 expressions on one association set to Default. Run TCDX (2512 to 2606): of 20 recreated with owner Both, 13 could be Default and then need no grant in the connector; 7 had to stay Both (Default gave CE0117 x42, CE0854 x3 and CE8812), with their connector grants lowered to ReadOnly for `TcConnector.User` only. `bin/repair/vendor_access.py check` lists both kinds |
| Studio Pro's module update keeps 2606 out ("local edits") | the update sees edits in the connector: an own Java fix, own associations, a snippet | Update by hand (`mxcli marketplace update --force`), port the Java fix onto the new file, record it in `java-port-done.txt` | stepupdate reports KEEP with the edited files |

### Compile

| Symptom | Cause | Fix | Detect |
|---|---|---|---|
| javac "cannot assign a value to final variable" on Java action parameters | M 10 | covered: `javafinal.py`, repair row 10 | covered |
| `cannot find symbol: variable OPERATION_...` in `tcconnector.internal...Constants` from the app's own Java action | C: the app's code uses an internal connector class that is not a stable API | Diff `Constants.java` of the old and new connector and add the missing constants to the app's own code; better, stop using the internal class | javac; grep own Java for `tcconnector.internal` |
| `rollbackTransAction()` not found | M 10 renamed it `rollbackTransaction()` (vendor modules such as e-mail and scheduler carried it) | Update the module, or rename | javac; add to `java-api.tsv` is backlog |
| A jar the old build had is missing (`jsr305`) | the jar lived in the old userlib and the update did not carry it | Copy the jar from the old userlib | javac "package does not exist" |
| `BOMInputStream.builder()` not found in a community module | an old `commons-io` (2.8) in userlib shadows the newer one the module needs (2.12 or later) | Put the newer jar in userlib, update `.classpath`, then `jardedupe.py` and `jarclash.py` | `jardedupe.py` lists two versions |
| Warnings: `new Integer(int)`, `new Double(double)`, `finalize()` deprecated for removal | J 21 | Not blocking; own Java only | javac |
| javac `cannot find symbol` on `tcconnector.proxies.microflows.Microflows.retrieveConfigNameFromSingleActiveConfiguration` or `retrieveTeamcenterConifgurationByName` (in `Viewer3D_TC` and own Java) | C 2606 excluded those microflows, so no proxy is generated; `mx check` is clean, only the build shows it | Call the copies in the own module (`tcconnector_ext.proxies.microflows.Microflows...`), or pass an empty configuration name to the Java action as the 2606 notes say | grep own `javasource` for the deprecated names before the build |

### Runtime and integration

| Symptom | Cause | Fix | Detect |
|---|---|---|---|
| `IOException: The file does exist in the Resource folder (...) or in the ClassPath (...)` (the text lacks "not") when a service with the app's OWN operation mapping file is called; or that file is read and its type is not found | C 2606.0.0: the connector reads `resources/TcConnector/OperationMapping/<path>`, then `resources/<path>`; 2512 read `resources/OperationMapping/<path>`, then `resources/<path>` (Java of the packages). The files also name connector types, and those were renamed | Before the module import, move each own file to `resources/TcConnector/OperationMapping/` with the same relative path; keep the connector's own files out of the move, and put a change you made in one of those into its 2606 file instead. Then delete `resources/OperationMapping`, `resources/TeamcenterCommon` and `resources/TeamcenterConnector` (upgrade page, step 2 and 3). In the moved files give `InputType`, `ResponseType` and `$Input/TcConnector.*` the 2606 names: the twelve underscore entities, and from 2606.1.0 `GetAllTasksInput` with `process` (now `EPMJob`) and `task` (now `actionableObject`). A path passed with a leading `OperationMapping/` no longer resolves once the old folder is gone: drop that part | nothing in the model shows it: `mx check` and the build stay clean. Triage lists the files (section 3 item 3); one journey per own mapping file |
| `NoClassDefFoundError ... CommonsFSCWholeFileIOImpl` caused by `NoSuchMethodError ... log4j ... ServiceLoaderUtil.loadServices` (or `LoaderUtil.newCheckedInstanceOfProperty`) | C 2506.0.0 and later manage log4j 2.24.3; older log4j-core, -api, -jcl, -slf4j-impl and log4j 1.2 jars from other modules or from the 3.5.0 era stay on the classpath | Leave exactly one log4j 2 version (2.24.3); remove the older jars and the markers of modules that no longer need them; check the other modules that declare an older one | `jardedupe.py`; list `log4j*` in userlib and vendorlib |
| The jar you added by hand to `vendorlib` vanishes at the next Studio Pro start or "Synchronize dependencies" | M: `vendorlib` is managed from the modules' Java dependencies | Keep it in `userlib`, or declare it as a managed dependency of the module | after a restart, list `vendorlib` |
| The same classpath error persists on one machine only | M: the run folder `deployment/model/lib/userlib` still holds the old jars (Studio Pro does not clean it) | Close Studio Pro, rename the `deployment` folder, run again (it is recreated); an `.mda` carries `deployment`, an `.mpk` does not | compare `deployment/model/lib/userlib` with `userlib` |
| `InvalidUserException (1000) User does not have a valid session` from a service call in a flow that runs without a UI login (scheduled event, batch) | C: in 3.5.0 the `SendService` microflow called `ExecuteRelogin`, so such flows logged in by themselves; the 2512 `SendService` does not | Log in explicitly in the flow. The field fix copied the old `SendService` over the new one, which edits a Marketplace module (see [edited-modules](edited-modules.md): it is lost at the next update) | journey for each scheduled or batch flow that calls the server |
| "Login to Teamcenter" fails for the app's administrator | C 2512: the Administrator module role no longer grants access; the `TcConnector.User` module role does (2606.0.0 notes: use the User role for integrations) | Map `TcConnector.User` to the administrator's user role | repair row 8 (new module roles not mapped); `bin/tcconnector.py` reports a removed module role the project security still maps (static; synthetic-fixture proof only) |
| `GetProperties` throws on an empty input list | C 2512 checks the list size | Guard the call | journey with an empty result |
| `getProperties` fails with `InternalServerException (214004)`, cause `214022` JSON parsing; or a relation (`items_tag` of an item revision) comes back empty | C 2512 with S 2506: the full business object mapping is not accepted or does not load the relation | Pass a minimal mapping naming the types you read, e.g. `Item=TcConnector.Item;ItemRevision=<own revision entity>` | journey that reads each relation the app shows |
| `GetAttributeValue` returns empty or `IllegalArgumentException ... has no corresponding member`, after the own attribute was renamed | C 2512: an attribute that exists on several entities carries a `__` suffix (`release_status_list__`) | Change the app's list of attribute names to the suffixed name; check every other attribute that sits on more than one entity | journey per displayed property |
| Under SSO, list-of-values come back in English | C 2512: the locale in the SSO login Java action is fixed to `en_US` | Edit the action to read the user's language (a connector edit; 2606.0.0 made the action private) | login journey as a non-English user |
| Commit fails with a foreign-key error on `System.Session` while the connector writes its session entity | C 2512: the session retrieval flow commits a connector session that points to an uncommitted `System.Session` or user | Commit them first in that flow (a connector edit) | admin or batch login journey |
| Documents or PDFs do not download: "All FMS servers are unavailable" | S 2506: from Teamcenter 2506 file access (FMS) needs authentication, not needed at 14.2; the connector at that time did not send the token | Set the FMS URL to the authenticating FSC form (`https://<host>:443/tc/fms/authenticatingfsc`); then apply the connector's hotfix (token entity, set the token after the SSO login, replacement `UploadFiles` action) or a newer connector patch. Temporary workaround on the server side: allow volume access without a token | journey that downloads one file |
| BOM expand shows "Unable to connect to FMS server because the FMS URL is empty." and the tree line opens with no children; no runtime log line | C 2512.1.4: the Java action `ExpandPSOneLevel2` creates an `FMSService` on its first line and its constructor checks the FMS URL, so every expand needs one, even with `DownloadFiles = false` (2512.0.1 made the field optional). 3.x expanded without it. 2606.1.1 still does (line 85 of the same file). Field run 2026-12-11: DownloadFiles = false in both sample expand flows failed 2/2, the fix below worked 1/1 | Configure an FMS URL in every environment's Teamcenter configuration, or create the `FMSService` inside the `if (DownloadFiles)` block (a connector edit, lost at every update). Report it to the connector team | BOM expand journey with the FMS URL empty; grep `ExpandPSOneLevel2.java` for `new FMSService` before `if (DownloadFiles)` |
| Logout shows "Deleting object failed for security reasons"; the log has `Failed to send the service operation Core-2006-03-Session/logout. MendixRuntimeException: null` at `CreateAction` under `SoaServiceRequest.<init>` | C 2606: the `TcConnector.User` role lost create and delete on `SoaServiceRequest` and `TcSession`, and the connector's own flows run without entity access; a deprecated flow copied to `TcConnector_Ext` (`ExecuteLogout`) still applies entity access | Turn entity access off on each copy in `TcConnector_Ext` that calls a connector Java action, as the stock `Logout` flow does (a model edit; re-executing `mxcli describe` output reports "Unchanged"), or call the stock `Logout` | live logout journey; list own flows with entity access on that call a connector Java action (sample: 1 of 9 copies) |
| Show Structure page: "An error occurred in a com.mendix.widget.custom.mxtreetable.MxTreeTable widget", browser log `Object(...) is not a function`, no `createBOMWindows2` call | Mendix 11.6 and later ship React 19 (11.12.9: 19.2.3) on the Dojo client as well; MxTreeTable 2.3.1 calls `findDOMNode` (9 calls), which React 19 removed. The sample app (last release 2506, Mendix 10.20) is no longer maintained, so no fixed version comes | Replace the widget by Tree Node, one nested node per level, fed by the same two microflows: [rearchitecture](rearchitecture.md) RA-1 | widget scan row R35 hit on the package; live BOM journey |
| Batch upload of files fails against the cloud server | S 2506 with C: batch users also need an OAuth token | Client-credentials token exchange and a batch login flow, as the connector's support prescribes (open in the field report) | batch journey |
| Login sessions pile up until the login limit | A: batches never log out; Mendix logout does not end the Teamcenter session | Log out explicitly at the end of every batch; set the shared-session constant to false where the app has one | count server sessions after a batch |
| Date `yyyyMMddhhmmss` fails, `yyyyMMddHHmmss` works | `hh` is the 12-hour field; the field report blamed the Java upgrade (UNVERIFIED: Mendix 10 parses strictly, see [9-to-10](9-to-10.md) on `parseDateTime`) | Use `HH` | grep expressions for `hh` in format patterns |
| SSO: `invalid_redirect_uri` on the callback; the SAML module fails on a long certificate serial number; HTTPS to the identity provider fails behind a proxy | environment: allowlist holds an address while the callback uses the host name; the module attribute is 200 long; JVM proxy options written with a scheme and only the `http.*` pair | Register the exact callback; raise the attribute length (4000 was enough, the vendor would not promise a finite size); host without scheme, both `http.*` and `https.*` options | SSO journey in the target environment |

## 3. What to do at triage and gate (so these are found before the user)

1. Triage step 12: record the connector version, the Teamcenter server release per environment, and whether the
   server moves in the same release as the Mendix upgrade. A server move and a Mendix move in one go cannot be told
   apart afterwards.
2. Triage step 12, the connector jump question. Ask the owner, and write the answers in `$W/connectors.md`:
   - Which connector version runs today, and which one the target needs (section 1: 2512.x for 10.24.8, 2606.0.x for
     11.12.1, 2606.1.x for 11.12.4)?
   - Does the jump cross a connector floor? Each one crossed is a row group in section 2:
     - managed dependencies (`vendorlib`): from a version without them (3.x, 2406.3.0 and older, 2412.0.0, 2412.225.0)
       to 2406.3.1 or 2506.0.0 and later. The notes do not say whether 2412.3.0 has them: ask.
     - 2512.0.0 and later: the removed login microflows, the User module role in place of AdminLogin (release notes);
       renamed attributes such as `DatasetUID` (field report).
     - Teamcenter X: release note 2412.0.0 says the connector is not supported with Teamcenter X 2412 and lower. Ask
       both the connector version and the Teamcenter X server release.
   - Item 1's server answers: does the server move in the same release, and which release runs on each environment?
   - Is there a Teamcenter test system (tenant) the run may call with READ flows, and the user the journeys log in as?

   The toolkit does not turn this into a proposal item: `proposal.py` does not read `connectors.md`, and
   `PROPOSAL.md` is never edited by hand. When the jump crosses a floor, the agent writes the jump, the floors and
   the three options below in `$W/AGENT-NOTES.md` (shown in the proposal and the cockpit) and asks the owner as a
   decision ([steps/decide.md](../steps/decide.md)): move the server first and upgrade the app against the new
   server; upgrade the app against the old server first; or both at once (only with a test system, and the owner
   accepts that a failure cannot be traced to one layer). In the field report the connector caused about 14 of 18
   runtime errors, none showed in the build, and the fixes took weeks with the vendor's support, one still open at
   the end. Without a test system the Teamcenter part of the verdict stays "not checked", never passed.
3. Before the module replace: list own associations and own entities that touch connector entities; list own Java
   that imports `tcconnector.internal`; list `log4j*` and `commons-io*` jars. After it, run the same lists. For a 2606
   step also list, in `$W/connectors.md`:
   - the app's own operation mapping files: every file under `resources/OperationMapping` that the installed connector
     package does not have, or has with other content. Compare with the package, not by eye: the folder also holds the
     connector's 38 own files (2512.1.4). None is an answer too: write "none".
     `(cd app/resources/OperationMapping && find . -name '*.json' | sort)` against
     `unzip -l <2512 package>.mpk | grep resources/OperationMapping`
   - own flows that call `Login`, `LoginSSO`, `ExecuteLogin` or `Logout`, or read `Credentials.LastError`: each needs an
     error handler (section 2).
   - own CLASH lines of `bin/tcconnector.py`: drop or rename is the owner's choice.
4. Gate: one journey per scheduled or batch flow that calls the server, one non-English login, one file download and
   one upload, one relation read per displayed relation. A green model and a rendered page prove none of these
   ([steps/triage.md](../steps/triage.md) item 12: mock signs).
5. Every edit to the connector module (SendService, session retrieval, the SSO login action, UploadFiles) is a local
   edit that the next module update removes: record each in the edited-modules list.

Not proved: the version split between connector patches, and which row belongs to the server rather than the
connector (several fixes came from the vendor's support, not from release notes). Detection code for the rows
marked "grep" is [BACKLOG](../BACKLOG.md) item 174; the version split is item 175.

## 4. A Teamcenter baseline when the customer gives no test system (field run, 2026-12-10)

Without the customer's tenant, prove the connector at the OLD version against any Teamcenter you may read, before the
upgrade, and run the same actions after it. The Marketplace "Teamcenter Connector Sample Application" (content 111688)
is the test app: 3.6.0 is its last Mendix 9 release (min 9.18.2), 2406.0.0 and later need Mendix 10. Its version
constants say 3.5.0 in the 3.6.0 package: record both.

The route, all headless, no Studio Pro (Studio Pro 9 is Windows-only; this ran on a Mac):

1. Probe the server with fake credentials (a login POST to `/tc/JsonRestServices/Core-2011-06-Session/login`): code
   515143 with an empty `ssoServerURL` means password login works; a 302 to a non-Teamcenter host means the egress IP
   is not allowlisted (VPN or Zscaler first).
2. `mxcli marketplace download 111688 --version 3.6.0`, unzip into an empty folder, then
   `mx9.sh <ver> mx convert --in-place <app>` (0 errors, 680 warnings 9.18.2 to 9.24.2.6130),
   `mx9.sh <ver> mxbuild --target=package` (about 2 min), `runapp.py start` (Java 11, Postgres).
3. As MxAdmin: Teamcenter Configurations > New: host `https://<host>/tc`, SSO No, Active Yes. FMS URL only if a
   download is tested. Then switch to `demo_user` (the User role) for the actions; credentials go from a local env file
   into the login form, never into the model, a constant or a file.
4. Six actions, one at a time, each matched to its service calls in the runtime log (`Service Request` lines):

| Action | Service calls (connector 3.x) |
|---|---|
| Login | `Core-2011-06-Session/login`, `Core-2006-03-Session/getAvailableServices` |
| Saved query (Advanced Search > "Item Revision...") | `findSavedQueries`, `describeSavedQueryDefinitions3`, `executeSavedQueries`, `loadObjects` |
| Open item, properties | `Core-2006-03-DataManagement/getProperties` |
| BOM, one level | revision rule popup (`getRevisionRules`, `getVariantRules`), `createBOMWindows2`, `expandPSOneLevel` per "+", `closeBOMWindows` |
| Attachments, download | `expandGRMRelationsForPrimary`; the download needs a dataset with a file (a UGMASTER showed 0 files: no FMS call) |
| Logout | `Core-2006-03-Session/logout` |

5. After the upgrade, run the same actions: the same calls without ERROR lines is the Teamcenter part of the verdict for
   these flows. It proves the connector against that server, not the customer's server release or SSO setup.

What the run taught:

- **BOM is a write.** Show Structure opens a BOM window (a create call, even though it is temporary). Run it only where
  the server rules allow it, and always press Close BOM Window. Start Edit (checkout), Initiate Workflow and Create
  Item write too.
- **Search types.** "General" and "Item Simple" call `performSearch` and need Active Workspace on the server;
  "Item Revision..." is a saved query and does not. On one server `executeSavedQueries` worked under 3.x and failed
  with a JSON parsing error under 2606: a connector difference worth a journey after the upgrade.
- **A Windows path in 3.x.** The first login after each runtime start warns `TeamcenterCommon\DefaultPropertyPolicy.json ... (No such file or
  directory)`: the backslash breaks it on a Linux runtime, so the server's Default.xml policy is used. Expect it on
  any Linux or cloud deployment of a 3.x app; check whether the target connector still warns.
- **Slow login.** The login response can take tens of seconds. A browser closed before it arrives leaves a Teamcenter
  session open on the server (one TcServer process) with no logout: wait for the home page, always log out.
- **BOM expand on 2512 needs an FMS URL.** With the FMS URL empty (as in this baseline), the 3.x sample expanded the
  BOM and the 10.24 / 2512.1.4 one did not (see the runtime table). Run the BOM action after the upgrade with the same
  configuration as before: a working build said nothing about it, and the runtime log does not show the popup.
- **Driving the sample headless.** Its tiles and buttons ignore Playwright's synthetic mouse and keyboard events;
  `element.click()` in the page works. Keep one Chrome open on a CDP port so the Mendix and Teamcenter sessions live
  across steps.
- **Teamcenter X is not covered.** This run used a self-hosted server with password login. A TcX tenant needs SSO
  client IDs from Siemens CApS. The connector skill pack notes that connector 3.7.0 on Mendix 9 does not support
  Teamcenter SSO against self-hosted Teamcenter 2506 or later; whether TcX SSO on 3.x has the same limit is not
  proved. If it fails, take the Mendix 10 sample (2412.0.0) as the baseline.
