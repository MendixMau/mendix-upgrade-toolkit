# Stuck items: ask, record, re-measure

Use when an item cannot be upgraded as it is. A decision here never closes a check: it moves the item from "needs a
decision" to "decided, pending <closes by>". The check closes only when the gate measures its rung PASS or PASS* again.

## Triggers
- a RED localedits module on the plan (SKILL stop rule); a stepupdate kept module or a data-bearing idcheck finding
- convertcheck or repair leaves a Java action that no longer compiles; vendorjava COMMENTED-OUT or EMPTIED
- dojo_report "can't move"; a replacement_check row still hitting a deprecated module
- widgets UNRENDERED, or a widget crash on the new client
- a REGRESSION still open after two repair attempts on the same page

Not triggers: INVALID from missing inputs (fix the measurement), a first-seen regression (repair first), REVIEW pairs
(accept-file judgement, READING-THE-VERDICT.md section 4).

## Options per kind (at most 4, plus "something else")
| kind | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| Marketplace module | update to the latest version and carry the edits over (`editroute.py`) | update, move the edits to `<Module>_Ext` by hand | keep old version for now (a reason and an end date) | hand to a named person |
| page / snippet | keep as converted, accept the look (PASS* path) | rebuild with the new widgets | remove if dead (`impact_map`) | hand to a named person |
| widget (.mpk) | keep old package, accept the risk | swap to the successor (`dojo-successors.tsv`) | rebuild as pluggable / native [RA-22] | hand to a named person |
| Java action / vendor Java | keep old jar, pin | port to the new API | replace with a Marketplace module or a microflow | hand to a named person |

Widget swap, properties with no counterpart: map every property the source widget had; for the rest run `bin/widget_defaults.py --widget <target> --mapped <list>` and commit the swap with its `--commit APP --subject ... -- <paths>` form. Rows verified `doc` or `manifest` in `playbooks/widget-config-defaults.tsv` are applied and written into the commit subject as `defaulted: <property> = <value> (best practice|widget default, <source>)`, which `bin/changelog.py` shows in CHANGES.md; `unverified` rows are listed as "not defaulted" and left at the widget's own value. The closing count line (table rows, mapped, defaulted, unverified) is the denominator: paste it in the decision.

