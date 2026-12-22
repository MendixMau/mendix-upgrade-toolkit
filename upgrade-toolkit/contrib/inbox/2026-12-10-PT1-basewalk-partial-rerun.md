---
title: "Basewalk cannot re-walk only the failing journeys"
topic: upgrade
kind: toolkit-bug
applies_to: "bin/cloud/upgrade-pipeline.sh step_basewalk"
versions: "10.24 to 11.12.9"
keywords: ["basewalk", "rerun", "--only", "journeys"]
layer: public
sources:
  - upgrade field run (see Field evidence)
confidentiality: public
status: draft-unreviewed
slug: basewalk-partial-rerun
---

# Basewalk cannot re-walk only the failing journeys

**From:** PT1, one field run, macOS Apple Silicon with Colima. run B: 10.24.25 → 11.12.9, toolkit 0cd97bf.
**Date:** 2026-12-10
**Kind:** toolkit-bug
**Upgrade:** 10.24 to 11.12.9
**Field evidence:** run B: 7 basewalk walks on one day, each about 10–11 minutes (state/timing.tsv, state/journeys-pace.tsv)
**Proposed target:** bin/cloud/upgrade-pipeline.sh (basewalk step)

---

## Summary

Every basewalk rerun repeats the whole step, including journeys that already passed. Getting past basewalk took 6 reruns of
about 10–11 minutes each.

## What happened

- Basewalk is the pipeline step that walks the old app's user journeys to record a baseline.
- Each rerun repeats the smoke walk and every journey: about 10–11 minutes in total here, of which the journeys take 4–5.5
  minutes.
- Run B needed 6 reruns to get past basewalk: first for sign-out, then create-save, then the guest-access row, which was
  finally parked.
- `run_journeys.py --only <journey ids>` exists, but only the heal step uses it. The pipeline's own `--only` takes a step
  name, not journey IDs.

## Evidence

- state/timing.tsv: 7 basewalk entries on one day, each about 10–11 minutes long.
- state/journeys-pace.tsv: 252–331 s for the journeys per walk (6–8 journeys).

- **Upstream status (checked 2026-12-11 at 8d0dfb3, 25 commits after 0cd97bf; "pending" = the CR1 triage, merged
  since as #312):** not fixed; basewalk still calls run_journeys without `--only` (upgrade-pipeline.sh:1634).
  Pending BACKLOG #186 (CR1-15) adds an early stop at basewalk, which does not cover a partial rerun.

## Root cause

The basewalk step calls run_journeys.py without `--only`. Nothing passes a journey filter through to it.

## Impact

About an hour of waiting in run B (6 reruns, about 64 minutes). Roughly half of each rerun was journeys (4–5.5 minutes); the
rest was the smoke walk and app start-up, whose results did not change between reruns.
