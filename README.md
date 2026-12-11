# Mendix upgrade toolkit

Ran it? [Tell us](https://github.com/MendixMau/mendix-upgrade-toolkit/issues/new/choose): even a one-line issue helps.

Upgrades a Mendix app to a newer Mendix version, then tells you in plain words whether anything broke for your users.

**You need:** your app (an `.mpk` or project zip) and the Mendix version it runs on now and the one you want;
a coding agent (such as Claude Code) in a terminal with Docker (macOS, Linux, or Windows through WSL2: see [Runs on](#runs-on));
a Mendix token (`MENDIX_PAT`). Machine setup, once: [upgrade-toolkit/SETUP.md](upgrade-toolkit/SETUP.md).

## Runs on

| | install | watch out | doctor checks | proof |
|---|---|---|---|---|
| **macOS, Apple Silicon** | Docker Desktop with Rosetta ticked, or colima `--vz-rosetta`; `brew install bash python@3.12 node` (advised: `coreutils gnu-sed`) | amd64 tools must run through Rosetta: under qemu mxcli crashes | `rosetta`, `bash` | [FSM example](upgrade-toolkit/examples/fsm) 9.24 → 10.24 → 11.12; field runs AM, GM ([FEEDBACK.md](upgrade-toolkit/FEEDBACK.md)) |
| **macOS, Intel** | Docker Desktop or colima; same `brew` line | macOS ships bash 3.2; the scripts need 4.4+ | `bash` | no field run yet |
| **Windows** | WSL2 + Ubuntu, Docker (Desktop with WSL integration, or in Ubuntu); `sudo apt install zsh git python3-venv nodejs npm` | WSL2 only, not Git Bash or PowerShell; clone and runs under `~`, not `/mnt/c` or OneDrive; give WSL2 12 GB | `platform`, `wsl-path`, `wsl-docker`, `wsl-memory` | no full run yet; doctor checks proven by controls only |
| **Linux** | Docker (or Podman with the docker shim), zsh, git, python3, node | none; this is the default and cloud-container path | none extra | cloud batch runs (B1) |

Run `bash upgrade-toolkit/bin/doctor.sh` first: one line per check, every FAIL with its fix.
On every platform it also checks `docker`, `zsh`, `bash`, `host-tools`, `python`, `node`, `chromium`, `disk`, `images`, `mxcli`, `sync-path` (no OneDrive or other sync folder) and `spawn`.
Details: [Apple Silicon](upgrade-toolkit/SETUP.md#apple-silicon), [Windows (WSL2)](upgrade-toolkit/SETUP.md#windows-wsl2).

**Start with one command:**
```bash
upgrade-toolkit/bin/cloud/upgrade-pipeline.sh --app-zip app.mpk --source <current full version> --target <new full version> --work run/work
```
**You will see** a page in your browser (`COCKPIT.html`, refreshes itself) and the same short brief in the terminal
at every stop: where the upgrade stands, what is broken for your users, what is not measured yet, what to do now,
who changed what. Print it any time with `--work run/work --brief`.

**A person decides** at two places: you approve the upgrade plan once (the sign-off), and you answer the few questions
the run cannot settle itself, each with a recommended answer. Answer in the chat with your agent or on the page.
The AI never signs off for you.

---
The rest of this page is detail; skip it on a first read.

## How it works

A scripted Mendix upgrade with gates, run by a coding agent. Scripts do the fixed work: triage, baseline, convert,
Marketplace module updates, build, data diff, smoke walk, page layout compare, journeys and the gate. The agent
repairs build errors, fixes journeys and compares results. Every rung ends in PASS, FAIL or INVALID, with evidence.
A person follows the run on one cockpit page and signs off there.

```
find ──> plan ──> upgrade ──> test ──> go-live
triage    proposal   convert     smoke, layout,    gate verdict,
release   (signed    modules     journeys, data    cockpit page
impact    by you)    repair      old vs new
```

## Quick start

```bash
# 1. set up a machine or a cloud container
bash upgrade-toolkit/bin/setup-container.sh        # or follow upgrade-toolkit/SETUP.md by hand

# 2. run the fixed steps end to end on an .mpk
upgrade-toolkit/bin/cloud/upgrade-pipeline.sh \
  --app-zip app.mpk --source <old full version> --target <new full version> --work run/work

# 3. the toolkit's own tests (a catch and a pass case per script)
bash upgrade-toolkit/controls/run-controls.sh --fast
```

The pipeline stops wherever a person must decide (a proposal to sign, a release-note row, an accepted exclusion) and
the cockpit page says what is still open. Nothing here runs against a customer's systems on its own: `--work` is a
local folder, and any outside system the app calls is a stand-in or an explicit, owner-approved connection.

## Walk through a finished run

[`upgrade-toolkit/examples/fsm/`](upgrade-toolkit/examples/fsm/) is a full run on the public Marketplace **Field
Service template** ([marketplace.mendix.com/link/component/204718](https://marketplace.mendix.com/link/component/204718),
FSM 1.1.1 on Mendix 9.24.2): two version rungs (9.24 → 10.24 → 11.12) and one client-swap rung (Dojo → React, same
Mendix version). Every step's triage, plan, build log, test diff and cockpit page is kept, so you can read what the
toolkit found and did on a real, sizeable app (58 modules, 253 pages) before pointing it at your own.

- Start at [`examples/fsm/README.md`](upgrade-toolkit/examples/fsm/README.md) for the result and the folder map.
- Open any rung's `COCKPIT.html` directly in a browser — it is one self-contained file.
- The original 9.24.2 package is **not** shipped here or as a release asset (it is the publisher's own Marketplace
  download, get it from the link above); its SHA-256 is `2e8bc2b33f1e6568f5bd2c2bed3e2a06c1e072d6a68ac03b25d464c61adfd2e8`
  (`examples/fsm/SHA256SUMS`), so you can confirm you're starting from the same build this example ran on. The
  10.24 and 11.12 upgraded packages this toolkit produced are attached to the
  [v0.1 release](../../releases/tag/v0.1).

## Start here

| | |
|---|---|
| What to run, in order | [upgrade-toolkit/SKILL.md](upgrade-toolkit/SKILL.md) |
| Set up a machine or a cloud container | [upgrade-toolkit/SETUP.md](upgrade-toolkit/SETUP.md), paste-in prompt [SETUP-PROMPT.md](upgrade-toolkit/SETUP-PROMPT.md) |
| Read a verdict | [upgrade-toolkit/READING-THE-VERDICT.md](upgrade-toolkit/READING-THE-VERDICT.md) |
| Version-specific playbooks | [upgrade-toolkit/playbooks/](upgrade-toolkit/playbooks/): 9-to-10, 10-to-11, 11-to-11, Dojo-to-React |
| Where it's going | [ROADMAP.md](ROADMAP.md) |
| What's next | [upgrade-toolkit/BACKLOG.md](upgrade-toolkit/BACKLOG.md) (top 20), [BACKLOG-PARKED.md](upgrade-toolkit/BACKLOG-PARKED.md) (the rest) |
| Contribute | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Related

- [mxcli-project-toolkit](https://github.com/MendixMau/mxcli-project-toolkit): the toolkit for building Mendix
  apps with a coding agent and [mxcli](https://github.com/mendixlabs/mxcli). Its journey engine is vendored here in
  `upgrade-toolkit/vendor/e2e`.
- [mxcli](https://github.com/mendixlabs/mxcli): the Mendix command line this toolkit drives.

## Licence

Apache License 2.0, see [LICENSE](LICENSE).
