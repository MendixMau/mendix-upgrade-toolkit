# The verdict is often not a verdict (VNV-1, 2026-12-11)

Only 5 of the 36 runs in `runs/HISTORY.md` ended PASS. This note counts why the other 31 did not, finds the top causes of
the biggest group (click paths that already fail on the unchanged old app), and says why the first fix is an early check
after the baseline, not a generator change.

Sources: `runs/HISTORY.md` (36 rows), `FEEDBACK.md` (WK-5, SW-15, NR1-31, FN-1 to FN-13, PR-F35, PR-F37, PRB-1, PRB-2, AM-U10,
AGO1-WALK3, RD-1, RD-5), `BACKLOG.md` (2, 3, 4, 6, 43, 53, 73, 89, 114, 116, 118), issues #251 and #253, and the committed Field
Service example `examples/fsm/rung1-9.24-to-10.24/steps/test/` (gate summary, heal report, journeys summary).

## 1. How the 36 runs ended

| end state | runs | which |
|---|---|---|
| PASS | 5 | E1, E6, MC, WKS, ERRH |
| **journeys could not judge: the old app fails its own click paths** | **10** | above the 30% bar: R1, R2, SNOW, ORG; guest or sign-out path with no route: APPD, App F, FM, APPE; old-app path failures at basewalk with no route (exit 11): PMNT, LDMS |
| journeys could not judge: paths not generated (todo) | 4 | E5b, E4, E7, TLT |
| stopped at a person's decision or sign-off | 9 | NL1, FA1, CHK, STOR, TBUD, RMS, ALT, WTD, GA1 |
| a regression (real or false) | 2 | DVS (2 real), SITS (1 false: an ambiguous widget name) |
| a toolkit route missing elsewhere | 1 | PSOP (afterwalk accept route) |
| environment, source version or another instrument | 5 | E2 (folder deleted), E5 (openapi checks), FR1 and MTA (9.12 source), AIB (disk full) |

The journeys rung is behind 14 of the 31 non-PASS runs, 10 of them because the unchanged old app could not pass the
generated paths. The Field Service example (not a HISTORY row) adds two more: rung 1 231 of 454 actions (50%), rung 2 367 of
455 (80%). The shares named in the runs: R1 147 of 240 (61%), R2 233 of 406 (57%), SNOW 424 of 495 (86%), ORG 47%, Field
Service 50% and 80%, against a bar of 30% (`run_journeys.DEFECT_MAX`).

## 2. When the share was learned

In every one of those runs the share was first measured in the `journeys` step, after propose, convert, update and build.
The basewalk walks only the always-on set (login, sign-out, create-save), which has no denominator (FEEDBACK RD-5), so
`readiness.py` could not say CANNOT JUDGE there even though `steps/baseline.md` item 9 asks for it. FEEDBACK WK-5 records the
gap: "a readiness line at the end of basewalk with the doomed share is not built".

What that cost, Field Service rung 1 (gate summary): basewalk 2 h 24 min, journeys 11 h 59 min, machine 16 h 2 min, and the
answer was INVALID with "231 of 454 actions fail on the baseline (50% > 30%)" and "240 baseline defects without evidence".
SNOW: the old-app walk alone took 2 h 15 min for 495 paths, 424 failing at one entry step.

## 3. Why the paths fail on the old app

### Field Service rung 1, every failing path (240)

Classified by the first not-PASS line of each path the gate lists as a baseline defect (`bin/oldapp_check.py judge` on the
committed summary). The committed summary is the new-app side; these 240 paths failed on both sides, and the lines read
alike, but the old side's own lines are not committed, so the split is near, not exact.

| cause | paths | what happened | who fixes it |
|---|---|---|---|
| not-shown | 140 | the button, tab or field the path needs never appeared on the reached page (121 "never appeared", 7 hidden tabs, the rest "not visible") | roles and data (it shows for some records or roles), and the generator |
| no-data | 70 | "no row to click: the list is empty, a fixture gap" | owner: test data |
| field | 15 | `locator.fill` time-outs and read-only drop-downs | toolkit (generator) |
| refused | 9 | the save wrote no row (8), an error box ("cannot be deleted, it is used for a work order") | owner: test data |
| login | 3 | a role's user could not sign in on the last batch | roles |
| other | 3 | a confirm with no dialog, a click under an overlay | toolkit |

