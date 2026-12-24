# Setting up the upgrade toolkit

Who can use it: anyone with this repo and a Mendix account. Nothing else private is needed.

Headless end to end: nothing here opens Studio Pro. Everything — triage, convert, module
updates, build, data diff, journeys, gate — runs in containers, driven by a coding agent.
You point it at your app and say "upgrade this"; Studio Pro, the latest version, is only for
opening the finished app afterward to look at it.

## What you need

| need | why | where it comes from |
|---|---|---|
| this repo, cloned anywhere | every path in SKILL.md starts at `TK`, the folder that holds SKILL.md | `git clone`; no fixed location (setup-container.sh still makes an old-style link `~/Mendix/mendix-upgrade-toolkit` for run folders from before, and warns when that path is another checkout; it never touches the folder of the separate build toolkit's own clone under `~/Mendix`; `setup-container.sh --plan` lists it) |
| `MENDIX_PAT` (a Mendix personal access token, Marketplace scope) | module updates and template downloads | Mendix Portal, user settings. Keep it in the environment, never in a file or a command line in a log. mxcli prefers it over `~/.mxcli/auth.json`, so a stale one gives 401 "credential for profile default was rejected" even with a valid auth.json: unset it (`bin/doctor.sh` WARNs `login` when both are there) |
| Docker, or Podman with a working `docker` command (podman-docker shim or alias) | mxbuild, mx check, app start, Postgres run in containers (Apple Silicon: amd64 must run through Rosetta, see below; Windows: WSL2, see "Windows (WSL2)") | images: eclipse-temurin 11/21, postgres:16 (pulled), mig-mx10/e5-mx9 (built from `bin/docker/`; e5-mx9-mono for Mendix 9 below 9.20, see below; for a source of 11.14 or newer also eclipse-temurin 25 and mig-mx10-j25, for an app set to Java 25). The pipeline scripts call `docker`, so under Podman install `podman-docker` or alias docker to podman; `bin/doctor.sh` FAILs until `docker info` answers. `UPG_CONTAINER_RUNTIME=podman` makes only the doctor probe podman first; the pipeline does not read it |
| mxcli | Marketplace updates, model reads, diffs | public repo `mendixlabs/mxcli`, built from source at `MXCLI_REF` (default the commit `78bdfa5`; see "The mxcli version" below), or a release binary at `tools/mxcli-linux` |
| mxbuild + runtime per Mendix version on the path | build and run old and new app | `cdn.mendix.com/runtime/` (public) |
| python3 with pymongo, bcrypt; node with Playwright; zsh; bash 4.4 or newer | the scripts (macOS ships bash 3.2: setup stops at step 2 until a newer bash is first on PATH; `--plan` says so up front) | pip / npm / apt; macOS: `brew install bash coreutils gnu-sed` with Homebrew first on PATH |

Not needed: `MendixMau/mxcli-project-toolkit` (the journey engine is vendored in `vendor/e2e`; set `TOOLKIT_E2E` to
use a live clone instead). The release-note "brain" is in this repo (`brain/baseline/versions`);
`UPG_BRAIN` points elsewhere (without it `brainpath.py` falls back to that shipped folder). Optional and not shipped: an upgrade scanner (`UPG_SCANNER`, its folder with `scripts/scan.py`); without it the
scanner rows are INVALID, said as such.

## One command

```
MENDIX_PAT=... bash upgrade-toolkit/bin/setup-container.sh ~/run1 <old full version> <new full version> [...]
source ~/run1/env.sh
```

**Which script, which env file.** `bin/setup-container.sh` is for a laptop and any Linux box; `bin/cloud/setup.sh` is for a Claude Code
cloud container (it also links toolsets under `~/.mxcli`). Both write the one file `<run>/env.sh`, the one the pipeline sources, and
each keeps the other's lines when it rewrites it; `upg-env.sh` is only a line that sources `env.sh`. A laptop uses `setup-container.sh`
and `source <run>/env.sh`.

**Chromium.** Setup step 8 installs the Chromium build Playwright 1.56.1 pins (revision 1194), and downloads nothing when that build is
already complete in the folder Playwright looks in (`PLAYWRIGHT_BROWSERS_PATH`, else `~/Library/Caches/ms-playwright` on macOS,
`~/.cache/ms-playwright` on Linux; found only in another of those, it says which folder to export). The download stops after
`UPG_PW_INSTALL_TIMEOUT` seconds (900) and names the proxy variables (`HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`). On macOS a failed or stalled install falls back to the pinned zips straight from the Playwright CDN (`UPG_PW_CDN`), unpacked with `ditto`, with Playwright's marker files written after (field run TCX: `npx playwright install` hung in the unpack twice while the zip was sound); `UPG_PW_ZIP_FALLBACK=0` turns that off. When that download hangs (a proxy) and another Chromium is
installed (a newer `chromium-<rev>` in the Playwright cache), `export PW_EXECUTABLE=<its executable>` in `<run>/env.sh`, outside the setup
block: the walks, the journeys and the doctor's probe then launch that one. Playwright only guarantees its pinned build (one field run, AGO1,
launched 1.56.1 on a newer build); setup never picks a newer cached build by itself (issue #247).
A cloud image is different: it brings its own Chromium in `/opt/pw-browsers`, not always the pinned build, and the download hosts can be
blocked. There both setup scripts launch what is installed (`bin/pwfind.sh`: your own `PW_EXECUTABLE` first, then the pinned build, then the
newest that launches), keep the answer in `<run>/env.sh` as `PW_EXECUTABLE`, and fail when nothing launches.

**macOS notes (field report CR1).** Node 26 breaks Playwright 1.56.1 (it removed the recursive `rmdir` Playwright calls): put Node 22
first on PATH (`brew install node@22`). Homebrew Python refuses `pip install` (an externally managed environment, PEP 668): setup sees that and
makes `<run>/venv` from it, installs into the venv and writes `UPG_PYTHON=<run>/venv/bin/python` into `env.sh` (field run TCX). Setup
writes `env.sh` right after the toolsets, so a later step that fails (pip, Chromium, auth) leaves a run folder you can still source. `colima start` switches the Docker context (see Apple Silicon below).
After the laptop slept, colima can lose its port forwarding and the containers their internet: `colima stop && colima start` fixes
both, and the Postgres data stays in its named volume.

<a id="apple-silicon"></a>
**Apple Silicon.** The Linux mxcli and mxbuild are amd64. Under qemu the Go mxcli crashes at random (all 10 module updates exit 2 in the
cold test that found it), so `bin/dockerhost.sh` refuses any Docker whose amd64 containers do not run through Rosetta, and setup runs it in
step 3 and stops there, before it pulls the build images (on a fresh Mac it pulls one small amd64 probe image, `alpine:3`, for the Rosetta test; every docker call of the probe is time-bounded). Two Dockers pass: Docker Desktop with "Use Rosetta for x86_64/amd64 emulation on Apple
Silicon" ticked (Settings, General; an amd64 container then shows `/proc/sys/fs/binfmt_misc/rosetta` or a "VirtualApple" cpu; field run
AGO1 saw `vendor_id : VirtualApple` on Docker Desktop 29.9, with no `binfmt_misc/rosetta` visible inside the container; `bin/doctor.sh` runs the
same probe in an amd64 image already there), or a colima VM with Rosetta:
`colima start -p upgrade --vm-type vz --vz-rosetta --cpu 6 --memory 12 --disk 60` (mxbuild and the runtime of two Mendix versions plus
Postgres). `colima start` switches the machine's docker context to `colima-upgrade`; run `docker context use <the previous one>` right
after, and give the pipeline the VM through `export DOCKER_HOST=unix://$HOME/.colima/upgrade/docker.sock` so other Docker users on the
laptop are not moved. colima mounts only `$HOME` into its VM (`mounts: []`): keep the run folder under `$HOME`, never under `/tmp`;
a `docker -v` of a folder outside it mounts an empty folder with no error (`bin/doctor.sh` WARNs `mounts`). The java for the ANTLR step must be a host JDK: setup smoke-tests the jar with `java -cp <jar> org.antlr.v4.Tool`
and, when that java is a wrapper that runs Java elsewhere, stops and says to put a host JDK's bin folder first on PATH or set `JAVA_HOME`. antlr4-tools starts the java found on PATH and ignores `JAVA_HOME`, so setup puts a working `$JAVA_HOME/bin` first on PATH itself and tests that java.

