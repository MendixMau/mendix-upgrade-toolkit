# Testing scope: systems outside the app, and run time

Research note, 10 Dec 2026. No code changed. Sources: `BACKLOG.md`, `FEEDBACK.md`, `runs/HISTORY.md`,
`bin/cloud/upgrade-pipeline.sh`, `bin/run_journeys.py`, `bin/cockpitpage.py`, and the outside-call tools in `bin/`.
Field run code names as in FEEDBACK.md. The newest field run (macOS + colima, 10.24 to 11.12, Dec) is called **the
colima run** here; its numbers come from the field report, not from a `timing.tsv` in this repo.

**Built after review (owner: "agree with all, go"):** TS-1, the cockpit header splits machine time, waiting for you and
time since start (`bin/cockpitpage.py run_clock`); TS-2, `bin/integrations.py` writes `integrations.md` at triage (the
first step of option d below). Both on synthetic fixtures; neither seen on a field app yet.

---

## Part 1: processes that span systems

### The answer in one picture

```
 SAP / Teamcenter / other backend            integration              Mendix app (the thing that changes)
 ───────────────────────────────            ───────────              ────────────────────────────────────
  user creates order ──────────────► pushes / is polled ──────► published REST / OData / WS  ─┐
                                                                scheduled event → Call REST    ├─► entity ─► page ─► user
                                                                connector module (Tc, OData)  ─┘
                       ◄──────────── app calls back ◄─────────── Call REST / send / connector write

  NOT changed by the upgrade            NOT changed               CHANGED: this is where the upgrade can break
  → the owner tests it in their landscape                        → the toolkit tests the boundary, old vs new
```

The upgrade changes only the right-hand column. The other system and the integration are the same before and after.
So the toolkit's job is the **boundary**: what the app sends, what it reads back, what it publishes. A full
SAP-to-Mendix run is the owner's acceptance test, and the toolkit's job there is to tell them exactly which ones to run.

### What the toolkit already reads from the model