The heal step had classed 244 of 253 rows `test-setup` with heal "none", so no row named its cause before this count.

### The other runs (from FEEDBACK, counts as reported there)

| run | count | cause | who |
|---|---|---|---|
| SNOW | 424 of 495 | one entry step: a card container that never renders, walked 424 times (SW-15) | generator |
| notification service R1 | 147 of 240 | paths through a menu microflow miss the row hop (NR1-31, backlog 43) | generator |
| notification service R2 | 59% to 28% | nine generator and verb fixes plus a fixture hook (FN-3 to FN-13); the second run, same tools, 45% again (FN-1) | generator, test data |
| notification service | (pages empty) | smoke users are plain accounts; pages that read the SSO user entity show nothing (FN-10, backlog 116) | roles |
| Purchase Request pipe-30 | 79 of 146 | about 20 instrument gaps (pop-up menu, Data grid 2 selection, PR-F35), 14 behind a tab guard (PR-F37), 10 that need an unassigned task (PRB-2), 4 one-click paths a process already walks (PRB-1) | generator, test data |
| App C | 27 of 41 menu paths | layouts that draw their own menu, not the navigation profile (AM-U10, backlog 28) | generator |
| AGO1 | 9 of 28 always-on | texts that never render (`Item`, page document names), issue #253 | generator (fixed in #284, unproved) |
| AGO1 | old app did not start | the seed put 1102 into a thread priority, and parse-as-number strings into String attributes (issue #251) | seed (partly fixed in #286); the owner's own data (`--seed-from`) went around it |
| APPD, App F, FM, APPE | 4 runs | INVALID only for a guest or sign-out path with no route (backlog 6, 73, 89) | owner: routes |
| PMNT, LDMS | 2 runs | basewalk exit 11, an old-app failure has no route past it (WK-5) | routes, toolkit |

### Top causes, ranked

1. **The path needs something not on screen** (not-shown, an entry step that never renders, a menu the generator guessed):
   the largest by count in every app with per-path evidence (Field Service 140 of 240, SNOW 424, R1 147, App C 27). Part of it
   is the generator (backlog 3, 28, 43, 53), part is data and role state (a button shown only for a record in some status, or
   only to the role that owns it).
2. **No test data, or data the app refuses** (no-data, refused, seed values): Field Service 79 of 240, Purchase Request 10,
   AGO1's seed. The owner can fix this one directly: a test database copy, the publisher's demo data, or confirmed processes.
3. **Guest and sign-out paths with no route**: the most runs for the smallest apps (4 INVALID only for this, 2 stuck at basewalk).
4. **Test users that are not real users** (plain accounts where the app reads its own login entity, a role user that cannot
   sign in): fewer paths, but it empties whole pages (FN-10).

## 4. Why the first fix is the early check, not a generator change

- The generator causes are many and differ per app. The notification service needed nine fixes to go from 59% to 28%, and its
  next run was at 45% again (FN-1). No single generator change found here moves several apps under the bar.
- What all 10 runs share is **when** the share was learned: after the upgrade work. A check right after the baseline turns a
  16 h INVALID into a stop before propose, whatever the cause.
- It says the cause per path and who fixes it, so the owner is asked for what they can bring (test data, test users per role,
  guest and sign-out routes) and the toolkit's own share is listed apart. That per-cause split is also what backlog 114 asks
  for, and it ranks the next generator fix by evidence instead of by one app.
- It reuses what exists: the action journeys are generated from the OLD model (`actions.json`), the walk is the journeys
  step's own old-app set-up, and the bar is `run_journeys.DEFECT_MAX`.

It does not lower the INVALID count by itself. The count drops when owners bring the data, users and routes the stop names,
and when the next generator fixes land (ranked below).

## 5. What was built (one PR)

- `bin/oldapp_check.py`: `pick` takes a fixed random sample of the generated action paths; `judge` reads an old-app
  journeys summary, says YES or NO in plain words, classes every failing path into the causes above, and writes what the
  owner must bring. For the full set it uses the gate's own share; for a sample it stops only when the share is
  surely above 30%. The 60 paths are walked in up to 4 looks (15, 30, 45, 60) and it stops at 10, 17, 23 or 27 failing: a set that
  truly fails 30% stops 1 time in 100, Field Service's 50% 82 times (after about 45 paths), the notification service's 57% 98 times
  (about 33 paths), one at 75% always (about 17 paths). These figures hold when no failing path needs a record another path may
  create; paths that do never make the stop by themselves, so an app with many of them mostly gets a warning.
- `upgrade-pipeline.sh` step basewalk: after the always-on journeys, `oldapp_sample` generates the action paths from the old
  model, walks 60 of them on a copy of the frozen database with the journeys step's set-up (sole-target smoke users, test-setup
  rows, the same scope), and stops with exit 11 before propose when the old app cannot pass. The stop asks the owner: bring
  what is listed and rerun (recommended), or go on without this check (writes `oldapp-accept.txt`; the full walk
  in the journeys step still decides). A warning without a stop is in PROPOSAL.md section 1, before the sign-off.
  `UPG_OLDAPP_SAMPLE=N` sets the size, 0 turns it off. At Field Service's ~45 s per path: 11 minutes for
  the first look, 45 for all. A rerun with the same inputs walks nothing.