Re-runnable. Versions are full CDN names (`10.24.26.123458`; Mendix 11 may be three-part, `11.15.0`). It handles the
cloud-container traps (dockerd not running, Docker Hub 429, GitHub release downloads blocked, the agent proxy CA). Then
put the app under `~/run1/app` (its own git) and follow [SKILL.md](SKILL.md) step 1. It pre-places the ANTLR jar for
the mxcli build (Maven Central 429: mirror fallback; `UPG_MAVEN_MIRROR` adds your own, credentials in `~/.netrc`, never
in the URL), installs pymongo, bcrypt and rsync, and ends with `toolcheck.sh --host`: exit non-zero = not ready, the
last lines say what is missing (B4T2-1, B4N1-3). Add a 10.24.x version to the list for the controls.

## Windows (WSL2)

Run the toolkit inside WSL2 (Ubuntu), not in Git Bash or PowerShell. The pipeline needs zsh, bash 4.4 and Linux
containers with Linux paths, and it never drives the Studio Pro window, so a Linux shell loses nothing. (The separate
mxcli project toolkit says the opposite, Git Bash, because it does drive Studio Pro; that reason does not apply here.)

1. PowerShell: `wsl --install -d Ubuntu` (once; a reboot may follow). A distro on WSL1: `wsl --set-version Ubuntu 2`.
2. Docker: Docker Desktop with Settings > Resources > WSL integration on for Ubuntu, or Docker Engine inside Ubuntu
   (`sudo apt install docker.io`, then `sudo usermod -aG docker $USER` and a new shell). Podman works as on Linux.