| Boundary | Read by | Tested how today | Gap |
|---|---|---|---|
| Call REST action (outbound) | `apimock.py` inventory (`rest:`), URL traced through constants, data, variables | stand-in answers; `apidirect.py` calls each REST microflow on old and new and compares what was **sent** and what was **read** | stand-in bodies are invented or hand-placed, not real |
| Send REST / consumed web service / call external action | `apimock.py` (`send:`) | stand-in when a constant routes it, else UNKNOWN | SOAP shapes "not yet seen on a real model" |
| Consumed OData (built-in) | `apimock.py` (`odata:`), `test_inventory.py` | stand-in serves the stored `$metadata`, two rows per set | no real rows |
| OData via connector module (SAP OData connector, query builder) | `odataconn.py` (name test + references) | counts as consumed OData, keeps release rows open | calls themselves not stood in |
| Teamcenter connector | `tcconnector.py` (BO mapping, own uses vs target connector), `connectors.md` (proof value, mock signs), triage item 12 | static check offline; readiness NEEDS proof values; apimock EXCLUDES Teamcenter (503) | no live read (extguard #61, #76 not built) |
| URL constants nobody models | `apimock.py` (`const:`) | overridden, UNKNOWN if called | — |
| Hard-coded URL in Java, URL from OIDC discovery | not seen | — | #166 (built once, never run in a real container) |
| Add-on modules | `apimock.py` (`addon:`) | one UNKNOWN per add-on, never "0 unknown" | protected flows unreadable by design |
| Published REST | `test_inventory.py`, `impact_map.py` (`service` changes), `restcontract.py` | contract diff old vs new, one live call per safe GET | write operations (the ones an integration pushes into) never called |
| Published OData / web services | `test_inventory.py`, `impact_map.py` | `$metadata` diff | no live query of an entity set as a client would |
| Scheduled events | `test_inventory.py`, `impact_map.py` (`scheduled` change kind) | **nothing runs them**; `readiness.py` says "NEEDS a decision per enabled event" | the poller side of most integrations is untested |
| NATS broker | `natsfixture.py` | local broker for both apps | — |
| Business events, Kafka, DB connector, external entities | counted (`test_inventory.py`, `release_impact.py` facts) | release rows only | no stand-in, no list for the owner |
| Entities fed by an integration | **not derived** | data rung checks row counts and values of the frozen DB | no link from "this entity is written by an import mapping / published POST" to "this page shows it" |

What is missing is not detection of single endpoints, it is the **chain**: entry (published operation, scheduled
event, startup) → microflow → call or import mapping → entity → page and role. `impact_map.py` already walks the
caller graph up to published operations and scheduled events, and `action_inventory.py` already knows which page
shows which entity for which role. Nothing joins them into "integration flow X, these pages depend on it".

### The four options

| | What | Feasible unattended? | Effort | Value | Verdict |
|---|---|---|---|---|---|
| **a** Map + handoff | from the model, list every cross-system flow and write the end-to-end tests the owner runs in their landscape | yes (read-only, model only) | **M** | high: closes the "yours to validate" hole with a concrete list; the `upgrade-handoff.md` template already has a "real-system closure tests" slot | **do first** |
| **b** UI automation in SAP GUI / Fiori / Teamcenter AWC | drive the other system's UI to create the start object | attended, not unattended: Fiori and AWC are web pages an agent with Playwright can drive (the owner has done this before at moderate effort). It needs three things only the owner gives: a test-landscape account, a browser profile they signed in to (SSO and MFA; the session lasts hours, so the run window is short), and a per-system skill (Fiori and AWC screens differ per customer). SAP GUI scripting needs Windows and is off on most servers, so Fiori only | **M per system** once the skill exists, plus per-customer setup | high where a process really starts in the other system: the only option that proves the whole handshake | **opt-in layer on top of d**, when the owner gives access |
| **c** Record and replay at the boundary | in the owner's test landscape, record the old app's real requests and responses; replay the responses to old and new through the stand-in; compare what each sends | partly: the recording needs a reachable test landscape and its credentials once; the replay and compare are unattended | **M–L** (foundations exist: `apimock --recorded`, `apidirect compare`, extguard design #61) | high for apps with a test landscape: real bodies instead of invented ones, catches mapping and parsing breaks | **second step, opt-in** |
| **d** Boundary contract + flow map (a + c-lite) | a: the map; plus: for every flow, the toolkit proves its side with what it has (stand-in or recorded body, scheduled event fired once on a copy, published POST called with a recorded payload) and hands over only the part that needs the real system | yes for the toolkit side | a + S per flow kind | highest: the owner's list shrinks to the real handshakes | **recommended target** |

What is never doable unattended: credentials to the other system's test landscape, a test landscape that exists and is
free, shared test data that two systems agree on (an SAP order number the Mendix test DB knows), and write calls into a
system other teams use. All four stay with the owner, named per flow.

### Recommendation

**Order: d (map, then record and replay), then b as an opt-in attended leg.** The map from d is the list of flows b
would drive, so b builds on it: per flow, the agent creates the start object in Fiori or AWC in the owner's signed-in
profile, and the existing Mendix journey checks that it arrived. Both b and record-on-old need the same owner session
(access and a signed-in browser), so one session in the owner's test landscape can record the boundary calls (c) and
run the end-to-end legs (b). Without that access, d alone is good enough: the toolkit proves its side, and the owner
gets the checklist.

**Option d, built as a first: the map.** The other system does not change in an upgrade; the boundary does. Test
the boundary old against new inside the toolkit, and hand the owner a short, concrete list for the real handshakes.

**First small step (S/M): `integrations.md` at triage**, read-only, from the old model:

- one block per outside system (grouped by connector module, constant host, or service document): inbound
  (published operations and their handler microflows, scheduled events that poll), outbound (calls, connector
  actions), the entities those flows write, and the pages and roles that show those entities (`action_inventory`);
- per flow, what the toolkit covers today (apidirect PASS, stand-in, EXCLUDED, nothing) read from the existing
  outputs;
- per flow, one handoff line in the owner's words: "Create a sales order in the test SAP client; within N minutes
  the order shows on page X for role Y with status Z". This fills the "real-system closure tests" table of
  `templates/upgrade-handoff.md`.

Done when: on a fixture model with scheduled event → Call REST → import mapping → entity → page, one chain comes
out with its page and role; on one real Teamcenter or SAP-connected app, the owner says the list matches their
integrations. Then `readiness.py` reads it (scheduled events and connector rows point at their flow), and the
record mode of extguard (#61) becomes step 2: one recording session in the owner's landscape feeds
`work/apimock-recorded/`, so `apidirect` compares old and new on real bodies.

---

## Part 2: run time

### Where 66 hours went (the colima run, 10.24 to 11.12, two rungs)

```
66 h shown in the cockpit
████████████████████████████████████████████████████████████████████  66 h  "run time"
│
├─ machine time (estimate, see below)         ████████████  ~12–16 h
│    ├─ useful: build, convert, update, walks, journeys that can tell something   ~6–8 h
│    ├─ journeys that already failed on the OLD app (223 of 329)                   ~1.5–2.5 h
│    ├─ rung 2 re-walks rung 1's result as its baseline (#146)                     ~1.5–2 h
│    └─ redo after one held module was approved (full rewind)                       ~3–5 h
└─ not machine time: nights, laptop asleep (colima VM paused mid-step),
   waiting for a person                        ██████████████████████████████████████████████████  ~50 h
```

The machine split is an estimate from field numbers in this repo (the run's own `timing.tsv` is not here; send it and
the estimate becomes a measurement with `bin/runlog.py`):

| Number | Source |
|---|---|
| old-app journeys ~2 h for 329 paths, 223 fail on the OLD app (68 %) | colima run |
| journeys ~2.5 h per app; 3 h+ on a mid-size app | BACKLOG #138, #152 (FSM, CMM, WM1) |
| rung N re-runs rung N-1's journeys as baseline: ~half of a 5–6 h step | BACKLOG #146 (FSM) |
| 2 h 15 min per side, 424 of 495 fail on the old app | SNOW, SW-15 |
| 57 % / 59 % / 47 % of generated journeys fail on the old app | NR2-21, FN-1, ORG |
| 80 s per journey, 573 journeys | GF-50 (`run_journeys.py` DEFAULT_SECONDS) |
| machine time per rung on template apps: 20 min to 2 h 40 | `runs/HISTORY.md` |

### Why the cockpit says 66 h

`cockpitpage.py run_minutes()` adds up, per step: **every attempt** in `timing.tsv` (reruns included), the full
start-to-end of a step **even when the laptop slept inside it**, and for steps with no timing row the gap between
done markers, **capped at 6 h each**, which is mostly person wait. `runlog.py` already splits machine time from person
wait (MET-1) for FIELD-RUNS.md; the cockpit does not use that split.

### The four kinds of time

| Kind | Share (est.) | Fix |
|---|---|---|
| Machine, useful | ~10 % | keep |
| Machine, tests that cannot tell anything (fail on both sides) | ~3 % | stop early, fix the fixture |
| Machine, wasted reruns (rung baseline rerun, full rewind) | ~8 % | reuse, redo only what changed |
| Not machine: nights, sleep, person | ~75 % | show it as such; ask the question earlier |

### Do we over-test?

**No in breadth, yes in spend.** The set of things tested is right for an upgrade. The hours go to three things that
add no evidence: paths that fail on the OLD app (here 2 of 3 paths measured the fixture: an empty encryption key and
pages with no data), doing the same work again (previous rung's baseline, every module update after one approval),
and counting nights as run time. The number that matters, machine time, is probably a quarter of what the cockpit shows.

### Cuts, ranked by hours saved against risk

| # | Cut | Saves (2-rung run) | Risk | Size | Exists today |
|---|---|---|---|---|---|
| 1 | **Cockpit shows active time and wall time apart** ("14 h machine · 3 h waiting for you · 66 h since start"); use runlog's split, no fallback gap counted as run time | 0 machine h; the headline drops ~50 h | none | S | `runlog.py` has the split |
| 2 | **Fixture health stop at basewalk**: when more than ~30 % of always-on or sampled paths fail on the OLD app, stop before the full journeys and name the cause class (decrypt fail = encryption key, empty page = seed data, same first step = entry); do not walk the other paths on either side or rung | 1.5–2.5 h, and the result becomes meaningful | low: those paths prove nothing today | M | readiness bar 30 % (#82), SW-15 entry probe, `--skip-baseline-fail`, #63 key reuse |
| 3 | **No rerun of the previous rung's after-pass as baseline** when the .mda and seed DB hash match | 1.5–2 h | low (hash proves sameness) | M | BACKLOG #146 |
| 4 | **Incremental redo after approving one held module**: update that module and its `keptdeps` dependants on the current head, then build and journeys, instead of a rewind to convert and every update again | 3–5 h per approval | medium: order effects between updates; keep the full rewind as fallback when keptdeps names a dependant already committed | M–L | SW-17 (two stops for one decision), `keptdeps.py` |
| 5 | **Risk-based journeys on intermediate rungs**: rung 1 runs impact-picked + always-on only (tiers 0 and 1, already in `journey_tier`); the full set runs once, on the final rung | ~2 h | medium-low: an unchanged page breaks only through a shared change, which tier 0 already follows up the caller graph | S (make the cap a default per rung) | GF-50 `--max`/`--budget-min`, opt-in today |
| 6 | **Parallel roles** for read-only journeys, destructive ones after, in serial | 1–2 h wall, 0 machine | medium: named-session limits on trial runtimes (BT-7), memory in a 6 GB colima VM (LAY-5), shared DB | L | BACKLOG #138 |
| 7 | **Keep the Mac awake while a step runs** (the pipeline holds a sleep inhibitor during a step) | 0 machine h; stops a paused VM from stretching one step over a night | none | S | — |

Cuts 1 to 3 together take the shown time from about 66 h to about 12 h of machine time with nothing tested less.
Cut 4 is the biggest single saving when it happens; cut 5 is the only one that tests less, and only on a rung that is
not the last.

### Recommendation

**Measure active time, and stop at a broken fixture.** First step: cut 1 (S), the cockpit header splits machine,
waiting and wall time from `runlog.py`'s numbers, so the next field report gives the real figure. Then cut 2: a
fixture health check at basewalk that stops the run when the OLD app fails most of its own paths, with the cause
named. That turns ~2 h of noise into one decision the owner can act on (set the key, add seed data), and it raises
what the remaining hours prove.