- step journeys: after the full old-app pass, the same report for the whole set (`oldapp-check-full.md`), as a note; it never
  stops there.

## 6. Next, ranked by the counts above

1. Not-shown paths: generate an action only when its guard widget renders once on the old app, and probe an entry step once
   per role (backlog 53, SW-15). Field Service 140, SNOW 424.
2. Test data from the pipeline: the seed skip list and `--seed-from` for the owner's own data (issue #251 items 3 and 4).
3. A generated guest journey and the "same INVALID on the baseline" marker (backlog 6, 73, 89).
4. Smoke users as the app's own login entity (backlog 116).
5. `readiness.py` reading the sample summary, so the triage scorecard and the stop say the same (RD-5).

## 7. Not proven yet (needs a field run)

- The sample has run only on stubs and the committed Field Service summary. A real basewalk must show that the generated
  set from `impact-base.json` plus `actions.json` matches the journeys step's set closely enough, the time per path, and that
  the stop text is clear to an owner.
- The cause words come from the engine's lines in the Field Service and FEEDBACK runs; another app may print lines that land
  in `other`.
- Whether owners then bring data, users and routes, and how much the INVALID share drops when they do.

## Checked on a real run (Purchase Request, 10.24 to 11.18)

(The stop described here is from before the NEEDS DATA rule, see the end.) That run had no sample. Its journeys step found, after convert, update and build, that 74 of 114 actions fail on the old app, with 23
more not walked. Replaying `pick` and `judge` on the stored old-app results gives the stop at basewalk: 39 of 52 sampled paths fail
(75%), 8 more could not start. 23 of the 39 break at the same step (`WorkflowDefinition_View`) and 11 at the task inbox, so two pages without
the workflow data they need explain most of it. The 60 results are in `controls/fixtures/journeys/oldapp-sample-purchase-request.json`.

Time, calculated from that run's own per-path times (18 s per path on average): the whole sample in one go takes 29 minutes. With the looks
the walk ends after the first 15 paths, about 7 minutes. App start not included, in both numbers; no real basewalk has
measured it. The answer there is now a warning, not a stop: all 39 failing paths need a record that another path may create (10 of 10 in
the first look). The full walk of that run failed on the old app too, so here the warning comes at basewalk and the
verdict still comes after the build. The shorter wait between role runs (10 s instead of 50) is part of the saving and has not run on a real app either.