3. Memory: WSL2 takes half the Windows RAM by default. Give it 12 GB (what mxbuild plus two Mendix runtimes and
   Postgres use): in `%UserProfile%\.wslconfig` put `[wsl2]` and `memory=12GB` on the next line, then `wsl --shutdown`.
4. Inside Ubuntu: `sudo apt install zsh git python3-venv nodejs npm`, then clone this repo **under `~`** and keep the runs
   there too (`export UPG_ROOT=~/upgrade-runs`). Then the one command above, unchanged.
5. `bash upgrade-toolkit/bin/doctor.sh` checks all of this and names the fix for each miss.

**Why it is slow on some Windows machines**, and what doctor catches (field-measured by the mxcli project toolkit on
Windows 11 laptops, Sep-Oct 2026):

| cause | effect | doctor line |
|---|---|---|
| Defender scans every process start under Git Bash | 100-150 ms per start against ~2 ms on Linux; script-heavy steps look like hangs | `FAIL platform` (Git Bash), `WARN spawn` (measured: 50 starts timed on every machine) |
| clone or runs under `/mnt/c` | every file git, mxbuild and docker touch crosses the Windows filesystem bridge and gets scanned | `FAIL wsl-path` |
| a OneDrive (or other sync) folder | the sync client rewrites files mid-write; Windows puts Documents and Desktop in OneDrive by default | `WARN sync-path` |
| WSL2 at its default memory | mxbuild and the runtimes swap | `WARN wsl-memory` |

Still to prove: no full run has been done on a Windows machine yet. The doctor checks are tested against recorded
WSL facts in the controls (`doctor-wsl2-*`, `doctor-gitbash-refused-catch`), not on a Windows laptop. The first
field run on Windows should report what else it met.

## What to expect, the first time

How long, build vs test: it varies a lot by app size, but test time (the journey walk) is consistently what
dominates, not the build. The shipped example (`examples/fsm/rung1-9.24-to-10.24/steps/test/gate-summary.md`) ran
16h2m of machine time on one rung: build itself was 26m, basewalk (mapping journeys) was 2h24m, and the journey
walk was 11h59m by itself — test time outweighs build time by roughly 30 to 1 here. 59m of person wait at the gate
on top. Smaller apps with fewer journeys will take less, but no figure for them has been measured. Either way: don't
expect it in a coffee break the first time, and don't assume something's stuck just because journeys are still
running hours in — check the step it's actually on before you worry.