## Asking
One question per item, with the options above and the evidence path in the question. On Claude Code use AskUserQuestion;
on any other harness print the same as a numbered markdown list ending "5. something else". Either way end the turn and
wait. Recommending an option from the evidence is fine; choosing silently is not. UNATTENDED runs take the recommendation and
record it ASSUMED, except where only a person may answer (below). For an edited Marketplace module the recommendation is always the update: an edit is no reason to stay behind
(the old version misses fixes and may not run on the next Mendix version). `bin/editroute.py` carries the edits over; only a real
logic edit, Java user code or a removal the app still uses is held, and its card names the element and says to move it into
`<Module>_Ext` (a module of the app's own that calls the Marketplace module) before the update. "Keep" is never the
recommendation unless it names a reason and an end date (cockpitcheck `keep-recommended`).

A build stop asks a person too when a module held at its old version is what keeps the new app from building (`bin/buildowner.py`:
stored data its update removes, or the app's own edits). When the recorded facts do not say who has to act, the stop carries an
`unsure:` line and the page says so: find the cause, and ask if it is a person's choice.
- **Only a person answers it.** An unattended run leaves this stop open and reports it: the recommendation is not taken, also not the one to
  update a held module. The same goes for any option that writes `approved.txt`, `accept-unsaved.txt` or `accept-drop.txt`, and for accepting a regression
  (`accept`, `old`, `old-wrong`) or a changed data row that may be real (`data:<check>.<hash>`: one question per row, put each row to the person; never ask for one yes for all of them). An agent may record "fix", but the question stays open for the person. A person's "fix" after an accept takes the accept back, and an older accept from the page's export never undoes it. For every question, `import` skips a click that is not later than a person's last answer, and says so; in the same second the chat answer stands. A person's answer always replaces an agent's, whatever the time (the output says so, and for a module question of the plan also when the update already ran on the agent's), and an agent's never replaces a person's. `decisions.py add`, `import` and
  `apply` refuse an answer by an agent, the toolkit, or an unattended or assumed one (`bin/signer.py`). Never put a person's name on your own choice.
  The tool cannot stop an agent from typing a real person's name or from editing `allow.txt` by hand; doing either to accept a regression is forbidden.
- **Changes the update cannot save** take two answers. After the first one, write `$W/unsaved-edits-<Module>.txt`, one line per change (from
  `localedits.json` and the update's log: the element, and its value or what was changed), and rerun the build step. The stop then shows that
  list and asks whether those changes may be overwritten; only that answer writes `accept-unsaved.txt`. It is not asked while
  the list is shorter than what the run recorded (the stop says what is missing). When the run could not tell whether there are any
  (`UNSAVED ... nothing shows whether it had UI edits`) and you find none, the list is one line: what you compared, and that you found none. A yes holds for that list and that kind of loss (screen changes, or settings) only: when either
  changes it is asked again. A line without a list's hash (what `editroute.py` writes for files with saved copies) is no yes to such changes. Put them back by hand after the update.
- **Screens nobody could compare** (triage.md item 4) are asked about before the updates; the question stays open as long as modules are kept without an answer.
  When such modules block the build, the stop asks one question for all of them, and one of its own for each module with recorded changes, which it
  lists. A yes covers that list only. The run reads it from `accept-unsaved.txt` only when the line names a person ("by NAME via chat" or "page"); a
  `list=` line without one is reported and not used. The last answer counts, also a keep given again after a release at the build stop.
- **A yes that needs your work first** (own logic in the module, or a reason no switch covers) is kept in `update-chosen.txt`. Do that work, then
  rerun from the update step as the stop says; it is not asked again.

The live cockpit asks the same questions: "Blocked on you" in the sidebar lists one row per open item, and Resolve opens
the question with its context, one button per option and what each option does; the plan approval comes last (cold test
WM1: the questions were two or three clicks deep in drawers and nobody found them). The approval carries the person's Git
name; nobody types a name, except where the Git name is no person's (a cloud session: the page then asks for one, once). A click posts to cockpitserve.py /decide, which runs decisions.py import and apply, so the page
and the chat write one ledger. The session that drives the run watches `<cockpit dir>/.cockpit-decided` every 15 s
(Monitor on `tail -F`), says what came in, and reruns from the stop once the plan is approved. A person can answer in
either place.

A triage check that did not run (for example the release notes, when the company brain's version tables are missing) is
never a silent pass: proposal.py makes it a section-3 question ("run the check first", "go on without it, a named person
reads the release notes", "pause"), so the plan cannot be approved before someone chose. "Needs a person anyway" items
(key-user confirmation, visual check, real test systems, go-live) are not plan questions: they belong to the test stage
and go-live, and the cockpit shows them as "For a person", never as blocking.

## Pattern catalogue (playbooks/rearchitecture.md)
Before asking, look for an RA entry for the item: bin/proposal.py already cites it in section 3 (`[RA-n, status]`). Ask with that
entry's options and recipe. When the owner answers **rebuild** or **replace** (options 2-3), the run, in the same commit as the
DECISIONS.md line:
- an RA entry exists: update it. Add the app code name, the decision id (S-n / P-n), the result and the date to `evidence`, and move
  `status` (idea -> tried once after one run; tried once -> proven after a second run or a gate that measured it). Fix `options` or
  `recipe` where the run found them wrong. Never raise a status without a run.
- none exists: append `### RA-<next n> <title>` with the fields in the file's entry format (topic, match, trigger, why, options,
  recommendation, effort, recipe, evidence, status, cards) as `tried once` (or `idea` before any run), and a FEEDBACK row.
- no company or customer names; apps by code name. Line format of the record in DECISIONS.md gets the id at the end:
  `... | CONFIRMED | closes by: <rung> | RA-3`

## Record
`$W/DECISIONS.md`, one line per item, append-only:

`S-1 | widgets: Viewer3D.mpk | widget | swap to successor | <reason> | <who> | CONFIRMED (or ASSUMED) | closes by: widgets rung PASS`

- A kept item stays listed as "kept (S-n)" in every later report; a kept module is never reported as upgraded.
- The progress line never reads DECISIONS.md.
- Owner sign-off cannot close while DECISIONS.md holds an ASSUMED line or a hand-off with no name. Only a person writes APPROVED.

## Step records
Every item above is a step in `$W/steps.jsonl` (`S-n`; a plan item keeps its `P-n` as an alias, see [propose.md](propose.md)). An answer is also the approval of that step:
- `decisions.py add --item S-n --choice approve|reject --by NAME --source chat` (or the P-n with its option key) writes the ledger row and the step approval together. `decisions.py import` does the same for page rows, and a second import adds nothing.
- A step answered this way is not changed by a later plan sign-off. An `assumed` approval (unattended) is replaced by a person's answer.
- The plan sign-off is added from chat only with the words the person typed: [propose.md](propose.md), "Ask, then stop".

## Choice or log (which D row becomes a step the owner must see)
Every row of AGENT-DECISIONS.md is one of two kinds. Decide before you open anything.
- **A choice**: the agent picked between real alternatives that change what the app does, what users see, or what it costs. Signals: the row names options or alternatives, says "instead of", "chose", "kept", "dropped", "replaced", "removed", or changes a screen, a login, a widget or a module version. Examples: jQuery scripts bridged or rewritten, keeping the SSO login page, the heal policy, keeping a module at its old version. A choice is a step with an `assumed` approval and is the only thing that becomes an open "Needs your OK" topic.
- **A log**: everything else. A finding, a tool error, a mishap, a retry, a routine module bump, a count, an observation, a test-side fix. A log never opens a step of its own. Write the parent step in the row (`| D71b (agent, log) S-14 | ... |`), so the text becomes evidence on that step. When no step fits, the log joins the one roll-up step of the run. A log has no buttons and no open topic: its step is `approved` by the agent with source `routine`.
- Unsure? Ask yourself: if the owner never read this row, could the app end up different from what they would have wanted? Yes means choice. `python3 $B/steps.py kind --title "<row title>" --choice "<the choice column>"` prints `choice` or `log` with the same rule the legacy import uses.
- Words on the page: the step title, the finding and the proposal are plain words (`steps.plain`). A title says WHAT is being chosen, starts with a capital and is never a bare module name or a decision id. Use a template from the kind plus the subject ("Keep or update module OIDC", "How to keep the Atlas_Web_Content style edits", "Seed data for the journeys"); when nothing better exists, "A choice about <topic>". `steps.py open` and `propose --new` refuse a bare name or a decision id as a title. A row whose own text is technical (file names, error output, version arrows) gets such a title, and the raw row goes into `--evidence`, behind the toggle.
- One topic is one step. A second choice about the same subject (the same module, widget or page) joins the open step instead of opening another.

## Mid-run decisions (the agent decides on its own)
A **choice** the agent makes during a run, outside the stuck-item list above, is a step too (a log is not: see Choice or log). Example: the agent moves 88 jQuery scripts into
JavaScript actions because the new client cannot run them. Written only as a D row in AGENT-DECISIONS.md, the owner never sees it as a topic.
- Every D row names its step id: write `S-n` in the row (for example `| D71 (agent) S-14 | ... |`). A follow-up row such as D71b may leave it out.
- No step yet: open one in the same command that records the decision, with plain words in `--found` and `--say`:
  `python3 $B/steps.py propose --work $W --new --topic scripts:HTMLSnippet --title "jQuery scripts on the new client" --found "The new client cannot run 88 jQuery scripts." --say "Run each script from a JavaScript action." --why "Same behaviour at the lowest cost." --option "Bridge now (recommended)" --option "Rewrite as widgets" --recommend 0 --decision D71`
  It prints the new `S-n`. The approval is `assumed` by the agent: the step stays an open topic until a person answers it (`decisions.py add --item S-n`, above).
- Then write the D row with that `S-n`, and pass the same `S-n` to the commits that do the work (`appcommit.sh --step S-n`, upgrade.md).
- `python3 $B/steps.py check --work $W` fails a D row that names no step, or a step that does not exist ("MISSING D71: the agent decided ..."). A log row passes when it names its parent step.
