# Propose: sign before anything changes

Use after basewalk and before convert, on every run. Nothing in the app model changes before a person signs.

## Run
`python3 $B/proposal.py --work $W --source <full> --target <full> [--app app/ --original $W/original.mpr]`
The pipeline does this as step `propose` (it first writes `$W/actions.json` and `$W/apimock-inventory.json` from
`original.mpr`). It reads the triage outputs by their real names (header of `bin/proposal.py`); a missing one is listed
under "not measured" in section 5, never skipped.

## Sections of `$W/PROPOSAL.md`
1 summary, 2 done by the toolkit (module updates, predicted repairs with repair-row ids), 3 needs your decision,
4 needs a person anyway, 5 human effort, 6 sign-off. A kept module, a stranded module, a RED local edit, Java or theme
edits and a widget with no successor are section 3, never section 2.

## Agent notes
A note for the reader of the proposal goes in `$W/AGENT-NOTES.md` (free text, one file, append to it). Never edit PROPOSAL.md: a rerun
writes the whole file. Propose shows the notes in an `## Agent notes` section and the cockpit shows them in the plan drawer under "Agent notes"; a rerun keeps
them. A choice you made on your own is not a note: it is a D row ([decide.md](decide.md)).

## Ask, then stop
The chat is where a person answers; nobody has to open the cockpit or PROPOSAL.md to go on.
1. `python3 $B/decisions.py summary --work $W` splits the plan: the questions that need the person's own answer, and the recommendations that signing accepts.
2. Ask only the first group, one question per turn, in plain words: what it is about, why it matters for their app, what you advise. Options and
   evidence are in the item (`decisions.py pending`); no rule ids, file names or tool names. Record each with `decisions.py add` ([decide.md](decide.md)), then end the turn.
3. Then show the summary in the chat, in plain words but complete: every recommendation with its id and its risk, so any one can still be changed. Ask: "Do you
   accept these and sign? Then type: I sign, <your first and last name>". End the turn. Never offer the signature as a button.
4. The person typed it: run the `decisions.py add --item signoff ...` line the summary ends with. `--by` is the name they typed, `--said` their message
   unchanged. It refuses "go ahead", a condition, a plan that changed since, an open question from step 1 and an unattended run: tell the person what is missing.
A person can also sign on the cockpit page, or write in section 6: `Signed-off: <name> <yyyy-mm-dd>` or `Status: PAUSED <reason>`. An agent never writes
that line, and never adds a sign-off the person did not type in this chat. Bad: they say "looks good, go on" and you record "I sign, <their Git name>".
Signing an item nobody answered accepts its recommendation (recorded as a P-n line, CONFIRMED, signer named).
A plan that only shrinks after the sign-off (a hold-back: items removed, none added or changed) clears the sign-off like any changed plan: same action (the person signs section 6 again), same exit 14, unattended handling unchanged. Only the reading is lighter: PROPOSAL.md gets a `Held back since signed` block listing exactly the held-back items, so the person sees what differs from the plan they signed. The cockpit page does not show that block. An agent never writes the line. An added or changed item, or a PROPOSAL.md without a readable stored item set (written before GM-21), gets the `Changed since signed` block as before (GM-21).
A regenerate that changes nothing signed keeps the sign-off (GH-217): the same versions, the same section-3 items with the same evidence, options and recommendations, the same section-4 items, and each module update from the same version to the same version. Moving updates between `plan-pre.txt` and `plan.txt` (a stop on 10.x before the convert) is such a regenerate: PROPOSAL.md keeps the person's section 6 as written and shows a `Re-planned since signed` block with the route change. Anything added, removed or changed still clears the sign-off. A recommendation or option that changed after the sign-off on an item nobody answered is never accepted in the signer's name: the sign-off is cleared and the item is asked again.

## Gate
| state | pipeline exit | next |
|---|---|---|
| unsigned | 14 | NEEDS-JUDGMENT.md points at PROPOSAL.md; ask and sign as above, rerun the command at its top |
| `Status: PAUSED` | 15 | the resume command is in NEEDS-JUDGMENT.md; remove the line, sign, rerun |
| signed | 0 | carry on to convert |
| plan input changed after the signature | 14 | PROPOSAL.md is rewritten with a "Changed since signed" block and the sign-off is cleared |
| plan input changed, nothing signed changed (only the route of module updates) | 0 | PROPOSAL.md gets a "Re-planned since signed" block; the sign-off is kept |

`Interview mode: unattended` (env `UPG_INTERVIEW_MODE=unattended` or `$W/interview-mode.txt`) signs nothing: the step
records `ASSUMED (unattended)` P-lines, goes on, and the gate summary and SUMMARY.md say "proposal not signed". A person
who later signs and answers the P-n lines closes them; the ASSUMED lines block the owner sign-off until then.

`Interview mode: auto` does the same at propose and also parks the later judgment stops that nothing after them depends on
(journeys, idcheck, smoke walk, diff, gate) in `$W/parked/<step>.md`; the run goes on. At the end NEEDS-JUDGMENT.md lists every
parked item and every ASSUMED line, grouped (modules and data, journeys, screens and gate), for one round of answers and one
rerun from the first parked step (bin/parked.py). A build or start failure, a missing plan or a replay that cannot be undone
still stops at once. A run with a parked item never ends in PASS.

Section-3 items that fit a pattern in playbooks/rearchitecture.md carry its options, effort and recommendation and cite `[RA-n, status]` (bin/proposal.py); the answer updates that entry (steps/decide.md).

## Step records
`bin/proposal.py` also writes `$W/steps.jsonl` through `bin/steps.py`. Every item of sections 2, 3 and 4 gets a step (`S-n`) with what was found and what is proposed, in plain words.
- Routine module updates are one step for the whole section 2 row; they are approved with the sign-off and get no button of their own. Each section-3 choice is one step. A section-3 step keeps its `P-n` as its `alias`; PROPOSAL.md still shows `[P-n]`.
- An unattended run records every step as `assumed` by `agent`. A sign-off records `approved` with the signer for every step nobody answered on its own (an answer a person already gave is kept).
- A rerun opens no second step for the same topic and title and adds no event when nothing changed.