Cost: the toolkit has a cost ledger (`bin/cost_ledger.py`, reported at the gate) for wall time, tokens and review
minutes per layer, but no field run has filled it in yet, so there's no real token-cost figure to give here. What we
do know from the wall-clock split above: the journey walk and basewalk are driven by deterministic browser scripts,
not the agent thinking per click, so that 12+ hours is machine time, not token spend. The steps where the agent is
actually reasoning over code (triage, propose, repair, heal) are the ones that would show up in a token bill, and
they're minutes each, not hours. Fill in `cost_ledger.py add` on your own run if you want a real number; until
someone does, don't repeat "16 hours" as if it were 16 hours of agent cost.

## Without mxcli: UPG_CLI=ham (all four parts are there, no full run yet)

`UPG_CLI` says which tool does the model work: `mxcli` (default, nothing changes) or `ham`, the Mendix CLI (the `mendix` command, tested
with 0.9.0-beta). Any other value stops the run. Install it with Mendix's own script and pin the version:
`curl -fsSL https://artifacts.rnd.mendix.com/mendix-cli/channels/install.sh | sh -s -- --version 0.9.0-beta`. The toolkit finds it through
`MENDIX_BIN`, PATH or `~/.local/bin/mendix`.

| Step | with `UPG_CLI=ham` today |
|---|---|
| Marketplace versions and packages | works, over HTTP with `MENDIX_PAT` (`bin/marketplace.py`) |
| Build step, error list | works: `<work>/ham-check-<n>.log` lists every error at once; `mx check` still decides (`bin/ham.sh`) |
| Repairs in the build step: widget refresh, renamed design properties, module roles an update added | works, also for errors only HAM sees; the app keeps its storage format, MPR v1 or v2 (`bin/ham.sh`) |
| Convert, old and new build | Mendix's own `mx` and `mxbuild`, not mxcli. HAM's convert gave the same result in more time; its build makes a package the start scripts do not read |
| Triage: list of local edits | works, in scratch copies, about 80 s for 8 modules (`bin/hamdiff.py`, `localedits.py --ham-diff`). No model catalog, so no endpoints list |
| Module updates after the convert | works: an unchanged module is replaced by the new version. One the app changed, or one that cannot be compared with its own package, is not touched: the run stops and asks per module, with the list (`bin/hamupdate.py`). The list does not see the folder a document is in, notes in the domain model, a widget's default text removed and a few module settings (`bin/hamdiff.py` names them) |
| Putting the app's changes back after an update | works for a document the new version left alone and for one the app added: it becomes exactly what it was (`bin/hamback.py`). "Left alone" is judged by the same comparison, with the same things it does not see. The rest is listed for a person, and the gate waits for it. When the app uses a document it added to the module elsewhere, the model check after the update stops first: accept those errors, the document comes back next. For a person: a document both sides changed, a deleted one, entities, associations, roles, Java |
| `setup.sh` | does not build or sign in mxcli; step `ham` fails when the Mendix CLI is not there |
| Module updates before the convert, edits written as `replay/*.mdl`, removing an unused sample module, the Java setting of a 10.x target, direct API test | no HAM version yet: the run stops there, names the step and exits 3. A plan with updates before the convert stops first and says how to move them after it |

A repair is kept when `mx check` gets no worse. For an error only HAM shows, `mx check` cannot see whether the repair helped: read HAM's count before and
after in the run notes. It never uses mxcli instead. Until the rest is there, use it on a run that mxcli has brought to the build step:
`UPG_CLI=ham upgrade-pipeline.sh ... --only build`. `bin/marketplace.py versions|download|search` works on its own, for any run.

## The mxcli version

`MXCLI_REF` (environment, default the full commit id of `78bdfa5`, the build every pipeline run so far used) is the mxcli tag, branch or commit that `bin/setup-container.sh` (step 5) and
`bin/cloud/setup.sh` (step `mxcli`) fetch at depth 1 and build; never HEAD. The binary is stamped with the ref (`make build VERSION=<ref>`),
`mxcli --version` is logged and must report it (a full commit id is stamped and matched as its 7-digit form, `78bdfa5`, which is what that build prints), and a binary an earlier setup built from another ref in the run folder is rebuilt. A binary
you put at `tools/mxcli-linux` yourself is kept and warned about. Build recipe (what the scripts do, for a hand build):

