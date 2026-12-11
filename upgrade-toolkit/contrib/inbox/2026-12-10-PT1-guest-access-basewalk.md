---
title: "Guest access stops basewalk; the documented ways past it do not work"
topic: upgrade
kind: toolkit-bug
applies_to: "run_journeys.py, steps/journeys.md"
versions: "10.24 to 11.17 and 10.24 to 11.12.9"
keywords: ["anonymous", "guest access", "basewalk", "exit 11", "hand-processes.json"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: guest-access-basewalk
---

# Guest access stops basewalk; the documented ways past it do not work

**From:** PT1, two field runs on one app, macOS Apple Silicon with Colima. run A: 10.24.25 → 11.17.0, toolkit d50cf16. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.17 and 10.24 to 11.12.9
**Field evidence:** basewalk exit 11 ×8 (run A) and ×6 (run B), with the anonymous row INVALID each time (the earlier stops also had sign-out/create-save open); journeys-base.out: `anonymous process: 0 of 1 required (role Anonymous; no confirmed process runs as it)`
**Proposed target:** steps/journeys.md, bin/run_journeys.py; related: BACKLOG #6, #73, #136, #142, #143; FEEDBACK SW-11

---

## Summary

For any app with guest access turned on, the basewalk step stops with exit 11 on every rerun, because the guest-role check
cannot pass there. The ways past it that the docs describe do not work. A route that should work exists in the code but is not
documented, and we did not find it in time.

## What happened

- **Basewalk** is the pipeline step that walks the old app's user journeys to record a baseline.
- **The guest-role check (called rule S in the code):** when the app has `EnableGuestAccess` on, `anonymous_check` in run_journeys.py requires one
  confirmed process that runs as the guest role and PASSes. If none does, the plan row `anonymous-<role>` stays INVALID, and
  basewalk stops with exit 11 ("Always-on journeys are not all PASS on the OLD app").
- **Why it cannot pass at basewalk:** processes are compiled by process_journeys.py, which only runs in the later journeys
  step. So at basewalk there is no process to pass.
- **What we tried:**
  - `steps/journeys.md` line 105 (107 at 8d0dfb3) says "accept the INVALID in the report". No switch or file implements
    an accept.
  - In run A we wrote a guest-role journey by hand (`anonymous-home`), and it PASSed. It did not close the row:
    `anonymous_check` always rewrites the row from the process verdicts, so with no passing *process* the row is set back
    to INVALID, whatever journeys passed.
  - To get on, we set `UPG_INTERVIEW_MODE=auto`, which parks the basewalk stop. In run A, propose then took all
    recommendations without a person's signature. In run B the owner still signed the plan on the cockpit page.
- **The undocumented route (found afterwards, not tested):** basewalk reads `WORK/hand-processes.json`
  (`{"<id>": ["<journey id>", ...]}`, run_journeys.py ~line 2166) and counts each entry as a confirmed, compiled process.
  Listing the passing guest-role hand journey there should close the row. Hypothesis: this is the intended route.
- **This app:** the guest role mostly serves the SSO/OIDC login page, but it can also view one public page by its page URL (a
  public dashboard). So a process the gate would accept was possible, but nothing in the step files or the stop text
  pointed us to hand-processes.json.

## Evidence

- `anonymous process: 0 of 1 required (role Anonymous; no confirmed process runs as it)` (run B, journeys-base.out)
- `steps/journeys.md:105`: "Walk the anonymous home by hand or accept the INVALID in the report."
- FEEDBACK SW-11 (toolkit's own log): hand-processes.json "is not described in any step file".

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; `anonymous_check` (run_journeys.py:2329) is unchanged, the journeys.md line is now
  107, and the stop text (upgrade-pipeline.sh:1639) still does not name hand-processes.json. Tracked in part as BACKLOG #6,
  #136, #142, #143 and FEEDBACK QJ-5, RD-1, SW-11.

## Root cause

The gate's requirement (a confirmed guest process) is checked at basewalk, but the only documented way to supply processes runs
later. The one route that works at basewalk, hand-processes.json, is undocumented and not named in the stop text.

## Impact

Every app with guest access stops at basewalk until someone finds the undocumented file or switches to auto mode. The toolkit's
own records show other apps hit it too (CMPL, COLLAB, APPD, App F).