```
git init mxcli && cd mxcli && git remote add origin https://github.com/mendixlabs/mxcli
git fetch --depth 1 origin 78bdfa51a2e0a84b971093ebd7b6b82e7596c950 && git checkout --detach FETCH_HEAD   # a tag, branch or FULL commit id
make -C mdl/grammar generate                       # the checkout ships no generated parser (needs ANTLR 4.13.2, a Java runtime)
make sync-all completions                         # natively: these `go run` a generator that must run on this host
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build   # only this final build is cross-built (GOOS/GOARCH on the whole make breaks a Mac) -trimpath -ldflags "-s -w -X main.Version=78bdfa5" ./cmd/mxcli
```

`make build VERSION=78bdfa5 BUILD_DIR=<dir>` does all of it (its prerequisites are `grammar sync-all completions`, checked on the v0.28.0
Makefile); the scripts use that. A depth-1 checkout has no tag for `git describe`, which is why the version is passed in.

One run, one version. The pipeline records the mxcli version at triage (`<work>/state/mxcli-version`) and every later step that uses mxcli
compares it; another version is REFUSED with exit 3 and the reason on stderr (`bin/mxcli_pin.sh`; `stepupdate.sh` checks it too when
`UPG_MXCLI_STATE` names the file). Why: DESCRIBE output changed between versions (widgets gain `readOnlyStyle`, microflow anchors are written
in full, context comments are qualified), and the triage localedits.json, the catalog and the replay scripts are compared with what a later
step reads. The container binary and the host binary of `UPG_UPDATE_CMD` (setup.sh T8) must be the same version too. To move a run to another
version on purpose: rerun with `--from triage` (re-records the version and redoes what depends on it), or start a new run.

v0.28.0 is BLOCKED, which is why it is not the default (field log: `controls/fixtures/mxcli-0.28.0/`): `mxcli marketplace update`
fails AFTER its local-edit gate with "install the new version's bundled files: open package target.mpk: ... no such file or directory",
having dropped the module already. `referenceFor` writes `<slot>.mpk` (`cmd/mxcli/cmd_marketplace_diff.go:216`), the target is fetched with slot
`"t"`, and the update reads `target.mpk` (`cmd/mxcli/cmd_marketplace_update.go:177`, slot passed at line 170); the same code is on main.
stepupdate treats the message as a TOOL ERROR (exit 3, tree reverted). The v0.28.0 changes the toolkit already handles (association
refusal, `association-*.mdl` files, all-or-nothing `exec`, no automatic `<Module>.User`) are in place and tested against the real logs.

Condition to move the default to a newer mxcli: (1) a tag that contains the fix, built with `MXCLI_REF=<that tag>`, and (2) one successful
real `marketplace update` with it on a copy of an app (ideally `--save-edits ... --force` on a module with incoming associations), its log
replacing `controls/fixtures/mxcli-0.28.0/update-force-saveedits.log` (FEEDBACK MX28-5). Then change the default in both setup scripts.

## Mendix 9 before 9.20 (Mono-era mxbuild)

The CDN mxbuild for Mendix 9.0 to 9.19 is a .NET Framework build: `modeler/mxbuild.exe` and `mx.exe`, no native launcher, so the plain
`e5-mx9` image cannot run it (INCL 9.3, TOUR 9.4, COLLAB 9.18 stopped at the baseline with `mx9.sh: no .../modeler/mxbuild`). 9.20 and later
are not affected. The recipe, all committed, no binary:

1. Image: `docker build --platform linux/amd64 --network host -t e5-mx9-mono -f bin/docker/Dockerfile.mx9-mono bin/docker` (the same as `e5-mx9` plus `mono-runtime
   mono-devel`, about 300 MB more). `bin/setup-container.sh` and `bin/cloud/setup.sh` build it when the source version is 9.x below 9.20.
2. Shims: `bash bin/mono-shim.sh tools/mxbuild-<full ver>` writes the two-line `modeler/mxbuild` and `modeler/mx` (`exec mono
   "$(dirname "$0")/<tool>.exe" "$@"`). The setup runs it after the unpack; `bin/mx9.sh` runs it itself when it finds only the `.exe`.
3. `bin/mx9.sh` picks `e5-mx9-mono` when it finds a shim (`UPG_IMAGE9` overrides) and says how to build the image when it is missing.

## The run log and step timing (automatic)

At the end of the gate step the pipeline appends one row to `$WORK/FIELD-RUNS.md` by itself (`bin/runlog.py --work $WORK`). Set the
code names before the run: `UPG_APP_CODE` (the app's code name; `UPG_APP_NAME` still works), `UPG_APP_TYPE` (a short type, e.g.
`purchase request`) and, only when the gate's own run id is not what you want, `UPG_RUN_ID`. Or write them once into the run:
`echo CODE > $WORK/state/app-code` and `echo "type text" > $WORK/state/app-type`. Without an app code name the row is refused.

- **It never fails the run.** If runlog refuses (the run id is already in the log, exit 3; a customer name, exit 4; no app code
  name, exit 2) the reason is printed, written as a `Run log:` line in `gate-summary.md` and as an information section in
  `NEEDS-JUDGMENT.md`; the exit code and the verdict stay as they were. Fix the cause, then run the command in that section.
- **The row goes into the run folder, not the toolkit checkout (GF-53).** `$WORK/FIELD-RUNS.md` by default; a read-only or
  shared toolkit checkout is never written. To collect rows in the toolkit's own log, set `UPG_FIELD_RUNS=toolkit` (or a path)
  before the gate; that file reaches the toolkit only through a PR: `git commit -- FIELD-RUNS.md ...` with explicit paths, then a
  toolkit PR. The pipeline prints this hint after a row is added there.
- **Step timing.** Every attempt of every step adds a row to `$WORK/state/timing.tsv` (step, start UTC, end UTC, exit code;
  appended, never rewritten, a resumed step gets a new row). `gate-summary.md` gets one `Time:` line from it, and FIELD-RUNS.md
  two columns: `run time (machine)` (the sum of the rows) and `person wait` (from a stop for a person, exit 10 to 15 or any
  NEEDS-JUDGMENT stop, until the pipeline ran again; a stop nobody resumed yet is not counted). The gate step itself is still
  running when its row is written, so it is not in these numbers. A run without `timing.tsv` shows `not recorded`.

## After a container restart

A cloud container restart kills dockerd and the running pipeline. `bash upgrade-toolkit/bin/cloud/resume.sh ~/run1 [~/run2 ...]`
starts dockerd if needed, then relaunches `run-pipeline.sh` detached (appending to the run's log) for every run folder with no
`work/state/gate.done` and no `exit N` last log line. Finished steps are skipped by their done markers; it never uses `--from`.

A relaunch from a fresh shell (resume.sh, or the pipeline command typed again) remembers how the run was started (GH-282). The
first launch writes `work/state/env` with exactly three keys, never a secret: `DOCKER_HOST`, `UPG_PYTHON` (else the `python3` it
resolved) and `UPG_INTERVIEW_MODE`. A relaunch whose shell sets no `DOCKER_HOST` or `UPG_PYTHON` reuses the recorded one and says so
in one line each; a shell that sets another value wins, and a line names both. `UPG_INTERVIEW_MODE` is never restored: unattended
(auto) is the choice of the person launching, because the owner's sign-offs depend on it. A run first launched with `auto` and
relaunched without it prints `this run was started with UPG_INTERVIEW_MODE=auto; this launch is attended ...` and goes on attended;
`export UPG_INTERVIEW_MODE=auto` before the relaunch (or `Interview mode: auto` in `work/interview-mode.txt`) to continue unattended.
The record is written once and never rewritten; delete it to record the next launch instead. A dry run writes none.

Check the instruments first: `cd upgrade-toolkit/controls && make fast` (no Docker) or `make test`.

## Unattended runs (pipeline)

`pipeline/` renders one prompt per app (`pipeline/workers/*.py`) and launches it as a cloud session; each worker
pushes `runs/<slug>/` (JOURNAL, SCORECARD, COMPARE, TOOLKIT-FEEDBACK, HANDWORK). See `pipeline/README.md`.

How to read what a run ends with: [READING-THE-VERDICT.md](READING-THE-VERDICT.md).
