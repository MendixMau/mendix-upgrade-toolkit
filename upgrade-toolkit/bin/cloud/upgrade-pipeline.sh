#!/usr/bin/env bash
# upgrade-pipeline.sh: run every FIXED step of a Mendix upgrade with no model, stop at the first step that needs judgment.
#
# Usage: upgrade-pipeline.sh (--app-zip PATH | --app-dir DIR) --source FULL --target FULL [--target2 FULL] --work DIR
#                            [--from STEP] [--only STEP] [--dry-run]
#   --app-zip PATH   a project zip/mpk, unpacked into <run>/app and put under its own git ("original" commit)
#   --app-dir DIR    an unpacked project folder (own git is created when it has none)
#   --to FULL        instead of --target/--target2: the version ladder picks the route (9.x to 11 goes through 10.24;
#                    --via 10.24.x.y names that toolset, else the newest mxbuild-10.24.* in UPG_TOOLS) and writes <work>/ladder.json.
#   --source/--target/--target2  FULL versions (10.24.26.123458; 11.x may be 11.15.0). With --target2 the script runs
#                    rung 1 (source -> target), then calls itself for rung 2 (target -> target2) in <work>/rung2.
#   --work DIR       $WORK of steps/*.md (state/, logs/, evidence). Sources $WORK/env.sh or $RUN/env.sh (bin/cloud/setup.sh).
#   --from STEP      forget the done markers of STEP and every later step, then run from there. An earlier step that is
#                    not done is never run: heal and apidirect are skipped by name (optional); any other refuses the run
#                    (exit 2, names the steps; rerun without --from to continue, or run one step with --only)
#   --only STEP      run just that step (even when done)
#   --dry-run        print the commands, run nothing
#   --cockpit        run no step: only regenerate $WORK/COCKPIT.html (needs just --work)
#   --brief          run no step: print the plain brief (where the upgrade stands, what is broken, what to do now, open
#                    questions) from the same model as the cockpit's top (bin/brief.py). Also printed at every stop and at the end.
# Steps, in order: fetch triage baseline basewalk propose convert update build after afterwalk journeys heal diff gate
# heal (steps/heal.md): classifies every failing row, heals what belongs to the test (start noise, selection-gated buttons, a runner
# that did not run, outside calls via apimock, known harness log lines) and reruns only the affected journeys, at most 2 rounds.
# UPG_HEAL=0 turns it off (journeys then stops on a failure as before). Resume it with --from heal.
# UPG_SMOKE_MICROFLOWS: the smoke walks (basewalk, afterwalk) follow microflow homes and menu items (smokewalk.js
# --microflows) whenever the plan has them; UPG_SMOKE_MICROFLOWS=0 turns that off. Safe: each walk runs on its own copy of
# the frozen DB. Needed when a role reaches its pages through microflows (WM1: the User home and both menu items; cold
# CMM: 13 of 23 steps, two roles judged on no page at all, and the skip was reported only when the walk was INVALID).
# UPG_SEED_ARGS: extra seed_pg.py options for the synthetic baseline seed, word-split (e.g. "--skip-module DatabaseConnector").
# Each finished step writes $WORK/state/<step>.done and is skipped on the next run. Logs: $WORK/logs/<step>.log.
# Judgment stops write $WORK/NEEDS-JUDGMENT.md. Exit codes:
#    0 gate PASS, nothing left for a person
#    2 usage / version-path error
#    3 missing tool or setup (run bin/cloud/setup.sh in a cloud container, bin/setup-container.sh elsewhere), an mxcli of another version than the run's (bin/mxcli_pin.sh), or the app dir
#      is not a working git tree at a step start (bin/apptree.sh, GM-10)
#    4 a fixed step failed unexpectedly (see the log named in the message)
#   10 mx check / mxbuild / quick start errors after convert+update: repair needed (steps/repair.md)
#   11 journeys INVALID or FAIL on the old app or the new one: fix the journey or write the todo (steps/journeys.md)
#   12 diff / gate REVIEW, FAIL or INVALID items need a comparison by a person (steps/gate.md). A FAIL is never a pass.
#   13 module plan missing, or a module kept / a replay held / a data-bearing finding needs a decision (steps/upgrade.md)
#   14 the upgrade proposal awaits sign-off ($WORK/PROPOSAL.md section 6, steps/propose.md); also when a plan input changed
#      after the sign-off (the sign-off is cleared). Nothing in the app model has changed yet.
#   15 the owner paused the run on purpose (`Status: PAUSED <reason>` in PROPOSAL.md); NEEDS-JUDGMENT.md has the resume command
# Interview mode unattended (env UPG_INTERVIEW_MODE=unattended, or a line `Interview mode: unattended` in $WORK/interview-mode.txt):
# the propose step signs nothing, records ASSUMED (unattended) in DECISIONS.md, goes on, and every report says 'proposal not signed'.
# Interview mode auto (UPG_INTERVIEW_MODE=auto, or `Interview mode: auto`): the same at propose, and a judgment stop that nothing
# after it depends on (journeys, idcheck, smoke walk, diff, gate: nj_park) is parked in $WORK/parked/<step>.md and the run goes on;
# at the end NEEDS-JUDGMENT.md lists every parked item grouped by kind (bin/parked.py) and the run exits with the first code.
# A build or start failure, a missing plan or a replay that cannot be undone still stops at once (nj_flush).
# Decisions (bin/decisions.py): at the start of the run and of every step the pipeline applies $WORK/decisions.json (the page buttons
# and the chat share it); after every step, and when a step stops, it regenerates $WORK/COCKPIT.html (bin/cockpitpage.py).
# Hidden options for rung 2 (set by this script): --db NAME --old-mda PATH --seed-from DB
set -Eeuo pipefail

# GF-8 (a field run): macOS ships bash 3.2, where `"${arr[@]}"` of an empty array under `set -u` is an unbound-variable error and
# the run died mid-triage. Refuse before anything runs. UPG_ASSUME_BASH=M.N stands in for the running version (controls only).
_bv=${UPG_ASSUME_BASH:-${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}}
if [ "${_bv%%.*}" -lt 4 ] || { [ "${_bv%%.*}" = 4 ] && [ "${_bv#*.}" -lt 4 ]; }; then
  echo "upgrade-pipeline.sh: bash $_bv is too old (macOS ships 3.2; the pipeline needs bash 4.4 or newer). Install it with: brew install bash, then put it first on PATH: export PATH=\"\$(brew --prefix)/bin:\$PATH\" (add that line to ~/.zshrc), open a new terminal and check that 'bash --version' says 5.x" >&2
  exit 3
fi
unset _bv

ARGS_ORIG=("$@")
SELF=$(readlink -f "${BASH_SOURCE[0]}")
TK="$(cd "$(dirname "$SELF")/../.." && pwd)"
APP_ZIP=""; APP_DIR_ARG=""; SOURCE=""; TARGET=""; TARGET2=""; WORK=""; TO=""; VIA=""
FROM=""; ONLY=""; DRY=0; COCKPIT=0; BRIEF=0; DB_ARG=""; OLD_MDA=""; SEED_FROM=""

STEPS=(fetch triage baseline basewalk propose convert update build after afterwalk journeys heal apidirect diff gate)
SMOKE_PW='Smoke-only-1!'
M2EE_PASS='m2ee-local-only'          # runapp.py's admin API password
PGC=mig-pg                           # runapp.py's Postgres container

usage_die() { echo "upgrade-pipeline.sh: $*" >&2; echo "usage: $0 (--app-zip PATH|--app-dir DIR) --source FULL --target FULL [--target2 FULL] --work DIR [--from STEP] [--only STEP] [--dry-run]" >&2; exit 2; }
die4() { echo "upgrade-pipeline.sh: $*" >&2; exit 4; }
on_err() { echo "upgrade-pipeline.sh: unexpected failure (exit $1) at line $2 in step '${STEP:-none}'; log: ${LOG:-none}" >&2; exit 4; }
trap 'on_err $? $LINENO' ERR

while [ $# -gt 0 ]; do
  case "$1" in
    --app-zip) APP_ZIP=${2:-}; shift 2 ;;
    --app-dir) APP_DIR_ARG=${2:-}; shift 2 ;;
    --source) SOURCE=${2:-}; shift 2 ;;
    --target) TARGET=${2:-}; shift 2 ;;
    --target2) TARGET2=${2:-}; shift 2 ;;
    --to) TO=${2:-}; shift 2 ;;
    --via) VIA=${2:-}; shift 2 ;;
    --work) WORK=${2:-}; shift 2 ;;
    --from) FROM=${2:-}; shift 2 ;;
    --only) ONLY=${2:-}; shift 2 ;;
    --db) DB_ARG=${2:-}; shift 2 ;;
    --old-mda) OLD_MDA=${2:-}; shift 2 ;;
    --seed-from) SEED_FROM=${2:-}; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --cockpit) COCKPIT=1; shift ;;
    --brief) BRIEF=1; shift ;;
    -h|--help) sed -n 2,43p "$SELF"; exit 0 ;;
    *) usage_die "unknown argument: $1" ;;
  esac
done

[ -n "$WORK" ] || usage_die "--work is required"
# TCL-29: a relative --old-mda reached runapp.py, which reads a relative .mda from the run folder (WORKDIR), so a hand-started
# rung 2 looked for <work>/<path> ("not found", exit 4 at baseline). Taken from the folder the pipeline was started in, as
# every other path option is; the rung-2 self-call already passes an absolute one.
case "$OLD_MDA" in ""|/*) ;; *) OLD_MDA="$PWD/$OLD_MDA" ;; esac
if [ "${BRIEF:-0}" = 1 ]; then   # step-free: the brief of the cockpit's top, in the terminal
  [ -d "$WORK" ] || usage_die "no such folder: $WORK"
  exec python3 "$TK/bin/brief.py" --work "$(cd "$WORK" && pwd)"
fi
if [ "$COCKPIT" = 1 ]; then   # step-free: regenerate the cockpit page and stop
  [ -d "$WORK" ] || usage_die "no such folder: $WORK"
  WORK=$(cd "$WORK" && pwd)
  exec python3 "$TK/bin/cockpitpage.py" --work "$WORK" --out "$WORK/COCKPIT.html"
fi
[ -n "$SOURCE" ] || usage_die "--source is required"
# FR-3: Mendix 10 converts no 9.x project below 9.24 ("the version '9.12.1.42381' of the mpr file is not supported"), and the ladder plans no
# 9.24 rung: before this check a 9.12 source ran triage, baseline and basewalk (about 15 minutes) before the convert refused it. It sits
# before the --to ladder so a 9.12 source is refused, not first told to fetch a 10.24 toolset it could not use.
if [[ "$SOURCE" =~ ^9\.([0-9]+)\. ]] && [ "${BASH_REMATCH[1]}" -lt 24 ] && [[ "${TO:-$TARGET}" =~ ^([0-9]+)\. ]] && [ "${BASH_REMATCH[1]}" -ge 10 ]; then
  usage_die "$SOURCE is below 9.24: Mendix 10 cannot convert it (playbooks/9-to-10.md: 9.x must be on 9.24 first). Open it in Studio Pro 9.24 (or convert it with a 9.24 mxbuild) and give the 9.24 version as --source; this run is refused now so nothing is built first"
fi
# --to: the version ladder. The pipeline picks the route from the start version: 9.x and 10.x below 10.24 go through 10.24
# (--via, else the newest mxbuild-10.24.* toolset in UPG_TOOLS) before 11; anything else is one rung.
if [ -n "$TO" ]; then
  [ -z "$TARGET$TARGET2" ] || usage_die "--to replaces --target and --target2: give one or the other"
  _sm=${SOURCE%%.*}; _sr=${SOURCE#*.}; _sn=${_sr%%.*}; _tm=${TO%%.*}
  if [ "$_tm" -ge 11 ] && { [ "$_sm" -le 9 ] || { [ "$_sm" -eq 10 ] && [ "$_sn" -lt 24 ]; }; }; then
    if [ -z "$VIA" ]; then
      VIA=$(ls -d "${UPG_TOOLS:-$(dirname "$WORK")/tools}"/mxbuild-10.24.* 2>/dev/null | sed 's#.*/mxbuild-##' | sort -t. -k3,3n -k4,4n | tail -1 || true)
      [ -n "$VIA" ] || usage_die "$SOURCE goes to $TO through 10.24: no mxbuild-10.24.* toolset found, give --via 10.24.x.y"
    fi
    TARGET=$VIA; TARGET2=$TO
  else
    TARGET=$TO
  fi
  echo "upgrade-pipeline.sh: version ladder $SOURCE -> $TARGET${TARGET2:+ -> $TARGET2}"
fi
[ -n "$TARGET" ] || usage_die "--target is required"
{ [ -n "$APP_ZIP" ] || [ -n "$APP_DIR_ARG" ]; } || usage_die "one of --app-zip / --app-dir is required"
{ [ -z "$APP_ZIP" ] || [ -z "$APP_DIR_ARG" ]; } || usage_die "--app-zip and --app-dir are exclusive"
[ -z "$APP_ZIP" ] || [ -f "$APP_ZIP" ] || usage_die "no such file: $APP_ZIP"
[ -z "$APP_DIR_ARG" ] || [ -d "$APP_DIR_ARG" ] || usage_die "no such folder: $APP_DIR_ARG"
for v in "$SOURCE" "$TARGET" ${TARGET2:+"$TARGET2"}; do
  [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || usage_die "'$v' is not a full version (10.24.26.123458)"
done
for s in "$FROM" "$ONLY"; do
  [ -z "$s" ] || [[ " ${STEPS[*]} " == *" $s "* ]] || usage_die "unknown step '$s' (steps: ${STEPS[*]})"
done

major() { echo "${1%%.*}"; }
minor() { local r=${1#*.}; echo "${r%%.*}"; }
# Version path rules (SKILL.md): 9 goes to 10, 10.x goes to 10.24 first, then to 11.
path_check() { # from to
  local fm tm
  fm=$(major "$1"); tm=$(major "$2")
  [ "$tm" -ge "$fm" ] || usage_die "target $2 is older than source $1"
  if [ "$fm" -le 9 ] && [ "$tm" -ge 11 ]; then usage_die "9.x goes to 10.24 first: use --target 10.24.x --target2 $2"; fi
  if [ "$fm" -eq 10 ] && [ "$tm" -ge 11 ] && [ "$(minor "$1")" -lt 24 ]; then
    usage_die "10.$(minor "$1") may not go to $2: take 10.24 first (--target 10.24.x --target2 $2)"; fi
}
path_check "$SOURCE" "$TARGET"
# patch windows (playbooks/patch-windows.tsv): a retracted or known-bad patch is refused; UPG_ALLOW_BAD_PATCH=1 goes on with a warning
BAD_PATCH_NOTE=""; CERT_USE=""; CERT_NOTE=""
pw_check() { python3 "$(dirname "$SELF")/../mxversion.py" --check "$@" 2>&1; }
# cert_use: does the app use client certificates (targetpick.py --detect, read-only)? Asked once, only when a window applies
# to such an app (11.18.0, PW8). Sets CERT_USE to yes (the model shows it, or the owner said so), "possible: ..." (only
# javasource names it, as the External Database Connector does in every app), "no: the owner's CONFIRMED answer ...", "not seen
# ..." or "unknown: <why>". Only yes refuses; a check that did not run is unknown.
cert_use() {
  local o
  [ -z "$CERT_USE" ] || return 0
  o=$(python3 "$(dirname "$SELF")/../targetpick.py" --detect --app "${APP_ZIP:-$APP_DIR_ARG}" --work "$WORK" 2>&1) || true
  CERT_USE=$(sed -n 's/^CLIENT-CERT //p' <<< "$o" | head -n 1)
  [ -n "$CERT_USE" ] || CERT_USE="unknown: targetpick.py --detect failed: $(tail -n 1 <<< "$o")"
  echo "upgrade-pipeline.sh: client-certificate use of the app: $CERT_USE"
  sed -n 's/^  /  /p' <<< "$o"
}
# cert_hint TARGET: how to record the owner's "no", as a command that works when pasted: the run's own work folder (rung 2 reads the
# answer there too), everything quoted
cert_hint() {
  local w=$WORK ans="'<11.18, 11.12 or stay>'"
  [ "$(basename "$w")" != rung2 ] || w=$(dirname "$w")
  case "$1" in 11.18.*) ans=11.18 ;; esac
  printf '\nWhen the owner says the app uses no client certificates, record that answer (--answer is the line the owner picked: 11.18, 11.12 or stay, no other):\n  python3 %q --source %q --app %q --work %q --mode attended --client-cert no --answer %s --by '"'<name>'" \
    "$(cd "$(dirname "$SELF")/.." && pwd)/targetpick.py" "$SOURCE" "${APP_ZIP:-$APP_DIR_ARG}" "$w" "$ans"
}
for v in "$TARGET" ${TARGET2:+"$TARGET2"}; do
  cert_ref=0
  if pw=$(pw_check "$v"); then pw_rc=0; else pw_rc=$?; fi
  if [ "$pw_rc" -le 1 ] && grep -q '(applies if: client-certificate)' <<< "$pw"; then
    cert_use
    case "$CERT_USE" in
      yes) cert_ref=1; if pw=$(pw_check "$v" --uses client-certificate); then pw_rc=0; else pw_rc=$?; fi ;;
      *) CERT_NOTE="target $v is in a client-certificate patch window (patch-windows.tsv); client-certificate use of the app: $CERT_USE" ;;
    esac
  fi
  [ -z "$pw" ] || echo "$pw" | grep '^WARN' || true
  if [ "$pw_rc" -ne 0 ] && ! { [ "$pw_rc" -eq 1 ] && echo "$pw" | grep -q '^REFUSE'; }; then
    echo "upgrade-pipeline.sh: warning: patch-window check not run for $v (exit $pw_rc): $(echo "$pw" | tail -1)" >&2
  elif [ "$pw_rc" -ne 0 ]; then
    if [ "${UPG_ALLOW_BAD_PATCH:-}" = 1 ]; then echo "upgrade-pipeline.sh: warning: $v is in a patch window, going on (UPG_ALLOW_BAD_PATCH=1): $pw" >&2
      BAD_PATCH_NOTE="${BAD_PATCH_NOTE:+$BAD_PATCH_NOTE | }target $v is in a patch window and was taken by override (UPG_ALLOW_BAD_PATCH=1): $pw"
    else usage_die "$pw
To take it on purpose (the owner's decision, recorded in the run's notes): UPG_ALLOW_BAD_PATCH=1$([ "$cert_ref" = 0 ] || cert_hint "$v")"; fi
  fi
done
# the source is never refused: an app already on a bad patch must be able to leave it. It is only said, because the old app
# then shows the defect in the baseline.
if pw=$(pw_check "$SOURCE"); then :; fi
if grep -q '(applies if: client-certificate)' <<< "$pw"; then
  cert_use
  [ "$CERT_USE" != yes ] || pw=$(pw_check "$SOURCE" --uses client-certificate) || true
fi
grep -E '^(WARN|REFUSE) ' <<< "$pw" | sed -E 's/^(WARN|REFUSE) /upgrade-pipeline.sh: note: the source is in a patch window (not refused: an app must be able to leave it): /' || true
if [ -n "$TARGET2" ]; then
  [ "$(major "$TARGET2")" -ge 11 ] && [ "$(major "$TARGET")" -eq 10 ] && [ "$(minor "$TARGET")" -eq 24 ] ||
    usage_die "--target2 is the 11.x rung and --target must be 10.24.x"
fi

mkdir -p "$WORK"; WORK=$(cd "$WORK" && pwd)
mkdir -p "$WORK/state" "$WORK/logs"
# GH-282: a relaunch from a fresh shell forgot how the run was started (a colima DOCKER_HOST, the python with bson,
# UPG_INTERVIEW_MODE=auto): it died twice, then stopped for a sign-off. The first launch records these keys (and UPG_CLI=ham), never a
# secret, in $WORK/state/env (env_record, at the start of main). A later launch reuses DOCKER_HOST and UPG_PYTHON from it when
# the shell sets none, one line each; a shell value wins, and a line names the difference. UPG_INTERVIEW_MODE is NEVER restored:
# unattended stays the choice of the person launching (owner sign-offs depend on it), so a line says how to keep it.
ENV_REC="$WORK/state/env"
env_rec_get() { sed -n "s/^$1=//p" "$ENV_REC" 2> /dev/null | head -n 1; }
if [ -s "$ENV_REC" ]; then
  for _k in DOCKER_HOST UPG_PYTHON; do
    _r=$(env_rec_get "$_k"); _s=${!_k:-}
    [ -n "$_r" ] || continue
    if [ -z "$_s" ]; then
      if [ "$_k" = UPG_PYTHON ]; then
        [ "$(command -v python3 || true)" != "$_r" ] || continue   # this shell's python3 is the run's already
        [ -x "$_r" ] || { echo "upgrade-pipeline.sh: resume: UPG_PYTHON=$_r of the run's first launch ($ENV_REC) is gone, not reused"; continue; }
      fi
      export "$_k=$_r"; echo "upgrade-pipeline.sh: resume: $_k=$_r reused from the run's first launch ($ENV_REC); export $_k to use another"
    elif [ "$_s" != "$_r" ]; then
      echo "upgrade-pipeline.sh: resume: $_k differs from the run's first launch: this shell $_s, first launch $_r ($ENV_REC); this shell's wins"
    fi
  done
  _r=$(env_rec_get UPG_INTERVIEW_MODE)
  if [ -n "$_r" ] && [ -z "${UPG_INTERVIEW_MODE:-}" ] && ! grep -qiE '^Interview mode:[[:space:]]*(unattended|auto)' "$WORK/interview-mode.txt" 2> /dev/null; then
    echo "upgrade-pipeline.sh: this run was started with UPG_INTERVIEW_MODE=$_r; this launch is attended (never restored: unattended is the launching person's choice): export UPG_INTERVIEW_MODE=$_r to continue unattended"
  elif [ -n "$_r" ] && [ -n "${UPG_INTERVIEW_MODE:-}" ] && [ "$_r" != "$UPG_INTERVIEW_MODE" ]; then
    echo "upgrade-pipeline.sh: resume: UPG_INTERVIEW_MODE differs from the run's first launch: this shell $UPG_INTERVIEW_MODE, first launch $_r; this shell's wins"
  fi
  if [ "$(env_rec_get UPG_CLI)" = ham ] && [ "${UPG_CLI:-}" != ham ]; then
    echo "upgrade-pipeline.sh: this run used UPG_CLI=ham before; this launch uses mxcli: export UPG_CLI=ham to go on without mxcli"
  fi
fi
env_record() { # the first launch only (an existing record is never rewritten); a dry run records nothing
  [ "$DRY" != 1 ] || return 0
  # a run that goes over to HAM later adds that one line, so a relaunch without it says so too
  if [ -s "$ENV_REC" ]; then [ "${UPG_CLI:-}" != ham ] || grep -qxF 'UPG_CLI=ham' "$ENV_REC" || echo 'UPG_CLI=ham' >> "$ENV_REC"; return 0; fi
  { echo "# the settings this run was first launched with (GH-282); a relaunch reuses DOCKER_HOST and UPG_PYTHON, never the interview mode"
    echo "DOCKER_HOST=${DOCKER_HOST:-}"
    echo "UPG_PYTHON=${UPG_PYTHON:-$(command -v python3 || true)}"
    [ "${UPG_CLI:-}" != ham ] || echo "UPG_CLI=ham"
    echo "UPG_INTERVIEW_MODE=${UPG_INTERVIEW_MODE:-}"; } > "$ENV_REC" 2> /dev/null || true
}
# the route of this run, for the cockpit's version ladder (rung 2 keeps the one rung 1 wrote)
[ "$(basename "$WORK")" = rung2 ] || [ "$DRY" = 1 ] ||
  printf '{"route": ["%s", "%s"%s]}\n' "$SOURCE" "$TARGET" "${TARGET2:+, \"$TARGET2\"}" > "$WORK/ladder.json"

# ---- env.sh from bin/cloud/setup.sh or bin/setup-container.sh (one file, GF-5): TK RUN MXCLI UPG_EXTRA UPG_UPDATE_CMD UPG_TOOLS ----
_tk=${TK:-}   # cold rfq run: env.sh's stale TK (~/Mendix/mxcli-project-toolkit/...) replaced this pipeline's own; exit 2
# A RUN from the caller's environment counts only when --work lies inside it (setup.sh exports it so). Cold WM1: a
# wrapper's own RUN=13 became the run folder, "missing source mxbuild toolset: 13/tools/..." and exit 3.
if [ -n "${RUN:-}" ]; then
  _rd=$(cd "$RUN" 2>/dev/null && pwd) || _rd=""
  case "$(cd "$WORK" && pwd)/" in
    "${_rd:-/nonexistent}"/*) ;;
    *) echo "upgrade-pipeline.sh: ignoring RUN=$RUN from the environment: --work $WORK is not inside it"; RUN="" ;;
  esac
fi
: "${RUN:=$(dirname "$WORK")}"
set +u
if [ -f "$WORK/env.sh" ]; then . "$WORK/env.sh"; elif [ -f "$RUN/env.sh" ]; then . "$RUN/env.sh"; fi
set -u
# FL1 (field run, macOS): UPG_PYTHON named the venv with bson, but the steps call a bare python3 (160+ call sites) and got
# the system one; appshape.py then exited 1 and triage stopped with "a module template, not an app". Put UPG_PYTHON's
# folder first on PATH so every bare python3 is the one the run named.
if [ -n "${UPG_PYTHON:-}" ] && [ -x "$(dirname "$UPG_PYTHON")/python3" ]; then PATH="$(dirname "$UPG_PYTHON"):$PATH"; export PATH; fi
if [ -n "$_tk" ] && [ "$TK" != "$_tk" ]; then echo "upgrade-pipeline.sh: ignoring TK=$TK from env.sh: this pipeline runs from $_tk"; TK=$_tk; fi
: "${RUN:=$(dirname "$WORK")}"
: "${UPG_TOOLS:=$RUN/tools}"
: "${MXCLI:=${UPG_MXCLI:-}}"
B="$TK/bin"
# Apple Silicon: every container call goes to a VM with Rosetta (bin/dockerhost.sh). Cold test WM1: the run used a qemu VM,
# mxcli crashed on all 10 module updates and each was recorded as "kept".
if DH=$(bash "$B/dockerhost.sh"); then
  [ -z "$DH" ] || [ "$DH" = "${DOCKER_HOST:-}" ] || { echo "upgrade-pipeline.sh: containers run on $DH (Rosetta)"; export DOCKER_HOST="$DH"; }
elif [ "${DRY:-0}" != 1 ]; then
  exit 2
fi
PORT_OFF=${PORT_OFF:-0}
APP_PORT=$((8080 + PORT_OFF)); ADMIN_PORT=$((8090 + PORT_OFF))
export TK RUN UPG_TOOLS
export UPG_ROOT="$RUN"
# cold rfq run on a Mac: env.sh from cloud/setup.sh set MXCLI to the Linux build; -x held, the host could not exec it (triage,
# exit 126). Such a binary runs in the container (mxcli-container.sh reads MXC_MXCLI); the Python helpers use the host mxcli.
mxcli_host_check() {
  [ -n "${MXCLI:-}" ] && [ -x "$MXCLI" ] || return 0
  local rc=0; "$MXCLI" --version >/dev/null 2>&1 || rc=$?
  [ "$rc" = 126 ] || return 0
  echo "upgrade-pipeline.sh: $MXCLI does not run on this host ($(uname -s)): mxcli calls go through mxcli-container.sh"
  export MXC_MXCLI="$MXCLI"; MXCLI=""; unset UPG_MXCLI
}
mxcli_host_check
# UPG_CLI=ham: the Mendix CLI does the model work and mxcli none. Unset = mxcli, nothing changes. bin/upgcli.py reads it; a typo stops here.
if [ -n "${UPG_CLI:-}" ]; then UPG_CLI=$(python3 "$B/upgcli.py") || exit 2; export UPG_CLI; fi
# with ham every tool of the run that would start an mxcli gets the wrapper, which refuses (exit 64): no quiet way back to mxcli
[ "${UPG_CLI:-}" != ham ] || { MXCLI="$B/mxcli-container.sh"; export MXCLI UPG_MXCLI_READ="$MXCLI"; }   # UPG_MXCLI_READ: repair/modroles.py
[ -z "${MXCLI:-}" ] || export UPG_MXCLI="$MXCLI"
export UPG_EXTRA="${UPG_EXTRA:-}"
export UPG_MXCLI_STATE="$WORK/state/mxcli-version"   # stepupdate.sh checks it too (bin/mxcli_pin.sh)
# two versions (--target2): every step of rung 1 belongs to the version of --target; rung 2 gets its own (set below), so one
# steps.jsonl and one COCKPIT.html cover 9 to 11 and gate 2 never rewrites the tests of gate 1 (steps.py UPG_PHASE)
[ -z "$TARGET2" ] || export UPG_PHASE=$(echo "$TARGET" | cut -d. -f1-3)
export UPG_STEPS_WORK="$WORK"   # steps.py trailer reads <work>/steps.jsonl: commits that fit a step carry Upgrade-Step (changelog.py -> steps.py done)
# F2 (Purchase Request 10.24, real run): mxrun.sh mounts only the run folder, so an --app-dir outside it was accepted and
# then failed at baseline with mxbuild's "Project file does not exist". Refuse it here, before any step runs.
if [ -n "$APP_DIR_ARG" ]; then
  _app=$(cd "$APP_DIR_ARG" && pwd -P); _run=$(mkdir -p "$RUN" && cd "$RUN" && pwd -P)
  case "$_app/" in "$_run"/*) ;; *)
    echo "upgrade-pipeline.sh: --app-dir $APP_DIR_ARG is outside the run folder $RUN; the containers only see the run folder. Move or copy the app under it (e.g. $RUN/app) and rerun." >&2
    exit 3 ;; esac
fi

APP=""; MPR=""
STEP=""; LOG="$WORK/logs/pipeline.log"; LOG_START=0
NJ_CODE=0; NJ_TMP="$WORK/state/nj.tmp"
APPS_UP=()

# ---- helpers ----
say() { printf '%s\n' "$*"; }
quoted() { printf ' %q' "$@"; }
x() { # run a command, append its output to the step log, return its exit code (never exits)
  if [ "$DRY" = 1 ]; then printf '+'; quoted "$@"; printf '\n'; return 0; fi
  { printf '+'; quoted "$@"; printf '\n'; } >> "$LOG"
  "$@" >> "$LOG" 2>&1
}
xo() { # xo FILE cmd...: like x, but the output goes to FILE (also logged by name)
  local out=$1; shift
  if [ "$DRY" = 1 ]; then printf '+'; quoted "$@"; printf ' > %q\n' "$out"; return 0; fi
  { printf '+'; quoted "$@"; printf ' > %q\n' "$out"; } >> "$LOG"
  "$@" > "$out" 2>&1
}
must() { local rc=0; x "$@" || rc=$?; [ "$rc" = 0 ] || die4 "step '$STEP': command failed (exit $rc): $*  (log: $LOG)"; }
note() { [ "$DRY" = 1 ] || printf '%s: %s\n' "$STEP" "$*" >> "$WORK/state/notes.txt"; }
# BAD-PATCH-NOTE: the override is a decision a reader of the run must be able to see, not only a line on stderr
if [ -n "$BAD_PATCH_NOTE" ]; then STEP=patch-window; note "$BAD_PATCH_NOTE"; STEP=""; fi
if [ -n "$CERT_NOTE" ] && ! grep -qxF "patch-window: $CERT_NOTE" "$WORK/state/notes.txt" 2> /dev/null; then STEP=patch-window; note "$CERT_NOTE"; STEP=""; fi
# END BAD-PATCH-NOTE
need_tool() { # need_tool CMD  -> exit 3 when missing (dry-run: warn)
  command -v "$1" > /dev/null 2>&1 && return 0
  if [ "$DRY" = 1 ]; then say "WARN missing tool: $1"; return 0; fi
  echo "upgrade-pipeline.sh: missing tool '$1'. Run: bash $B/cloud/setup.sh --run-dir $RUN --source $SOURCE --target $TARGET${TARGET2:+ --target2 $TARGET2} (a Claude Code cloud container), or on a laptop or any other Linux box: bash $B/setup-container.sh $RUN <full versions>. Both write $RUN/env.sh." >&2
  exit 3
}
need_path() { # need_path PATH WHAT
  [ -e "$1" ] && return 0
  if [ "$DRY" = 1 ]; then say "WARN missing $2: $1"; return 0; fi
  echo "upgrade-pipeline.sh: missing $2: $1. Run: bash $B/cloud/setup.sh --run-dir $RUN --source $SOURCE --target $TARGET${TARGET2:+ --target2 $TARGET2} (a Claude Code cloud container), or on a laptop or any other Linux box: bash $B/setup-container.sh $RUN <full versions>. Both write $RUN/env.sh." >&2
  exit 3
}

# ---- judgment stops ----
# Who the section is for (cockpit clarity): nj_meta agent|info|person ["question" "recommended-key" "key|label|what it does"...] before the
# NEXT nj_add/nj_file. The cockpit shows an agent or info section as no question for the person, and a person section as its real
# question with the options and the recommended one ("none:<why>" in place of the key: no default exists, the page says why). A section
# without nj_meta is read as before.
# Rule for every person section (run DVS): the question says what users notice, 2-3 options each carry a plain consequence (what users
# notice, what the run does next, never an instruction to the agent), the toolkit recommends one when it can judge, and says why when it
# cannot ("none:<why>"). An option that the run can carry out itself gets `nj_writes key|file|line` so one answer is all a person does.
NJ_META=""
nj_meta() {
  NJ_META="owner: $1"; shift
  [ $# -gt 0 ] || return 0
  NJ_META="$NJ_META"$'\n'"question: $1"; local rec=$2; shift 2
  case "$rec" in   # "none:<why>": the toolkit has no default here; the page says so and gives the reason
    none:*) NJ_META="$NJ_META"$'\n'"why: ${rec#none:}" ;;
    "") ;;
    *) NJ_META="$NJ_META"$'\n'"recommended: $rec" ;;
  esac
  local o; for o in "$@"; do NJ_META="$NJ_META"$'\n'"option: $o"; done
}
nj_add() { # nj_add CODE "title" "text"
  [ "$NJ_CODE" != 0 ] || NJ_CODE=$1
  { printf '\n## %s (exit %s)\n\n' "$2" "$1"; [ -z "${NJ_META:-}" ] || printf '%s\n\n' "$NJ_META"; printf '%s\n' "$3"; } >> "$NJ_TMP"
  NJ_META=""
}
nj_file() { # nj_file CODE "title" FILE [lines] [grep-pattern]: first lines of a file (optionally only lines matching)
  local body="(file not found: $3)"
  if [ -f "$3" ]; then
    local from=1; [ "$3" != "$LOG" ] || from=$((LOG_START + 1))   # the step's own log: only the lines of this run (WM1: a stop quoted a walk of yesterday)
    if [ -n "${5:-}" ]; then body=$(tail -n "+$from" "$3" | grep -E "$5" | head -n "${4:-20}" || true); else body=$(tail -n "+$from" "$3" | head -n "${4:-20}" || true); fi
    body=$(printf 'file: %s\n\n```\n%s\n```' "$3" "$body")
  fi
  nj_add "$1" "$2" "$body"
}
# The question of a final check with open rows. Issue 20 (TBUD): "open failures, repair the cause" over 0 regressions. When the
# Progress line counts 0 regressions nothing that worked before fails (T34 below is the exception): the open rows are checks that could not be measured or still need a yes or no,
# so the recommended answer is to hand them to the owner. No count (an older summary): the old wording, repair first.
# T34: user paths that fail on the new app and never ran on the old one are no regression, but nobody may say "nothing is broken" either.
gate_open_nj_meta() { # gate_open_nj_meta REGRESSIONS [NEED_A_DECISION NOT_MEASURED [NEVER_RUN_ON_OLD]]: the counts of gate-summary.md's Progress line, or empty
  GATE_OPEN_TITLE="gate.sh: open FAIL / REVIEW / INVALID / NOT RUN (exit $rc: 1 = FAIL, 2 = INVALID or NOT RUN); accept in writing (allow files, steps/gate.md) or repair"
  if [ "${1:-}" = 0 ] && [ "${4:-0}" != 0 ]; then
    GATE_OPEN_TITLE="$4 user path(s) fail on the new app and were never run on the old app: not known yet whether the upgrade broke them (exit $rc, gate-summary.md)"
    nj_meta person "$4 user path(s) fail on the new app, and the old app never ran them, so it is not known whether the upgrade broke them. Open in all: ${2:-0} checks need a yes or no, ${3:-0} are not measured yet. What should we do?" "measure" "measure|Run these paths on the old app first|The old app stopped at their first step. The agent repairs that step, or runs the old app's paths by hand with run_journeys.py --label before-picked --no-entry-probe, then reruns with --from diff, which judges the stored results again." "repair|Repair the cause on the new app now|When the pages show a real defect. After a model change rerun with --from build." "handoff|Hand them to the owner as not measured|They may be broken for your users; the owner takes that in writing (steps/gate.md)."
  elif [ "${1:-}" = 0 ]; then
    GATE_OPEN_TITLE="No regression was found; open rows could not be measured or need a yes or no (exit $rc, gate-summary.md)"
    local what="Some checks could not be measured or still need a yes or no."
    [ -z "${2:-}${3:-}" ] || what="${3:-0} checks could not be measured yet and ${2:-0} still need a yes or no."
    nj_meta person "No regression was found. $what What should we do?" "handoff" "handoff|Hand the open lists to the owner|Nothing is broken for your users; the owner measures or accepts each open row in writing (steps/gate.md)." "accept|Accept a row in writing, with a reason|Allow files in steps/gate.md; only for a change that is intended." "repair|Repair a cause, then rerun the final check|Only if an open row turns out to be a real defect. A repair that changes the model (.mpr, javasource) needs the rerun from the build step (--from build): the final check judges the last build, and refuses a build older than the model."
  else
    nj_meta person "The final check has open failures. What should we do?" "repair" "repair|Repair the cause, then rerun the gate|A real defect is fixed or handed off, never accepted. After a model change rerun with --from build, not --from diff: the gate judges the last build and refuses one older than the model." "accept|Accept a row in writing, with a reason|Allow files in steps/gate.md; only for a change that is intended. This answer writes nothing by itself. A regression is accepted on its own card, or in the question that lists them all; a changed data row that may be real on its own card. For any other row, write the line in allow.txt yourself: <check> <detail> # by NAME via chat: reason."
  fi
}
reg_writes() { # after nj_meta: "accept" (and "old") at the stop that names them write one line per open regression, and only a person can give them (#392: accept wrote nothing)
  local ln o=()
  [ -f "$WORK/heal.json" ] || return 0
  while IFS= read -r ln; do [ -z "$ln" ] || o+=("$ln"); done < <(python3 "$B/heal.py" writes --work "$WORK" 2> /dev/null || true)
  [ "${#o[@]}" = 0 ] || { nj_writes "${o[@]}"; NJ_META="$NJ_META"$'\n'"signer: accept,old"; }
}
rerun_cmd() { # the command that resumes at the current step: the run's own --from is dropped so the hint carries exactly one
  # Cold rfq: rung 2 gets RUN, UPG_PHASE and UPG_COCKPIT_OUT from rung 1's exec; a hint without them made the run folder
  # <work> (dirname of rung2), the app outside it, exit 3. A rung-2 hint carries them as an env prefix.
  # A stop that must resume at another step (NJ_FROM) also drops --only: it would keep that step from running, and the stop would come back.
  local a=() skip=0 v pre="" e from=${NJ_FROM:-$STEP}
  if [ "$(basename "$WORK")" = rung2 ]; then
    for e in RUN UPG_PHASE UPG_COCKPIT_OUT; do [ -z "${!e:-}" ] || pre+="$e=$(printf %q "${!e}") "; done
  fi
  # an override the run was launched with: without it the printed line is refused at the patch-window check
  [ -z "${UPG_ALLOW_BAD_PATCH:-}" ] || pre+="UPG_ALLOW_BAD_PATCH=$(printf %q "$UPG_ALLOW_BAD_PATCH") "
  [ "${UPG_CLI:-}" != ham ] || pre+="UPG_CLI=ham "   # without it the printed line would go back to mxcli without a word
  [ -z "$pre" ] || pre="env $pre"
  for v in ${ARGS_ORIG[@]+"${ARGS_ORIG[@]}"}; do
    if [ "$skip" = 1 ]; then skip=0; continue; fi
    case "$v" in --from) skip=1; continue ;; --from=*) continue ;; esac
    if [ "$from" != "$STEP" ]; then case "$v" in --only) skip=1; continue ;; --only=*) continue ;; esac; fi
    a+=("$v")
  done
  printf '%s%s%s --from %s' "$pre" "$SELF" "$(quoted ${a[@]+"${a[@]}"})" "$from"
}
nj_brain_notes() { # nj_brain_notes < STOP-TEXT: the company brain's notes that match a stop (path + title, top 3), read only; nothing without a brain
  [ "$DRY" != 1 ] || return 0
  local st=$STEP   # a step word every stop shares ("update" pulls in OQL UPDATE notes) says nothing about this stop
  case $st in update|triage|heal|repair|gate|build|test|fetch|plan) st= ;; esac
  local q; q="$st $({ grep -E '^(#{2,3} |question: )' 2> /dev/null || true; } | head -n 40 | tr '\n' ' ')"
  python3 "$B/brainnotes.py" --stop "$q" 2> /dev/null || true
}
nj_flush() { # write NEEDS-JUDGMENT.md and exit with the first recorded code
  [ "$NJ_CODE" != 0 ] || return 0
  {
    printf '# NEEDS JUDGMENT: step %s, exit %s\n\nrun folder: %s\nwork: %s\nsource %s -> target %s\n' "$STEP" "$NJ_CODE" "$RUN" "$WORK" "$SOURCE" "$TARGET"
    printf 'Rule: the items below are pending, not passed: a REGRESSION is fixed, the rest are decided in writing (allow/approved files named in steps/*.md), then rerun:\n\n'
    printf '    %s\n' "$(rerun_cmd)"
    local bn; bn=$(nj_brain_notes < "$NJ_TMP"); [ -z "$bn" ] || printf '\n%s\n' "$bn"   # triage, repair, heal and gate stops all end here
    cat "$NJ_TMP"
  } > "$WORK/NEEDS-JUDGMENT.md"
  rm -f "$WORK/state/running"   # the step has ended: the page written now must not say "Running now" (reviews 02 and 03 of a lane run)
  # one row per stop (step, exit code, a fingerprint of what it said with the digits left out): the brief counts "stopped here N times
  # in a row" from the rows that agree, so a stop with a new cause is never called stuck (lane B, PMNT: three reruns, the same two FAILs)
  { mkdir -p "$WORK/state"; printf '%s\t%s\t%s\n' "$STEP" "$NJ_CODE" "$(tr -d '0-9' < "$NJ_TMP" | cksum | cut -d' ' -f1)" >> "$WORK/state/stops.tsv"; } 2> /dev/null || true
  cockpit_regen
  say "STOP    $STEP: needs judgment (exit $NJ_CODE), see $WORK/NEEDS-JUDGMENT.md"
  brief_say || true   # the brief is information: it never changes a stop's exit code
  exit "$NJ_CODE"
}
# WM1 cold test 2026-11-17: 16 stops, one question each, most answered with the recommendation. Auto mode parks the stops
# nothing later depends on and asks them all at the end (park_finish).
nj_park() { # like nj_flush, but in Interview mode auto the items go to $WORK/parked/$STEP.md and the step goes on
  [ "$NJ_CODE" != 0 ] || return 0
  if [ "$DRY" = 1 ] || ! interview_auto; then nj_flush; return 0; fi
  mkdir -p "$WORK/parked"
  { printf '<!-- park exit %s step %s -->\n' "$NJ_CODE" "$STEP"; cat "$NJ_TMP"; } >> "$WORK/parked/$STEP.md"
  say "PARKED  $STEP: exit $NJ_CODE parked (Interview mode: auto), the run goes on; $WORK/parked/$STEP.md"
  : > "$NJ_TMP"; NJ_CODE=0
}
parked_any() { [ -n "$(ls "$WORK/parked" 2> /dev/null)" ] || { [ "$(basename "$WORK")" = rung2 ] && [ -n "$(ls "$WORK/../parked" 2> /dev/null)" ]; }; }
park_finish() { # end of the run: every parked item in one NEEDS-JUDGMENT.md, exit with the first parked code
  [ "$DRY" != 1 ] && parked_any || return 0
  local also=() out first code step
  [ "$(basename "$WORK")" != rung2 ] || [ ! -d "$WORK/../parked" ] || also=(--also "$(cd "$WORK/.." && pwd)/parked")
  out=$(python3 "$B/parked.py" report --work "$WORK" --steps "${STEPS[*]}" ${also[@]+"${also[@]}"}) || return 0
  first=$(printf '%s\n' "$out" | tail -n 1); code=$(echo "$first" | cut -d' ' -f2); step=$(echo "$first" | cut -d' ' -f3)
  STEP=$step
  local bn; bn=$(printf '%s\n' "$out" | nj_brain_notes)
  { printf '%s\n' "$out" | sed '$d'
    printf '\nRerun once, after the answers, from the first parked step (%s; a rung-1 step: the rung-1 command with --from %s):\n\n    %s\n' "$step" "$step" "$(rerun_cmd)"
    [ -z "$bn" ] || printf '\n%s\n' "$bn"
  } > "$WORK/NEEDS-JUDGMENT.md"
  rm -f "$WORK/state/running"
  cockpit_regen
  say "STOP    auto: $(grep -c '^<!-- parked at' "$WORK/NEEDS-JUDGMENT.md") parked item(s) to answer in one round (exit $code), see $WORK/NEEDS-JUDGMENT.md"
  brief_say || true   # the brief is information: it never changes a stop's exit code
  exit "$code"
}

# nj_writes KEY|FILE|LINE ...: after nj_meta person, what answering KEY writes into the work folder (decisions.py apply does it, so
# one answer on the page or in chat is all a person does; run DVS: choosing "update" left the plan line to be written by hand)
nj_writes() { local w; for w in "$@"; do NJ_META="$NJ_META"$'\n'"writes: $w"; done; }
# java_wait_nj TITLE: owner decision, the Java rewrite needs an explicit answer. When the build step's 1:1 Java rewrite waits because the
# proposal was signed without answering the Java item (javaapi.py --approved: "needs an explicit answer", kept in JAVA_WAITS), every
# stop of the build step after it names the item and the command first: a javac failure on the removed calls is that unanswered item
java_wait_nj() {
  [ -n "${JAVA_WAITS:-}" ] || return 0
  # a question and one option, so the cockpit draws it as a question card that points at the open Plan choice card (the generic
  # stop card's only button, "Decided, rerun", writes nothing and reads as if the stop itself were the answer; PR #293 review)
  local pid; pid=$(printf '%s' "$JAVA_WAITS" | grep -oE 'P-[0-9]+' | head -n 1); pid=${pid:-the Java item}
  local opt="rerun|Rerun after answering the Java item above|Without an answer the rewrite still waits and this stop comes back"
  nj_meta person "Answer the Java item $pid in its Plan choice card above (or in chat), then rerun" "" "$opt"
  nj_add 10 "$1" "javaapi.py --approved: $JAVA_WAITS
The 1:1 rewrites wait in $WORK/java-rewrite.diff; until they are applied the build fails on the removed Java API calls (steps/repair.md row 40). Answer the item, then rerun."
}
# widget_drop_stop: the "installed package lacks it" stop in reader words (bin/widgetfix.py names the module, the fixing version,
# what users lose); returns 1 when widgetfix has nothing, and the caller keeps the generic wording
widget_drop_stop() {
  local out q="" r="" k t1 t2 body="" opts=() ws=() mods=()
  [ -s "$WORK/widgetdrop.json" ] || return 1
  out=$(python3 "$B/widgetfix.py" "$APP" --drops "$WORK/widgetdrop.json" --plan "$WORK/plan.txt" --target "${TARGET:-}" 2> /dev/null) || return 1
  while IFS=$'\t' read -r k t1; do
    case "$k" in Q) q=$t1 ;; R) r=$t1 ;; O) opts+=("$t1") ;; W) ws+=("$t1") ;; B) body="$body$t1"$'\n' ;; esac
  done <<< "$out"
  [ -n "$q" ] && [ "${#opts[@]}" -gt 0 ] || return 1
  nj_meta info; nj_file 13 "Widget settings that update-widgets would drop: the installed widget package is older than the pages (steps/repair.md row 33)" "$WORK/widgetdrop.out" 10 '^WIDGET-DROP'
  nj_meta person "$q" "$r" "${opts[@]}"; nj_writes "${ws[@]}"
  nj_add 13 "Decision" "${body%$'\n'}"
}

# stepcheck_stop: stepupdate undid a step because it added model errors (exit 4) and wrote .stepupdate/stepcheck-stop.txt in
# widgetfix's field shape (Q question, R recommended, O options, W what answering writes, B body). Never committed before the
# check was read (GM-23 / A-1). Returns 1 when that file is missing, and the caller dies with the generic message.
stepcheck_stop() {
  local f="$APP/.stepupdate/stepcheck-stop.txt" k t1 q="" r="" body="" opts=() ws=()
  [ -s "$f" ] || return 1
  while IFS=$'\t' read -r k t1; do
    case "$k" in Q) q=$t1 ;; R) r=$t1 ;; O) opts+=("$t1") ;; W) ws+=("$t1") ;; B) body="$body$t1"$'\n' ;; esac
  done < "$f"
  [ -n "$q" ] && [ "${#opts[@]}" -gt 0 ] || return 1
  nj_meta info; nj_file 13 "A module update added model errors; the step was undone before it was committed (steps/upgrade.md, steps/repair.md)" "$WORK/stepupdate-$1.out" 14 '^(   NEW|STOP|   stepcheck)'
  # TCR-14: the stop quotes the first 8 new errors; the full list (115 CE1613 in the field) is kept in the work folder and named
  if [ -s "$APP/.stepupdate/stepcheck-stop-new.txt" ]; then
    cp "$APP/.stepupdate/stepcheck-stop-new.txt" "$WORK/stepcheck-stop-new.txt"
    body="${body}All $(grep -c . "$WORK/stepcheck-stop-new.txt") new error(s) of this step, one per line: $WORK/stepcheck-stop-new.txt"$'\n'
  fi
  nj_meta person "$q" "$r" "${opts[@]}"; nj_writes "${ws[@]}"
  nj_add 13 "Decision" "${body%$'\n'}"
  # FR-7: auto mode parks a stop nothing later depends on; this one is not parked, and the person asks why it differs
  if interview_auto; then nj_meta info; nj_add 13 "Why the run stopped here in auto mode" "Interview mode auto parks only stops that no later step builds on. Every step after the updates (routes, replays, repair rows, the build) works on the model this step leaves, so the module update cannot be left open and decided at the end: answer it, then rerun."; fi
  nj_flush
}

# widgetskew_stop: the decision of the WIDGET-SKEW stop (field run RKT: it offered update / restore / accept with nothing
# recommended, and `update` could not succeed: the kept module had been kept for a data finding only approved.txt clears).
# The recommendation follows why the module was kept: a data finding (idcheck, approved.txt) = accept (update needs the data
# approval first); local file edits (steps/repair.md row 32: often OS junk) or a network failure = update; a package no
# Studio Pro here can import = accept; an owner's --skip or anything else = accept.
# Reads $WORK/widgetskew.out (the module the styles belong to) and $APP/.stepupdate/kept.txt ("<module> <why it was kept>").
widgetskew_stop() {
  local mods mod reason what="" cls="" c rec upd body q ack="$WORK/widgetskew-ack.txt"
  mods=$(sed -nE 's/^WIDGET-SKEW .* ships with ([^ ]+) [^ ;]+;.*/\1/p' "$WORK/widgetskew.out" 2> /dev/null | awk '!s[$0]++' | paste -sd, - | sed 's/,/, /g' || true)
  for mod in ${mods//,/}; do
    reason=$(awk -v m="$mod" '$1 == m { if (NF > 1) { sub(/^[^ ]+ +/, ""); print }; exit }' "$APP/.stepupdate/kept.txt" 2> /dev/null || true)
    if printf '%s' "$reason" | grep -Eqi '^idcheck|approved\.txt|persistence'; then c=data
      what="$what$mod was kept because updating it would remove or change data the app stores. "
    elif printf '%s' "$reason" | grep -Eqi 'theme/javascript file edits'; then c=files
      what="$what$mod was kept because it has local theme/javascript file edits. "
    elif printf '%s' "$reason" | grep -Eqi 'FILES-EDITED javasource'; then c=javasrc
      what="$what$mod was kept because it has local Java code edits (real logic). "
    elif printf '%s' "$reason" | grep -Eqi 'local edits refuse'; then c=model
      what="$what$mod was kept because it has local model edits (real changes). "
    elif printf '%s' "$reason" | grep -Eqi 'NETWORK'; then c=net
      what="$what$mod was not updated because the network failed, not because anything was refused. "
    elif printf '%s' "$reason" | grep -Eqi 'skipped by --skip'; then c=skip
      what="$what$mod was left out on request (--skip); nothing was refused. "
    elif printf '%s' "$reason" | grep -Eqi 'made before 10\.21'; then c=pre
      what="$what$mod has no importable target package here (it was made before Studio Pro 10.21, and Mendix 11 cannot import it). "
    elif printf '%s' "$reason" | grep -Eqi 'made before'; then c=old
      what="$what$mod has no importable target package (it was made for an older Studio Pro). "
    else c=other; what="$what$mod was kept (${reason:-the reason was not recorded}). "; fi
    # one class for the whole stop: the earliest in this list wins, so every refusal (and a --skip, and an unknown
    # reason) outranks files/net: `update` is recommended only when nothing in the stop refused it
    for k in data javasrc model pre old skip other files net; do
      if [ "$k" = "$c" ] || [ "$k" = "$cls" ]; then cls=$k; break; fi
    done
  done
  [ -n "$cls" ] || cls=other
  [ -n "$mods" ] || mods="the kept module"
  case "$cls" in
    data) rec=accept
      upd="Needs a data approval first: the update cannot go through until the owner approves, in $WORK/approved.txt, the data it removes or changes. That is a separate decision after this one."
      body="Recommended: accept the skew. The app still builds and no data changes; the only cost is that grids may look unstyled until $mods is updated, and the screens check lists each page it touches. ${what}Updating it is not a quick fix: $upd Restoring the old widget is not recommended, because pages already saved with the new widget can then stop building. To accept, create $ack with the reason." ;;
    files) rec=update
      upd="Look at the local edits first: they are often only OS junk (.DS_Store), which does not need keeping. Then update the module with --force-ui <module> (stepupdate saves the edits it overwrites), or through a one-line plan (<content id> <version> <module>) with bin/stepupdate.sh."
      body="Recommended: update the kept module. ${what}Such edits are often only OS junk, and a field app was left with 23 unstyled grid pages by accepting the skew. $upd To accept the skew instead, create $ack with the reason." ;;
    javasrc) rec=accept
      upd="The local Java code edits are real logic and the update would overwrite them: update with --port-java <module> (it saves the old Java under .stepupdate/saved/<module> and prints a PORT-JAVA line per file), then port the listed Java files by hand."
      body="Recommended: accept the skew. ${what}Updating it means running the update with --port-java <module> and then porting the listed Java files by hand, which is real work. Until then grids may look unstyled, and the screens check lists each page it touches. To accept, create $ack with the reason." ;;
    model) rec=accept
      upd="The local model edits are real changes and the update refuses them: keep the module at the installed version, or run the update and port the edits by hand AFTER it. If stepupdate reports the edits are UI only (pages, layouts, snippets), --force-ui <module> is its remedy: it saves the edits and replays them after the update."
      body="Recommended: accept the skew. ${what}Updating it means running the update and then porting those edits to the new version by hand (or, if they are UI only, using --force-ui <module>), which is real work. Until then grids may look unstyled, and the screens check lists each page it touches. To accept, create $ack with the reason." ;;
    net) rec=update
      upd="Rerun the module update (--from the kept module): nothing refused it, the network failed."
      body="Recommended: update the kept module. ${what}Rerunning the update is the fix. To accept the skew instead, create $ack with the reason." ;;
    skip) rec=accept
      upd="Nothing refused it; take it off --skip and rerun the update."
      body="Recommended: accept the skew, since the owner left $mods out on purpose. ${what}If the grids matter more, take it off --skip and update. To accept, create $ack with the reason." ;;
    pre) rec=accept
      upd="Not possible here: Mendix 11 cannot import this package. The update belongs in plan-pre.txt, before the convert (steps/triage.md)."
      body="Recommended: accept the skew. ${what}The update belongs in plan-pre.txt, before the convert, so it cannot be done at this point. Until then grids may look unstyled, and the screens check lists each page it touches. To accept, create $ack with the reason." ;;
    old) rec=accept
      upd="Not possible: the target package cannot be imported here (it was made for an older Studio Pro), or take a later version of the module."
      body="Recommended: accept the skew. ${what}No update to this version can cure it (or take a later version of the module), and putting the old widget back can leave pages that no longer build. Grids may look unstyled, and the screens check lists each page it touches. To accept, create $ack with the reason." ;;
    *) rec=accept
      upd="The update repeats the step that was refused earlier, so the reason it was kept has to be settled first."
      body="Recommended: accept the skew. The app still builds and no data changes; grids may look unstyled until $mods is updated, and the screens check lists each page it touches. ${what}To accept, create $ack with the reason." ;;
  esac
  q="A module update replaced a widget whose styles stay with a kept module. What should we do?"
  nj_meta person "$q" "$rec" "update|Update the kept module|$upd" "restore|Put the old widget back|The old widget package returns; pages already saved with the new widget can then stop building." "accept|Accept the skew|The app builds and its data is untouched; grids may look unstyled until $mods is updated. Create $ack."
  nj_add 13 "Decision" "$body"
}

# step_keeps FILE: the modules step-keep.txt keeps. A later "-Module" line (a person chose the update after all) takes one off; the last line wins.
step_keeps() {
  awk 'NF && $1 !~ /^#/ { m = $1; off = sub(/^-/, "", m); if (!(m in keep)) o[++n] = m; keep[m] = !off } END { for (i = 1; i <= n; i++) if (keep[o[i]]) print o[i] }' "$1"
}
# build_owner check|build LOG: who a build stop waits for (bin/buildowner.py: the errors of LOG against the modules the update step held).
# Sets BO_OUT; nj_meta_build heads the stop's own error section, build_owner_ask adds a question per held module that blocks the build.
# A tool that did not run is "not known", never "nothing for you to answer" (11.18 field run, T7 and T12).
build_owner() {
  BO_OUT=$(python3 "$B/buildowner.py" --work "$WORK" --app "$APP" "--$1" "$2" 2>> "$LOG") && [ -n "$BO_OUT" ] ||
    BO_OUT=$'OWNER\tunsure\nAGENT\tyes\nNOTE\tThe check for modules that wait for a person did not run'
  case "$BO_OUT" in *$'\nRERUN\tupdate'*) NJ_FROM=update ;; esac   # the answer is read by the update step, not by the build
}
nj_meta_build() {
  local k v who=agent note=""
  while IFS=$'\t' read -r k v; do
    case "$k" in AGENT) [ "$v" = yes ] || who=info ;; NOTE) note=$v ;; esac
  done <<< "$BO_OUT"
  nj_meta "$who"
  [ -z "$note" ] || NJ_META="$NJ_META"$'\n'"unsure: $note"
}
nj_meta_signer() { NJ_META="$NJ_META"$'\n'"signer: person"; }   # decisions.py takes no agent's or unattended answer to this question
build_owner_ask() {
  local k v q="" r="" body="" opts=() ws=()
  while IFS=$'\t' read -r k v; do
    case "$k" in
      Q|END)
        if [ -n "$q" ]; then
          nj_meta person "$q" "$r" "${opts[@]}"; [ "${#ws[@]}" = 0 ] || nj_writes "${ws[@]}"
          nj_meta_signer; nj_add 10 "Decision" "${body%$'\n'}"
        fi
        q=$v; r=""; body=""; opts=(); ws=() ;;
      R) r=$v ;; O) opts+=("$v") ;; W) ws+=("$v") ;; B) body="$body$v"$'\n' ;;
    esac
  done <<< "$BO_OUT"$'\nEND\t'
}

# decisions.json (page + chat) -> the files the steps read; the cockpit page from the run's files. Neither can fail a step.
decisions_apply() {
  [ "$DRY" != 1 ] || return 0
  python3 "$B/decisions.py" apply --work "$WORK" >> "$WORK/logs/decisions.log" 2>&1 || true
}
brief_say() { # the brief at a stop and at the end of a run: one answer to "what do I do next?", same words as the cockpit's top
  [ "$DRY" != 1 ] || return 0
  printf '\n'; python3 "$B/brief.py" --work "$WORK" 2> /dev/null || true; printf '\n'
}
cockpit_regen() {
  [ "$DRY" != 1 ] || return 0
  python3 "$B/cockpitpage.py" --work "$WORK" --out "$WORK/COCKPIT.html" >> "$WORK/logs/decisions.log" 2>&1 || true
  # the page must not contradict the run (cold test WM1: ghost "Not approved yet" rows, a stop bar while running); a problem is
  # said in the step log and kept in cockpit-check.txt, never a failed step
  if ! python3 "$B/cockpitcheck.py" --work "$WORK" > "$WORK/cockpit-check.txt" 2>&1; then
    say "cockpit: the page contradicts the run, see $WORK/cockpit-check.txt"; sed 's/^/  /' "$WORK/cockpit-check.txt"
  fi
  # rung 2 also refreshes the cockpit of rung 1, so the run keeps one page from start to end
  [ -z "${UPG_COCKPIT_OUT:-}" ] || [ ! -f "$WORK/COCKPIT.html" ] || cp "$WORK/COCKPIT.html" "$UPG_COCKPIT_OUT" 2>/dev/null || true
  # UPG_COCKPIT_HISTORY=1 keeps every version of the page (a demo video shows the cockpit filling up), next to the one cockpit
  if [ "${UPG_COCKPIT_HISTORY:-0}" = 1 ] && [ -f "$WORK/COCKPIT.html" ]; then
    local h; h=$(dirname "${UPG_COCKPIT_OUT:-$WORK/COCKPIT.html}")/cockpit-history; mkdir -p "$h"
    cp "$WORK/COCKPIT.html" "$h/$(date +%Y%m%d-%H%M%S)-$(basename "$(dirname "$WORK/x")").html" 2>/dev/null || true
  fi
  cockpit_live
}
# The live cockpit: from triage on (also a stop in triage), the page is open in the browser and reloads itself when it changes. bin/cockpitserve.py serves
# COCKPIT-view.html next to the one cockpit; the page polls it, and each poll is a heartbeat in .cockpit-seen. After every step
# (and at a stop) the view is rewritten, and when no tab polled in the last UPG_COCKPIT_SEEN seconds (default 90: a background
# tab polls at least once a minute) the page is opened again. On by default where a desktop is (macOS, or Linux with a display);
# UPG_COCKPIT_OPEN=0 turns it off, =1 forces it; UPG_COCKPIT_OPENER replaces the open command (controls).
cockpit_live() {
  local d opener port up state
  [ "$DRY" != 1 ] && [ "${UPG_COCKPIT_OPEN:-auto}" != 0 ] || return 0
  # from triage on: after it, or when it stops for a decision (exactly when the owner should look)
  case "${STEP:-}" in ""|fetch) [ -f "$WORK/state/triage.done" ] || return 0 ;; esac
  opener=${UPG_COCKPIT_OPENER:-}
  if [ -z "$opener" ]; then
    if [ "$(uname -s)" = Darwin ] && command -v open > /dev/null; then opener=open
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open > /dev/null; then opener=xdg-open; fi
  fi
  d=$(dirname "${UPG_COCKPIT_OUT:-$WORK/COCKPIT.html}")
  # the server runs whether or not there is an opener (a headless host still has a cockpit to reach by URL: DV-4); only the
  # browser-open below needs one. cockpit-up.sh also writes .cockpit-work (the rung now running: /status reads its state/running
  # and step log) and the view, rewritten only when it differs, so the tab reloads on a change and not after every step.
  up=$(bash "$B/cloud/cockpit-up.sh" --work "$WORK" ${UPG_COCKPIT_OUT:+--out "$UPG_COCKPIT_OUT"} 2> /dev/null) || {
    say "cockpit: no cockpit is running: ${up#failed: }"; return 0; }
  state=${up% *}; port=${up#* }
  [ -n "$port" ] || return 0
  if [ -z "$opener" ]; then
    [ "$state" != started ] || say "cockpit: server up at http://127.0.0.1:$port/ (no browser opener here (open, xdg-open); open that URL yourself, or set UPG_COCKPIT_OPENER)"
    return 0
  fi
  if [ -f "$d/.cockpit-seen" ] && [ $(( $(date +%s) - $(python3 -c 'import os,sys; print(int(os.stat(sys.argv[1]).st_mtime))' "$d/.cockpit-seen") )) -lt "${UPG_COCKPIT_SEEN:-90}" ]; then
    return 0
  fi
  touch "$d/.cockpit-seen"   # the tab polls within seconds; until then the next step does not open a second one
  say "cockpit: server up at http://127.0.0.1:$port/ (opened in the browser; it reloads itself as the run goes)"
  $opener "http://127.0.0.1:$port/" > /dev/null 2>&1 || true
}

# ---- Postgres / apps ----
db_exists() { # db_exists NAME
  [ "$DRY" = 1 ] && return 1
  [ -n "$(docker exec "$PGC" psql -U mendix -tAc "SELECT 1 FROM pg_database WHERE datname='$1'" 2> /dev/null || true)" ]
}
fresh_name() { # fresh_name BASE: a database name no earlier snapshot, walk or probe used (ledger) and that does not exist
  local n=$1 i=1
  while db_exists "$n" || { [ -f "$WORK/db-ledger.txt" ] && grep -q "^$n " "$WORK/db-ledger.txt"; }; do i=$((i + 1)); n="${1}_r$i"; done
  echo "$n"
}
copy_db() { # AGO1: every copy lands on the container VM's disk; stop with the cause before Postgres runs out (exit 3, environment)
  if [ "$DRY" != 1 ]; then
    local out rc=0
    out=$("$B/diskcheck.sh" --pg "$PGC" --copy-of "$1") || rc=$?
    [ "$rc" = 0 ] || { echo "upgrade-pipeline.sh: step '$STEP': $out" >&2; exit 3; }
  fi
  must docker exec "$PGC" createdb -U mendix -T "$1" "$2"
}
# FR-6: --seed-from copies into the working database X. A rerun after an environment stop found X already there ("createdb:
# database already exists"). Only a copy this run made is dropped: seed_copy stamps it with the run folder (like the frozen
# one); an X without that stamp may be the person's, so it is refused with the name and the exact command, never dropped.
# a quote in the run path is doubled: it must not end the SQL string (q, not an inline pattern: bash 3.2 reads quotes in a quoted ${//} pattern differently)
db_stamp() { local q=\'; must docker exec "$PGC" psql -U mendix -qc "COMMENT ON DATABASE $1 IS 'upgrade-toolkit run ${RUNP//$q/$q$q}'"; }
seed_copy() { # seed_copy SRC DST
  local owner
  [ "$1" != "$2" ] || die4 "--seed-from $1 is the working database itself: give a different source database"
  if db_exists "$2"; then
    owner=$(docker exec "$PGC" psql -U mendix -tAc "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname='$2'" 2> /dev/null || true)
    if [ "$owner" = "upgrade-toolkit run $RUNP" ]; then
      note "dropping $2: the seed copy of $1 an earlier attempt of this run made (stamped with this run folder)"
      must docker exec "$PGC" dropdb -U mendix "$2"
    else
      die4 "database $2 already exists and this run did not stamp it, so it is not proven to be the toolkit's scratch copy of $1 (it may be yours). If it is a leftover, drop it and rerun: docker exec $PGC dropdb -U mendix $2   (or pick another name with --db)"
    fi
  fi
  copy_db "$1" "$2"; db_stamp "$2"
}
# TCL-8: a baseline that has not frozen yet starts on a FRESH working database X. A rerun after a failed seed or start
# (--from baseline) reused the half-seeded X: rows of the earlier seed stayed, so a changed seed setting (UPG_SEED_ARGS) had
# no effect until the database was dropped by hand. X is a throwaway by design: one this run stamped is dropped (--force: a
# leftover container of this run may still hold it) and made again, stamped. One without the stamp may be the person's or
# predate the stamp: kept and reused, said in the notes and on stderr with the drop command. Another run's X is refused.
run_db_fresh() {
  local owner
  if db_exists "$X"; then
    owner=$(docker exec "$PGC" psql -U mendix -tAc "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname='$X'" 2> /dev/null || true)
    if [ "$owner" = "upgrade-toolkit run $RUNP" ]; then
      note "dropping $X: the working database of an earlier baseline attempt of this run (never frozen); the seed starts again on a fresh one"
      must docker exec "$PGC" dropdb -U mendix --force "$X"
    elif [ -z "$owner" ]; then
      note "reusing $X: it exists without this run's stamp, so it is not dropped; rows of an earlier attempt stay and a changed seed setting does not reach them. For a clean baseline: docker exec $PGC dropdb -U mendix $X, then rerun"
      echo "upgrade-pipeline.sh: step '$STEP': reusing database $X (not stamped by this run, not dropped); for a clean baseline: docker exec $PGC dropdb -U mendix $X" >&2
      return 0
    else
      die4 "database $X already exists and belongs to another run ($owner; this run: $RUNP). Give this run its own name with --db upg_<name>, or drop that database if it is a leftover: docker exec $PGC dropdb -U mendix $X"
    fi
  fi
  must docker exec "$PGC" createdb -U mendix "$X"; db_stamp "$X"
}
mark_used() { must python3 "$B/snapshot.py" --ledger "$WORK/db-ledger.txt" --mark-used "$1" --use "$2"; }
psql_str() { echo "docker exec -i $PGC psql -U mendix -d $1"; }

# Where the walks and journeys sign in: env UPG_LOGIN_PATH, else the first line of $WORK/login-path.txt, else /login.html.
# An app whose login.html is an SSO redirect needs e.g. /login-with-mendixsso-button.html (seen on a 10.24 app).
login_path() { local p="${UPG_LOGIN_PATH:-}"; [ -n "$p" ] || p=$(head -n1 "$WORK/login-path.txt" 2> /dev/null || true); echo "${p:-/login.html}"; }
runenv() { # env words for runapp.py
  RUNENV=("WORKDIR=$WORK" "UPG_TOOLS=$UPG_TOOLS" "UPG_SESSION_TIMEOUT=30000" "PORT_OFF=$PORT_OFF")
  [ ! -d "$WORK/demo-files" ] || RUNENV+=("UPG_DATA_FILES=$WORK/demo-files")
  if [ -s "$WORK/env-values.json" ]; then RUNENV+=("CONST_OVERRIDES=$(cat "$WORK/env-values.json")"); fi
  # heal reruns: the apimock stand-in's and the NATS broker's constant overrides, merged under the person's env-values.json (theirs win)
  local src=()
  if [ -f "$WORK/state/heal-standin" ] && [ -s "$WORK/apimock/overrides.json" ]; then src+=("$WORK/apimock/overrides.json"); fi
  if { [ -f "$WORK/state/heal-nats" ] || nats_on; } && [ -s "$WORK/natsfixture/overrides.json" ]; then src+=("$WORK/natsfixture/overrides.json"); fi
  if [ "${#src[@]}" -gt 0 ]; then
    [ -s "$WORK/env-values.json" ] && src+=("$WORK/env-values.json")
    python3 -I -c '
import json, sys, os
ov = {}
for f in sys.argv[1:-1]:
    if os.path.isfile(f) and os.path.getsize(f):
        ov.update(json.load(open(f)))
json.dump(ov, open(sys.argv[-1], "w"), indent=1)' "${src[@]}" "$WORK/state/const-heal.json"
    RUNENV+=("CONST_OVERRIDES=$WORK/state/const-heal.json")
  fi
}
infra_rc() { # infra_rc RC NAME: runapp.py exit 3 is an environment fault (F21: a taken port), never a judgment
  [ "$1" != 3 ] || {
    # FR-6: say what the INFRA line says (which port, which container, the command), not only where to find it
    echo "upgrade-pipeline.sh: $2 could not start: environment fault: $(grep -h 'runapp: INFRA' "$LOG" 2> /dev/null | tail -n 1 | sed 's/^runapp: INFRA //') (log: $LOG)" >&2; exit 3; }
}
first_err() { # first_err FILE: the first CRITICAL line, else the first ERROR/Exception line (at most 200 characters), or nothing
  [ -s "$1" ] || return 0
  local l
  l=$(grep -a -m1 'CRITICAL' "$1" 2> /dev/null || true)
  [ -n "$l" ] || l=$(grep -a -m1 -E 'ERROR|Exception' "$1" 2> /dev/null || true)
  printf '%s\n' "$l" | cut -c1-200
}
app_up() { # app_up NAME MDA FULLVER DB  -> 0 started
  local rc=0 e n0=0
  runenv
  [ ! -f "$LOG" ] || n0=$(wc -l < "$LOG" | tr -d ' ')
  x env "${RUNENV[@]}" python3 "$B/runapp.py" start "$1" "$2" "$3" "$4" || rc=$?
  infra_rc "$rc" "$1"
  # a start that failed says why in the first line a person reads (lane B, DVS: exit 4 named only a log path).
  # Only when THIS start saved the runtime log: runapp.py prints one of these two markers into $LOG just when it does (save_log).
  if [ "$rc" != 0 ] && [ "$DRY" != 1 ] && [ -f "$LOG" ] &&
    tail -n +"$((n0 + 1))" "$LOG" | grep -aqE '^runapp: (NOT started;|admin API did not come up;)'; then
    e=$(first_err "$WORK/logs/runtime-$1.log")
    [ -z "$e" ] || echo "upgrade-pipeline.sh: $1 did not start; first error in $WORK/logs/runtime-$1.log: $e" >&2
  fi
  [ "$rc" != 0 ] || { APPS_UP+=("$1"); export UPG_RUNTIME_LOG_CMD="docker logs ${UPG_NAME:-mig}-$1"; }   # GF-17: smokewalk.js and run_journeys.py quote the home-microflow error from it
  return "$rc"
}
app_down() {
  runenv
  x env "${RUNENV[@]}" python3 "$B/runapp.py" stop "$1" || true
  local keep=() a
  for a in "${APPS_UP[@]:-}"; do [ -z "$a" ] || [ "$a" = "$1" ] || keep+=("$a"); done
  APPS_UP=("${keep[@]:-}")
}
# ---- step timing ($WORK/state/timing.tsv) ----
# One row per ATTEMPT of a step: step, start (UTC), end (UTC), exit code. Appended, never rewritten: a resumed or re-run step
# gets a new row. bin/runlog.py reads it: machine time = the sum of the rows; person wait = the gap after a row that stopped
# for a person (exit 10 to 15, NEEDS-JUDGMENT.md) until the pipeline next ran. A failure to write a row never fails the run.
TIMING_STEP=""; TIMING_START=""
now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }
timing_open() { # timing_open STEP
  [ "$DRY" != 1 ] || return 0
  TIMING_STEP=$1; TIMING_START=$(now_utc)
  # the running step for the cockpit ("Running now"): step, start (epoch), the pipeline's pid (a dead pid = not running)
  printf '%s\t%s\t%s\n' "$1" "$(date +%s)" "$$" > "$WORK/state/running" 2> /dev/null || true
}
timing_close() { # timing_close EXITCODE
  [ -n "$TIMING_STEP" ] || return 0
  rm -f "$WORK/state/running"
  local f="$WORK/state/timing.tsv" end
  end=$(now_utc)
  { [ -s "$f" ] || printf 'step\tstart_utc\tend_utc\texit\n' > "$f"; printf '%s\t%s\t%s\t%s\n' "$TIMING_STEP" "$TIMING_START" "$end" "$1" >> "$f"; } 2> /dev/null || true
  TIMING_STEP=""
}
# feedback (bin/feedback_report.py): every exit, a stop as much as a PASS, harvests what the run taught into
# $WORK/learnings/ and writes $WORK/FEEDBACK-REPORT.md: where it stopped, the drafts, and how to send them back (PR) or
# file a toolkit bug (issue). Rung 2 reports on the whole run folder. Never changes the exit code. UPG_HARVEST=0 skips the
# harvest; the report still comes. Before this, harvest.py ran only when someone remembered steps/report.md 3c (cold WM1).
# rung 2 localedits: modules rung 1 updated carry content id 0 in the MPR, so rung 2's localedits printed UNKNOWN ("give
# --cid Module=<id>") for each one and the run stopped for a hand-written localedits.args (cold CMM, 7 modules). The content
# ids are in rung 1's plan.txt: add a --cid=Module=ID line for each plan module the args file does not name yet.
# localedits_args FILE: the words of FILE, one per output line. A line is split into words, so `--cid Administration=23513`
# (the form steps/triage.md and the stop text show) reaches localedits.py as two arguments; `--cid=Administration=23513`
# (the form rung2_cids writes) stays one. Before: the whole line was one argv word and localedits.py exited 2 ("unrecognized
# arguments: --cid Administration=23513"), seen on a Marketplace sample (field run ERRH). Blank lines and lines starting with # (after indent) are skipped.
localedits_args() {
  local l w
  [ -f "$1" ] || return 0
  while IFS= read -r l || [ -n "$l" ]; do
    case "${l#"${l%%[![:space:]]*}"}" in ''|\#*) continue ;; esac
    IFS=$' \t\n' read -r -a w <<< "$l"; [ "${#w[@]}" -eq 0 ] || printf '%s\n' "${w[@]}"
  done < "$1"
}
rung2_cids() { # rung2_cids PLAN ARGSFILE
  [ -f "$1" ] || return 0
  local cid ver mod
  while read -r cid ver mod _; do
    case "$cid" in ''|\#*) continue ;; esac
    [[ "$cid" =~ ^[0-9]+$ ]] && [ "$cid" != 0 ] && [ -n "$mod" ] || continue
    grep -Eq -- "(^|[= ])$mod=" "$2" 2> /dev/null || printf -- '--cid=%s=%s\n' "$mod" "$cid" >> "$2"
  done < "$1"
}
# App code name: UPG_APP_CODE (UPG_APP_NAME is the older spelling), else the line in state/app-code of the rung 1 work
# folder (rung 2 shares it), else a neutral code from the .mpr file name, written there: app-<6 hex>, no name in it,
# so runlog and harvest never carry a customer name. Cold CMM: no code at all, harvest and the run log skipped.
app_code() {
  local c="${UPG_APP_CODE:-${UPG_APP_NAME:-}}" fw=$WORK m
  [ "$(basename "$WORK")" != rung2 ] || fw=$(dirname "$WORK")
  [ -n "$c" ] || c=$(cat "$WORK/state/app-code" "$fw/state/app-code" 2> /dev/null | head -n 1 || true)
  if [ -z "$c" ] && m=$(ls "${APP:-/nonexistent}"/*.mpr 2> /dev/null | head -n 1) && [ -n "$m" ]; then
    c="app-$(basename "$m" | shasum | cut -c1-6)"
    [ "${DRY:-0}" = 1 ] || { mkdir -p "$fw/state" && printf '%s\n' "$c" > "$fw/state/app-code"; }
  fi
  printf '%s' "$c"
}
feedback_finish() { # feedback_finish EXITCODE STEP
  [ "${DRY:-0}" != 1 ] && [ -d "${WORK:-}" ] || return 0
  local fw=$WORK app
  [ "$(basename "$WORK")" != rung2 ] || fw=$(dirname "$WORK")
  app=$(app_code)
  python3 -I "$B/feedback_report.py" --work "$fw" --exit "$1" --step "$2" --code "$app" \
    --source "${SOURCE:-}" --target "${TARGET:-}" 2>&1 | sed 's/^/  /' || true
}
cleanup() {
  local a rc=$? st=${TIMING_STEP:-${STEP:-}}
  # a kill ends here with status 0 while a step still runs: that step is stopped, not done (field run PR1118: "exit 0 at end of run")
  [ "$rc" != 0 ] || [ -z "${TIMING_STEP:-}" ] || rc=143
  [ "$rc" != 0 ] || st=""
  timing_close "$rc" || true   # the step that is stopping (exit 4, a judgment stop, an error) gets its row with its own exit code
  # exit 4 (a failed step) and exit 3 (an environment fault: disk full, docker down, mxcli pin) write no stop file: the page must still say
  # the run is not working (MTA: page "agent is working", brief "waiting"; exit 3 stopped the same way and left the last in-step page).
  # After timing_close, which ends "running". Exit 2 (usage) and a run with no work folder yet have no page to refresh.
  if [ "$rc" != 0 ] && [ "$rc" -lt 10 ] && [ "$rc" != 2 ] && [ -d "${WORK:-/nonexistent}/state" ] && [ ! -f "${WORK:-}/NEEDS-JUDGMENT.md" ] \
     && declare -F cockpit_regen > /dev/null; then
    # the exact command that resumes the failed step (rung 2 carries its env prefix and --work): the page and the brief quote it, so a
    # reader holding the ladder command is not sent to rerun rung 1; cockpitpage.failed_step ignores it unless the last timing row is this step
    printf '%s\t%s\n' "$st" "$(rerun_cmd)" > "$WORK/state/failed-rerun.txt" 2> /dev/null || true
    cockpit_regen || true
    # the brief at exit 4 too (issue 30: it was printed at judgment stops only, so a failed step ended on one error line and no "what next")
    [ "$rc" != 4 ] || ! declare -F brief_say > /dev/null || brief_say || true
  fi
  # run log (bin/runlog.py): a gate step that stops for judgment still leaves its row; the exit code stays the step's own
  if [ "${STEP:-}" = gate ] && [ "${DRY:-0}" != 1 ] && [ -z "${RUNLOG_DONE:-}" ]; then record_runlog || true; fi
  for a in "${APPS_UP[@]:-}"; do [ -z "$a" ] || { runenv; env "${RUNENV[@]}" python3 "$B/runapp.py" stop "$a" > /dev/null 2>&1 || true; }; done
  feedback_finish "$rc" "$st" || true
  # no `return "$rc"` here: under set -E a non-zero return from the EXIT trap fires the ERR trap and turns every stop into exit 4.
  # bash 4.4+ (refused below that, GF-8) keeps the run's exit status itself.
}
trap cleanup EXIT

# BT-10: a full disk reads as an app defect ("An error occurred while creating the deployment package"). Check before the
# heavy steps (exit 3, environment fault) and name the cause when a build fails. Threshold: UPG_MIN_FREE_MB (default 2000).
disk_gate() { # disk_gate STEP: stop before a heavy step when the disk is nearly full
  [ "$DRY" = 1 ] && return 0
  local out rc=0
  out=$("$B/diskcheck.sh" --need-mb "${UPG_MIN_FREE_MB:-2000}" "$WORK") || rc=$?
  [ "$rc" = 0 ] || { echo "upgrade-pipeline.sh: step '$1': $out" >&2; exit 3; }
}
disk_cause() { # disk_cause [LOG]: after a failed build, a judgment item that names a full disk first (nothing when the disk is fine)
  [ "$DRY" = 1 ] && return 0
  local out rc=0
  out=$("$B/diskcheck.sh" --need-mb 300 --log "${1:-$LOG}" "$WORK") || rc=$?
  [ "$rc" = 0 ] || { nj_meta person "The disk is full, so the step cannot go on. This is the machine, not the app. What should we do?" "none:Only you know what else lives on this disk, so the toolkit cannot say what to delete." "free|Free space on this disk, then rerun|Finished run folders, tools of finished runs, docker prune; the step is retried from here." "move|Run on a disk with 4 GB or more free|Point the run folder at it and rerun."; nj_add 10 "DISK FULL, not an app defect" "$out"; }
}

# ---- toolset / project helpers ----
mxw() { if [ "$(major "$1")" -le 9 ]; then echo "$B/mx9.sh"; else echo "$B/mx10.sh"; fi; }
heavy() { # heavy LABEL VER tool args...: a mx/mxbuild call under the heavy lock (steps/repair.md)
  local label=$1 ver=$2; shift 2
  "$B/heavy-lock.sh" "$label" "$(mxw "$ver")" "$ver" "$@"
}
ham_on() { [ "${UPG_CLI:-mxcli}" = ham ]; }
# ham_none stands before a repair starts, never inside one: x() sends a repair's output to the log, and a repair may have written already
ham_bin() { local b=${MENDIX_BIN:-$(command -v mendix 2> /dev/null || true)}; echo "${b:-$HOME/.local/bin/mendix}"; }   # as bin/ham.sh finds it
ham_none() { # ham_none WHAT: called before mxcli would run. With UPG_CLI=ham: WHAT has no HAM version yet, say so and stop (exit 3), never mxcli instead
  ham_on || return 0
  if [ "$DRY" = 1 ]; then say "+ STOP here with UPG_CLI=ham: no HAM version yet of: $1"; return 0; fi
  echo "upgrade-pipeline.sh: STOP in step '$STEP' (exit 3): UPG_CLI=ham, and the toolkit has no HAM version yet of: $1. mxcli was not used instead. To let mxcli do it, rerun with UPG_CLI=mxcli." >&2
  note "UPG_CLI=ham: stopped, no HAM version yet of: $1"
  exit 3
}
mxcli_run() { if [ -n "${MXCLI:-}" ] && [ -x "$MXCLI" ]; then "$MXCLI" "$@"; else "$B/mxcli-container.sh" "$@"; fi; }
# GM-8 / NR2-7: the original is a git ARCHIVE of the .mpr and its mprcontents/, never `git show rev:App.mpr`: on an MPR v2 app the bare
# .mpr has no units, and impact_map, crosscalls --own, action_inventory and journey_scope would read nothing. mprcontents/ lands
# beside original.mpr ($WORK/mprcontents), where mprmodel.py looks for it.
write_original() { # write_original REV
  local rev=$1 base tmp paths
  base=$(basename "$MPR"); tmp="$WORK/.original.tmp"
  rm -rf "$tmp" "$WORK/mprcontents"; mkdir -p "$tmp"
  paths=("$base"); [ -z "$(git_app ls-tree "$rev" -- mprcontents 2> /dev/null)" ] || paths+=(mprcontents)
  git_app archive "$rev" -- "${paths[@]}" | tar -x -C "$tmp" || { rm -rf "$tmp"; return 1; }
  [ ! -d "$tmp/mprcontents" ] || mv "$tmp/mprcontents" "$WORK/mprcontents"
  mv -f "$tmp/$base" "$WORK/original.mpr"; rm -rf "$tmp"
}
# GF-9: .git is a FILE in a git worktree, so `[ -d .git ]` was false there and the pipeline ran git init. The app has its own git when
# its repo's top level is the app folder itself (a plain subfolder of a bigger repo still gets its own, as before).
app_has_own_git() {
  local top; top=$(git -C "$APP" rev-parse --show-toplevel 2> /dev/null) || return 1
  [ "$(cd "$top" && pwd -P)" = "$(cd "$APP" && pwd -P)" ]
}
# GF-28 / GF-33: "original" is the newest commit the pipeline itself made with subject `original` or `original: ...`, never the repo's
# first commit (an app with history: that is years old). Prints nothing when there is none.
original_rev() { git_app log --format='%H %s' 2> /dev/null | awk '{h=$1; sub(/^[^ ]+ ?/, "")} !f && ($0 == "original" || $0 ~ /^original: /) {f=1; r=h} END {if (f) print r}'; }   # reads the whole log: an early exit would SIGPIPE git under pipefail
git_app() { git -C "$APP" -c user.name="upgrade-pipeline" -c user.email="upgrade-pipeline@localhost" "$@"; }
# The step scripts (stepupdate.sh, convertpre.py, jardedupe.py, ...) commit with plain git: on a machine with no git identity
# that failed ("Author identity unknown", cold CMM: stepupdate post-convert, exit 4). They get the pipeline's identity then.
git_identity() {
  [ -z "$(git config user.email 2> /dev/null || true)" ] || return 0
  export GIT_AUTHOR_NAME="${GIT_AUTHOR_NAME:-upgrade-pipeline}" GIT_AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-upgrade-pipeline@localhost}"
  export GIT_COMMITTER_NAME="${GIT_COMMITTER_NAME:-upgrade-pipeline}" GIT_COMMITTER_EMAIL="${GIT_COMMITTER_EMAIL:-upgrade-pipeline@localhost}"
}
git_identity
# The pipeline names its containers ${UPG_NAME:-mig}-<name> but did not export the name: runapp.py, with UPG_NAME unset, then
# REFUSED to stop mig-oldjp because another run's cmm-oldjp existed (FM-9 guard), and newjp found port 8080 taken (cold WM1
# journeys, next to cold CMM). Exported, every tool it calls uses the same prefix it does.
export UPG_NAME="${UPG_NAME:-mig}"
ensure_gitignore() {
  local f="$APP/.gitignore" l
  for l in '.claude/' '.mxcli/' '.stepupdate/' 'deployment/'; do
    grep -qxF "$l" "$f" 2> /dev/null || printf '%s\n' "$l" >> "$f"
  done
}
commit_app() { # commit_app "subject" KIND RULE: commit all changes in the app repo when there are any. Every toolkit commit
  # carries the trailers Changed-By: toolkit and Upgrade-Change: KIND RULE (trust.md section 3; bin/changelog.py reads them), and
  # Upgrade-Step: S-n when the step records know a step for that kind (steps.py trailer; UPG_STEPS_WORK is the work folder, exported below)
  [ "$DRY" = 1 ] && { say "+ git -C $APP commit -am '$1' (Upgrade-Change: $2 $3)"; return 0; }
  storage_ok "commit '$1'" || return 1   # GF-42: never commit a storage-format change (undone; the caller decides, convert stops)
  # callers run commit_app under `||`, which switches errexit and the ERR trap off in here: a real git failure must die by hand,
  # so that `return 1` above means a storage refusal and nothing else
  git_app add -A > /dev/null || die4 "git add failed for '$1' (not a storage refusal), see $LOG"
  git_app diff --cached --quiet && return 0
  git_app commit -q -m "$1" -m "$(printf 'Changed-By: toolkit\nUpgrade-Change: %s %s' "$2" "$3"; t=$(python3 "$B/steps.py" trailer --kind "$2" 2> /dev/null); [ -z "$t" ] || printf '\n%s' "$t")" >> "$LOG" 2>&1 || die4 "git commit '$1' failed (not a storage refusal), see $LOG"
  bash "$B/mxnote.sh" write --app "$APP" >> "$LOG" 2>&1 || true   # #212: the Studio Pro version note the portal reads (the project's own version: source before the convert, target from it on)
}
resolve_app() {
  if [ -f "$WORK/state/app-dir" ]; then APP=$(cat "$WORK/state/app-dir")
  elif [ -n "$APP_DIR_ARG" ]; then APP=$(cd "$APP_DIR_ARG" && pwd)
  else APP="$RUN/app"; fi
  MPR=""
  if [ -d "$APP" ]; then
    local list=() f
    for f in "$APP"/*.mpr; do [ -e "$f" ] && list+=("$f"); done
    [ "${#list[@]}" -ne 1 ] || MPR=${list[0]}
    [ "${#list[@]}" -le 1 ] || die4 "more than one .mpr in $APP: ${list[*]}"
  fi
  [ -n "$MPR" ] || MPR="$APP/<app>.mpr"
}
project_version() { python3 "$B/mxversion.py" "$1" 2> /dev/null || true; }
open_errors() { # open_errors CHECKLOG -> number of errors
  local n
  n=$(grep -oE 'The app contains: *[0-9]+ errors' "$1" 2> /dev/null | grep -oE '[0-9]+' | head -n 1 || true)
  [ -n "$n" ] || n=$(grep -c '^\[error\]' "$1" 2> /dev/null || true)
  echo "${n:-0}"
}
roles_of_plan() { # roles_of_plan plan.json -> comma list of the non-guest roles of the smoke-walk plan
  python3 -I -c '
import json, sys
p = json.load(open(sys.argv[1]))
print(",".join(r["role"] for r in p.get("roles", []) if r.get("role") and r["role"] != p.get("guest_role")))' "$1"
}
write_users() { # write_users ROLES out.json: {"<Role>": {"user": "smoke_<role>", "pass": PW}}
  python3 -I -c '
import json, sys
roles, out, pw = sys.argv[1], sys.argv[2], sys.argv[3]
json.dump({r: {"user": "smoke_" + r.lower(), "pass": pw} for r in roles.split(",") if r}, open(out, "w"), indent=1)' "$1" "$2" "$SMOKE_PW"
}
# UPG_SMOKE_MICROFLOWS (header); the after walk also follows the baseline: a baseline that ran microflow steps compared
# with a walk that skipped them gave 4 false REGRESSIONs on WM1 (rerun 7, env not set on the rerun)
smoke_mf() {
  [ "${UPG_SMOKE_MICROFLOWS:-}" != 0 ] || return 0
  if [ "${UPG_SMOKE_MICROFLOWS:-}" = 1 ] || grep -q '"landed": *"microflow ran"' "$WORK/smoke-before.json" 2> /dev/null ||
    grep -q '"kind": *"microflow"' "$WORK/plan.json" 2> /dev/null; then echo --microflows; fi
}
# GF-17: the user entity the smoke users are made as. UPG_SMOKE_ENTITY (Module.Entity) wins, else the first line of
# $WORK/smoke-entity.txt; neither -> smoke_users.py reads the model itself (Account specialization, else the System.User
# specialization with rows). Printed as `--entity X` for word splitting: smoke_users.py refuses anything but Module.Entity.
smoke_entity_args() {
  local e=${UPG_SMOKE_ENTITY:-}
  [ -n "$e" ] || e=$(head -n1 "$WORK/smoke-entity.txt" 2> /dev/null | tr -d ' \r\t') || true
  [ -z "$e" ] || { echo "--entity $e"; return 0; }
  # T37: nothing chosen: per role, the entity the app's workflows look for (read once from the original model, so old and new get the same users)
  # a run whose old app was walked before this existed keeps its users: only basewalk, which walks the old app again, starts it on such a run
  [ -f "$WORK/smoke-targets.txt" ] || [ ! -f "$WORK/original.mpr" ] || { [ "${STEP:-}" != basewalk ] && [ -f "$WORK/smoke-before.json" ]; } || python3 "$B/workflowusers.py" "$WORK/original.mpr" > "$WORK/smoke-targets.txt" 2>> "${LOG:-/dev/stderr}" || rm -f "$WORK/smoke-targets.txt"
  e=$(head -n1 "$WORK/smoke-targets.txt" 2> /dev/null) || true
  [ -z "$e" ] || echo "--targets $e"
}
# GF-21: the roles that get a smoke user are the roles of the smoke-walk plan AND the roles the impact map makes journeys
# for (roles_all PLAN IMPACT): two sources gave "no test user for this role" for the ones only the impact map knew.
roles_all() {
  python3 -I -c '
import json, sys, os
p = json.load(open(sys.argv[1])); out = [r["role"] for r in p.get("roles", []) if r.get("role") and r["role"] != p.get("guest_role")]
guest = p.get("guest_role")
if len(sys.argv) > 2 and os.path.isfile(sys.argv[2]):
    m = json.load(open(sys.argv[2])); guest = guest or (m.get("user_roles") or {}).get("guest")
    for r in (m.get("roles") or {}):
        if r and r != guest and r not in out: out.append(r)
print(",".join(out))' "$1" "${2:-}"
}
user_args() { # user_args ROLES -> sets UARGS for smokewalk.js
  UARGS=(); local r
  IFS=',' read -ra _rl <<< "$1"
  for r in "${_rl[@]}"; do [ -z "$r" ] || UARGS+=(--user "$r=smoke_${r,,}:$SMOKE_PW"); done
}
mda_old() { if [ -n "$OLD_MDA" ]; then echo "$OLD_MDA"; else echo "$WORK/old-$SOURCE.mda"; fi; }
mda_new() { echo "$WORK/new-$TARGET.mda"; }

# DB names: <X> working, <X>_frozen never started. Cold CMM (2026-11-17): every run folder named "run" (the README's own
# example) got upg_run_*, and a second app's baseline reused the first app's frozen database without a word. The default
# name carries a hash of the run folder and is kept in $WORK/state/db-prefix; a run whose db-ledger.txt predates that keeps
# its old name. The frozen database carries its run folder as a comment (frozen_owner), checked before every reuse.
RUNP=$(cd "$RUN" 2> /dev/null && pwd -P || echo "$RUN")
if [ -n "$DB_ARG" ]; then X=$DB_ARG
elif [ -s "$WORK/state/db-prefix" ]; then X=$(head -n1 "$WORK/state/db-prefix")
else
  X="upg_$(basename "$RUN" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9_\n' '_' | cut -c1-24)"
  [ -f "$WORK/db-ledger.txt" ] || X="${X}_$(printf '%s' "$RUNP" | cksum | awk '{printf "%06x", $1 % 16777216}')"
fi
X_FROZEN="${X}_frozen"
[[ "$X" =~ ^[a-z0-9_]+$ ]] || usage_die "database name '$X' must be lower case letters, digits, underscore (use --db)"
# An explicit --db replaces the kept name: a later --from without --db must not drop back to the old database (cold
# CMM: rerun --from baseline --db upg_cmm_demo, then a resume without --db would have run update on upg_run_*).
[ "$DRY" = 1 ] || { [ -s "$WORK/state/db-prefix" ] && [ "$(head -n1 "$WORK/state/db-prefix")" = "$X" ]; } ||
  { mkdir -p "$WORK/state" && echo "$X" > "$WORK/state/db-prefix"; }
# same doubling as db_stamp; the owner reads below compare the UNdoubled string Postgres stores
frozen_stamp() { local q=\'; must docker exec "$PGC" psql -U mendix -qc "COMMENT ON DATABASE $X_FROZEN IS 'upgrade-toolkit run ${RUNP//$q/$q$q}'"; }
frozen_owner() { # refuse a frozen database that another run made: its comment names another run folder, or it has none and
  # this run's ledger never used a copy of it (a run from before the stamp adopts its own one here)
  local own
  own=$(docker exec "$PGC" psql -U mendix -tAc "SELECT coalesce(shobj_description(oid, 'pg_database'), '') FROM pg_database WHERE datname='$X_FROZEN'" 2> /dev/null || true)
  [ "$own" != "upgrade-toolkit run $RUNP" ] || return 0
  if [ -z "$own" ] && grep -q "^${X}_" "$WORK/db-ledger.txt" 2> /dev/null; then frozen_stamp; return 0; fi
  die4 "frozen database $X_FROZEN exists but this run did not make it (${own:-no owner stamp}; this run: $RUNP). Another app's data would be the baseline: give this run its own name with --db upg_<name>, or drop that database if it is yours."
}

preflight() {
  local t
  # BT-8: `--only propose` reads triage outputs only: no toolset, runtime or mxcli is needed, so none is demanded (a worker
  # who had deleted the 300 MB source runtime to make disk room could not regenerate PROPOSAL.md)
  local toolfree=0
  [ "$ONLY" != propose ] || toolfree=1
  for t in docker zsh git python3 node; do [ "$toolfree" = 1 ] && [ "$t" = docker ] && continue; need_tool "$t"; done
  [ -z "$APP_ZIP" ] || need_tool unzip
  # GF-34: a hung `docker info` (a Docker CLI plugin that never answers) stalled a run 22 minutes with an empty log. Say what is waited on,
  # bound the probe (UPG_DOCKER_PROBE_SECS, default 30), and name the likely cause when it times out.
  if [ "$DRY" != 1 ] && [ "$toolfree" = 0 ]; then
    say "waiting on: docker info (at most ${UPG_DOCKER_PROBE_SECS:-30} s)"
    local drc=0; bash "$B/bounded.sh" "${UPG_DOCKER_PROBE_SECS:-30}" docker info > /dev/null 2>&1 || drc=$?
    [ "$drc" != 124 ] || { echo "upgrade-pipeline.sh: 'docker info' did not answer in ${UPG_DOCKER_PROBE_SECS:-30} s: the docker CLI hangs. A Docker CLI plugin is the usual cause: try DOCKER_CONFIG=<a folder without cli-plugins> (mkdir -p ~/.docker-bare && DOCKER_CONFIG=~/.docker-bare), or restart Docker Desktop, then rerun" >&2; exit 3; }
    [ "$drc" = 0 ] || { echo "upgrade-pipeline.sh: docker daemon not running (setup.sh step docker); after a container restart run bin/cloud/resume.sh <run folder>, which restarts dockerd and the cockpit server and relaunches the pipeline" >&2; exit 3; }
  fi
  [ "$toolfree" = 0 ] || return 0
  need_path "$UPG_TOOLS/mxbuild-$SOURCE" "source mxbuild toolset"
  need_path "$UPG_TOOLS/mxbuild-$TARGET" "target mxbuild toolset"
  local v
  for v in "$SOURCE" "$TARGET" ${TARGET2:+"$TARGET2"}; do
    [ "$DRY" = 1 ] && continue
    ls -d "$UPG_TOOLS/runtime-$v" "$UPG_TOOLS/runtime-${v%.*}" > /dev/null 2>&1 || need_path "$UPG_TOOLS/runtime-$v" "runtime $v"
  done
  [ -z "$TARGET2" ] || need_path "$UPG_TOOLS/mxbuild-$TARGET2" "rung 2 mxbuild toolset"
  if ham_on; then need_path "$(ham_bin)" "Mendix CLI (UPG_CLI=ham: MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)"
  elif [ -z "${MXCLI:-}" ] || [ ! -x "${MXCLI:-}" ]; then need_path "$UPG_TOOLS/mxcli-linux" "mxcli (MXCLI in env.sh, or tools/mxcli-linux)"; fi
  [ -x "$B/heavy-lock.sh" ] || need_path "$B/heavy-lock.sh(+x)" "toolkit scripts"
}

# =====================================================================================================
# Steps
# =====================================================================================================

# fetch: unpack, put the project under git, record the original MPR. Script: unzip, git, mxversion.py
step_fetch() {
  if [ -n "$APP_ZIP" ]; then
    APP="$RUN/app"
    if [ -z "$(ls -A "$APP" 2> /dev/null || true)" ]; then
      must mkdir -p "$APP"
      # BT-9: a package may ship the build output deployment/ next to the .mpr (DOCGEN: 858 MB). mxbuild writes it again and
      # ensure_gitignore ignores it, so it is not unpacked; the zip itself is untouched. Only the folder beside the .mpr.
      local mprpath dpre="" listing
      # the listing is read once: `unzip -Z1 | grep -q` under pipefail failed whenever grep quit first (SIGPIPE), and then
      # deployment/ was unpacked after all (bt9-fetch-* controls, 1 run in 3)
      listing=$(unzip -Z1 "$APP_ZIP" 2> /dev/null || true)
      mprpath=$(printf '%s\n' "$listing" | grep -E '\.mpr$' | awk -F/ '{print NF, $0}' | sort -n | head -n 1 | cut -d' ' -f2- || true)
      case "$mprpath" in */*) dpre="${mprpath%/*}/" ;; esac
      if [ "$DRY" != 1 ] && grep -q "^${dpre}deployment/." <<< "$listing"; then
        must unzip -q -o "$APP_ZIP" -d "$APP" -x "${dpre}deployment/*"
        note "fetch: the package ships a deployment/ folder (build output); not unpacked, mxbuild writes it again (BT-9)"
      else
        must unzip -q -o "$APP_ZIP" -d "$APP"
      fi
    fi
    # a zip with one top folder: the project is the folder that holds the .mpr
    if [ "$DRY" != 1 ] && ! ls "$APP"/*.mpr > /dev/null 2>&1; then
      local sub
      sub=$(find "$APP" -mindepth 2 -maxdepth 2 -name '*.mpr' -print -quit)
      sub=${sub%/*}
      [ -n "$sub" ] || die4 "no .mpr found in $APP_ZIP"
      APP=$sub
    fi
  else
    APP=$(cd "$APP_DIR_ARG" && pwd)
  fi
  [ "$DRY" = 1 ] || printf '%s\n' "$APP" > "$WORK/state/app-dir"
  resolve_app
  if [ "$DRY" != 1 ] && ! app_has_own_git; then
    must git -C "$APP" init -q
    ensure_gitignore
    must python3 "$B/buildout.py" exclude "$APP"   # DV-6: before ANY git add -A, so .classpath/.project/*.launch are never committed
    git_app add -A > /dev/null
    git_app commit -q -m "original" -m "$(printf 'Changed-By: toolkit\nUpgrade-Change: config run-start')" >> "$LOG" 2>&1
    mkdir -p "$WORK/state"; git_app rev-parse HEAD > "$WORK/state/original-rev" 2> /dev/null || rm -f "$WORK/state/original-rev"   # a fresh repo: an older run's hash must not survive
  elif [ "$DRY" != 1 ]; then
    local gi_before; gi_before=$(git_app status --porcelain -- .gitignore)   # FR-1: the person's own .gitignore change, if any, is seen BEFORE we touch it
    ensure_gitignore
    must python3 "$B/buildout.py" exclude "$APP"   # DV-6: before the commit_app calls below (git add -A)
    # FR-1: an app that already has its own git and a tracked .gitignore got the tool folders appended above, and the clean-tree
    # check below then refused the run at the very first step ("has uncommitted changes") over a file the toolkit itself had
    # just edited. Commit that one path (never `add -A`: the person's own changes are not ours to commit).
    # Only when .gitignore was clean before: a .gitignore the person had already changed stays uncommitted and the check below reports it.
    if [ -z "$gi_before" ] && [ -n "$(git_app status --porcelain -- .gitignore)" ]; then
      git_app add -- .gitignore > /dev/null
      git_app commit -q -m "toolkit: ignore tool folders" -m "$(printf 'Changed-By: toolkit\nUpgrade-Change: config gitignore-tool-folders')" -- .gitignore >> "$LOG" 2>&1 || true
    fi
    if [ -n "$OLD_MDA" ]; then commit_app "rung start $SOURCE" config rung-start || die4 "the rung-start commit was refused (storage format changed); undone, see $LOG"; fi
    [ -z "$(git_app status --porcelain)" ] || die4 "$APP has uncommitted changes: commit or discard them first (steps/baseline.md needs a clean tree)"
    # heldreplays.py: where this rung starts (commit_app above commits only when there is something to commit); a rerun of the rung keeps it
    if [ -z "$OLD_MDA" ]; then rm -f "$WORK/state/rung-start-rev"
    elif ! git_app merge-base --is-ancestor "$(cat "$WORK/state/rung-start-rev" 2> /dev/null || echo none)" HEAD 2> /dev/null; then
      mkdir -p "$WORK/state"; git_app rev-parse HEAD > "$WORK/state/rung-start-rev"
    fi
    # GF-28: an app with its own history gets an empty "original" commit at the run start, so original.mpr is the model this run
    # started from and never the repo's first commit. Not on a rung run (the rung start commit is the mark). The hash goes to
    # $WORK/state/original-rev: a rerun of this run reuses it, a fresh run makes its own marker and never an older pushed one.
    if [ -z "$OLD_MDA" ]; then
      mkdir -p "$WORK/state"
      orig_rev=$(cat "$WORK/state/original-rev" 2> /dev/null || true)
      if [ -z "$orig_rev" ] || ! git_app cat-file -e "$orig_rev^{commit}" 2> /dev/null; then
        git_app commit -q --allow-empty -m "original" -m "$(printf 'Changed-By: toolkit\nUpgrade-Change: config run-start')" >> "$LOG" 2>&1 || true
        orig_rev=$(git_app rev-parse HEAD 2> /dev/null || true)
        [ -z "$orig_rev" ] || { printf '%s\n' "$orig_rev" > "$WORK/state/original-rev"; note "ASSUMED: added an empty 'original' commit to the app's branch to mark the run start (original.mpr is read from it); drop it with git rebase/reset when the branch is not meant to carry it"; }
      fi
    fi
  else say "+ git init + commit original (when $APP has no .git)"; fi
  if [ "$DRY" != 1 ]; then
    local rev
    if [ -n "$OLD_MDA" ]; then rev=HEAD; else rev=$(cat "$WORK/state/original-rev" 2> /dev/null || true); { [ -n "$rev" ] && git_app cat-file -e "$rev^{commit}" 2> /dev/null; } || rev=$(original_rev); [ -n "$rev" ] || rev=HEAD; fi
    write_original "$rev" || die4 "could not write $WORK/original.mpr from $rev (git archive failed)"
    local v
    v=$(project_version "$APP")
    if [[ "$v" != *"$SOURCE"* ]]; then
      echo "upgrade-pipeline.sh: the project is version '${v:-unknown}', not --source $SOURCE" >&2
      # FR-4: say which toolset to fetch: the app's own full version, then rerun with --source of it
      [ -z "$v" ] || echo "  fetch the mxbuild and runtime toolset of exactly $v, then rerun with --source $v:  bash $B/cloud/setup.sh --run-dir $RUN --source $v --target $TARGET${TARGET2:+ --target2 $TARGET2} --only toolsets,mxlinks" >&2
      exit 2
    fi
    if [ -n "$(find "$APP" -maxdepth 2 \( -name 'data-snapshot.zip' -o -name '*.script' \) -print -quit)" ]; then
      todo_hsql_replay
    fi
  fi
}

# Demo data inside the package (HSQLDB data-snapshot.zip): baseline replays it into Postgres with seed_snapshot.py
# (seed_demo). A package with only loose *.script files has no route yet: those runs get seed_pg.py rows.
todo_hsql_replay() {
  if [ -n "$(demo_snapshot)" ]; then say "        hsql demo data present: baseline loads it (seed_snapshot.py)"; return 0; fi
  note "TODO todo_hsql_replay: the package carries HSQLDB *.script data but no data-snapshot.zip; it was NOT replayed, the data baseline uses seed_pg.py rows"
  say "TODO    hsql data present, not replayed (see $WORK/state/notes.txt)"
}
demo_snapshot() { [ -n "${APP:-}" ] && find "$APP" -maxdepth 2 -name 'data-snapshot.zip' -print -quit 2> /dev/null || true; }
# seed_demo: load the package's demo rows into $X (the old app made the schema). 1 = no snapshot or nothing loaded:
# the caller seeds synthetic rows. The file contents go to $WORK/demo-files, which runapp.py copies into every start.
# AGO1: the synthetic seed ran without --mpr, so every enum column stayed NULL (167 in the field) and pages that read an
# enum broke on the baseline (T6R-13: seed_pg.py fills an enum with its first value only when it can read the model).
seed_synthetic() {
  local mp=()
  if [ -f "$WORK/original.mpr" ]; then mp=(--mpr "$WORK/original.mpr"); elif [ -f "${MPR:-}" ]; then mp=(--mpr "$MPR"); fi
  [ ${#mp[@]} -gt 0 ] || note "seed_pg.py without --mpr: no model file found, enum columns stay NULL"
  # TCL-7: the pipeline had no way to pass seeder options (--skip-module M, --seed-module M, --per-entity-override E=N):
  # UPG_SEED_ARGS is word-split onto the seed_pg.py line, and named in the notes
  local extra=(); [ -z "${UPG_SEED_ARGS:-}" ] || { read -r -a extra <<< "$UPG_SEED_ARGS"; note "seed_pg.py with UPG_SEED_ARGS: $UPG_SEED_ARGS"; }
  must python3 "$B/seed_pg.py" --psql "$(psql_str "$X")" --per-entity 5 ${mp[@]+"${mp[@]}"} ${extra[@]+"${extra[@]}"}
}
seed_demo() {
  local snap rc=0
  snap=$(demo_snapshot); [ -n "$snap" ] || return 1
  xo "$WORK/logs/seed-snapshot.txt" python3 "$B/seed_snapshot.py" "$snap" --psql "$(psql_str "$X")" || rc=$?
  if [ "$rc" != 0 ] && ! grep -q 'the load was applied' "$WORK/logs/seed-snapshot.txt" 2> /dev/null; then
    note "demo data NOT loaded (seed_snapshot.py exit $rc, UNMAPPED in logs/seed-snapshot.txt): synthetic seed_pg.py rows instead"
    return 1
  fi
  # STOR: a snapshot whose app tables are all empty ("applied: 0 rows") loaded nothing: the frozen database then held only System rows
  # and the baseline diff stopped as vacuous. Same as "nothing loaded": the caller seeds synthetic rows.
  if grep -q '^applied: 0 rows in ' "$WORK/logs/seed-snapshot.txt" 2> /dev/null; then
    note "demo data NOT loaded (the snapshot holds no rows for the app's tables, logs/seed-snapshot.txt): synthetic seed_pg.py rows instead"
    return 1
  fi
  [ "$rc" = 0 ] || note "demo data loaded, but some table counts differ (logs/seed-snapshot.txt)"
  [ "$DRY" = 1 ] || { rm -rf "$WORK/demo-files"; mkdir -p "$WORK/demo-files"
    unzip -qo "$snap" 'data/files/*' -d "$WORK/demo-files/x" 2> /dev/null && mv "$WORK/demo-files/x/data/files"/* "$WORK/demo-files/" 2> /dev/null; rm -rf "$WORK/demo-files/x"; }
  note "demo data loaded from $(basename "$snap") ($(grep -o 'applied: [0-9]* rows in [0-9]* tables' "$WORK/logs/seed-snapshot.txt" 2> /dev/null || echo 'counts in logs/seed-snapshot.txt'))"
  return 0
}

# GM-38: the two facts that close a Java removal row on "target build green, symbols gone from the final javasource".
# Prints "--final-dir DIR --build-log LOG", one word per line, only when this run's target build log ($WORK/build-$TARGET.log, written by
# step_build for this $WORK and $TARGET) AND the project folder it built ($MPR's folder, the run's $APP) both exist; otherwise
# nothing, and release_impact.py is called as before a build. Same-run is not proved here: release_impact.py refuses a log
# older than the newest .java or .mpr of the folder (a rerun after the app was rewound reads as "not the build of that tree").
ri_build_args() {
  local log="$WORK/build-$TARGET.log"
  [ -f "$log" ] && [ -f "$MPR" ] || return 0
  printf '%s\n' --final-dir "$(dirname "$MPR")" --build-log "$log"
}
# GM-38: right after a green target build, close the open java-actions removal rows of the EXISTING release-impact.md whose
# symbols are gone from the final javasource (release_impact.py --close-proved: same rule and staleness check as --auto
# --final-dir, no facts, brain or rows regenerated, no entry replaced, no other triage output touched). Same conditions as
# ri_build_args (this run's log and project folder exist). Never fails the step: a failure warns, the rows stay open.
close_proved_rows() {
  [ "$DRY" != 1 ] && [ -f "$WORK/release-impact.md" ] || return 0
  local args=() rib rc=0
  while IFS= read -r rib; do args+=("$rib"); done < <(ri_build_args)
  [ "${#args[@]}" -gt 0 ] || return 0
  xo "$WORK/release-impact-close.out" python3 "$B/release_impact.py" --close-proved "$WORK/release-impact.md" "${args[@]}" || rc=$?
  if [ "$rc" != 0 ]; then note "release_impact.py --close-proved exit $rc: Java removal rows stay open, see $WORK/release-impact-close.out"
  else note "$(tail -n 1 "$WORK/release-impact-close.out" 2> /dev/null)"; fi
  return 0
}
# triage: versions, catalog, localedits, xmod, scanner, inventory, jarclash, impact map, release impact.
# Judgment: the module plan ($WORK/plan.txt, steps/triage.md item 3) is picked by bin/modplan.py, run by the agent after review: exit 13 when absent.
# The plan.txt stop (exit 13). modplan.py writes nothing while a module is NOT PICKED (a build-number version, no content id, no version
# rows): which release such a module moves to, or whether it stays, is the owner's decision, so that stop is a person section with
# options, not "Nothing you can answer here" (SW-25, same fix as SW-7). With nothing NOT PICKED the plan is the agent's task. $MODPLAN_NP
# holds the NOT PICKED lines (read only: no --out, no download). A module only NOT PICKED because its versions are not cached yet
# (--no-fetch) is the agent's to pick, not the owner's: those lines are left out. The page shows the first 12; the count and the keep
# answer (AGO1) cover them all: answering keep writes `keep <Module> ...` into $WORK/modplan-keep.txt (nj_writes, decisions.py apply),
# and modplan_keep_apply acts on it at the next triage.
modplan_np() { # the NOT PICKED lines the owner is asked about, all of them
  [ -s "$WORK/localedits.json" ] || return 0
  python3 "$B/modplan.py" "$WORK/localedits.json" --target "${TARGET:-0}" --no-fetch 2> /dev/null | grep -E '^NOT PICKED ' | grep -v 'versions not cached and --no-fetch given' || true
}
modplan_stop_meta() {
  local all
  all=$(modplan_np)
  MODPLAN_NP=$(printf '%s\n' "$all" | head -n 12)
  [ -n "$all" ] || MODPLAN_NP=""
  MODPLAN_HEAD=""   # not inline in the nj_add text: a line starting with a closing brace ends the step_triage range the wired-pass controls sed
  if [ -n "$MODPLAN_NP" ]; then
    MODPLAN_HEAD="NOT PICKED, waiting for the owner:
$MODPLAN_NP

"
    nj_meta person "$(printf '%s\n' "$all" | grep -c '') module(s) cannot be picked by the toolkit, so no plan is written. What should we do with them?" "none:the right release for each depends on the app and only the owner knows it" \
      "pick|Name the release for each|Give --proxy Module=VERSION or --cid Module=ID in localedits.args; the plan then includes them and users get the newer module." \
      "keep|Keep them at the installed version|The run writes the plan without them (modplan --allow-unresolved) at the next triage and goes on; they stay as installed and may not run on the new Mendix version. On a two-version run the answer holds for both rungs."
    nj_writes "keep|modplan-keep.txt|keep $(printf '%s\n' "$all" | sed -n 's/^NOT PICKED \([^:]*\):.*/\1/p' | tr '\n' ' ' | sed 's/ $//')"
  else
    nj_meta agent
  fi
}
# modplan_keep_apply (AGO1): the owner answered keep on the NOT PICKED stop, so the run writes the plan itself, as that option says,
# instead of asking again under a new stop id. Field run AGO1 (9.24 -> 10.24 -> 11.12): keep was recorded and consumed, nothing wrote
# plan.txt, the rerun stopped again as stop:triage:1.2, and rung 2 asked the same 6 modules once more (exit 13 in interview mode auto).
# The answer is $WORK/modplan-keep.txt (`keep <Module> ...`, decisions.py apply); rung 2 also reads rung 1's file: a module kept at its
# installed version on rung 1 is the same module at the same version on rung 2. modplan runs WITH fetch (the plan needs the version
# tables) into a scratch folder; the files move into place only when every module it leaves NOT PICKED is named by a keep line, so a
# module the owner never saw (a delisted one is only found by the fetch) still stops. Returns 0 when plan.txt was written.
modplan_keep_apply() {
  local kf=() kept np left rc=0 tmp="$WORK/.modplan-keep" pre=()
  [ ! -s "$WORK/modplan-keep.txt" ] || kf+=("$WORK/modplan-keep.txt")
  [ "$(basename "$WORK")" != rung2 ] || [ ! -s "$WORK/../modplan-keep.txt" ] || kf+=("$WORK/../modplan-keep.txt")
  [ "${#kf[@]}" -gt 0 ] && [ -s "$WORK/localedits.json" ] && [ ! -f "$WORK/plan.txt" ] || return 1
  kept=$(grep -h '^keep ' "${kf[@]}" | sed 's/ #.*//' | cut -d' ' -f2- | tr ' ' '\n' | grep -v '^$' | sort -u || true)
  [ -n "$kept" ] || return 1
  # UPG_CLI=ham: the Mendix CLI writes no app below 11, so every update goes in plan.txt, after the convert
  if [ "${UPG_CLI:-mxcli}" != ham ] && [ "$(major "$SOURCE")" = 10 ] && [ "$(major "$TARGET")" -ge 11 ] 2> /dev/null; then pre=(--pre-target "$SOURCE" --pre-out "$tmp/plan-pre.txt"); fi
  rm -rf "$tmp"; mkdir -p "$tmp"
  xo "$WORK/modplan-keep.out" python3 "$B/modplan.py" "$WORK/localedits.json" --target "$TARGET" --app "$APP" --out "$tmp/plan.txt" \
    --jumps "$tmp/module-jumps.txt" ${pre[@]+"${pre[@]}"} --allow-unresolved || rc=$?
  if [ "$rc" != 0 ] && [ "$rc" != 3 ] || [ ! -f "$tmp/plan.txt" ]; then
    note "owner kept the NOT PICKED modules, but modplan --allow-unresolved failed (exit $rc): no plan written, see $WORK/modplan-keep.out"
    rm -rf "$tmp"; return 1
  fi
  np=$(sed -n 's/^NOT PICKED \([^:]*\):.*/\1/p' "$WORK/modplan-keep.out")
  left=$(printf '%s\n' "$np" | grep -v '^$' | grep -vxF -f <(printf '%s\n' "$kept") || true)
  if [ -n "$left" ]; then
    note "owner kept $(printf '%s\n' "$kept" | paste -sd, -), but modplan also leaves $(printf '%s\n' "$left" | paste -sd, -) NOT PICKED: no plan written, the owner is asked again"
    rm -rf "$tmp"; return 1
  fi
  mv "$tmp/plan.txt" "$tmp/module-jumps.txt" "$WORK/"
  [ ! -f "$tmp/plan-pre.txt" ] || mv "$tmp/plan-pre.txt" "$WORK/"
  rm -rf "$tmp"
  note "module plan written by modplan --allow-unresolved on the owner's keep ($(printf '%s\n' "$np" | grep -c . || true) module(s) stay as installed: $(printf '%s\n' "$np" | paste -sd, - | sed 's/,/, /g')); planbuild.py and atlascap.py were not run on it (steps/triage.md item 4), see $WORK/modplan-keep.out"
  say "triage: module plan written on the owner's keep (modplan --allow-unresolved), see $WORK/modplan-keep.out"
  return 0
}
step_triage() {
  local rc
  # GF-15: a rerun appended to state/notes.txt, so the first attempt's "no module-jumps.txt" read as current. This run's triage
  # notes replace the earlier attempt's (other steps' notes stay).
  if [ "$DRY" != 1 ] && [ -f "$WORK/state/notes.txt" ]; then
    grep -v '^triage: ' "$WORK/state/notes.txt" > "$WORK/state/notes.txt.new" || true; mv "$WORK/state/notes.txt.new" "$WORK/state/notes.txt"
  fi
  if [ "$DRY" = 1 ]; then say "+ mxversion.py app + toolsets > $WORK/versions.txt"; else
    { printf 'app: %s\n' "$(project_version "$MPR")"; printf 'toolset %s: %s\n' "$SOURCE" "$(project_version "$UPG_TOOLS/mxbuild-$SOURCE")"
      printf 'toolset %s: %s\n' "$TARGET" "$(project_version "$UPG_TOOLS/mxbuild-$TARGET")"; } > "$WORK/versions.txt"
  fi
  # BT-2: a module-only template (no navigation home page, no theme) has no baseline to freeze; say so now, not as "OLD app does not build"
  if [ "$DRY" != 1 ] && [ "${UPG_ALLOW_MODULE_ONLY:-}" != 1 ]; then
    rc=0; xo "$WORK/appshape.out" python3 "$B/appshape.py" "$APP" || rc=$?
    if [ "$rc" = 1 ]; then
      nj_meta person "The source is a module template, not an app: there is no running old app to compare against. What should we do?" "none:Whether a host app exists is something only you know." "wrap|Wrap it in a host app and upgrade that|An app with a home page, a theme and the module imported (steps/triage.md)." "modules|Upgrade its modules inside the app that uses them|Record the template as not upgradeable on its own." "goon|Go on anyway|Set UPG_ALLOW_MODULE_ONLY=1; the build is expected to fail."; nj_add 13 "The source is a module, not an app: it needs a host app" "$(cat "$WORK/appshape.out")

No navigation profile of this project has a home page, so mxbuild stops it with 'Select a default home page' (and, when the layouts use design properties, 'Design property ... is not supported by your theme'): there is no running old app to freeze as the baseline, and no journey to compare. This is a template to import into an app, not an app.
Decide, in writing: (a) wrap it in a host app (an app with a home page, a theme and the module imported) and run the upgrade on that app; or (b) record the template as not upgradeable on its own and upgrade its modules inside the app that uses them. Then rerun. To go on anyway (the build will fail): UPG_ALLOW_MODULE_ONLY=1."
      nj_flush
    fi
  fi
  if ham_on; then note "UPG_CLI=ham: no mxcli catalog is made; the endpoints list for the API tests is not made either"
  else must mxcli_run -p "$MPR" -c "REFRESH CATALOG FULL"; fi
  # mxcli marketplace diff finds its toolchain at ~/.mxcli/mxbuild/<ver>; a run over shared toolsets never ran setup.sh (GA1: 16 of 16 UNKNOWN)
  [ "$DRY" = 1 ] || bash "$B/mxbuild_link.sh" "$UPG_TOOLS" "$SOURCE" ${TARGET:+"$TARGET"} ${TARGET2:+"$TARGET2"} ${VIA:+"$VIA"} 2>&1 | while IFS= read -r l; do note "$l"; done
  local le=() a
  while IFS= read -r a; do le+=("$a"); done < <(localedits_args "$WORK/localedits.args")
  # GM-11: the element contents (microflows, pages, layouts) are compared only through `mxcli marketplace diff`. Pass it when an
  # mxcli runs here and the model is Mendix 10+ (mx below 10 has no module-import); otherwise localedits.py prints
  # "element contents NOT compared" itself, never a bare "unchanged". UPG_TRIAGE_MXCLI_DIFF=0 opts out (about 1 to 2 min per module).
  local pv; pv=$(project_version "$MPR")
  if ham_on; then   # in scratch copies, about 80 s for 8 modules (bin/hamdiff.py)
    local UPG_TRIAGE_MXCLI_DIFF=0; [ "${pv%%.*}" -lt 10 ] 2> /dev/null || le+=(--ham-diff)
  fi
  if [ "${UPG_TRIAGE_MXCLI_DIFF:-1}" != 0 ] && [ -n "${MXCLI:-}" ] && [ -x "$MXCLI" ] && [ "${pv%%.*}" -ge 10 ] 2> /dev/null; then le+=(--mxcli-diff); fi
  # GA1: "rerun --from triage" after the module plan stop repeated all of localedits (about 15 minutes of mxcli diff): reuse it while
  # the model, the args and the mxcli build are the same (bin/localedits_cache.sh; UPG_LOCALEDITS_FRESH=1 redoes it)
  if [ "$DRY" != 1 ] && rc=$(bash "$B/localedits_cache.sh" check "$APP" "$WORK" "${le[@]}"); then
    say "localedits: reused the earlier result (same model, args and mxcli; UPG_LOCALEDITS_FRESH=1 redoes it)"
    note "localedits reused from the earlier run"
    # an UNKNOWN can also come from the environment (DNS, a proxy 407, a missing toolchain): say how to redo it once that is fixed
    [ "$rc" != 2 ] || say "localedits: the reused result has UNKNOWN modules; if their cause was the network or this machine and is fixed now, UPG_LOCALEDITS_FRESH=1 redoes it"
  else
    [ "$DRY" = 1 ] || rm -f "$WORK/localedits.md" "$WORK/localedits.json"  # a dry run deletes nothing; a run that dies before its report must not leave an older one to be cached under exit 2
    rc=0; xo "$WORK/localedits.out" python3 "$B/localedits.py" "$APP" --md "$WORK/localedits.md" --json "$WORK/localedits.json" "${le[@]}" || rc=$?
    [ "$DRY" = 1 ] || bash "$B/localedits_cache.sh" save "$APP" "$WORK" "$rc" "${le[@]}"
  fi
  [ "$rc" -le 2 ] || die4 "localedits.py failed (exit $rc), see $WORK/localedits.out"
  [ "$rc" = 0 ] || note "localedits exit $rc (1 = RED local edits, 2 = some module UNKNOWN): never read as 'no edits'; stepupdate refuses edited modules and keeps them"
  # BT-6: a renamed or republished Marketplace module is outside every version plan; name it (playbooks/module-renames.tsv)
  rc=0; xo "$WORK/renamed.md" python3 "$B/renamed_modules.py" "$WORK/localedits.json" || rc=$?
  [ "$rc" != 1 ] || note "RENAMED modules in $WORK/renamed.md: not version updates, a decision item in the proposal"
  rc=0; xo "$WORK/xmod.txt" python3 "$B/idcheck.py" "$APP" --xmod || rc=$?
  # scanner (steps/triage.md item 6): optional, lives in the company brain checkout
  # the optional scanner: $EA, $UPG_SCANNER, or UPG_SCANNER= in the private ~/.config/upgrade-toolkit/local.env; `|| true`: without
  # that file sed exits 2 and the ERR trap printed "unexpected failure at line 624" in every triage (cold WM1 #12, cold CMM)
  local EA="${EA:-${UPG_SCANNER:-$(sed -n 's/^UPG_SCANNER=//p' "$HOME/.config/upgrade-toolkit/local.env" 2>/dev/null || true)}}"
  if [ -f "$EA/scripts/scan.py" ]; then
    rc=0; (cd "$APP" && x python3 "$EA/scripts/scan.py" --project . --target "$TARGET" --from-version auto --data "$EA/data" --out "$WORK/findings.json") || rc=$?
    if [ "$rc" = 0 ]; then
      rc=0; xo "$WORK/scancover.out" python3 "$B/scancover.py" "$WORK/findings.json" || rc=$?
      [ "$rc" = 0 ] || note "scancover exit $rc: NO COVERAGE, scanner checked nothing for this rung: scanner rung INVALID, do the manual checks in $WORK/scancover.out"
    else note "scan.py failed (exit $rc): scanner rung INVALID"; fi
  elif [ -z "$EA" ]; then note "scanner not configured (EA, UPG_SCANNER, or UPG_SCANNER= in ~/.config/upgrade-toolkit/local.env): scanner rung INVALID"
  else note "scanner not found at $EA (no scripts/scan.py): scanner rung INVALID"
  fi
  if [ "$(major "$SOURCE")" -le 9 ]; then
    rc=0; xo "$WORK/javafinal.out" python3 "$B/javafinal.py" "$APP" --md "$WORK/javafinal.md" || rc=$?
    [ "$rc" != 1 ] || note "javafinal.py found assignments to Java action parameters: javac will fail at the build (by-hand fix, steps/repair.md row 10), see $WORK/javafinal.md"
  fi
  rc=0; xo "$WORK/test-inventory.out" python3 "$B/test_inventory.py" "$APP" --md "$WORK/test-inventory.md" --endpoints "$WORK/endpoints.txt" || rc=$?
  [ "$rc" = 0 ] || note "test_inventory.py exit $rc: no endpoints list (see $WORK/test-inventory.out)"
  ext_docs_report
  # TS-2: the processes that cross the app's edge, as chains, with the owner's end-to-end test per flow (handoff, readiness)
  rc=0; xo "$WORK/integrations.out" python3 "$B/integrations.py" "$WORK/original.mpr" --md "$WORK/integrations.md" --json "$WORK/integrations.json" || rc=$?
  [ "$rc" = 0 ] || note "integrations.py exit $rc: no integrations list for the handoff (see $WORK/integrations.out)"
  rc=0; xo "$WORK/jarclash-before.out" python3 "$B/repair/jarclash.py" "$APP" --md "$WORK/jarclash-before.md" || rc=$?
  # impact map of the old app alone (always-on journey set, steps/journeys.md)
  must python3 "$B/impact_map.py" "$WORK/original.mpr" "$WORK/original.mpr" --out "$WORK/impact-base.json"
  # DV-3: which company brain this run uses (or that none was found), once, from the same script the gate summary asks
  # GH-429: and whether it is older than a target of the ladder, or this toolkit clone is behind main (a line with OLD goes into the run's notes too)
  if [ "$DRY" = 1 ]; then say "+ brainpath.py --describe --to $TARGET${TARGET2:+,$TARGET2}"; else
    python3 "$B/brainpath.py" --describe --to "$TARGET${TARGET2:+,$TARGET2}" 2>&1 | tee "$WORK/brain.txt" || say "brain: not reported (brainpath.py failed)"; fi
  [ "$DRY" = 1 ] || while IFS= read -r l; do case $l in "brain: OLD"* | "toolkit: OLD"*) note "$l" ;; esac; done < "$WORK/brain.txt"
  # AGO1: an owner's keep on the NOT PICKED stop writes the plan here, before the release impact reads module-jumps.txt
  [ "$DRY" = 1 ] || [ -f "$WORK/plan.txt" ] || modplan_keep_apply || true
  # release impact (V31-RI): needs the module jumps, which come from the plan. --auto with the app's own model and javasource
  # closes the rows the app cannot hit; --evidence: a row stays open only when the app's own modules use what it names, and the
  # environment rows become one go-live checklist (cold test: 190 open rows). The production database and OS come from
  # UPG_DB_VENDOR, UPG_DB_VERSION, UPG_RUNTIME_OS when set (no file holds them).
  rc=0
  local riargs=(--from "$SOURCE" --to "$TARGET" --out "$WORK/release-impact.md")
  if [ -f "$WORK/module-jumps.txt" ]; then riargs+=(--plan "$WORK/module-jumps.txt")
  else note "no module-jumps.txt: release-impact.md holds Studio Pro rows only; module rows NOT generated"; fi
  local riauto=(--auto --evidence --facts-from-mpr "$MPR")
  [ -z "${UPG_DB_VENDOR:-}" ] || riauto+=(--db-vendor "$UPG_DB_VENDOR")
  [ -z "${UPG_DB_VERSION:-}" ] || riauto+=(--db-version "$UPG_DB_VERSION")
  [ -z "${UPG_RUNTIME_OS:-}" ] || riauto+=(--runtime-os "$UPG_RUNTIME_OS")
  local rib; while IFS= read -r rib; do riauto+=("$rib"); done < <(ri_build_args)   # GM-38: after a target build only (a rerun, --only triage); nothing before one
  xo "$WORK/release-impact.out" python3 "$B/release_impact.py" "${riargs[@]}" "${riauto[@]}" || rc=$?
  if [ "$rc" != 0 ] && [ "$rc" != 2 ]; then   # the facts could not be counted: the rows without auto, all open
    note "release_impact.py --auto exit $rc (facts not counted from $MPR): rows written without auto, see $WORK/release-impact.out"
    rc=0; xo "$WORK/release-impact.out" python3 "$B/release_impact.py" "${riargs[@]}" || rc=$?
  fi
  [ "$rc" = 0 ] || note "release_impact.py exit $rc (2 = a module is UNKNOWN to the brain: fill its row by hand), see $WORK/release-impact.out"
  dojo_report
  replacement_report
  brain_coverage
  # judgment: the plan
  if [ "$DRY" != 1 ] && [ ! -f "$WORK/plan.txt" ]; then
    local prehint="; on a 10.x source add \`--pre-target <source> --pre-out "$WORK/plan-pre.txt"\`: the updates that install before the convert, or a comment when there are none" preopt="\`$WORK/plan-pre.txt\` (updates BEFORE the convert, 10.x sources only), "
    ! ham_on || { prehint="; UPG_CLI=ham: every update runs after the convert, so there is no plan-pre.txt"; preopt=""; }
    modplan_stop_meta   # nj_meta person when modplan leaves modules NOT PICKED, else nj_meta agent
    nj_add 13 "Module plan missing: write $WORK/plan.txt" "${MODPLAN_HEAD}Pick them with \`python3 "$B/modplan.py" "$WORK/localedits.json" --target <target> --app <app> --out "$WORK/plan.txt" --jumps "$WORK/module-jumps.txt"\` (newest version whose min Mendix fits the target; steps/triage.md item 3$prehint), then read its NOT PICKED and STRANDED lines and the release notes, and run planbuild.py, atlascap.py and absentmods.py on the plan.
The plan is \`$WORK/plan.txt\`: one line per module, \`<content id> <version> <Module>\`, a cross-module association target before its owner (modplan --app and planorder.py do this). An empty plan (comments only) is allowed and means no module updates.
\`$WORK/module-jumps.txt\` (modplan --jumps, or \`<Module> <installed> -> <target>\` lines) feeds the release-impact rows. Optional: $preopt\`$WORK/localedits.args\` (\`--cid Module=ID\` or \`--proxy Module=VER\` arguments; each line is split into words, so \`--cid Module=ID\` on one line works), \`$WORK/env-values.json\` (the environment's constants, same for old and new)."
    nj_meta info; nj_file 13 "localedits result" "$WORK/localedits.md" 40
    nj_meta info; nj_file 13 "cross-module association targets (last, unless an owner is on the plan too: then before the owner, planorder.py --write)" "$WORK/xmod.txt" 20
    nj_flush
  fi
  kept_java_check
  charts11_check
  kept_vendor_check triage
  kept_style_check triage
  plan_loss_report
  answers_ahead
  nj_flush
}

kept_vendor_check() { # GM-15: does a KEPT module's themesource still find the mixins, variables and files it uses in the planned packages?
  # kept_vendor_check triage|update. keptvendor.py exit: 0 judged and none missing, 1 MISSING, 3 NOT CHECKED (package not cached or
  # unreadable: never clean), 2 input error. The kept list is .stepupdate/kept.txt, written by the update step: a first triage has none,
  # so it says "not measured" (never "clean") and the update step runs this again once the list exists. Only a triage MISSING stops (nj
  # item, code 13; GF-56: own styling items are also in the proposal hash, see proposal.py main); NOT CHECKED, input errors and the update-step call are notes: the package may simply not be cached yet.
  local mode=${1:-triage} rc=0 kf="$APP/.stepupdate/kept.txt" pf="$WORK/keptvendor-plan.txt"
  if [ "$DRY" = 1 ]; then x python3 "$B/keptvendor.py" "$APP" --kept-file "$kf" --own --plan-file "$pf" --json "$WORK/keptvendor.json"; return 0; fi
  # GF-56: the app's own styling is read too (--own), so a first triage with no kept.txt still measures it before the sign-off
  local kopt=(--kept-file "$kf")
  [ -s "$kf" ] || kopt=(--kept '')
  [ -f "$WORK/plan.txt" ] || { note "keptvendor NOT MEASURED: no $WORK/plan.txt to check the app's own and kept themesources against"; return 0; }
  # awk 1 adds the missing final newline of the first file: with cat, its last line and the first of the next became one line.
  # plan-pre.txt comes FIRST: keptvendor.py keeps the LAST version of a module, and plan.txt (the final target) must win over the
  # older pre-convert version of the same module (GF-56 review: Atlas_Core 10 to 11 was judged against the pre-convert package)
  awk 1 "$WORK/plan-pre.txt" "$WORK/plan.txt" > "$pf" 2> /dev/null || awk 1 "$WORK/plan.txt" > "$pf"
  xo "$WORK/keptvendor.out" python3 "$B/keptvendor.py" "$APP" "${kopt[@]}" --own --plan-file "$pf" --json "$WORK/keptvendor.json" || rc=$?
  case "$rc" in
    0) ;;
    1) note "keptvendor MISSING (exit 1): a kept or own themesource (theme/ included) uses a mixin, variable or file a planned package removed; fix that SCSS or hold the package, see $WORK/keptvendor.out"
       if [ "$mode" = triage ]; then
         nj_meta info; nj_file 13 "A kept or own module's styling uses something a planned package removes (GM-15, GF-56: the theme compile would fail; fix that SCSS or hold the package)" "$WORK/keptvendor.out" 20 '^MISSING'
       fi ;;
    3) note "keptvendor NOT CHECKED (exit 3): target package not cached or unreadable, so some kept SCSS uses are NOT measured (never read as clean), see $WORK/keptvendor.out" ;;
    *) note "keptvendor exit $rc: kept themesources NOT measured, see $WORK/keptvendor.out" ;;
  esac
}

kept_style_check() { # MC-11: does a KEPT module's themesource carry rules on platform widgets (.widget-*, .mx-listview ...) the plan updates?
  # kept_style_check triage|update. keptstyle.py exit: 0 none, 1 RISK hits, 2 input error. RISK hits are visual risks, never a stop (no nj
  # item, no new stop code): the widget markup changes with its major and only a screenshot shows it. They reach the screens rung as a
  # line in $WORK/screen-causes.txt (gate.sh passes it to shotdiff --causes): a pixel-only REVIEW of any page then names the kept module(s)
  # as the likely cause. The cause names no page: the screens rung shoots the pages the walk reaches, not a list this step can extend.
  # Runs in triage (a rerun has kept.txt) and again after the update step, which is the first point a first run has the final kept list.
  local mode=${1:-triage} rc=0 kf="$APP/.stepupdate/kept.txt" cf="$WORK/screen-causes.txt" mods
  if [ "$DRY" = 1 ]; then x python3 "$B/keptstyle.py" "$APP" --kept-file "$kf" --json "$WORK/keptstyle.json"; return 0; fi
  # a rerun that cannot measure must not leave an earlier run's cause naming kept modules (the [gridlayout] line stays)
  clear_cause() { rm -f "$WORK/keptstyle.json"; [ ! -f "$cf" ] || { grep -v '\[keptstyle\]' "$cf" > "$cf.tmp" 2> /dev/null || true; mv "$cf.tmp" "$cf"; }; return 0; }   # grep -v exits 1 on an empty result: never let set -e see it
  if [ ! -s "$kf" ]; then
    clear_cause
    [ "$mode" != triage ] || note "keptstyle NOT MEASURED: no $kf yet (the update step writes the kept list); kept themesources are scanned for platform widget selectors after it"
    return 0
  fi
  xo "$WORK/keptstyle.out" python3 "$B/keptstyle.py" "$APP" --kept-file "$kf" --json "$WORK/keptstyle.json" || rc=$?
  case "$rc" in
    0) clear_cause ;;
    1) mods=$(sed -n 's/^RISK \([^ ]*\) .*/\1/p' "$WORK/keptstyle.out" | sort -u | paste -sd, -)
       note "keptstyle RISK (exit 1): kept module(s) $mods style platform widgets; a visual risk, not a stop: read a screenshot of a page with that widget (screens rung REVIEW names this cause), see $WORK/keptstyle.out"
       { [ ! -f "$cf" ] || grep -v '\[keptstyle\]' "$cf" || true; echo "* # kept module(s) $mods style platform widgets (keptstyle RISK, MC-11): look at a page with that widget [keptstyle]"; } > "$cf.tmp" && mv "$cf.tmp" "$cf" ;;
    *) clear_cause; note "keptstyle exit $rc: kept themesources' platform widget selectors NOT measured (never read as clean), see $WORK/keptstyle.out" ;;
  esac
}

kept_java_check() { # a plan that keeps a module whose Java calls Runtime API that Mendix 11 removed: javac fails at the build
  # Cold rfq rung 2: a minimum-impact plan kept ExcelImporter, MxModelReflection and SAPODataConnector; the build after
  # convert and update stopped on 34 "cannot find symbol" (Core.retrieveXPathQuery, Core.isSubClassOf). replacements.md R18
  # had the hit, nothing tied it to the plan. MendixSSO's R18 hits (other patterns) built, so only these calls count.
  # AGO1-JAVA11 (10.24.29 to 11.12.8): ICoreAction.getMetaInfo() (an own helper, two other modules) failed javac too, 7 calls.
  [ "$DRY" != 1 ] && [ -f "$WORK/plan.txt" ] && [ -d "${APP:-/nonexistent}/javasource" ] || return 0
  [ "$(echo "$TARGET" | cut -d. -f1)" -ge 11 ] 2> /dev/null || return 0
  local re='Core\.(retrieveXPathQuery[A-Za-z]*|isSubClassOf) *\(|com\.mendix\.core\.conf\.RuntimeVersion|\.getMetaInfo *\( *\)' d m f skip hits=""
  skip=$(cat "$WORK/plan.txt" "$WORK/plan-pre.txt" 2> /dev/null | grep -vE '^[[:space:]]*(#|$)' | awk '{ print tolower($3) }' || true)
  skip+=$'\n'$(grep -vE '^[[:space:]]*(#|$)' "$WORK/java-port.txt" 2> /dev/null | awk '{ print tolower($1) }' || true)
  for d in "$APP"/javasource/*/; do
    m=$(basename "$d")
    ! printf '%s\n' "$skip" | grep -qxi "$m" || continue
    f=$(grep -rlE "$re" --include='*.java' "$d" 2> /dev/null | grep -v '/proxies/' | sed "s#^$APP/##" || true)
    [ -z "$f" ] || hits+="$m: $(printf '%s\n' "$f" | wc -l | tr -d ' ') file(s), e.g. $(printf '%s\n' "$f" | head -2 | tr '\n' ' ')"$'\n'
  done
  [ -n "$hits" ] || return 0
  nj_meta agent; nj_add 13 "Kept module calls Java API Mendix $TARGET removed (javac will fail at the build)" "Not on the plan, and their Java calls Core.retrieveXPathQuery*, Core.isSubClassOf, com.mendix.core.conf.RuntimeVersion or ICoreAction.getMetaInfo() (playbooks/10-to-11.md: update those modules, do not edit their code):

$hits
Put each Marketplace module on $WORK/plan.txt (newest version for $TARGET); a module with no 11 release or an own module is ported as a repair (playbooks/10-to-11.md row 11): name it in $WORK/java-port.txt, one per line."
}

# LV-7: documents a Studio Pro extension made (agents) that Studio Pro will show as errors while mx check and mxbuild say 0. Each finding
# is one item in section 3 of the proposal (extdocs.json); no JSON is "not checked", never clean (a crash also exits 1).
# A re-check that gives no result keeps the earlier findings, and with them a person's hold; extdocs-recheck.out says so in the proposal.
ext_docs_report() {
  [ "$DRY" != 1 ] || { say "+ extdocs.py $APP --json $WORK/extdocs.json"; return 0; }
  local rc=0 n new="$WORK/extdocs-recheck"
  rm -f "$new.json" "$new.out"
  xo "$new.out" python3 "$B/extdocs.py" "$APP" --json "$new.json" --previous "$WORK/extdocs.json" || rc=$?
  if [ ! -s "$new.json" ] && [ -s "$WORK/extdocs.json" ]; then
    note "extdocs.py exit $rc: the re-check of the documents a Studio Pro extension made FAILED, the findings of the earlier check stay in the proposal, see $new.out"; return 0
  fi
  mv -f "$new.out" "$WORK/extdocs.out"; [ ! -s "$new.json" ] || mv -f "$new.json" "$WORK/extdocs.json"
  if [ ! -s "$WORK/extdocs.json" ]; then note "extdocs.py exit $rc: documents of a Studio Pro extension (agents) NOT CHECKED, see $WORK/extdocs.out"
  elif [ "$rc" = 1 ]; then
    n=$(grep -cE '^(UNPROVIDED|NOT COMMITTED|BROKEN) ' "$WORK/extdocs.out" || true)
    say "READ THIS: $n finding(s) on documents a Studio Pro extension made; Studio Pro shows them as errors, mx check does not (section 3 of the proposal):"
    grep -E '^(UNPROVIDED|NOT COMMITTED|BROKEN) ' "$WORK/extdocs.out" | while IFS= read -r l; do say "  $l"; done
    note "extdocs: $n finding(s) on documents a Studio Pro extension made, items in section 3 of the proposal, see $WORK/extdocs.out"
  fi
}

charts11_check() { # Charts 3.x widgets on an 11 target: the build stops on them (T7-29), but only after convert and update
  # Cold run 4, rung 2 (10.24 -> 11.12): basewalk, propose, convert and update ran (16 min), then the build stopped on
  # 36 AnyChart widgets the 10.24 model already held. The old model answers it here; the build check stays.
  [ "$DRY" != 1 ] || return 0
  [ "$(echo "$TARGET" | cut -d. -f1)" -ge 11 ] 2> /dev/null || return 0
  [ ! -s "$WORK/charts11.txt" ] || return 0
  local rc=0
  xo "$WORK/missing_deps-triage.txt" python3 "$B/repair/missing_deps.py" "$APP" --target "$TARGET" || rc=$?
  # exit 2 is INVALID (the model could not be read), never "no Charts 3.x": say it, the build check stays
  if [ "$rc" -ge 2 ]; then note "missing_deps exit $rc: Charts 3.x widgets not checked before convert, see $WORK/missing_deps-triage.txt"; return 0; fi
  grep -q '^DEPRECATED-11' "$WORK/missing_deps-triage.txt" 2> /dev/null || return 0
  # One ask, never two: a removed widget is handled once. When widgetroute.py can read a route for these uses, the build routes them
  # (widget_routes) and asks its own one OK at the end, so this early stop stands down; it stays only when no route can be read (exit 2).
  rc=0; xo "$WORK/widgetroute-triage.txt" python3 "$B/repair/widgetroute.py" "$APP" --target "$TARGET" --approved "$WORK/widget-routes-approved.txt" || rc=$?
  [ "$rc" -ge 2 ] || return 0
  nj_meta agent; nj_add 13 "Charts 3.x widgets on a Mendix $TARGET target: the build stops on them after convert and update" "$(grep -E '^(DEPRECATED-11|  module )' "$WORK/missing_deps-triage.txt" | cut -c1-400)

They build, but fail at runtime on Mendix 11 (T7-29). Route per module: the app's own pages get the Charts 6.x widgets
(playbooks/widgets.md) on the 10.24 rung; a Marketplace module's own demo pages go with that module (update it on the
plan, remove it, or exclude its pages). Write the route in $WORK/charts11.txt, then rerun (the build checks again)."
}

# LDMS (repair row 34): mxbuild on Linux unpacks an add-on into .mendix-cache/modules/<lower case>.mxmodule, Gradle asks for the
# case of modules/<Name>.mxmodule. After a build that failed with that message, link the other case; true when a link was made.
modcase_fix() { # modcase_fix BUILD_LOG
  [ "$DRY" != 1 ] || return 1
  tail -n 2000 "$1" 2> /dev/null | grep -q "mendix-cache/modules/.*\.mxmodule/javasource.*not found" || return 1
  local out="$WORK/mxmodulecase.out"
  xo "$out" python3 "$B/repair/mxmodulecase.py" "$APP" --log "$1" || return 1
  grep -q '^LINK ' "$out" || return 1
  note "add-on cache folder case fixed (repair row 34): $(grep -c '^LINK ' "$out") link(s), building once more"
  return 0
}

javabase_fix() { # javabase_fix BUILD_LOG: field report CR1: javac stopped on three own Java actions still on the removed
  # com.mendix.webui.CustomJavaAction although the build writes Java actions again onto UserAction (java-api.tsv J16). Rewrite
  # them the way Studio Pro writes them (the import and the base class only), one repair commit, then the caller builds once more
  [ "$DRY" != 1 ] || return 1
  tail -n 2000 "$1" 2> /dev/null | grep -Eq 'com\.mendix\.webui|CustomJavaAction' || return 1
  local out="$WORK/java-base-class.out" rc=0
  xo "$out" python3 "$B/repair/java_base_class.py" "$APP" --apply || rc=$?
  [ "$rc" = 1 ] && grep -q '^REWRITE ' "$out" || return 1
  commit_app "repair: Java action base class CustomJavaAction -> UserAction ($(grep -c '^REWRITE ' "$out") file(s))" repair repair-java-base-class || return 1
  note "Java actions on the removed CustomJavaAction rewritten to UserAction: $(grep -c '^REWRITE ' "$out") file(s) ($out), building once more"
  return 0
}

# baseline: build old, start on a fresh DB, seed, freeze, endpoint probe, snapshot, controls.
# Scripts: heavy-lock.sh + mx9/mx10.sh mxbuild, runapp.py, seed_pg.py, snapshot.py, diff.py
ports_gate() { # ports_gate NAME: GF-14: both host ports (8080+PORT_OFF app, 8090+PORT_OFF admin) free before a build or a start that needs them
  [ "$DRY" != 1 ] || return 0
  local rc=0
  runenv
  x env "${RUNENV[@]}" python3 "$B/runapp.py" ports "$1" || rc=$?
  infra_rc "$rc" "$1"
}
pg_up() { # T2 (11.18 field run): start Postgres before the first database command; an environment fault is exit 3
  local rc=0
  x python3 "$B/runapp.py" pg || rc=$?
  infra_rc "$rc" "Postgres"
  [ "$rc" = 0 ] || die4 "step '$STEP': runapp.py pg failed (exit $rc) (log: $LOG)"
}
step_baseline() {
  local old rc=0 base probe keep line p code
  old=$(mda_old)
  # before the first db_exists: on a fresh host there was no container ("No such container: mig-pg", exit 4 at createdb), and
  # with a stopped one db_exists reads an existing frozen database as absent
  pg_up
  # GF-14: a taken port used to show only after the 190 s build of the old app; check it first (the run's own old app is not a holder)
  if [ -z "$OLD_MDA" ] && ! db_exists "$X_FROZEN"; then ports_gate old; fi
  # DV-6: idempotent again here, because a run resumed (--from/--only baseline) on an app whose run start predates the exclude never passed it
  x python3 "$B/buildout.py" exclude "$APP" || note "buildout.py exclude failed: .classpath, .project, *.launch may show as dirty (DV-6)"
  if [ -z "$OLD_MDA" ] && [ ! -f "$old" ]; then
    disk_gate baseline
    # LDMS: a publisher SCSS import with the wrong letter case (components/ for Components/) fails the theme compile of the OLD app on
    # Linux too, and repair row 11 only ran for the new one: fix it before the old build, one commit
    x python3 "$B/repair/scsscase.py" "$APP" || note "scsscase.py failed on the old app: the theme compile may fail"
    commit_app "linux: SCSS import case fix (old app)" repair repair-row-11 || note "SCSS case fix refused and undone (storage format)"
    x heavy build-old "$SOURCE" mxbuild --target=package -o "$old" "$MPR" || rc=$?
    if [ "$rc" != 0 ] && modcase_fix "$LOG"; then   # LDMS: add-on cache folder case on Linux (repair row 34): link, build once more
      rc=0; x heavy build-old "$SOURCE" mxbuild --target=package -o "$old" "$MPR" || rc=$?
    fi
    if [ "$rc" != 0 ]; then
      disk_cause
      nj_meta agent; nj_file 10 "OLD app does not build (exit $rc)" "$LOG" 20 '^ERROR at|ERROR|error'
      nj_flush
    fi
    commit_app "build: regenerated stubs" config build-stubs || note "stub commit refused and undone (storage format)"
  fi
  if db_exists "$X_FROZEN"; then
    frozen_owner
    note "reusing existing frozen database $X_FROZEN"
  else
    [ -n "$SEED_FROM" ] || run_db_fresh
    if [ -n "$SEED_FROM" ]; then seed_copy "$SEED_FROM" "$X"; fi
    app_up old "$old" "$SOURCE" "$X" || die4 "old app did not start on $X (log: $LOG, $WORK/logs/runtime-old.log)"
    app_down old
    if [ -z "$SEED_FROM" ]; then
      seed_demo || seed_synthetic
      app_up old "$old" "$SOURCE" "$X" || die4 "old app did not start after the seed (log: $LOG)"
      app_down old
    fi
    # GM-A5: the baseline is frozen only from a CLEAN start: read the old app's start log first (bin/startcheck.py).
    # UNCLEAN (after-startup unfinished or failed, never started) and INVALID (log missing or unreadable) stop as a judgment item:
    # a log nobody read proves nothing. A plain ERROR outside after-startup is CLEAN-WITH-ERRORS: noted, listed in
    # $WORK/start-errors-old.txt, not a stop. Accept a known benign line with $WORK/startup-allow.txt (fnmatch, "# reason").
    local sc_rc=0 sc_allow=()
    [ ! -s "$WORK/startup-allow.txt" ] || sc_allow=(--allow "$WORK/startup-allow.txt")
    if [ "$DRY" != 1 ]; then
      python3 "$B/startcheck.py" "$WORK/logs/runtime-old.log" --list "$WORK/start-errors-old.txt" ${sc_allow[@]+"${sc_allow[@]}"} > "$WORK/startcheck-old.txt" 2>&1 || sc_rc=$?
      if [ "$sc_rc" != 0 ]; then
        note "baseline NOT frozen: $(head -1 "$WORK/startcheck-old.txt")"
        nj_meta agent "The old app did not start cleanly (startcheck exit $sc_rc), so $X_FROZEN is not frozen. Fix the cause, or accept a known benign line?" "fix the cause; or add a pattern to $WORK/startup-allow.txt (ERROR Node: message*  # reason), then rerun"
        nj_file 10 "Old app did not start cleanly" "$WORK/startcheck-old.txt"
        nj_flush
      fi
      if grep -q '^ERROR line' "$WORK/start-errors-old.txt" 2> /dev/null; then
        note "old app start log has $(grep -c '^ERROR line' "$WORK/start-errors-old.txt") ERROR line(s) outside after-startup (baseline frozen anyway, listed in $WORK/start-errors-old.txt)"
      fi
      if grep -q '^line .*accepted:' "$WORK/start-errors-old.txt" 2> /dev/null; then
        note "old app start log: $(grep -c '^line .*accepted:' "$WORK/start-errors-old.txt") ERROR line(s) accepted by startup-allow.txt (listed in $WORK/start-errors-old.txt)"
      fi
    fi
    copy_db "$X" "$X_FROZEN"; frozen_stamp
  fi
  # endpoint probe on its own copy (steps/triage.md item 8): drop listed paths that answer 404 on the old app
  if [ -s "$WORK/endpoints.txt" ] && [ ! -f "$WORK/endpoints.probed" ]; then
    probe=$(fresh_name "${X}_probe")
    copy_db "$X_FROZEN" "$probe"
    app_up oldprobe "$old" "$SOURCE" "$probe" || die4 "old app did not start for the endpoint probe (log: $LOG)"
    keep="$WORK/endpoints.new"; : > "$keep"
    if [ "$DRY" != 1 ]; then
      while IFS= read -r line; do
        p=$(printf '%s\n' "$line" | awk '{for(i=1;i<=NF;i++) if ($i ~ /^\//) {print $i; exit}}')
        [ -n "$p" ] || { printf '%s\n' "$line" >> "$keep"; continue; }
        code=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$APP_PORT$p" || true)
        if [ "$code" = 404 ]; then note "endpoint $p dropped: 404 on the old app"; else printf '%s\n' "$line" >> "$keep"; fi
      done < "$WORK/endpoints.txt"
      cp "$WORK/endpoints.txt" "$WORK/endpoints.all.txt"; mv "$keep" "$WORK/endpoints.txt"; : > "$WORK/endpoints.probed"
    else say "+ curl each endpoint of $WORK/endpoints.txt on the old app, drop the 404s"; fi
    app_down oldprobe
    mark_used "$probe" probe; drop_copy "$probe"
  fi
  base=$(fresh_name "${X}_base")
  copy_db "$X_FROZEN" "$base"
  app_up oldbase "$old" "$SOURCE" "$base" || die4 "old app did not start on $base (log: $LOG)"
  local ep_args=()
  [ ! -s "$WORK/endpoints.txt" ] || ep_args=(--endpoints "$WORK/endpoints.txt")
  rc=0
  x python3 "$B/snapshot.py" --label before --ledger "$WORK/db-ledger.txt" --psql "$(psql_str "$base")" \
    --app-url "http://localhost:$APP_PORT" "${ep_args[@]}" --log-cmd "docker logs ${UPG_NAME:-mig}-oldbase" \
    --admin-url "http://localhost:$ADMIN_PORT" --admin-pass "$M2EE_PASS" --out "$WORK/before.json" || rc=$?
  app_down oldbase
  [ "$rc" = 0 ] || die4 "snapshot before failed (exit $rc), log: $LOG"
  # controls (steps/baseline.md item 4)
  rc=0; x python3 "$B/diff.py" "$WORK/before.json" "$WORK/before.json" || rc=$?
  [ "$rc" = 0 ] || die4 "control failed: diff before vs before is not clean (exit $rc): the instrument is broken, log: $LOG"
  baseline_twin
  todo_mutant_control
}
# GF-51: the restart control belongs to the baseline, not to heal: a run with no heal, or whose journeys never ran, had no restart.json,
# so diff.py could not tell start noise from a regression. It must not fail the baseline (the control is a measurement, and the gate
# says "start noise not measured" without it), so a failed twin is a note and the twin app is stopped.
baseline_twin() {
  [ "$DRY" != 1 ] || { say "+ restart control: heal_twin (second start of the old app, restart.json, twin-old.md)"; return 0; }
  local rc=0
  ( heal_twin ) || rc=$?
  if [ "$rc" != 0 ]; then
    app_down oldtwin
    # a failed twin can leave a restart.json of an earlier run: it would be read as THIS baseline's control, so it goes
    rm -f "$WORK/restart.json" "$WORK/twin-old.md"
    note "restart control did not complete (exit $rc, log: $LOG): the gate will say start noise not measured"
  fi
}

# TODO (not automated): the mutant control needs a data-bearing table and column chosen from the schema and a value
# that fits the column length (T1, T2 both failed their first guess). It is reported as NOT RUN, never as passed.
todo_mutant_control() {
  note "TODO todo_mutant_control: mutant control NOT RUN (steps/baseline.md item 4); the tools' proof is 'make test' in controls/"
}

# basewalk: smoke users + smoke walk + always-on journeys on the OLD app, each on its own copy of the frozen DB.
# Scripts: smokewalk_gen.py, smoke_users.py, smokewalk.js, gen_journeys.py, run_journeys.py
step_basewalk() {
  local old roles rc=0 db
  old=$(mda_old)
  must python3 "$B/smokewalk_gen.py" "$APP" -o "$WORK/plan.json"
  roles=""; [ "$DRY" = 1 ] || roles=$(roles_all "$WORK/plan.json" "$WORK/impact-base.json")
  [ "$DRY" = 1 ] && roles="Role1,Role2"
  [ -n "$roles" ] || { nj_meta agent; nj_add 11 "No user roles in the smoke-walk plan" "plan.json has no non-guest role: nothing can log in. $WORK/plan.json"; nj_flush; }
  [ "$DRY" = 1 ] || write_users "$roles" "$WORK/users.json"
  user_args "$roles"
  # smoke walk
  db=$(fresh_name "${X}_smoke_walk")
  copy_db "$X_FROZEN" "$db"; setup_sql_db "$db"
  app_up oldwalk "$old" "$SOURCE" "$db" || die4 "old app did not start for the smoke walk (log: $LOG)"
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --apply
  while IFS= read -r t; do note "$t"; done < <(tail -n "+$((LOG_START + 1))" "$LOG" 2> /dev/null | sed -n 's/^.*WARNING: *\(role .*: the workflows give its tasks to .*\)$/\1/p' | sort -u)
  fixture_users_db "$db"
  rc=0; x node "$B/smokewalk.js" --plan "$WORK/plan.json" --url "http://localhost:$APP_PORT" "${UARGS[@]}" $(smoke_mf) --login-path "$(login_path)" \
    --out "$WORK/smoke-before.json" --shots "$WORK/smoke-before-shots" || rc=$?
  app_down oldwalk
  mark_used "$db" walk; drop_copy_if "$rc" "$db"
  [ "$rc" -le 1 ] || { nj_meta agent; nj_file 11 "Smoke walk on the OLD app is INVALID (exit $rc)" "$LOG" 30 'INVALID|FAIL|credential'; }
  ! grep -q 'microflow (use --microflows)' "$LOG" 2> /dev/null ||
    note "the smoke walk SKIPPED microflow steps (UPG_SMOKE_MICROFLOWS=0): roles that reach pages only through them are judged on less; unset it to walk them on the walk's own DB copy"
  [ "$rc" != 1 ] || note "smoke walk on the old app has FAIL steps (baseline defects, listed apart): $WORK/smoke-before.json"
  # always-on journeys
  # BT-4: baseline-evidence.txt (a NO-SIGNOUT line for an app with no sign-out UI) is read here as well as at the gate
  local create=() ev=()
  [ ! -f "$WORK/create-spec.json" ] || create=(--create "$WORK/create-spec.json")
  [ ! -f "$WORK/baseline-evidence.txt" ] || ev=(--baseline-evidence "$WORK/baseline-evidence.txt")
  # BT-12: a NO-CREATE / UNREACHABLE line is checked against the --actions inventory of the OLD model: write it here too
  if [ -f "$WORK/baseline-evidence.txt" ] && [ "$DRY" != 1 ] && [ -f "$WORK/original.mpr" ]; then
    { [ -s "$WORK/actions.json" ] && [ "$WORK/actions.json" -nt "$B/action_inventory.py" ]; } \
      || must python3 "$B/action_inventory.py" "$WORK/original.mpr" --out "$WORK/actions.json"
    ev+=(--actions "$WORK/actions.json")
  fi
  must python3 "$B/gen_journeys.py" "$WORK/impact-base.json" --out-dir "$WORK/journeys-base" --roles-with-users "$roles" --data-rung "${create[@]}"
  # hand-written journeys (WORK/hand-journeys/<Role>/*.journey.json, e.g. the anonymous visitor) join the generated set
  [ ! -d "$WORK/hand-journeys" ] || cp -R "$WORK/hand-journeys/." "$WORK/journeys-base/journeys/"
  db=$(fresh_name "${X}_smoke_jbase")
  copy_db "$X_FROZEN" "$db"; setup_sql_db "$db"
  app_up oldj "$old" "$SOURCE" "$db" || die4 "old app did not start for the journeys (log: $LOG)"
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --apply
  fixture_users_db "$db"
  rc=0; xo "$WORK/journeys-base.out" python3 "$B/run_journeys.py" "$WORK/journeys-base" --label before --port "$APP_PORT" --psql "$(psql_str "$db")" \
    --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" --work "$WORK/e2e-base" --pause "$(journey_pause)" ${ev[@]+"${ev[@]}"} || rc=$?
  app_down oldj
  mark_used "$db" journeys; drop_copy_if "$rc" "$db"
  local aon=$rc
  if [ "$aon" != 0 ]; then
    nj_meta agent; nj_file 11 "Always-on journeys are not all PASS on the OLD app (exit $aon): fix the journey, drop it, or write the todo" "$WORK/journeys-base.out" 40 'FAIL|INVALID|todo|skipped|INFO'
    local guest; guest=$(sed -n 's/^guest role //p' "$WORK/journeys-base.out" 2> /dev/null | head -n 1)
    [ -z "$guest" ] || { nj_meta agent; nj_add 11 "Guest access is on: a visitor's journey is owed" "Guest role $guest
The files and an example: steps/journeys.md, Guest access. Then $(rerun_cmd). There is no switch that accepts this row."; }
    nj_meta info; nj_add 11 "Plan items" "plan: $WORK/journeys-base/plan.json (skipped, todo, not_browser). An MFA journey needs a user with an MFA type (users.json \`_mfa\`); this script cannot create one."
  fi
  oldapp_sample "$old" "$roles"   # a stop here also carries the always-on items above (one stop, both lists)
  [ "$aon" = 0 ] || nj_park
}

# VNV-1 (FEEDBACK WK-5): can the unchanged OLD app pass its own click paths? Only 5 of 36 runs in runs/HISTORY.md ended PASS; most
# ended INVALID because the generated paths failed on the old app above the gate's 30% bar, which the journeys step measured only after
# convert, update and build (Field Service rung 1: 231 of 454, found after 16 h). A sample of the action journeys, generated from the
# OLD model, is walked here on a copy of the frozen database (the same set-up as the journeys step's old-app pass), and
# oldapp_check.py says per cause what the owner must bring. Stop (exit 11) only when the sequential rule there is sure (at most 2.5% error), or when most
# paths cannot start. Time: the paths are walked in up to 4 looks and the walk ends when the answer is clear; a rerun with the same old app, paths,
# test data and users takes the stored result (state/oldapp-sample.json) and starts nothing.
# UPG_OLDAPP_SAMPLE=N paths (default 60; 0 = off). The answer "go" (oldapp-accept.txt) goes on without the sample.
# It is an optional check: a fault in it (generator, app start, disk) is a note, never the end of the run (oldapp_walk runs in a subshell).
oldapp_sample() { # oldapp_sample OLD_MDA ROLES
  local n=${UPG_OLDAPP_SAMPLE:-60} rc=0
  [ "$n" != 0 ] || { note "old-app sample off (UPG_OLDAPP_SAMPLE=0): whether the old app passes its own click paths is first measured in the journeys step"; return 0; }
  if [ "$DRY" = 1 ]; then
    say "+ gen_journeys.py $WORK/impact-base.json --actions $WORK/actions.json --out-dir $WORK/journeys-pre; oldapp_check.py pick --n $n; the stored result when nothing changed, else per look: run_journeys.py --label look<i> --only <paths> --work $WORK/e2e-oldapp; oldapp_check.py judge --sample --look <i> (exit 5 = next look, 3 or 4 = stop 11)"
    return 0
  fi
  if grep -qE '^go([^[:alnum:]]|$)' "$WORK/oldapp-accept.txt" 2> /dev/null; then
    note "old-app sample not walked: the owner chose to go on without this check (oldapp-accept.txt): the full walk in the journeys step decides. To measure again, delete that file"
    return 0
  fi
  [ -f "$WORK/original.mpr" ] || { note "old-app sample not walked: no original.mpr to generate the click paths from"; return 0; }
  rm -f "$WORK/oldapp-check.rc" "$WORK/oldapp-check.db" "$WORK/oldapp-check.json"   # no earlier answer may reach the proposal when this walk fails
  # the walk's own APPS_UP is lost with its subshell: name its app here, so a run that is stopped (Ctrl-C, kill) stops it too
  local was=(${APPS_UP[@]+"${APPS_UP[@]}"}); APPS_UP+=(oldjs)
  ( oldapp_walk "$1" "$2" "$n" ) || rc=$?
  APPS_UP=(${was[@]+"${was[@]}"})
  if [ "$rc" != 0 ]; then
    app_down oldjs; [ -z "${UPG_STANDIN:-}" ] || heal_standin_stop
    [ ! -s "$WORK/oldapp-check.db" ] || drop_copy "$(cat "$WORK/oldapp-check.db")"
    say "old-app sample: NOT MEASURED, a fault in this optional check (exit $rc, see $LOG). The run goes on."
    note "old-app sample NOT MEASURED: a fault in this optional check (exit $rc, log: $LOG); whether the old app passes its own click paths is first measured in the journeys step"
    return 0
  fi
  [ -s "$WORK/oldapp-check.rc" ] || return 0   # nothing to judge, the walk said why
  rc=$(cat "$WORK/oldapp-check.rc")
  say "$(head -n 1 "$WORK/oldapp-check.out")"
  local q title
  case "$rc" in
    0) note "$(head -n 1 "$WORK/oldapp-check.out") ($WORK/oldapp-check.md)"; return 0 ;;
    3) title="The old app very likely cannot pass its own tests (a sample of its click paths, before any change)"
       q="The unchanged old app already fails too many of its own click paths, so the upgrade very likely gets no journeys verdict. What should we do?" ;;
    4) title="Most click paths cannot start on the old app: the first step of a role fails (a sample, before any change)"
       q="Most click paths cannot start on the unchanged old app, because the first page of a role lacks what they click. What should we do?" ;;
    *) note "oldapp_check.py exit $rc: the old-app sample is not judged (see $WORK/oldapp-check.out)"; return 0 ;;
  esac
  # B5-3: with the confirmed key-user processes as the bar the generated paths do not block at the gate, so here they only warn
  if [ "${JOURNEY_BAR:-}" = processes ] || grep -qE '^[[:space:]]*JOURNEY_BAR=.?processes' "$WORK/gate.conf" 2> /dev/null; then
    note "WARNING, no stop (JOURNEY_BAR=processes: the confirmed key-user processes decide): $(head -n 1 "$WORK/oldapp-check.out") ($WORK/oldapp-check.md)"; return 0
  fi
  local od="data|Bring what the old app needs, then rerun|Rows: put them in $WORK/test-setup.sql and rerun with --from basewalk. A whole database: load it in the container $PGC under its own name, run (you, the toolkit never does): docker exec $PGC dropdb -U mendix $X_FROZEN   and rerun with --from baseline --seed-from YOUR_DATABASE. Without that drop the kept database is used again and this stop comes back. Paths that need an open task or a workflow: SQL cannot build one, so bring a database with running workflows, or confirmed key-user processes with JOURNEY_BAR=processes. Nothing in the app has changed yet."
  local og="go|Go on without this check|Step basewalk runs again first, without this sample. The full walk of all click paths in the journeys step still runs and decides, and it takes hours; when the old app fails it too, the end result is INVALID at best. Build, data, screens and the rest are checked either way."
  nj_meta person "$q" "data" "$od" "$og"; nj_writes "go|oldapp-accept.txt|go: go on without the old-app sample; the full walk in the journeys step decides"
  nj_file 11 "$title" "$WORK/oldapp-check.md" 60
  nj_park   # Interview mode auto: parked with the always-on items, the run goes on
}
oldapp_walk() { # oldapp_walk OLD_MDA ROLES N: walk the sample or take the stored result; the judge's exit code goes to oldapp-check.rc
  local n=$3 ids db rc=0 SC=() create=() si=()
  [ -z "${UPG_STANDIN:-}" ] || si=(--standin)   # the journeys step's own set-up: the same stand-in APIs, the same generated paths
  { [ -s "$WORK/actions.json" ] && [ "$WORK/actions.json" -nt "$B/action_inventory.py" ]; } \
    || must python3 "$B/action_inventory.py" "$WORK/original.mpr" --out "$WORK/actions.json"
  scope_run
  [ ! -f "$WORK/create-spec.json" ] || create=(--create "$WORK/create-spec.json")
  rm -rf "$WORK/journeys-pre"
  must python3 "$B/gen_journeys.py" "$WORK/impact-base.json" --actions "$WORK/actions.json" --out-dir "$WORK/journeys-pre" --roles-with-users "$2" \
    --users "$WORK/users.json" --data-rung ${create[@]+"${create[@]}"} ${si[@]+"${si[@]}"} ${SC[@]+"${SC[@]}"}
  local plan="$WORK/journeys-pre/looks.json" store="$WORK/state/oldapp-sample.json" i=0 same est t0 min walked jr=2
  ids=$(python3 "$B/oldapp_check.py" pick "$WORK/journeys-pre" --n "$n" --plan "$plan") || die4 "oldapp_check.py pick failed"
  [ -n "$ids" ] || { note "old-app sample: no action journey was generated, nothing to sample"; return 0; }
  say "old-app sample: taking a fingerprint of the test database $X_FROZEN, to see whether a stored result still holds (a large database takes minutes)"
  same=$(oldapp_inputs "$1" "$2" "$plan" "$store") || same="NEW"
  if [ "${same%% *}" = SAME ]; then
    i=$(find "$WORK/e2e-oldapp" -mindepth 2 -maxdepth 2 -name summary.json 2> /dev/null | wc -l) || i=0
    rc=5; [ "$i" -lt 1 ] || { rc=0; oldapp_judge "$plan" $((i - 1)) || rc=$?; }
    case "$rc" in
      0|3|4) note "old-app sample not walked again: the old app, its click paths, the test data and the users are the same as in the stored walk (${same#SAME }). To walk it anyway: rm $store" ;;
      *) same="CHANGED the stored results" ;;
    esac
  fi
  if [ "${same%% *}" != SAME ]; then
    case "$same" in CHANGED*) note "old-app sample walked again: changed since the stored walk: ${same#CHANGED }" ;; esac
    est=$(python3 "$B/oldapp_check.py" minutes --plan "$plan" --pace "$WORK/state/journeys-pace.tsv") || est="expected time unknown"
    say "old-app sample: $est. It ends as soon as the answer is clear."
    rm -rf "$WORK/e2e-oldapp" "$store"
    t0=$(date +%s); fixtures_start
    [ "${#si[@]}" = 0 ] || heal_standin_start
    db=$(fresh_name "${X}_smoke_jsample"); echo "$db" > "$WORK/oldapp-check.db"; copy_db "$X_FROZEN" "$db"; fixture_db "$db"
    kill -0 $$ 2> /dev/null || exit 0   # the run itself was stopped ($$ is the run, not this subshell): start no app nobody will stop
    app_up oldjs "$1" "$SOURCE" "$db" || die4 "old app did not start for the old-app sample (log: $LOG)"
    must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$2" --sole-target --apply
    fixture_users_db "$db"
    : > "$WORK/oldapp-sample.out"
    i=0; rc=5
    while [ "$rc" = 5 ]; do
      ids=$(python3 "$B/oldapp_check.py" look "$plan" "$i") || ids=""
      [ -n "$ids" ] || break
      # --pause 10, not 50: a signed-out session is freed within 45 s and a role run takes longer than 10 s, so at most 3 of the trial runtime's
      # 6 sessions are held; a refused sign-in is retried after 65 s and, failing that, "not measured"
      jr=0; xo "$WORK/oldapp-sample.look" python3 "$B/run_journeys.py" "$WORK/journeys-pre" --label "look$((i + 1))" --only "$ids" --entry-state "$WORK/journeys-pre/entry-state.json" \
        --port "$APP_PORT" --psql "$(psql_str "$db")" --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" \
        --work "$WORK/e2e-oldapp" --pause 10 --actions "$WORK/actions.json" || jr=$?
      kill -0 $$ 2> /dev/null || exit 0   # stopped during the look: the app is down, and a new run may already use its name
      cat "$WORK/oldapp-sample.look" >> "$WORK/oldapp-sample.out"
      [ "$jr" != 2 ] || break
      rc=0; oldapp_judge "$plan" "$i" || rc=$?
      i=$((i + 1))
    done
    rm -f "$WORK/oldapp-sample.look"
    app_down oldjs
    [ "${#si[@]}" = 0 ] || heal_standin_stop
    mark_used "$db" journeys; drop_copy "$db"   # failures on the old app are what is measured here: the copy is not kept
    [ "$jr" != 2 ] || { note "old-app sample: run_journeys.py exit 2 (could not start), not judged: $WORK/oldapp-sample.out"; return 0; }
    min=$(( ($(date +%s) - t0 + 30) / 60 ))
    walked=$(python3 -I -c 'import json, sys; d = json.load(open(sys.argv[1])); print(d["total"])' "$WORK/oldapp-check.json" 2> /dev/null) || walked=0
    say "old-app sample: took $min min for $walked paths, the app start included (expected: $est)"
    case "$rc" in 0|3|4) python3 "$B/oldapp_check.py" keep --store "$store" --check "$WORK/oldapp-check.json" --walked "$walked" --minutes "$min" > /dev/null || true ;; esac
  fi
  echo "$rc" > "$WORK/oldapp-check.rc"
}

oldapp_judge() { # oldapp_judge PLAN LOOK: judge what is walked so far (exit 5 = not clear yet, walk the next look)
  xo "$WORK/oldapp-check.out" python3 "$B/oldapp_check.py" judge "$WORK/e2e-oldapp" --sample --plan "$1" --look "$2" --frozen "$X_FROZEN" --pg "$PGC" --work "$WORK" --md "$WORK/oldapp-check.md" --json "$WORK/oldapp-check.json"
}
# Seconds between two batches of click tests. 10 is enough for the sign-outs (run_journeys.py waits longer by itself when short batches fill the
# trial runtime's 6 seats); it was 50, more than a third of the click test time in the 11.18 field run. Teamcenter allows an account one session
# at a time (TC-6, steps/journeys.md) and two batches can use the same account: with its connector in the app the session gets the 50 s to end.
journey_pause() {
  if [ -n "${UPG_JOURNEYS_PAUSE:-}" ]; then echo "$UPG_JOURNEYS_PAUSE"
  elif grep -qs '"name": *"TcConnector"' "$WORK/localedits.json"; then echo 50; else echo 10; fi
}
oldapp_inputs() { # oldapp_inputs OLD_MDA ROLES PLAN STORE [GEN]: with GEN (and an empty PLAN) the full walk of the journeys step. SAME ..., CHANGED <what> or NEW; everything the walk's result depends on
  # the frozen database by its content: it can be filled again under the same name. A dump that fails is never "the same"
  local q=() f dump ent
  ent=$(smoke_entity_args 2> /dev/null) || ent=""   # T37: other user entities are other test users
  dump=$(docker exec "$PGC" sh -c '{ pg_dump -U mendix "$1" || echo "failed $(date) $$"; } | grep -v "^.\(un\)\{0,1\}restrict " | sha256sum' _ "$X_FROZEN" 2> /dev/null) || dump="failed $(date) $$"
  for f in test-setup.sql test-setup-users.sql; do q+=(--file "the test data=$WORK/$f"); done
  [ ! -d "$WORK/demo-files" ] || q+=(--dir "the test data=$WORK/demo-files")
  q+=(--file "the app settings=$WORK/env-values.json")
  ! nats_on || q+=(--text "the app settings=test broker" --file "the app settings=$B/natsfixture.py")
  # the stand-in's own files are written while it serves: hash what decides its answers, never overrides.json
  if [ -n "${UPG_STANDIN:-}" ]; then
    q+=(--text "the stand-in APIs=on" --file "the stand-in APIs=$B/apimock.py" --file "the stand-in APIs=$WORK/apimock-classify.txt")
    [ ! -d "$WORK/apimock-recorded" ] || q+=(--dir "the stand-in APIs=$WORK/apimock-recorded")
    [ -z "${5:-}" ] || q+=(--file "the stand-in APIs=$MPR")   # it answers from the new model too
  fi
  local which=(--plan "$3" --gen "$WORK/journeys-pre")
  if [ -n "${5:-}" ]; then
    which=(--whole --gen "$5")
    q+=(--file "the action list=$WORK/actions.json" --text "the cap on the paths=max ${UPG_JOURNEYS_MAX:-}" --text "the pause between batches=$(journey_pause)")
  fi
  python3 "$B/oldapp_check.py" inputs "${which[@]}" --store "$4" --file "the old app=$1" --text "the old app=$SOURCE" \
    --text "the test data=$dump" --file "the test users=$WORK/users.json" --text "the test users=$2 $(login_path)${ent:+ $ent}" "${q[@]}"
}

# propose (trust spec section 2): nothing in the app model changes before a person signs $WORK/PROPOSAL.md.
# Scripts: action_inventory.py + apimock.py inventory on the original model (their output is a proposal input), proposal.py.
interview_unattended() { # auto takes the recommendations at propose the same way
  case "${UPG_INTERVIEW_MODE:-}" in unattended|auto) return 0 ;; esac
  grep -qiE '^Interview mode:[[:space:]]*(unattended|auto)' "$WORK/interview-mode.txt" 2> /dev/null
}
interview_auto() {
  [ "${UPG_INTERVIEW_MODE:-}" = auto ] || grep -qiE '^Interview mode:[[:space:]]*auto' "$WORK/interview-mode.txt" 2> /dev/null
}
scope_run() { # journey_scope.py on the OLD model: sets SC=(--scope FILE) for gen_journeys.py, or SC=() when it cannot run
  SC=()
  [ -s "$WORK/actions.json" ] && [ -f "$WORK/original.mpr" ] || return 0
  local sa=(--out "$WORK/journey-scope.json" --md "$WORK/journey-scope.md") rc=0
  [ ! -s "$WORK/localedits.json" ] || sa+=(--localedits "$WORK/localedits.json")
  [ ! -s "$WORK/usage.json" ] || sa+=(--usage "$WORK/usage.json")   # optional: without it nothing is said about usage
  [ ! -s "$WORK/vendor-modules.txt" ] || sa+=(--vendor "$(tr '\n' ',' < "$WORK/vendor-modules.txt" | sed 's/,$//')")
  [ ! -d "$APP/javasource" ] || sa+=(--code-root "$APP")
  xo "$WORK/journey-scope.out" python3 "$B/journey_scope.py" "$WORK/actions.json" --model "$WORK/original.mpr" "${sa[@]}" || rc=$?
  if [ "$rc" = 0 ]; then
    SC=(--scope "$WORK/journey-scope.json")
    # why the reachable actions have no click path (read only; a failure only loses the cause text of the INVALID rows)
    if xo "$WORK/click-causes.out" python3 "$B/click_causes.py" "$WORK/actions.json" --model "$WORK/original.mpr" --scope "$WORK/journey-scope.json" \
         --out "$WORK/click-causes.json" --md "$WORK/click-causes.md"; then SC+=(--causes "$WORK/click-causes.json"); fi
  else note "journey_scope.py exit $rc: every action counts toward the journeys rung (see $WORK/journey-scope.out)"; fi
}
proposal_args() { # sets PA for proposal.py
  PA=(--work "$WORK" --source "$SOURCE" --target "$TARGET" --app "$APP")
  [ -z "$TARGET2" ] || PA+=(--target2 "$TARGET2")
  [ ! -f "$WORK/original.mpr" ] || PA+=(--original "$WORK/original.mpr")
  ! interview_unattended || PA+=(--unattended)
}
proposal_stop() { # proposal_stop RC: rc 14 / 15 end the run with NEEDS-JUDGMENT.md, anything else but 0 is a failed fixed step
  case "$1" in
    0) return 0 ;;
    14) nj_meta person "Do you approve the upgrade plan?" "approve" "approve|Approve and continue|Signs with your Git name; nothing in the app changes before this." "change|Change a choice first|Answer the plan questions, then approve."; nj_add 14 "Upgrade proposal awaits sign-off: read $WORK/PROPOSAL.md" "$(head -n 3 "$WORK/proposal.out" 2> /dev/null)
Nothing in the app model has changed. In the chat: \`python3 $B/decisions.py summary --work $WORK\` shows the questions that need
your own answer and what signing accepts; answer them, then type \"I sign\" and your name (steps/propose.md). Or answer and approve in the live cockpit
(there the approval carries your Git name).
To stop on purpose, write \`Status: PAUSED <reason>\` in PROPOSAL.md section 6. Then run the command at the top of this file."
       nj_meta info; nj_file 14 "PROPOSAL.md (head)" "$WORK/PROPOSAL.md" 30 ;;
    15) nj_meta info; nj_add 15 "Upgrade proposal PAUSED by the owner" "$(head -n 3 "$WORK/proposal.out" 2> /dev/null)
The run stopped on purpose; no step after propose has run. Resume: remove the \`Status: PAUSED\` line from $WORK/PROPOSAL.md section 6, write \`Signed-off: <name> <yyyy-mm-dd>\`, then
    $(rerun_cmd)" ;;
    *) die4 "proposal.py failed (exit $1), see $WORK/proposal.out" ;;
  esac
  nj_flush
}
# Dojo to React (B6-4) on every run, against the last rung: the move is part of each upgrade, not a later project. Cold
# test WM1: the pipeline never ran dojo_report.py, so 144 legacy core widgets in 83 documents showed up nowhere.
# AGO1: it read $WORK/original.mpr, a bare .mpr copy with no widgets/, javascriptsource/ or theme/ beside it, and said
# "0 packages" for an app with 42 (16 Dojo). It reads the app folder, like replacement_report.
dojo_report() {
  [ "$DRY" != 1 ] || { say "+ dojo_report.py $APP --to ${TARGET2:-$TARGET} --out $WORK/dojo-react.md"; return 0; }
  [ -d "${APP:-/nonexistent}" ] || return 0
  local rc=0
  xo "$WORK/dojo-react.out" python3 "$B/dojo_report.py" "$APP" --to "${TARGET2:-$TARGET}" --out "$WORK/dojo-react.md" || rc=$?
  case "$rc" in
    0) ;;
    2) note "dojo_report.py exit 2: $(grep -m1 -E 'INVALID|cannot read' "$WORK/dojo-react.out" 2> /dev/null || echo 'the app or a table could not be read'); the proposal says dojo-react.md not measured, see $WORK/dojo-react.out" ;;
    *) note "dojo_report.py exit $rc, see $WORK/dojo-react.out" ;;
  esac
}

# Replacements (B6) on every run, against the last rung, like dojo_report. Cold CMM: rung 2 built and walked 11.12.7 with
# MicroflowTimer 4.0.3 on the mix wizard pages; R38 (mx.logger, removed in 11.0) names it from the .mpk, but only the
# agent's triage item 10 ran replacement_check.py, so the unattended proposal said "not measured: replacements.md" and
# the wizard steps never rendered (TypeError reading 'debug').
# brain coverage card (research/brain-coverage.md, GH-233): which of the plan's modules the brain knows, partly knows or has no
# table for, before anyone reads release-impact.md; a report, never a stop (exit 1 = some module PARTLY or UNKNOWN)
brain_coverage() {
  [ "$DRY" != 1 ] || { say "+ braincover.py --plan $WORK/module-jumps.txt --to $TARGET --md $WORK/brain-coverage.md"; return 0; }
  [ -f "$WORK/module-jumps.txt" ] || return 0
  local rc=0 inst=(); [ -f "$WORK/modules-installed.txt" ] && inst=(--installed "$WORK/modules-installed.txt")
  xo "$WORK/brain-coverage.out" python3 "$B/braincover.py" --plan "$WORK/module-jumps.txt" ${inst[@]+"${inst[@]}"} --to "$TARGET" --md "$WORK/brain-coverage.md" || rc=$?
  case "$rc" in
    0|1) note "$(head -1 "$WORK/brain-coverage.out"), see $WORK/brain-coverage.md" ;;
    *) note "braincover.py exit $rc: no coverage card, see $WORK/brain-coverage.out" ;;
  esac
  return 0
}
replacement_report() {
  [ "$DRY" != 1 ] || { say "+ replacement_check.py $APP --to ${TARGET2:-$TARGET} --out $WORK/replacements.md"; say "+ javaapi.py $APP --json $WORK/java-api.json --md $WORK/java-api.md"; return 0; }
  [ -d "${APP:-/nonexistent}" ] || return 0
  local rc=0
  xo "$WORK/replacements.out" python3 "$B/replacement_check.py" "$APP" --to "${TARGET2:-$TARGET}" --out "$WORK/replacements.md" || rc=$?
  case "$rc" in
    0) ;;
    1) note "replacement_check.py: $(grep -cE '^HIT ' "$WORK/replacements.out" 2> /dev/null || true) HIT row(s) for ${TARGET2:-$TARGET} (open in the proposal), see $WORK/replacements.md" ;;
    2) note "replacement_check.py exit 2: the app could not be read or an extra rule table failed ($(grep -cE '^HIT ' "$WORK/replacements.out" 2> /dev/null || true) HIT row(s) printed for ${TARGET2:-$TARGET}), see $WORK/replacements.out" ;;
    *) note "replacement_check.py exit $rc, see $WORK/replacements.out" ;;
  esac
  # the Java rows (R18 removed API, R30 changedDate/changedBy) per call site: removed API -> replacement call, effort, release note
  # row; the proposal closes a row with no call site ("checked: not used in this app") and names the fix on the others (cold run)
  rc=0; xo "$WORK/java-api.out" python3 "$B/javaapi.py" "$APP" --json "$WORK/java-api.json" --md "$WORK/java-api.md" || rc=$?
  [ "$rc" -le 1 ] || note "javaapi.py exit $rc: the Java rows have no per-call fix (see $WORK/java-api.out)"
}

# GM-12: the target packages of the planned updates are read for calls into modules the app does not have; proposal.py
# makes each one a section-3 item "needs module X". Run at propose (plan.txt exists then), fresh each time: the plan may change.
absent_modules_report() {
  local pf=(--plan-file "$WORK/plan.txt")
  [ ! -f "$WORK/plan-pre.txt" ] || pf+=(--plan-file "$WORK/plan-pre.txt")   # the pre-convert updates are planned and checked too
  [ "$DRY" != 1 ] || { say "+ absentmods.py $WORK/original.mpr ${pf[*]} --json $WORK/absentmods.json"; return 0; }
  [ -f "$WORK/plan.txt" ] && [ -e "$WORK/original.mpr" ] || return 0
  local rc=0
  rm -f "$WORK/absentmods.json"   # a failed or crashed rerun must not leave an earlier run's answer for proposal.py
  xo "$WORK/absentmods.out" python3 "$B/absentmods.py" "$WORK/original.mpr" "${pf[@]}" --json "$WORK/absentmods.json" || rc=$?
  # a Python traceback also exits 1: it is NEEDS only when the output has a NEEDS line
  if [ "$rc" = 1 ] && ! grep -q '^NEEDS ' "$WORK/absentmods.out" 2> /dev/null; then rc=9; fi
  case "$rc" in
    0) ;;
    1) note "absentmods.py: $(grep -c '^NEEDS ' "$WORK/absentmods.out" 2> /dev/null || true) absent module(s) a planned update calls (section 3 of the proposal), see $WORK/absentmods.out" ;;
    3) note "absentmods.py: a planned update's package is not in the cache: NOT CHECKED, not clean, see $WORK/absentmods.out" ;;
    *) note "absentmods.py failed (exit $rc, no NEEDS line): calls into absent modules NOT CHECKED, see $WORK/absentmods.out" ;;
  esac
}

# GF-39: own documents that call something a planned package no longer has (CE1613 after the update) are a section-3 item BEFORE the
# sign-off. The update step ran this too late (a field run met 21 CE1613 for a dropped admin-option microflow). Fresh each time.
own_gone_report() {
  local pf=()
  [ ! -f "$WORK/plan-pre.txt" ] || pf+=(--plan-file "$WORK/plan-pre.txt")   # pre-convert plan FIRST: crosscalls keeps the last version of a module (plan.txt = where it ends); same files in triage and update, so owngone.out never changes under a signature
  pf+=(--plan-file "$WORK/plan.txt")
  [ "$DRY" != 1 ] || { say "+ crosscalls.py $WORK/original.mpr --kept '' --own ${pf[*]} > $WORK/owngone.out"; return 0; }
  [ -f "$WORK/plan.txt" ] && [ -e "$WORK/original.mpr" ] || return 0
  local rc=0
  rm -f "$WORK/owngone.out"
  xo "$WORK/owngone.out" python3 "$B/crosscalls.py" "$WORK/original.mpr" --kept '' --own "${pf[@]}" || rc=$?
  case "$rc" in
    0) ;;
    1) note "crosscalls --own: own modules use $(grep -c '^  GONE' "$WORK/owngone.out" 2> /dev/null || true) target(s) the plan versions drop (section 3 of the proposal), see $WORK/owngone.out" ;;
    3) note "crosscalls --own: $(sed -n 's/^crosscalls: \(targets NOT CHECKED for .*\) (the NOTE lines say why)$/\1/p' "$WORK/owngone.out"), see $WORK/owngone.out" ;;
    *) note "crosscalls --own exit $rc: own modules NOT checked against the plan versions, see $WORK/owngone.out" ;;
  esac
}

# issue #397 T24: own layouts with classes the plan's Atlas 4 drops (a copied Atlas 3 top bar) are a section-3 item before the sign-off. Kept
# while the plan is the same, like planloss: after the repair the app's own styling no longer shows what was asked.
atlas_layout_report() {
  local pf=() rc=0 f j="$WORK/atlaslayouts.json"
  [ ! -f "$WORK/plan-pre.txt" ] || pf+=(--plan-file "$WORK/plan-pre.txt")   # pre-convert plan first: the last version of a module wins
  pf+=(--plan-file "$WORK/plan.txt")
  [ "$DRY" != 1 ] || { say "+ atlaslayouts.py $WORK/original.mpr --app $APP ${pf[*]} --json $j"; return 0; }
  [ -f "$WORK/plan.txt" ] && [ -e "$WORK/original.mpr" ] || return 0
  if [ -s "$j" ] && grep -q '"not_checked": ""' "$j"; then
    for f in "$WORK/plan.txt" "$WORK/plan-pre.txt" "$WORK/original.mpr" "$B/atlaslayouts.py"; do [ ! "$f" -nt "$j" ] || rc=1; done
    [ "$rc" = 1 ] || return 0
  fi
  rm -f "$j"; rc=0
  xo "$WORK/atlaslayouts.out" python3 "$B/atlaslayouts.py" "$WORK/original.mpr" --app "$APP" "${pf[@]}" --json "$j" || rc=$?
  # a Python traceback also exits 1: it is a finding only when the output has a LAYOUT line
  if [ "$rc" = 1 ] && ! grep -q '^LAYOUT ' "$WORK/atlaslayouts.out" 2> /dev/null; then rc=9; fi
  case "$rc" in
    0) ;;
    1) note "atlaslayouts.py: $(grep -c '^LAYOUT ' "$WORK/atlaslayouts.out") own layout(s) use classes Atlas 4 drops or changes (section 3 of the proposal), see $WORK/atlaslayouts.out" ;;
    3) note "atlaslayouts.py: Atlas_Core's styling cannot be read on both sides: own layouts NOT CHECKED, not clean, see $WORK/atlaslayouts.out" ;;
    *) note "atlaslayouts.py failed (exit $rc): own layouts NOT CHECKED against Atlas 4, see $WORK/atlaslayouts.out" ;;
  esac
}

# 11.18 field run: planned updates that need each other (design properties of the packages) and the stored data they drop, one owner
# question before the first update. Kept while the plan is the same: after an update the app no longer shows what it needed.
plan_loss_report() {
  local pf=() rc=0 f
  [ ! -f "$WORK/plan-pre.txt" ] || pf+=(--plan-file "$WORK/plan-pre.txt")   # pre-convert plan first: the last version of a module wins
  pf+=(--plan-file "$WORK/plan.txt" --target "$TARGET")
  [ "$DRY" != 1 ] || { say "+ planloss.py report --work $WORK --original $WORK/original.mpr --app $APP ${pf[*]}"; return 0; }
  [ -f "$WORK/plan.txt" ] && [ -e "$WORK/original.mpr" ] || return 0
  if [ -s "$WORK/planloss.json" ]; then
    for f in "$WORK/plan.txt" "$WORK/plan-pre.txt" "$WORK/original.mpr" "$WORK/localedits.json" "$B/planloss.py"; do [ ! "$f" -nt "$WORK/planloss.json" ] || rc=1; done
    [ "$rc" = 1 ] || ! python3 "$B/planloss.py" fresh --work "$WORK" || return 0   # not fresh: a package that was missing is there now, or the file was changed
  fi
  rm -f "$WORK/planloss.json"; rc=0
  xo "$WORK/planloss.out" python3 "$B/planloss.py" report --work "$WORK" --original "$WORK/original.mpr" --app "$APP" "${pf[@]}" || rc=$?
  if [ "$rc" = 1 ] && grep -q '^GROUP ' "$WORK/planloss.out"; then note "planloss: $(grep -c '^GROUP ' "$WORK/planloss.out") group(s) of module updates that need each other are one question in section 3 of the proposal, see $WORK/planloss.out"
  elif [ "$rc" != 0 ]; then note "planloss.py exit $rc: linked updates and the data they drop NOT CHECKED before the update, see $WORK/planloss.out"; fi
  ! grep -q '^UNSEEN ' "$WORK/planloss.out" || note "planloss: the screens of $(sed -n 's/^UNSEEN .*modules=\([^ ]*\).*/\1/p' "$WORK/planloss.out" | tr ',' '\n' | grep -c .) module(s) could not be fully compared; $(grep -c '^UNSEEN ' "$WORK/planloss.out") question(s) in section 3 of the proposal, without an answer they stay at their version and the convert goes on"
}
# A person's answer on that question, into approved.txt / step-keep.txt; an unattended line approves nothing (planloss.py apply).
plan_loss_apply() {
  if [ "$DRY" = 1 ]; then x python3 "$B/planloss.py" apply --work "$WORK"; return 0; fi
  local rc=0   # also without a planloss.json: the lines of an answer that can no longer be checked are taken back
  xo "$WORK/planloss-apply.out" python3 "$B/planloss.py" apply --work "$WORK" || rc=$?
  [ ! -s "$WORK/planloss-apply.out" ] || note "planloss: $(head -3 "$WORK/planloss-apply.out" | tr '\n' ';')"
  [ "$rc" -le 1 ] || note "planloss.py apply exit $rc: the answer on linked updates was not read, see $WORK/planloss-apply.out"
}
# 11.18 field run: an unattended run learned after the whole baseline that the convert waits for a person (old file documents). Said at the
# end of triage instead; the hold itself stays as it is, and only a person's answer on the P-n item ends it.
answers_ahead() {
  [ "$DRY" != 1 ] || { say "+ proposal.py --ahead --work $WORK (answers the convert will wait for)"; return 0; }
  local rc=0 n
  rm -f "$WORK/answers-needed.txt"
  proposal_args
  python3 "$B/proposal.py" "${PA[@]}" --ahead > "$WORK/answers-needed.tmp" 2>&1 || rc=$?
  n=$(grep -cE '^[a-z]+: ' "$WORK/answers-needed.tmp" || true)
  if [ "$rc" = 1 ] && [ "$n" -gt 0 ]; then
    mv "$WORK/answers-needed.tmp" "$WORK/answers-needed.txt"
    say "ANSWER NEEDED FROM A PERSON before the convert, also in an unattended run: $n item(s), see $WORK/answers-needed.txt"
    grep -E '^[a-z]+: ' "$WORK/answers-needed.txt" | while IFS= read -r l; do say "  $l"; done
    note "$n item(s) will hold the convert until a person answers them; ask now, the answer is recorded on the P-n item once the proposal exists: $(grep -E '^[a-z]+: ' "$WORK/answers-needed.txt" | tr '\n' ';')"
  elif [ "$rc" != 0 ]; then note "proposal.py --ahead exit $rc: answers the convert will wait for not listed early, see $WORK/answers-needed.tmp"
  else rm -f "$WORK/answers-needed.tmp"; fi
  # #387: these never hold the convert, so what silence means is said here, before the first update
  local un; un=$(python3 "$B/planloss.py" open --work "$WORK" 2>> "${LOG:-/dev/null}" | paste -sd, - || true)
  [ -n "$un" ] || return 0
  n=$(printf '%s' "$un" | tr ',' '\n' | grep -c .)
  say "ANSWER WANTED FROM A PERSON before the module updates: may the update of $n module(s) replace changes made in the app that the run lists or could not see? Not answered = $n module(s) stay old and the build may stop: ${un//,/, }"
  note "may the update of ${un//,/, } replace changes made in the app that the run lists or could not see? Not answered = $n module(s) stay old and the build may stop; the convert does not wait for it"
}

# TCU-2: the app's own use of the Teamcenter connector against the plan's target package (static, no Teamcenter system). Findings go to the
# proposal; a package not in the cache is exit 3 = NOT COMPARED, never clean. Fresh each time, like owngone.out.
tc_connector_report() {
  local pf=()
  [ ! -f "$WORK/plan-pre.txt" ] || pf+=(--plan-file "$WORK/plan-pre.txt")
  pf+=(--plan-file "$WORK/plan.txt")
  [ "$DRY" != 1 ] || { say "+ tcconnector.py $WORK/original.mpr ${pf[*]} --json $WORK/tcconnector.json --md $WORK/tcconnector.md"; return 0; }
  [ -f "$WORK/plan.txt" ] && [ -e "$WORK/original.mpr" ] || return 0
  local rc=0
  rm -f "$WORK/tcconnector.json" "$WORK/tcconnector.md"
  xo "$WORK/tcconnector.out" python3 "$B/tcconnector.py" "$WORK/original.mpr" "${pf[@]}" --json "$WORK/tcconnector.json" --md "$WORK/tcconnector.md" || rc=$?
  case "$rc" in
    0) ;;
    1) note "tcconnector.py: $(grep -cE '^(REMOVED|RENAMED|CHANGED TYPE|CLASH|BO MAPPING) ' "$WORK/tcconnector.out" 2> /dev/null || true) own use(s) of the Teamcenter connector the target changes (section 3 of the proposal), see $WORK/tcconnector.md" ;;
    3) note "tcconnector.py: the target connector package is not in the cache: NOT COMPARED, not clean, see $WORK/tcconnector.out" ;;
    *) note "tcconnector.py failed (exit $rc): the Teamcenter connector use NOT checked, see $WORK/tcconnector.out" ;;
  esac
}

step_propose() {
  local rc=0
  absent_modules_report
  own_gone_report
  atlas_layout_report
  plan_loss_report
  tc_connector_report
  ext_docs_report   # again: the item goes away once someone committed the add-on
  # a run whose triage predates the report
  [ -s "$WORK/dojo-react.md" ] || dojo_report
  [ -s "$WORK/replacements.md" ] || replacement_report
  if [ "$DRY" = 1 ]; then
    say "+ action_inventory.py $WORK/original.mpr --out $WORK/actions.json; apimock.py inventory $WORK/original.mpr --json $WORK/apimock-inventory.json"
    say "+ proposal.py --work $WORK --source $SOURCE --target $TARGET (exit 14 unsigned, 15 PAUSED, 0 signed or unattended)"
    return 0
  fi
  if [ -f "$WORK/original.mpr" ]; then
    # the same file and the same freshness rule as the journeys step, so that step finds it done
    if [ ! -s "$WORK/actions.json" ] || [ ! "$WORK/actions.json" -nt "$B/action_inventory.py" ]; then
      rc=0; xo "$WORK/actions.out" python3 "$B/action_inventory.py" "$WORK/original.mpr" --out "$WORK/actions.json" || rc=$?
      [ "$rc" = 0 ] || note "action_inventory.py exit $rc: the proposal shows the action count as not measured (see $WORK/actions.out)"
    fi
    scope_run   # the triage line "journeys in scope: N reachable, M out of scope (...)" the proposal cites
    rc=0; xo "$WORK/apimock-inventory.out" python3 "$B/apimock.py" inventory "$WORK/original.mpr" --json "$WORK/apimock-inventory.json" || rc=$?
    [ "$rc" -le 3 ] || note "apimock.py inventory exit $rc: the proposal lists external systems as not measured (see $WORK/apimock-inventory.out)"
    # every version reviews its stand-ins again, as a step of its own; rung 2 compares with the inventory of rung 1
    if [ -s "$WORK/apimock-inventory.json" ]; then
      local prev=(); [ "$(basename "$WORK")" != rung2 ] || [ ! -s "$WORK/../apimock-inventory.json" ] || prev=(--previous "$WORK/../apimock-inventory.json")
      python3 "$B/steps.py" standins --work "$WORK" --inventory "$WORK/apimock-inventory.json" ${prev[@]+"${prev[@]}"} --by toolkit >> "$LOG" 2>&1 ||
        note "steps.py standins failed: the stand-ins of this version are not a step (see $LOG)"
    fi
  else
    note "no original.mpr: the proposal counts no modules, pages, microflows or actions"
  fi
  proposal_args
  rc=0; python3 "$B/proposal.py" "${PA[@]}" > "$WORK/proposal.out" 2>&1 || rc=$?
  cat "$WORK/proposal.out" >> "$LOG"
  if [ "$rc" = 0 ] && interview_unattended && [ "$(python3 "$B/proposal.py" --status --work "$WORK")" != signed ]; then
    note "proposal not signed: Interview mode unattended, ASSUMED (unattended) lines in $WORK/DECISIONS.md"
  fi
  proposal_stop "$rc"
}
# a plan input that changed after the sign-off clears it (proposal.py): every step after propose asks again
proposal_recheck() {
  local rc=0 keep=$STEP
  STEP=propose
  proposal_args
  python3 "$B/proposal.py" "${PA[@]}" > "$WORK/proposal.out" 2>&1 || rc=$?
  cat "$WORK/proposal.out" >> "$WORK/logs/propose.log"
  proposal_stop "$rc"
  STEP=$keep
}

# convert: mx convert in place with the TARGET toolset, convertcheck, commit. Scripts: heavy-lock.sh, mx10.sh, convertcheck.py, stepupdate.sh
step_convert() {
  local rc=0 cur
  cur=$(project_version "$APP")
  if [ "$DRY" != 1 ] && [[ "$cur" == *"$TARGET"* ]]; then note "project already at $TARGET, convert skipped"; return 0; fi
  # GH-97: a section-3 item left on "hand to a named person" holds the convert, in unattended mode too (the sign-off and an
  # unattended run take the recommendation, which would otherwise let the convert go on without that person's answer).
  if [ "$DRY" != 1 ]; then
    local ho hrc=0; ho=$(python3 "$B/proposal.py" --handoffs --work "$WORK" 2> /dev/null) || hrc=$?
    if [ "$hrc" -gt 1 ] || { [ "$hrc" = 1 ] && [ -z "$ho" ]; }; then   # rc 1 is "open items" only with item lines; rc 1 with none is an uncaught exception, so the convert does not go on blind
      nj_meta agent
      nj_add 13 "Convert held: the hand-off check failed" "proposal.py --handoffs exited $hrc, so it is unknown whether an item is handed to a named person. The convert has not run and the app is unchanged. Run python3 $B/proposal.py --handoffs --work $WORK to see the error, fix it, then rerun: $(rerun_cmd)"
      nj_flush
    elif [ "$hrc" = 1 ]; then
      nj_meta person "$(printf '%s\n' "$ho" | grep -c '^P-') item(s) are handed to a named person and wait for their answer. Has that person answered?" "none:only the named person can decide this" "answer|The named person picks another option for each item|Record the choice on the P-n item with decisions.py add --item P-n --choice KEY --by NAME (or tell the agent in chat); an item still on hand to a named person keeps the convert held."
      nj_add 13 "Convert held: an item is handed to a named person and is not answered" "$ho

The convert has not run and the app is unchanged. Answering means the named person picks one of the other options of the item (not hand to a named person) and it is recorded as theirs, with their name, as a decision on the P-n item (decisions.py add --item P-n --choice KEY --by NAME, or in chat so the agent records it); the sign-off and an unattended run do not answer it. Then rerun: $(rerun_cmd)"
      nj_flush
    fi
  fi
  # F13 (Purchase Request 10.24, real run): with only plan.txt, all eight updates ran after the convert and Mendix 11
  # refused every package (made before Studio Pro 10.21). A 10.x to 11 run states its pre-convert plan, even an empty one.
  if [ "$DRY" != 1 ] && ham_on && grep -qsvE '^[[:space:]]*(#|$)' "$WORK/plan-pre.txt"; then
    nj_meta agent; nj_add 13 "UPG_CLI=ham: module updates are planned before the convert, and the Mendix CLI writes no app below Mendix 11" "Move the lines of $WORK/plan-pre.txt to $WORK/plan.txt (they run after the convert) and take, per module, a version that Mendix 11 can import: python3 \"$B/modplan.py\" \"$WORK/localedits.json\" --target <target> --app <app> --out \"$WORK/plan.txt\" --jumps \"$WORK/module-jumps.txt\" --force writes the plan by minimum Mendix version; then python3 \"$B/planbuild.py\" \"$WORK/plan.txt\" --target <target> names the packages Mendix 11 cannot import. Then empty $WORK/plan-pre.txt and rerun: $(rerun_cmd)"
    nj_flush
  fi
  if [ "$DRY" != 1 ] && ! ham_on && [ "$(major "$SOURCE")" = 10 ] && [ "$(major "$TARGET")" -ge 11 ] && [ ! -e "$WORK/plan-pre.txt" ] \
     && [ -f "$WORK/plan.txt" ] && grep -qvE '^[[:space:]]*(#|$)' "$WORK/plan.txt"; then
    nj_meta agent; nj_add 13 "plan-pre.txt missing on a 10.x to 11 run" "Mendix 11 imports no package made before Studio Pro 10.21, so those updates must run before the convert. Split $WORK/plan.txt: lines whose package was made before 10.21 go to $WORK/plan-pre.txt (steps/triage.md, ORDER). Nothing to run before the convert: write $WORK/plan-pre.txt with only a comment. Or let modplan write both: python3 \"$B/modplan.py\" \"$WORK/localedits.json\" --target <target> --pre-target <source> --pre-out \"$WORK/plan-pre.txt\" --out \"$WORK/plan.txt\" --force (a comment-only plan-pre.txt when nothing installs before the convert)."
    nj_flush
  fi
  if [ "$(major "$SOURCE")" -ge 10 ] && [ -s "$WORK/plan-pre.txt" ]; then
    run_stepupdate "$WORK/plan-pre.txt" "pre-convert"
    replay_edits pre
  fi
  # TCB-30: a unit whose $ID is BSON binary subtype 3 (a hand tool's Binary(uuid, 3)) passes mx check on 10.24 but makes
  # mx convert to 11 fail with "Expected '$ID' as the first property of a storage object". Found = stop before the convert;
  # unreadable (exit 2) = said, the convert goes on (convertcheck still decides).
  rc=0; xo "$WORK/idsubtype.out" python3 "$B/repair/idsubtype.py" "$APP" || rc=$?
  if [ "$DRY" != 1 ]; then
    [ "$rc" = 1 ] && die4 "convert held: model units store \$ID as a BSON binary subtype other than 0, and mx convert fails on them (see $WORK/idsubtype.out). Commit the app, run python3 $B/repair/idsubtype.py $APP --apply, mx check, commit, then rerun: $(rerun_cmd)"
    [ "$rc" = 0 ] || note "idsubtype.py exit $rc: \$ID subtypes not checked before the convert (see $WORK/idsubtype.out)"
  fi
  disk_gate convert
  rc=0
  xo "$WORK/convert-$TARGET.log" env "UPG_ROOT=$RUN" "$B/heavy-lock.sh" convert "$B/mx10.sh" "$TARGET" mx convert --in-place "$APP" || rc=$?
  [ "$DRY" = 1 ] || note "mx convert exit $rc (never trusted, convertcheck decides)"
  rc=0; xo "$WORK/convertcheck.out" python3 "$B/convertcheck.py" "$WORK/convert-$TARGET.log" "$APP" --target "$TARGET" || rc=$?
  [ "$DRY" = 1 ] || cat "$WORK/convertcheck.out" >> "$LOG"
  [ "$rc" = 0 ] || die4 "NOT CONVERTED to $TARGET (convertcheck exit $rc): see $WORK/convertcheck.out and $WORK/convert-$TARGET.log. A 10.x below 10.24 must take the 10.24 rung first"
  commit_app "convert $TARGET" convert mx-convert || die4 "convert $TARGET changed the MPR storage format (MPR v2 became a single-file v1 .mpr): the change was undone, so $APP is still the unconverted model and nothing was committed. See $LOG; run the convert on a copy by hand and tell the toolkit owner"
  rc=0; xo "$WORK/localedits-post-convert.out" python3 "$B/localedits.py" "$APP" --md "$WORK/localedits-post-convert.md" --json "$WORK/localedits-post-convert.json" || rc=$?
}

# one stepupdate batch, unattended. Exit 1 = modules kept (recorded), anything else = failure.
run_stepupdate() { # run_stepupdate PLAN label
  local plan=$1 rc=0 cmd="${UPG_UPDATE_CMD:-}"
  if [ "$DRY" != 1 ] && ! grep -qvE '^[[:space:]]*(#|$)' "$plan"; then note "$2 plan $plan has no module lines: no module updates"; return 0; fi
  # WK-6 (WKS and ERRH field runs): on a ladder a plan runs on one rung. A pick whose min Mendix is above the project's
  # version (the 11 picks at 10.24, or the 10.24 picks before the convert at 10.21) kept every module with no cause named.
  if [ "$DRY" != 1 ] && [ -d "$WORK/modvers" ]; then
    local rf rfv; rfv=$(project_version "$APP")
    if [ -z "$rfv" ]; then if [ "$2" = pre-convert ]; then rfv=$SOURCE; else rfv=$TARGET; fi; fi   # an unreadable MPR: the rung's own version
    if [ -n "$rfv" ]; then
      local rfrom=update; [ "$2" = pre-convert ] && rfrom=convert   # plan-pre.txt runs inside step_convert
      rf=0; python3 "$B/rungfit.py" "$plan" --at "$rfv" --modvers "$WORK/modvers" > "$WORK/rungfit-$2.out" 2>&1 || rf=$?
      if [ "$rf" = 1 ]; then
        nj_meta agent; nj_add 13 "Module plan has picks that need a newer Mendix than this rung ($2, project $rfv)" "$(grep '^MISFIT' "$WORK/rungfit-$2.out") Plan each rung with its own target (steps/triage.md item 3): plan-pre.txt = picks that install at the SOURCE version, plan.txt = picks for the version the project has after the convert; the picks for the next rung go in that rung's plan. Rewrite $plan, then rerun --from $rfrom."
        nj_flush
      fi
      tail -n 1 "$WORK/rungfit-$2.out" | while IFS= read -r l; do note "$l"; done
    fi
  fi
  [ "$2" != pre-convert ] || ham_none "module updates before the convert (the Mendix CLI writes no app below Mendix 11)"
  if ham_on; then cmd="python3 $(printf %q "$B/hamupdate.py") {cid} --to {version} --module {module} -p {mpr}"; fi
  # the routes that force an update over what mx convert wrote excuse mxcli's reading; hamupdate.py compares two sides saved by one tool, so every row is real
  local hs=(); ! ham_on || hs=(--no-convert-made --no-fallback)
  [ -f "$WORK/approved.txt" ] || { [ "$DRY" = 1 ] || printf '# accepted step-idcheck findings: <pattern> # reason\n' > "$WORK/approved.txt"; }
  plan_loss_apply
  # an MPR name with a space broke the unquoted {mpr} in T1, T4, T8: quote it
  if [ -n "$cmd" ] && [[ "$cmd" != *"'{mpr}'"* ]] && [[ "$cmd" != *'"{mpr}"'* ]]; then cmd=${cmd//\{mpr\}/\'\{mpr\}\'}; fi
  local envs=("UPG_ROOT=$RUN" "UPG_JARS_BY_REPAIR=1")   # AGO1: step_build runs sync-java-dependencies and jardedupe (repair rows 2 and 3)
  [ -z "$cmd" ] || envs+=("UPG_UPDATE_CMD=$cmd")
  ! ham_on || envs+=("UPG_HAM_ACCEPTED=$WORK/ham-accept.txt")
  # F1 (Purchase Request 10.24, real run): an edited module the judgment says to update anyway (and replay the edits) was
  # always KEPT, since --unattended keeps every refused module. $WORK/force-ui.txt names them, one per line.
  local fu=()
  if [ -f "$WORK/force-ui.txt" ]; then
    local mods; mods=$( { grep -vE '^[[:space:]]*(#|$)' "$WORK/force-ui.txt" || true; } | awk '{print $1}' | paste -sd, -)
    [ -z "$mods" ] || fu=(--force-ui "$mods" --saved-edits "$WORK/saved-edits")
  fi
  # R-hook (pr-rerun): $WORK/accept-unsaved.txt names modules whose update may commit although the installed package cannot
  # prove their theme/JavaScript files unedited (stepupdate --accept-unsaved; NanoflowCommons 6.0.0 is not in the catalog)
  local au=()
  if [ -f "$WORK/accept-unsaved.txt" ]; then
    # a line with a list's hash is a person's yes to that list of changes, for that list and that kind of loss only. A line without one (editroute's
    # FILES route, a yes about files) covers files whose copies are saved, never changes saved nowhere (buildowner.py --accepted)
    local amods; amods=$(python3 "$B/buildowner.py" --work "$WORK" --accepted list 2> "$WORK/accept-unsaved.err" | paste -sd, - || true)
    [ ! -s "$WORK/accept-unsaved.err" ] || note "$(paste -sd' ' "$WORK/accept-unsaved.err")"
    [ -z "$amods" ] || au=(--accept-unsaved "$amods")
    amods=$(python3 "$B/buildowner.py" --work "$WORK" --accepted files 2>> "$LOG" | paste -sd, - || true)
    [ -z "$amods" ] || au+=(--accept-files "$amods")
  fi
  # accept-drop.txt: modules whose update a person let cut the number of theme/JavaScript files (FILES-DROP, asked at the build stop)
  if [ -f "$WORK/accept-drop.txt" ]; then
    local dmods; dmods=$(awk 'NF && $1 !~ /^#/ { print $1 }' "$WORK/accept-drop.txt" | paste -sd, -)
    [ -z "$dmods" ] || au+=(--accept-drop "$dmods")
  fi
  # cold rfq: $WORK/java-port.txt names modules whose local Java edits a person ports by hand onto the newer version
  # (stepupdate --port-java); the build waits for $WORK/java-port-done.txt
  local pj=()
  if [ -f "$WORK/java-port.txt" ]; then
    local jmods; jmods=$( { grep -vE '^[[:space:]]*(#|$)' "$WORK/java-port.txt" || true; } | awk '{print $1}' | paste -sd, -)
    [ -z "$jmods" ] || pj=(--port-java "$jmods")
  fi
  # F14: approved-step.txt holds step-only acceptances (a removal the replay restores): the step idcheck reads them,
  # the total idcheck (original vs final) never does, so a restore that did not happen still stops the run
  local apf="$WORK/approved.txt"
  if [ -f "$WORK/approved-step.txt" ]; then
    apf="$WORK/.approved-with-step.txt"
    [ "$DRY" = 1 ] || cat "$WORK/approved.txt" "$WORK/approved-step.txt" > "$apf"
  fi
  # the pre-convert localedits report tells stepupdate which modules have UI edits at all (UNSAVED, convert-made rows)
  local le=()
  [ ! -s "$WORK/localedits.json" ] || le=(--localedits "$WORK/localedits.json")
  # GM-23 / A-1: the model check after every step, read before the commit (stepcheck-run.sh = mx check under the heavy lock);
  # UPG_NO_STEPCHECK=1 turns it off. Answers: stepcheck-accepted.txt (errors accepted for a module), step-keep.txt (modules kept).
  # GM-24: the original-to-now idcheck at each batch end reads approved.txt only, never the step-only acceptances.
  local sc=()
  if [ "${UPG_NO_STEPCHECK:-0}" != 1 ]; then
    local scc="${UPG_STEPCHECK_CMD:-}"   # (a default inside ${..:-..} would end at the first } of {mpr})
    [ -n "$scc" ] || scc="bash $(printf %q "$B/stepcheck-run.sh") {mpr} {log}"
    envs+=("UPG_STEPCHECK_CMD=$scc")
    [ ! -s "$WORK/stepcheck-accepted.txt" ] || sc+=(--check-accepted "$WORK/stepcheck-accepted.txt")
    # step_build runs repair rows 5 and 6 itself, so their codes are no question; and what the plan already asked is not asked again
    sc+=(--build-repairs)
    if [ -s "$WORK/owngone.out" ] && [ -s "$WORK/DECISIONS.md" ]; then sc+=(--known "$WORK/owngone.out" --decisions "$WORK/DECISIONS.md"); fi
  fi
  if [ -s "$WORK/step-keep.txt" ]; then
    local kmods; kmods=$( step_keeps "$WORK/step-keep.txt" | paste -sd, -)
    [ -z "$kmods" ] || sc+=(--skip "$kmods")
    local un; while IFS= read -r un; do [ -z "$un" ] || sc+=(--skip-reason "$un"); done <<< "$(sed -n 's/^\([A-Za-z0-9_]*\) # \(nobody answered .*\) \[planloss\]$/\1=\2/p' "$WORK/step-keep.txt")"
  fi
  [ ! -f "$WORK/approved.txt" ] || sc+=(--approved-total "$WORK/approved.txt")
  xo "$WORK/stepupdate-$2.out" env "${envs[@]}" bash "$B/stepupdate.sh" "$APP" "$plan" --approved "$apf" \
    --baseline "$WORK/original.mpr" --unattended ${hs[@]+"${hs[@]}"} ${fu[@]+"${fu[@]}"} ${au[@]+"${au[@]}"} ${pj[@]+"${pj[@]}"} ${le[@]+"${le[@]}"} ${sc[@]+"${sc[@]}"} || rc=$?
  [ "$DRY" = 1 ] || cat "$WORK/stepupdate-$2.out" >> "$LOG"
  if [ "$rc" = 4 ] && [ "$DRY" != 1 ]; then stepcheck_stop "$2" || true; fi
  # a batch-end finding is said here, with the cause still near; the stop stays the total idcheck after the routes and replays
  # (a route restores GUIDs, so stopping before them would stop on what they repair)
  if [ "$DRY" != 1 ] && grep -q '^stepupdate: BATCH-IDCHECK original' "$WORK/stepupdate-$2.out" 2> /dev/null; then
    note "idcheck original -> now after the $2 batch has open finding(s): $(grep -c '^   BATCH-IDCHECK' "$WORK/stepupdate-$2.out") listed in $WORK/stepupdate-$2.out; the total idcheck decides after the routes and replays"
  elif [ "$DRY" != 1 ] && grep -q '^stepupdate: BATCH-IDCHECK could not run' "$WORK/stepupdate-$2.out" 2> /dev/null; then
    note "batch idcheck not run after the $2 batch, see $WORK/stepupdate-$2.out; the total idcheck after the routes and replays still runs"
  fi
  # GF-44: stepupdate compares the widget settings with the run's first model; its reset (exit 1) is said in the run notes too
  if [ "$DRY" != 1 ] && grep -q '^stepupdate: WIDGET SETTINGS RESET' "$WORK/stepupdate-$2.out" 2> /dev/null; then
    note "widget settings were reset to the package defaults or changed by the $2 batch (compared with the run's first model), see $WORK/stepupdate-$2.out and $APP/.stepupdate/widgetvalues.txt"
  elif [ "$DRY" != 1 ] && grep -q '^stepupdate: WIDGET-VALUES NOT RUN' "$WORK/stepupdate-$2.out" 2> /dev/null; then
    note "widget settings comparison NOT RUN after the $2 batch (the comparison could not run), see $WORK/stepupdate-$2.out: do not read this as 'nothing was reset'"
  fi
  if [ "$rc" -gt 1 ]; then die4 "stepupdate ($2) failed (exit $rc), output: $WORK/stepupdate-$2.out"; fi
  return 0
}

# replay: the local edits of a --force-ui module, run after the updates and committed one module at a time ("replay: <Module>"):
#   $WORK/replay/<Module>.mdl    model edits, run with mxcli exec (write it against the NEW version's definition: a
#                                "create or modify entity" drops every attribute it does not list)
#   $WORK/replay/<Module>.patch  file edits (theme SCSS, JavaScript), a diff against the OLD package with paths relative to
#                                the app folder, applied with git apply onto the NEW files: copying the old files back would
#                                undo the update. A patch that does not apply is never applied in part: like a failed .mdl it is
#                                HELD (replay-held.txt, the gate stops 13), its own changes undone.
# A module that was kept (not updated) is not replayed: its edits are still there. The total idcheck that follows compares
# the result with the original, so a replay that misses a model edit stays visible.
replay_edits() { # replay_edits [pre]: pre = only modules the post-convert plan does not touch (their final version came
  # before the convert; F14: else the convert runs with MendixSSO's six associations gone); a replayed module is not redone
  [ -d "$WORK/replay" ] || return 0
  local f mod rc
  for f in "$WORK/replay"/*.mdl "$WORK/replay"/*.patch; do
    [ -f "$f" ] || continue
    mod=$(basename "$f"); mod=${mod%.*}
    if [ "${1:-}" = pre ] && grep -qE "^[0-9]+ [^ ]+ $mod([[:space:]]+#.*)?\$" "$WORK/plan.txt" 2> /dev/null; then continue; fi
    # one replay per module per rung: the 10.24 rung's replay must not skip the 11 rung's (editroute writes a new replay/ each rung)
    # no -q: grep must read the whole log, or git dies of SIGPIPE and pipefail makes the check false
    if [ "$DRY" != 1 ] && git_app log --format=%s 2> /dev/null | grep -xF "replay: $mod${UPG_PHASE:+ ($UPG_PHASE)}" > /dev/null; then note "replay $mod skipped: replayed already"; continue; fi
    if [ "$DRY" != 1 ] && grep -q "^$mod " "$APP/.stepupdate/kept.txt" 2> /dev/null; then note "replay $mod skipped: the module was kept, its edits are in place"; continue; fi
    rc=0 clean=1
    [ "$DRY" = 1 ] || [ -z "$(git_app status --porcelain 2> /dev/null)" ] || clean=0
    case "$f" in
      *.mdl) ham_none "putting model edits back (mxcli exec, $f)"; xo "$WORK/replay-$mod.out" mxcli_run exec "$f" -p "$MPR" || rc=$?
             # F14 (Purchase Request 10.24, real run): MendixSSO 10.6.2 dropped the six associations PurchaseApprovals
             # owns into MendixSSOUser. Re-created by MDL they get new GUIDs (DROP + ADD column, the data is gone), so
             # replay/<Module>.guids names the elements whose ORIGINAL GUID goes back (restore_guid.py, one per line)
             if [ "$rc" = 0 ] && [ -f "$WORK/replay/$mod.guids" ]; then
               local el
               while read -r el; do
                 case "$el" in ''|'#'*) continue ;; esac
                 xo "$WORK/replay-$mod-guid-${el##*.}.out" python3 "$B/restore_guid.py" "$MPR" "$el" --from "$WORK/original.mpr" || { rc=$?; break; }
               done < "$WORK/replay/$mod.guids"
             fi ;;
      *.patch) # F15 (Purchase Request 10.24, real run): Atlas_Core 4.5.0 rewrote the line next to the edited one, so the
               # context no longer matched. Fallbacks, in order: already in place (reverse applies) = nothing to do; every
               # removed block found exactly once in its file = apply without context (patch_unique.py); else a stop
               if xo "$WORK/replay-$mod-patch.out" git -C "$APP" apply --check "$f"; then
                 xo "$WORK/replay-$mod-patch.out" git -C "$APP" apply "$f" || rc=$?
               elif git -C "$APP" apply --check --reverse "$f" > /dev/null 2>&1; then
                 note "replay $mod: the edit is already in place"
               elif xo "$WORK/replay-$mod-unique.out" python3 -I "$B/patch_unique.py" "$f" "$APP" &&
                    xo "$WORK/replay-$mod-patch.out" git -C "$APP" apply --check -C0 "$f"; then
                 xo "$WORK/replay-$mod-patch.out" git -C "$APP" apply -C0 "$f" || rc=$?
                 note "replay $mod: context changed, applied without context (each removed line unique in its file)"
               else rc=1; fi ;;
    esac
    local rlog="$WORK/replay-$mod$([ "${f##*.}" = patch ] && echo -patch).out"
    if [ "$rc" != 0 ] && [ "$clean" = 0 ]; then
      nj_meta agent; nj_file 13 "replay of $mod failed (exit $rc) on a tree that was not clean before it, so it cannot be undone: $f" "$rlog" 30; nj_flush
    elif [ "$rc" != 0 ]; then
      # a failed replay is held, not a stop (WM1): its own changes are undone (the tree was clean before it), the build,
      # journeys and gate still run and give evidence, and the gate stops 13 on replay-held.txt until a person decides
      git_app checkout -q -- . 2> /dev/null || true
      git_app ls-files -z --others --exclude-standard 2> /dev/null | (cd "$APP" && xargs -0 rm -f --)   # paths are relative to the app
      printf '%s exit %s: %s (log: %s)\n' "$mod" "$rc" "$f" "$rlog" >> "$WORK/replay-held.txt"
      note "replay $mod HELD (exit $rc): its changes undone, the run goes on; the gate stops on $WORK/replay-held.txt"
      continue
    fi
    [ ! -f "$WORK/replay-held.txt" ] || { grep -v "^$mod exit " "$WORK/replay-held.txt" > "$WORK/replay-held.txt.n" || true; mv "$WORK/replay-held.txt.n" "$WORK/replay-held.txt"; }
    commit_app "replay: $mod${UPG_PHASE:+ ($UPG_PHASE)}" replay "replay-$mod" || { note "replay of $mod refused and undone (storage format): the local edits of $mod are NOT in the model"; continue; }
    note "replayed the local edits of $mod from $f"
  done
}

# mxcli v0.28.0 (#1502): `--save-edits` also writes the associations OTHER modules own that point into the updated module, as
# saved-edits/<Module>/association-<Owner>_<Name>.mdl (the update removes them with the entity). One that no replay/<Module>.mdl
# names is a lost association: noted here, and the total idcheck (original vs now) shows its removal.
assoc_unreplayed() {
  [ "$DRY" != 1 ] || return 0
  local f mod qn
  for f in "$WORK"/saved-edits/*/association-*.mdl; do
    [ -f "$f" ] || continue
    mod=$(basename "$(dirname "$f")"); mod=${mod%%.*}
    qn=$(grep -m1 -ioE 'association +[A-Za-z0-9_]+\.[A-Za-z0-9_]+' "$f" | awk '{print $2}')
    [ -n "$qn" ] || continue
    if [ ! -f "$WORK/replay/$mod.mdl" ] || ! grep -qF "$qn" "$WORK/replay/$mod.mdl"; then
      note "association $qn (owned by another module, removed by the $mod update) is saved in $f but no replay/$mod.mdl creates it: NOT replayed"
    fi
  done
}

# A person answered "update and set the changes again afterwards" (planloss.py): once the module is updated, every change is a line
# "<Module> set-again: ..." in replay-held.txt (set_again gate: brought up to date without the note), and the gate stops 13 until it is closed (bin/heldreplays.py).
set_again() {
  [ "$DRY" != 1 ] || return 0
  python3 "$B/heldreplays.py" setagain --work "$WORK" --app "$APP" > "$WORK/set-again.out" 2>&1 \
    || { note "heldreplays.py setagain failed: changes to set again are not listed, see $WORK/set-again.out"; return 1; }
  [ "${1:-}" = gate ] || [ "$(grep -c . "$WORK/set-again.out")" = 0 ] || note "SET AGAIN: $(grep -c . "$WORK/set-again.out") updated module(s) have changes of the app to set again; the gate stops until that is done ($WORK/replay-held.txt)"
}

# Cold WM1: editroute held both Atlas layouts for a person (edit-routes.json held[]) inside a replay that itself ran fine,
# so nothing stopped; every page lost the app's shell and only the screens caught it. A held element is a local edit that
# is NOT in the app, like a failed replay: it goes in replay-held.txt (as "<module> held: ...") and the gate stops 13.
held_routes() {
  [ "$DRY" != 1 ] && [ -s "$WORK/edit-routes.json" ] || return 0
  local f="$WORK/replay-held.txt" n
  [ ! -f "$f" ] || { grep -v '^[^ ]* held: ' "$f" > "$f.n" || true; mv "$f.n" "$f"; }
  python3 - "$WORK/edit-routes.json" >> "$f" <<'PY' || note "held_routes: edit-routes.json unreadable, held elements not listed"
import json, sys
for x in json.load(open(sys.argv[1])):
    for h in x.get("held") or []:
        print(f"{x.get('module')} held: {h} (edit-routes.json)")
PY
  n=$(grep -c '^[^ ]* held: ' "$f" 2> /dev/null || true)
  [ "${n:-0}" = 0 ] || note "editroute: $n element(s) held for a person are not in the app; the gate stops on $f"
  [ -s "$f" ] || rm -f "$f"
}

# ham_kept: with UPG_CLI=ham a module with changes of the app in it was not updated (hamupdate.py). A person decides per module, with the list,
# which says per change whether a script can put it back: update and put back, keep the module, or update it and lose the changes.
ham_kept() {
  [ "$DRY" != 1 ] && [ -s "$APP/.stepupdate/kept.txt" ] || return 0
  local m rest log list lid q why opts ws n=0
  while read -r m rest; do
    case "$rest" in *"local edits refuse the update"*|*"elements could not be read"*) ;; *) continue ;; esac
    log=$(ls -t "$APP/.stepupdate/"step*-"$m.log" 2> /dev/null | head -1 || true); n=$((n + 1))
    list=$(sed -n '/^refusing to update/,/^Save them first/p' "$log" 2> /dev/null | grep -v '^Save them first' || true)
    lid=$(sed -n 's/^Save them first.* list=\([0-9a-f]*\)$/\1/p' "$log" 2> /dev/null | tail -1 || true)
    if [[ "$rest" = *"could not be read"* ]]; then
      q="$m was not updated: it could not be compared with its own package, so nobody knows which changes of the app an update would lose. What should we do?"
      why="none:only the owner knows whether this module was changed"
      opts=("keep|Keep $m at its version|Written to step-keep.txt." "studio|A person updates it in Studio Pro|With a compare against the package, then rerun.")
      ws=("keep|step-keep.txt|$m # kept: it could not be compared with its package")
    else
      q="$m was not updated: the app changed it, and an update loses those changes. What should we do?"
      why="none:only the owner knows whether these changes are still wanted"
      opts=("back|Update $m and put the changes back|$(grep -c '(can go back by script)' <<< "$list" || true) by script, $(grep -c '(for a person: ' <<< "$list" || true) for a person to set again; the gate waits for those."
        "keep|Keep $m at its version|Written to step-keep.txt; its old version may give errors on Mendix $TARGET."
        "lose|Update $m and lose the changes listed|They stay in the app's Git history and in saved-edits/$m/changes.json.")
      ws=("back|step-keep.txt|-$m" "back|force-ui.txt|$m # a person chose: update, then put the changes back (UPG_CLI=ham)" "back|ham-accept.txt|$m list=$lid" "back|ham-back.txt|$m"
        "keep|step-keep.txt|$m # kept for the changes of the app in it" "keep|ham-back.txt|-$m" "lose|step-keep.txt|-$m"
        "lose|force-ui.txt|$m # a person accepted that the listed changes are lost (UPG_CLI=ham)" "lose|ham-accept.txt|$m list=$lid" "lose|ham-back.txt|-$m")
    fi
    nj_meta person "$q" "$why" "${opts[@]}"; nj_writes "${ws[@]}"
    nj_add 13 "Decision" "${list:-See $log.}"
  done < <(sort "$APP/.stepupdate/kept.txt")
  [ "$n" = 0 ] || nj_flush   # never parked: what follows works on the modules this leaves
}

# ham_back: the changes of the app go back into the modules a person chose that for (ham-back.txt), each module in a commit of its own
# ("replay: <Module>"), and only over the update of this run that the saved list describes: not updated after all, or closed by a person since:
# left alone, an older update's state would go over today's app. What a script cannot put back, or all of it when the script fails, is held: the gate stops on it (heldreplays.py).
ham_back() {
  [ "$DRY" != 1 ] && [ -s "$WORK/ham-back.txt" ] || return 0
  local m c rc to start before list held="$WORK/replay-held.txt" tried="$WORK/ham-back-tried.txt"
  start=$(cat "$WORK/state/rung-start-rev" 2> /dev/null || cat "$WORK/state/original-rev" 2> /dev/null || true); start=${start%%[[:space:]]*}
  [ -z "$start" ] || git_app merge-base --is-ancestor "$start" HEAD 2> /dev/null || start=""
  while read -r m <&3; do
    [[ "$m" =~ ^[A-Za-z0-9_]+$ ]] || continue
    list="$WORK/saved-edits/$m/changes.json"
    [ -s "$list" ] && ! grep -q "^$m " "$APP/.stepupdate/kept.txt" 2> /dev/null || continue   # not updated (yet): its changes are in the app
    to=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("to", ""))' "$list" 2> /dev/null || true); [ -n "$to" ] || continue
    c=$(git_app log --format='%H %s' ${start:+"$start..HEAD"} 2> /dev/null | awk -v s="step: $m $to (" 'index($0, " " s) == index($0, " ") && c == "" { c = $1 } END { print c }')
    [ -n "$c" ] || { note "$m: no update to $to in this run, so there is nothing to put back"; continue; }
    git_app log --format=%s "$c..HEAD" 2> /dev/null | grep -xF "replay: $m${UPG_PHASE:+ ($UPG_PHASE)}" > /dev/null && continue
    if grep -qxF "$m $c" "$tried" 2> /dev/null; then   # done for this very update. Only a failure nobody closed is tried again: a person may have set the changes by hand
      python3 "$B/heldreplays.py" open --work "$WORK" --app "$APP" > "$WORK/.held-open" || true
      grep -q "^$m held: putting its changes back failed" "$WORK/.held-open" || { note "$m: put back or closed for this update already, nothing is written over it"; continue; }
      # not closed yet, but somebody worked on the app since (a commit without the toolkit's trailer): that may be these very changes
      [ -z "$(git_app log --format=%H --invert-grep --grep='^Changed-By: toolkit' "$c..HEAD" 2> /dev/null)" ] || {
        note "$m: putting its changes back failed before and somebody changed the app since, so it is not tried again; close its line in $WORK/replay-held-ack.txt"; continue; }
    else python3 "$B/heldreplays.py" renew --work "$WORK" --module "$m" >> "$LOG"; fi   # an ack of an earlier update closes nothing of this one
    if [ -f "$held" ]; then grep -v "^$m held: " "$held" > "$held.n" || true; mv "$held.n" "$held"; fi
    [ -z "$(git_app status --porcelain 2> /dev/null)" ] || die4 "the app has uncommitted changes, so putting the changes in $m back could not be undone. Commit or remove them, then rerun"
    before="$WORK/.before-$m"; rm -rf "$before"; mkdir -p "$before"; rc=0
    (cd "$APP" && git archive "$c^" .) | tar -xf - -C "$before" || rc=4
    [ "$rc" != 0 ] || xo "$WORK/ham-back-$m.out" "$B/heavy-lock.sh" put-back python3 "$B/hamback.py" -p "$MPR" --before "$before" --changes "$list" --held "$held" || rc=$?
    rm -rf "$before"
    if [ "$rc" = 0 ] && [ -z "$(git_app status --porcelain 2> /dev/null)" ]; then note "$m: none of its changes can go back by script, all are for a person ($held)"; echo "$m $c" >> "$tried"; continue; fi
    if [ "$rc" = 0 ] && commit_app "replay: $m${UPG_PHASE:+ ($UPG_PHASE)}" replay "replay-$m"; then
      note "$m: $(grep -c '^back: ' "$WORK/ham-back-$m.out" || true) change(s) of the app put back after the update, $(grep -c "^$m held: " "$held" 2> /dev/null || true) for a person (the gate waits for those)"; continue
    fi
    [ "$rc" != 0 ] || rc="0, but the commit was refused: storage format"
    git_app checkout -q -- . 2> /dev/null || true
    git_app ls-files -z --others --exclude-standard 2> /dev/null | (cd "$APP" && xargs -0 rm -f --)
    printf '%s held: putting its changes back failed (exit %s), so all of them are missing: %s (log: %s)\n' "$m" "$rc" "$list" "$WORK/ham-back-$m.out" >> "$held"
    grep -qxF "$m $c" "$tried" 2> /dev/null || echo "$m $c" >> "$tried"
    note "$m: putting its changes back failed and was undone, see $WORK/ham-back-$m.out; the gate stops on $held"
  done 3< <(step_keeps "$WORK/ham-back.txt")   # the last line about a module counts, -Module takes it off
}

# route_kept (cold test WM1): a module the update refused is not kept at its old version by default. editroute.py routes each one
# (diagram-only, UI and constants replayed, unreadable but unedited, files kept as copies, vendor drops nothing uses, associations
# of other modules replayed with their ids) and a second stepupdate pass updates the routed modules; only HOLD rows stay kept.
route_kept() {
  if ham_on; then ham_kept; ham_back; return 0; fi   # editroute.py reads and writes through mxcli
  if [ "$DRY" = 1 ]; then x python3 "$B/editroute.py" plan --work "$WORK" --app "$APP" --original "$WORK/original.mpr" --plan "$WORK/plan.txt"; return 0; fi
  [ -s "$APP/.stepupdate/kept.txt" ] || return 0
  local rc=0 le=()
  [ ! -s "$WORK/localedits.json" ] || le=(--localedits "$WORK/localedits.json")
  xo "$WORK/editroute.out" python3 "$B/editroute.py" plan --work "$WORK" --app "$APP" --original "$WORK/original.mpr" --plan "$WORK/plan.txt" "${le[@]}" || rc=$?
  cat "$WORK/editroute.out" >> "$LOG"
  [ "$rc" = 0 ] || { note "editroute: no kept module could be routed, they stay kept (see $WORK/editroute.out)"; return 0; }
  local pass
  for pass in 1 2 3; do   # a routed update can keep a module for a second reason (WM1 Email_Connector: diagram-only, then 3 associations)
    run_stepupdate "$WORK/route-plan.txt" routed
    [ -s "$APP/.stepupdate/kept.txt" ] && [ "$pass" -lt 3 ] || break
    rc=0; xo "$WORK/editroute.out" python3 "$B/editroute.py" plan --work "$WORK" --app "$APP" --original "$WORK/original.mpr" --plan "$WORK/plan.txt" "${le[@]}" || rc=$?
    cat "$WORK/editroute.out" >> "$LOG"
    [ "$rc" = 0 ] || break
  done
  # check with the mxcli that exec runs (the container's may be older than the local one)
  local chk="$B/mxcli-container.sh"; [ -z "${MXCLI:-}" ] || [ ! -x "$MXCLI" ] || chk=$MXCLI
  rc=0; xo "$WORK/editroute-collect.out" env UPG_MXCLI_CHECK="$chk" python3 "$B/editroute.py" collect --work "$WORK" || rc=$?
  cat "$WORK/editroute-collect.out" >> "$LOG"
  ! grep -q '^HELD ' "$WORK/editroute-collect.out" || note "editroute: $(grep -c '^HELD ' "$WORK/editroute-collect.out" || true) replayed element(s) held for a person: $(grep '^HELD ' "$WORK/editroute-collect.out" | head -3 | tr '\n' ';')"
  ! grep -q '^NOPLAN ' "$WORK/editroute.out" || note "editroute: $(grep '^NOPLAN ' "$WORK/editroute.out" | head -3 | tr '\n' ';')"
  note "editroute: $(grep -c '^ROUTE' "$WORK/editroute.out" || true) kept module(s) routed, $(grep -c ' HOLD:' "$WORK/editroute.out" || true) held for a person (edit-routes.json)"
}

# An association a KEPT module owns into a module that WAS updated is gone: planorder puts the target first because the owner's own
# update puts it back, and a kept owner has none (11.18 field run: 12 CE1613 that hid every other error). Replayed with its id.
kept_owner_assocs() {
  ! ham_on || return 0   # as route_kept; the step's idcheck still stops on an association that is gone
  if [ "$DRY" = 1 ]; then x python3 "$B/editroute.py" assocs --work "$WORK" --app "$APP" --original "$WORK/original.mpr"; return 0; fi
  local rc=0 chk="$B/mxcli-container.sh"; [ -z "${MXCLI:-}" ] || [ ! -x "$MXCLI" ] || chk=$MXCLI
  xo "$WORK/editroute-assocs.out" env UPG_MXCLI_CHECK="$chk" python3 "$B/editroute.py" assocs --work "$WORK" --app "$APP" --original "$WORK/original.mpr" || rc=$?
  cat "$WORK/editroute-assocs.out" >> "$LOG"
  case "$rc" in
    0) note "editroute: association(s) of kept modules that another update dropped are replayed: $(grep '^ASSOC ' "$WORK/editroute-assocs.out" | head -3 | tr '\n' ';')" ;;
    1) ;;
    *) note "editroute assocs exit $rc: associations of kept modules not checked, see $WORK/editroute-assocs.out" ;;
  esac
  ! grep -q '^HELD ' "$WORK/editroute-assocs.out" || note "editroute: held for a person: $(grep '^HELD ' "$WORK/editroute-assocs.out" | head -3 | tr '\n' ';')"
}

# update: module updates with the post-convert plan; kept modules are routed (route_kept), the rest decided at the gate.
step_update() {
  [ -f "$WORK/plan.txt" ] || [ "$DRY" = 1 ] || { nj_meta agent; nj_add 13 "plan.txt missing" "$WORK/plan.txt does not exist"; nj_flush; }
  # an update rerun cannot redo this rung's replays: the module steps read as applied ("0 committed"), replay skips what the
  # log holds, and the replayed copies and menu pointers stay. Cold WM1: an older replay's empty Account_Overview copy
  # stayed in the menu after the rerun, the Local Users tab showed nothing. Rewind to the convert commit first.
  if [ "$DRY" != 1 ] && [ ! -f "$WORK/replay-keep.txt" ]; then
    local conv reps
    # awk reads the whole log: an awk that quit at the match made git log die of SIGPIPE, and under pipefail the step with it
    # (cold rfq rung 2, the convert the newest commit: exit 4 at this line, 29 of 40 tries)
    conv=$(git_app log --format='%h %s' 2> /dev/null | awk -v s="convert $TARGET" 'substr($0, index($0, " ") + 1) == s && c == "" { c = $1 } END { print c }')
    reps=$([ -z "$conv" ] || git_app log --format='%h %s' "$conv..HEAD" 2> /dev/null | grep -E '^[0-9a-f]+ replay: ' | head -5 | tr '\n' ';' || true)
    if [ -n "$reps" ]; then
      nj_meta info; nj_add 12 "Update rerun on an app that holds replay commits" "Since convert $conv: $reps an update rerun keeps their documents and menu changes and does not route again."
      # TCR-17 (a Teamcenter app, 9.24 -> 10.24 -> 11.12): an answer of keep in chat (decisions.py add) recorded the choice but wrote no file, so the rerun asked again under a new id;
      # nj_writes makes the answer and the file one action (decisions.py apply, which every rerun runs first)
      nj_meta person "The update rerun finds replay commits already in the app. What should we do?" "" "rewind|Rewind the app to the convert commit|Tag a backup, rewind, rerun from update." "keep|Keep the replays|The answer writes replay-keep.txt; the rerun keeps their documents and menu changes."; nj_writes "keep|replay-keep.txt|replay commits kept since convert $conv"
      nj_add 12 "Decision" "Tag a backup, then rewind the app to $conv (git -C $APP tag backup/<name>; git -C $APP reset --hard $conv) and rerun --from update; to keep the replays, answer keep (that writes $WORK/replay-keep.txt) and rerun."
      nj_flush
    fi
  fi
  # a rerun starts as the first run did: an earlier routing's force-ui lines would force modules before they are routed
  [ "$DRY" = 1 ] || { python3 "$B/editroute.py" reset --work "$WORK" --app "$APP" | tee -a "$LOG" > /dev/null || true; }
  # own modules that use a document the plan version drops get CE1613 after the update; say which before it (cold CMM:
  # Administration 4.5.0 has no UserRole_Select or RetrieveTimeZones, two own employee pages used them)
  if [ "$DRY" != 1 ]; then
    local orc=0 opf=()
    [ ! -f "$WORK/plan-pre.txt" ] || opf+=(--plan-file "$WORK/plan-pre.txt")   # pre-convert plan FIRST: crosscalls keeps the last version of a module (plan.txt = where it ends); same files in triage and update, so owngone.out never changes under a signature
    opf+=(--plan-file "$WORK/plan.txt")
    xo "$WORK/owngone.out" python3 "$B/crosscalls.py" "$WORK/original.mpr" --kept '' --own "${opf[@]}" || orc=$?
    if grep -q '^  GONE' "$WORK/owngone.out" 2> /dev/null; then
      note "own modules use $(grep -c '^  GONE' "$WORK/owngone.out") target(s) the plan versions drop: CE1613 after the update, see $WORK/owngone.out (steps/repair.md row 28)"
    elif [ "$orc" != 0 ]; then   # 2 = input error, 3 = a planned package could not be read, 1 without a GONE line = a crash
      note "crosscalls --own exit $orc: own modules not (all) checked against the plan versions, see $WORK/owngone.out"
    fi
  else
    local opf=()
    [ ! -f "$WORK/plan-pre.txt" ] || opf+=(--plan-file "$WORK/plan-pre.txt")   # pre-convert plan FIRST: crosscalls keeps the last version of a module (plan.txt = where it ends); same files in triage and update, so owngone.out never changes under a signature
    opf+=(--plan-file "$WORK/plan.txt")
    x python3 "$B/crosscalls.py" "$WORK/original.mpr" --kept '' --own "${opf[@]}"
  fi
  run_stepupdate "$WORK/plan.txt" post-convert
  route_kept
  kept_owner_assocs
  replay_edits
  held_routes
  set_again || true   # the gate asks again, and stops when it still cannot tell
  if [ "$DRY" != 1 ] && [ -s "$WORK/edit-routes.json" ]; then   # did each route work, here and across runs (route ledger)
    local sl="${UPG_ROUTE_LEDGER:-${UPG_CACHE:-$HOME/.cache/upgrade-toolkit}/route-ledger.tsv}"; mkdir -p "$(dirname "$sl")"
    python3 "$B/editroute.py" score --work "$WORK" --app "$APP" --plan "$WORK/plan.txt" --ledger "$sl" > "$WORK/editroute-score.out" 2>&1 || true
    note "$(tail -1 "$WORK/editroute-score.out") (editroute-score.tsv; all runs: $sl)"
  fi
  assoc_unreplayed
  if [ "$DRY" != 1 ]; then
    # a stale kept.txt from an earlier pass parked a module updated since (cold WM1: Email_Connector, on 6.4.4 by then)
    if [ -s "$APP/.stepupdate/kept.txt" ]; then cp "$APP/.stepupdate/kept.txt" "$WORK/kept.txt"; else rm -f "$WORK/kept.txt"; fi
    kept_vendor_check update
    kept_style_check update
    local rc=0
    xo "$WORK/jarclash.out" python3 "$B/repair/jarclash.py" "$APP" --md "$WORK/jarclash.md" || rc=$?
    [ "$rc" = 0 ] || note "jarclash after the updates exit $rc: classes in two jars, see $WORK/jarclash.md (clashes listed in jarclash-before.md are older than the upgrade)"
    # a widget another module's update replaced, styled by a kept module (cold CMM: Datagrid 2.30.6 under DataWidgets' old
    # styles; afterwalk passed every grid page, the rows rendered unstyled)
    rc=0
    xo "$WORK/widgetskew.out" python3 "$B/widgetskew.py" "$APP" --plan "$WORK/plan.txt" || rc=$?
    if [ "$rc" = 1 ] && [ ! -f "$WORK/widgetskew-ack.txt" ]; then
      nj_meta info; nj_file 13 "A module update replaced a widget whose styles stay with a kept module (steps/repair.md row 32)" "$WORK/widgetskew.out" 10 '^WIDGET-SKEW'
      widgetskew_stop
      nj_park
    fi
    # a module update brought pages saved with a newer widget than the installed package: update-widgets (row 5) would
    # drop the settings the old package lacks (cold CMM: Administration 4.5.0's Roles filter lost its association mode)
    rc=0
    rm -f "$WORK/widgetdrop.json"
    xo "$WORK/widgetdrop.out" python3 "$B/widgetdrop.py" "$APP" --json "$WORK/widgetdrop.json" || rc=$?
    if [ "$rc" = 1 ] && [ ! -f "$WORK/widgetdrop-ack.txt" ]; then
      if grep -q '^WIDGET-DROP .*installed package lacks it' "$WORK/widgetdrop.out" && widget_drop_stop; then
        :
      elif grep -q '^WIDGET-DROP .*installed package lacks it' "$WORK/widgetdrop.out"; then
        nj_meta info; nj_file 13 "Widget settings that update-widgets would drop: the installed widget package is older than the pages (steps/repair.md row 33)" "$WORK/widgetdrop.out" 10 '^WIDGET-DROP'
        nj_meta person "Widget settings would be dropped: the installed widget package is older than the pages. What should we do?" "" "update|Update the module that ships the widget|Before the build." "accept|Accept the loss|Create widgetdrop-ack.txt."; nj_add 13 "Decision" "Update the module that ships the widget (stepupdate with a one-line plan) before the build; to accept the loss, create $WORK/widgetdrop-ack.txt."
      else   # cold rfq: every drop is a property a widget update in this rung removed upstream
        nj_meta info; nj_file 13 "Widget settings the newer widget no longer has: a module update in this rung replaced the widget (steps/repair.md row 33)" "$WORK/widgetdrop.out" 10 '^WIDGET-DROP'
        nj_meta person "A widget update in this rung removed settings the pages used. Have the pages been checked on the new widget?" "" "accept|Accept the loss after checking each page|Write widgetdrop-ack.txt with the reason."; nj_add 13 "Decision" "No module update brings these settings back. Check each page on the new widget (the listed setting now has the new widget's behaviour), then accept with a reason in $WORK/widgetdrop-ack.txt."
      fi
      nj_park
    elif [ "$rc" -ge 2 ]; then   # input error (model unreadable): nothing was checked, never read as "no drops"
      note "widgetdrop exit $rc: widget settings update-widgets would drop not checked, see $WORK/widgetdrop.out"
    fi
  else
    x python3 "$B/repair/jarclash.py" "$APP" --md "$WORK/jarclash.md"
    x python3 "$B/widgetskew.py" "$APP" --plan "$WORK/plan.txt"
    x python3 "$B/widgetdrop.py" "$APP"
  fi
  local rc=0 ap=()
  [ ! -f "$WORK/approved.txt" ] || ap=(--approved "$WORK/approved.txt")
  xo "$WORK/idcheck-total.out" python3 "$B/idcheck.py" "$WORK/original.mpr" "$MPR" --md "$WORK/idcheck-total.md" "${ap[@]}" || rc=$?
  if [ "$rc" != 0 ]; then
    nj_meta person "The update removes or changes data the app stores. What should we do?" "none:Each finding is data that may be lost; only the owner knows whether that data matters." "accept|Accept each finding in writing|One line per finding in approved.txt with a reason (steps/upgrade.md)." "keep|Keep the module at its old version|The module is dropped from the plan and listed as kept."; nj_file 13 "Total idcheck (original vs now) has open data-bearing findings (exit $rc)" "$WORK/idcheck-total.md" 30
    nj_park
  fi
}

# build: mx check + the FIXED repair rows + mxbuild + stubs commit + quick start.
# Fixed rows (steps/repair.md): 0 JavaVersion (CE2513), 1 backslash paths, 2 sync-java-dependencies, 3 jardedupe, 5 update-widgets
# (CE0463), 6 design_props_guard (CE6087), 36 gridlayout (theme, no code). Everything else (rows 4, 7-10 and own-document fixes) is a judgment stop (10).
CHECK_N=0
mxcheck() { # writes $WORK/check-N.log, sets CHECK_LOG
  CHECK_N=$((CHECK_N + 1)); CHECK_LOG="$WORK/check-$CHECK_N.log"
  # -j (mx 10 and later): the JSON names the document of each error, which the text output leaves out (cold CMM: four
  # CE0117 "at Action button 'actionButton1'" with no page); checkwhere.py appends those as [where] lines
  local cj="$WORK/check-$CHECK_N.json" j=()
  [ "$(major "$TARGET")" -le 9 ] || j=(-j "$cj")
  # -j goes AFTER the mpr: before it, mx prints its usage (steps/repair.md row 15, T8R2 R-6)
  if [ "$DRY" = 1 ]; then printf '+ %s check %s%s > %s\n' "$B/heavy-lock.sh check $(mxw "$TARGET") $TARGET mx" "$MPR" "${j[@]+" ${j[*]}"}" "$CHECK_LOG"; return 0; fi
  rm -f "$cj"
  heavy check "$TARGET" mx check "$MPR" ${j[@]+"${j[@]}"} > "$CHECK_LOG" 2>&1 || true
  [ ! -s "$cj" ] || python3 "$B/checkwhere.py" "$cj" "$CHECK_LOG" || true
  # no summary line = mx check died (it prints "The app contains: N errors." on every finished check, 0 included); a
  # crash is never 0 errors (cold CMM: a copied page with a stale pointer, KeyNotFoundException on load, and the run went on
  # to mxbuild with "0 errors")
  if ! grep -q 'The app contains:' "$CHECK_LOG" 2> /dev/null; then
    printf '[error] [MXCHECK] mx check ended without a result (it died loading or checking the model): %s\n' \
      "$(grep -m1 -E '^ERROR' "$CHECK_LOG" 2> /dev/null | cut -c1-200 || true)" >> "$CHECK_LOG"
  fi
}
# ham_list: with UPG_CLI=ham, every error at once next to mx check, which reports one layer at a time (field pilot: 1 error, then 10 more
# after its repair). A list for the person or agent who repairs, never the verdict: every count and stop below reads mx check's log.
HAM_LOG=""
ham_list() {
  ham_on || return 0
  HAM_LOG="$WORK/ham-check-$CHECK_N.log"; local rc=0
  if [ "$DRY" = 1 ]; then printf '+ %s check %s > %s\n' "$B/heavy-lock.sh ham-check $B/ham.sh $TARGET mx" "$MPR" "$HAM_LOG"; return 0; fi
  "$B/heavy-lock.sh" ham-check "$B/ham.sh" "$TARGET" mx check "$MPR" > "$HAM_LOG" 2>&1 || rc=$?
  if grep -q 'The app contains:' "$HAM_LOG" 2> /dev/null; then
    say "        HAM lists $(open_errors "$HAM_LOG") errors at once, mx check says $(open_errors "$CHECK_LOG") (mx check decides): $HAM_LOG"
    note "HAM check: $(open_errors "$HAM_LOG") errors, mx check: $(open_errors "$CHECK_LOG"), see $HAM_LOG"
  else say "        HAM check did not finish (exit $rc), this is not 0 errors: $HAM_LOG"; note "HAM check did not finish (exit $rc), see $HAM_LOG; mx check decides"; HAM_LOG=""; fi
}
has_code() { grep -q "\[$1\]" "$CHECK_LOG" 2> /dev/null; }
# GF-42: MPR v2 (Git, mprcontents/*.mxunit) must stay v2. bin/mprstorage.sh compares the work tree with HEAD; a collapse is undone
mpr_v2() { [ -n "$(find "$APP/mprcontents" -name '*.mxunit' -print -quit 2> /dev/null)" ]; }
storage_ok() { # storage_ok "what": 0 = format unchanged, else says so, undoes the work tree and returns 1
  local msg
  msg=$(bash "$B/mprstorage.sh" guard "$APP" 2> /dev/null) && return 0
  [ -n "$msg" ] || return 0
  note "$1: $msg"; say "        REFUSED $1: $msg"
  git_app checkout -q -- . ; git_app clean -fdq; return 1
}
# ham_code CODE: with UPG_CLI=ham a repair row also runs for a code only HAM sees (field trial, MPR v2: 128 CE0463 in HAM, none in mx check)
ham_code() { ham_on && [ -n "$HAM_LOG" ] && grep -q "\[$1\]" "$HAM_LOG" 2> /dev/null; }
mxcli_bin() { if [ -n "${MXCLI:-}" ] && [ -x "$MXCLI" ]; then echo "$MXCLI"; else echo "$B/mxcli-container.sh"; fi; }
update_widgets() { # row 5: mx update-widgets on MPR v1; on MPR v2 it rewrites the project as v1 (GF-42, NR2-14), so mxcli fix widgets
  local rc=0
  if mpr_v2 && ham_on; then "$B/heavy-lock.sh" fix-widgets "$B/ham.sh" "$TARGET" update-widgets "$MPR" || rc=$?
  elif mpr_v2; then "$B/heavy-lock.sh" fix-widgets "$(mxcli_bin)" fix widgets -p "$MPR" || rc=$?
  else heavy update-widgets "$TARGET" mx update-widgets "$MPR" || rc=$?; fi
  [ "$rc" = 0 ] && widgetvalues_note "after update-widgets"
  return $rc
}
# GF-44: a pass can put a widget's configured settings back to the package defaults. The comparison is always against the run's
# first model ($WORK/original.mpr), never against the model one pass started from: a value that went 12 -> 10 in one pass and
# back in the next would show as no change per pass. The old side is parsed once ($WORK/widgetvalues-original.json).
# A reset, a gone property, a widget that vanished and a comparison that could not run are all run notes.
wv_note() { # a note now, or held (WV_DEFER=1, inside try_fix) until the fix is kept: an undone fix leaves no note about its widgets
  if [ "${WV_DEFER:-0}" = 1 ]; then WV_PENDING="${WV_PENDING:-}$*"$'\n'; else note "$*"; fi
}
widgetvalues_note() { # widgetvalues_note "after <what>"
  [ "$DRY" != 1 ] && [ -f "$WORK/original.mpr" ] || return 0
  local wrc=0 out="$WORK/widgetvalues.out" g
  python3 "$B/widgetvalues.py" "$WORK/original.mpr" "$MPR" --cache "$WORK/widgetvalues-original.json" > "$out" 2>&1 || wrc=$?
  grep -E '^(MARKETPLACE-WIDGET-RESET|WIDGET-RESET|WIDGET-PROP-GONE|WIDGET-MISSING|widgetvalues:)' "$out" | sed 's/^/        /'
  if [ "$wrc" = 1 ]; then
    wv_note "widgetvalues $1: configured widget settings were reset to the package defaults or changed (compared with the run's first model), see $out; put them back before the build (steps/repair.md row 5)"
  elif [ "$wrc" -gt 1 ]; then
    wv_note "widgetvalues NOT RUN: could not compare the widget settings $1 (exit $wrc), see $out: do not read this as 'nothing was reset'; rerun bin/widgetvalues.py $WORK/original.mpr $MPR"
  fi
  g=$(grep -c '^MARKETPLACE-WIDGET-RESET' "$out" 2> /dev/null || true)
  [ "${g:-0}" = 0 ] || wv_note "widgetvalues $1: $g widget setting(s) in Marketplace module documents differ from the first model: the module's new version changed its own default (field: DataGrid _WidgetsExporterSnippet filterOptions 2 to 0); vendor content, not written back, see $out. The feedback widget's App ID (sprintrapp) is not in this list: it is the app's own value, reported as WIDGET-RESET above and put back by the owner (steps/repair.md row 5)"
  g=$(grep -c '^WIDGET-PROP-GONE' "$out" 2> /dev/null || true)
  [ "${g:-0}" = 0 ] || wv_note "widgetvalues $1: $g widget propert(ies) no longer exist in the new package, their configured values are gone, see $out (steps/repair.md row 5)"
  g=$(grep -c '^WIDGET-MISSING' "$out" 2> /dev/null || true)
  [ "${g:-0}" = 0 ] || wv_note "widgetvalues $1: $g widget instance(s) with configured values are missing in the new model, see $out"
  return 0
}
try_dprops() { # row 6: the guard around mx rename-design-properties; on MPR v2 the fixer is mxcli fix design-properties (GF-42)
  if mpr_v2 && ham_on; then try_fix "$1" repair-row-6 CE6087 "$B/repair/design_props_guard.sh" "$APP" "$TARGET" --fixed CE6087 -- "$B/ham.sh" "$TARGET" rename-design-properties APP
  elif mpr_v2; then try_fix "$1" repair-row-6 CE6087 "$B/repair/design_props_guard.sh" "$APP" "$TARGET" --fixed CE6087 -- "$(mxcli_bin)" fix design-properties -p APP
  else try_fix "$1" repair-row-6 CE6087 "$B/repair/design_props_guard.sh" "$APP" "$TARGET" --fixed CE6087 -- "$(mxw "$TARGET")" "$TARGET" mx rename-design-properties APP; fi
}
try_fix() { # try_fix "subject" RULE CODES cmd...: run a fixer, re-check, keep when checkdiff says not worse, else undo
  local subj=$1 rule=$2 codes=$3 prev rc=0; shift 3
  prev=$CHECK_LOG; WV_DEFER=1; WV_PENDING=   # GF-44: update_widgets's widgetvalues notes wait until the fix is kept
  x "$@" || { rc=$?; WV_DEFER=0; WV_PENDING=; note "fixer '$subj' failed (exit $rc): left undone"; [ "$DRY" = 1 ] || { git_app checkout -q -- . ; git_app clean -fdq; }; return 0; }
  WV_DEFER=0
  # GF-42: a repair tool that rewrote MPR v2 as v1 lowers the error count too; the format is checked before the errors are
  if [ "$DRY" != 1 ] && ! storage_ok "fix '$subj'"; then WV_PENDING=; CHECK_LOG=$prev; return 0; fi
  mxcheck
  [ "$DRY" = 1 ] && return 0
  python3 "$B/checkdiff.py" "$prev" "$CHECK_LOG" --fixed "$codes" >> "$LOG" 2>&1 || rc=$?
  if [ "$rc" = 0 ]; then commit_app "repair: $subj" repair "$rule" || { WV_PENDING=; CHECK_LOG=$prev; return 0; }
    [ -z "$WV_PENDING" ] || { while IFS= read -r wl; do [ -z "$wl" ] || note "$wl"; done <<< "$WV_PENDING"; WV_PENDING=; }; say "        repair: $subj ($(open_errors "$prev") -> $(open_errors "$CHECK_LOG") errors)"
  else WV_PENDING=; note "fix '$subj' made mx check WORSE (checkdiff exit $rc): undone"; git_app checkout -q -- . ; git_app clean -fdq; CHECK_LOG=$prev; fi
}
# row 37 (cold rung 2: 36 Any Chart uses stopped the build with "replace with Charts 6" and a list of documents): every
# deprecated widget gets one route per module from playbooks/widget-routes.json (bin/repair/widgetroute.py). The toolkit
# heals itself: the recommended candidate goes into the test build, each kind its own repair commit (mx check may not get
# worse, else undone): replace (Any Chart -> Custom chart, update-widgets in it), wrap (a use straight on a snippet
# parameter gets a data view on it first) and remove (a sample module nothing opens). A pass that was undone makes its
# route propose the next candidate. What was applied waits for one OK at the end (widget_routes_ok); the person's B
# (keep-module M, route-b R in widget-routes-approved.txt) undoes it on the rerun (widgetroute_undo).
widgetroute_pass() { # widgetroute_pass replace|wrap|remove
  local rc=0
  rm -f "$WORK/widgetroute.mdl"
  python3 "$B/repair/widgetroute.py" "$APP" --target "$TARGET" --approved "$WORK/widget-routes-approved.txt" --apply --pass "$1" \
    --done "$WORK/widgetroute-done.new" --mdl "$WORK/widgetroute.mdl" || rc=$?
  [ "$rc" -le 1 ] || return "$rc"
  if [ "$1" = remove ]; then [ ! -s "$WORK/widgetroute.mdl" ] || mxcli_run exec "$WORK/widgetroute.mdl" -p "$MPR"
  else update_widgets; fi
}
widgetroute_undo() { # the person picked B on the one-OK list: revert what the test build did for it, once
  local ok="$WORK/widget-routes-approved.txt" done="$WORK/widgetroute-done.txt" h subj pat
  [ -f "$ok" ] && [ -f "$done" ] || return 0
  for subj in "unused sample module removed" "deprecated widgets"; do
    if [ "$subj" = "deprecated widgets" ]; then pat=$(sed -nE 's/^(REPLACED|APPROXIMATED) [^ ]+ [^ ]+ \[([a-z0-9]+)\] .*/route-b \2/p' "$done")
    else pat=$(sed -nE 's/^REMOVED-MODULE ([^ ]+) .*/keep-module \1/p' "$done"); fi
    [ -n "$pat" ] && sed 's/[[:space:]]*#.*//' "$ok" | grep -qxF "$pat" || continue
    for h in $(git_app log --format='%H %s' | awk -v s="repair: $subj" 'index($0, " " s) && / \(widgetroute\)$/ {print $1}'); do
      git_app revert --no-commit "$h" > /dev/null 2>&1 || { note "widgetroute: could not revert $h, see git -C $APP status"; git_app revert --abort > /dev/null 2>&1; return 0; }
    done
    commit_app "repair: undone on the person's B ($subj, widgetroute)" repair repair-widgetroute || { note "widgetroute: the undo of $subj was refused (storage format)"; return 0; }
    if [ "$subj" = "deprecated widgets" ]; then sed -i.bak -E '/^(REPLACED|APPROXIMATED) /d' "$done"; else sed -i.bak '/^REMOVED-MODULE /d' "$done"; fi
    rm -f "$done.bak"; note "widgetroute: B picked, '$subj' undone"
  done
}
nj_sections() { # nj_sections CODE FILE: "## title" sections written by a tool, each one stop item
  [ -s "$2" ] || return 0
  [ "$NJ_CODE" != 0 ] || NJ_CODE=$1
  { echo; sed "s/^## \(.*\)$/## \1 (exit $1)/" "$2"; } >> "$NJ_TMP"
}
widget_routes() {
  local rc=0 wr=(python3 "$B/repair/widgetroute.py" "$APP" --target "$TARGET" --approved "$WORK/widget-routes-approved.txt")
  if [ "$DRY" = 1 ]; then
    xo "$WORK/widgetroute.txt" "${wr[@]}"
    try_fix "deprecated widgets replaced (widgetroute)" repair-widgetroute CE0463 widgetroute_pass replace
    try_fix "deprecated widgets wrapped in a data view and replaced (widgetroute)" repair-widgetroute CE0463 widgetroute_pass wrap
    try_fix "unused sample module removed (widgetroute)" repair-widgetroute CE0463 widgetroute_pass remove
    return 0
  fi
  widgetroute_undo
  xo "$WORK/widgetroute.txt" "${wr[@]}" || rc=$?
  if [ "$rc" -ge 2 ]; then   # no route could be read: the plain list, as before
    nj_meta agent; nj_file 10 "Charts 3.x widgets on an 11 target: replace with Charts 6.x before the gate (T7-29)" "$WORK/missing_deps.txt" 30 '^DEPRECATED-11'
    return 0
  fi
  local pass subj pat failed=""
  for pass in replace wrap remove; do
    case "$pass" in
      replace) pat='^  WOULD-(REPLACE|APPROXIMATE) '; subj="deprecated widgets replaced (widgetroute)" ;;
      wrap)    pat='^  WOULD-WRAP '; subj="deprecated widgets wrapped in a data view and replaced (widgetroute)" ;;
      remove)  pat='-> remove the module: .*\[AUTO\]'; subj="unused sample module removed (widgetroute)" ;;
    esac
    grep -qE -- "$pat" "$WORK/widgetroute.txt" || continue
    rm -f "$WORK/widgetroute-done.new"
    [ "$pass" != remove ] || ham_none "removing an unused sample module (mxcli exec)"
    try_fix "$subj" repair-widgetroute CE0463 widgetroute_pass "$pass"
    if [ "$(git_app log -1 --format=%s)" = "repair: $subj" ]; then
      [ ! -f "$WORK/widgetroute-done.new" ] || cat "$WORK/widgetroute-done.new" >> "$WORK/widgetroute-done.txt"
    else failed="$failed${failed:+,}$pass"; note "widgetroute: $pass made mx check worse or failed: undone, the next candidate is proposed (see $LOG)"; fi
  done
  rc=0; xo "$WORK/widgetroute.txt" "${wr[@]}" --failed "$failed" --report "$WORK/widgetroute-report.md" --json "$WORK/widgetroute.json" || rc=$?
  note "widgetroute: $(tail -1 "$WORK/widgetroute.txt") (see $WORK/widgetroute.txt)"
  [ "$rc" != 1 ] || nj_sections 10 "$WORK/widgetroute-report.md"
}
widget_routes_ok() { # end of build: what the test build applied, one OK per route and per removed module (parked in Interview mode auto)
  [ "$DRY" != 1 ] && [ -s "$WORK/widgetroute-done.txt" ] || return 0
  python3 "$B/repair/widgetroute.py" "$APP" --target "$TARGET" --approved "$WORK/widget-routes-approved.txt" \
    --ok-report "$WORK/widgetroute-done.txt" > "$WORK/widgetroute-ok.md" || return 0
  nj_sections 10 "$WORK/widgetroute-ok.md"
  nj_park
}
# LC-1 / backlog 54: a stub where the run-start model had code builds green and throws at runtime (NR2-22 Java, LC-1 JS).
# stub_check BUILD_FAILED (1 when mxbuild failed): only a LOST action (a stub where code was) is a stop; a MISSING one (the
# file is gone with its action: a module update dropped it) is an info line, not a stop. A failed mxbuild is never hidden behind
# this stop: the findings are recorded and the mxbuild-failed block that follows still runs with its own error lines and flushes
# them together; when mxbuild passed this stop flushes (and exits) itself.
stub_check() {
  local orev src=0
  [ "$DRY" != 1 ] || return 0   # before original_rev: a dry run's app may be no git repository, and git log fails under pipefail
  orev=$(original_rev || true)
  [ -n "$orev" ] || return 0
  xo "$WORK/stubcheck.out" python3 "$B/stubcheck.py" "$APP" --baseline "git:$orev" --md "$WORK/stubcheck.md" || src=$?
  if [ "$src" -ge 2 ]; then
    note "stubcheck exit $src: the action stubs were not compared with the run start ($WORK/stubcheck.out)"
  elif grep -qE '^ +LOST' "$WORK/stubcheck.out" 2> /dev/null; then
    nj_meta agent; nj_file 10 "Action code lost: a JS or Java action is a stub now and had code at the run start (bin/stubcheck.py)" "$WORK/stubcheck.out" 20 '^ +LOST'
    if grep -qE '^ +MISSING' "$WORK/stubcheck.out" 2> /dev/null; then
      nj_meta info; nj_file 10 "Actions the model no longer has (a module update dropped them; Studio Pro writes no stub for them)" "$WORK/stubcheck.out" 20 '^ +MISSING'
    fi
    [ "${1:-0}" = 1 ] || nj_flush
  elif [ "$src" = 1 ]; then
    note "stubcheck: $(grep -cE '^ +MISSING' "$WORK/stubcheck.out") action(s) with code at the run start are no longer in the model (a module update dropped them): not a stop ($WORK/stubcheck.out)"
  fi
}
# LC-2 / backlog 163: what left the model and what was swapped, per document, for the owner's report (bin/changeledger.py).
# A removal no decision names is a question for a person (parked in Interview mode auto); the hand-over shows the table.
# change_ledger BUILD_FAILED (1 when mxbuild failed): a failed mxbuild keeps its own exit 10 and error lines, the same pattern as
# stub_check: the unexplained removals are carried into the mxbuild-failed stop as an info item (changeledger.md is written either
# way), never a person stop of their own that would exit 12 and hide the build. A tool exit of 2 (input error) is a run note.
change_ledger() {
  [ "$DRY" != 1 ] && [ -f "$WORK/original.mpr" ] || return 0
  local dec=() d src=0
  for d in "$WORK/DECISIONS.md" "$WORK/PROPOSAL.md" "$WORK/../AGENT-DECISIONS.md"; do [ ! -f "$d" ] || dec+=("$d"); done
  xo "$WORK/changeledger.out" python3 "$B/changeledger.py" "$WORK/original.mpr" "$MPR" ${dec[@]+--decisions "${dec[@]}"} --md "$WORK/changeledger.md" || src=$?
  if [ "$src" -ge 2 ]; then
    note "changeledger exit $src: the removals were not compared with the run start ($WORK/changeledger.out)"
  elif [ "$src" = 1 ] && [ "${1:-0}" = 1 ]; then
    nj_meta info; nj_file 10 "Also: removed by the run, no decision names it (bin/changeledger.py; table: $WORK/changeledger.md; name them once the build is green)" "$WORK/changeledger.out" 30 'UNEXPLAINED'
  elif [ "$src" = 1 ]; then
    nj_meta person "The run removed model elements no decision names. Keep them out, or put them back?" "explain" "explain|Name the removal in DECISIONS.md, then rerun from build|The owner reads the change ledger; a removal without a reason reads as silent." "restore|Put the element back|It was removed by the run, not by a module update."; nj_file 12 "Removed by the run, no decision names it (bin/changeledger.py; table: $WORK/changeledger.md)" "$WORK/changeledger.out" 30 'UNEXPLAINED'
    nj_park
  fi
}
# LC-7: the theme compiled with the strict Sass Studio Pro uses, no time limit. mx check's own theme compile timed out at 30 s
# in the container (CE6093 "took longer than the allowed time") or printed nothing, and mxbuild compiled `and(min-width`
# without a word: the owner's Studio Pro showed CE6093 on first open. No Sass to run is a stop too: an unproven theme is not a pass.
# Only a Sass compile error (themecheck exit 1) is a theme stop; a Sass that crashed (rc 139 through the container) is exit 2, and
# mxrun.sh retries a crash twice (UPG_RETRY_CRASH=2). UPG_THEMECHECK=skip: the override for a false FAIL (a guard never blocks its own
# remedy): no stop, and a run note that says the check was skipped by override.
# theme_compile_check BUILD_FAILED (1 when mxbuild failed): a failed mxbuild is never hidden behind this stop (same pattern as
# stub_check): the finding is recorded with exit 10, the same code as the mxbuild-failed block that follows, and that block
# flushes both; when mxbuild passed this stop flushes (and exits) itself.
theme_compile_check() {
  [ "$DRY" != 1 ] || return 0
  if [ "${UPG_THEMECHECK:-}" = skip ]; then
    note "theme compile check skipped by override (UPG_THEMECHECK=skip): the theme was NOT compiled with Studio Pro's Sass"
    return 0
  fi
  local sass=() src=0 tb="$UPG_TOOLS/mxbuild-$TARGET/modeler/tools/sass/linux-x64/sass"
  [ -n "${UPG_SASS:-}" ] || [ ! -x "$tb" ] || sass=(--sass "env UPG_RETRY_CRASH=2 UPG_RETRY_CRASH_SLEEP=3 $B/mxrun.sh ${UPG_IMAGE10:-mig-mx10} $tb")
  xo "$WORK/themecheck.out" python3 "$B/themecheck.py" "$APP" --mpr "$MPR" --version "$TARGET" --tmp "$WORK" ${sass[@]+"${sass[@]}"} --md "$WORK/themecheck.md" || src=$?
  if [ "$src" = 1 ]; then
    nj_meta agent; nj_file 10 "The web theme does not compile with Studio Pro's Sass (CE6093 on open; bin/themecheck.py; a false FAIL: UPG_THEMECHECK=skip, recorded in the run notes)" "$WORK/themecheck.out" 20 'Error|FILE|│'
    [ "${1:-0}" = 1 ] || nj_flush
  elif [ "$src" != 0 ]; then
    nj_meta agent; nj_add 10 "The theme compile is unproven: Sass did not run cleanly (bin/themecheck.py exit $src)" "Summary file: $WORK/themecheck.out (set UPG_SASS to a Dart Sass command, or give the toolset its modeler/tools/sass; UPG_THEMECHECK=skip records an override)"
    [ "${1:-0}" = 1 ] || nj_flush
  fi
}
step_build() {
  local n=0 rc=0
  # cold rfq: an update with --port-java replaced Java files that carried a local edit; mxbuild would pass without it
  # (javac knows nothing of the edit), so the build waits until a person ports it and writes $WORK/java-port-done.txt
  if [ "$DRY" != 1 ] && [ ! -f "$WORK/java-port-done.txt" ]; then
    local pjl; pjl=$(cat "$WORK"/stepupdate-*.out 2> /dev/null | grep -E '^ *PORT-JAVA ' | sed 's/^ *//' | sort -u || true)
    if [ -n "$pjl" ]; then
      nj_meta agent; nj_add 13 "Local Java edits to port by hand before the build" "The update replaced these files; the old edited copy is under the path shown. Port each edit onto the new file, commit it in the app, then write $WORK/java-port-done.txt (one line per file: what was ported) and rerun.

$pjl"
      nj_flush
    fi
  fi
  CHECK_N=0
  local f
  for f in "$WORK"/check-*.log; do if [ -e "$f" ]; then CHECK_N=$((CHECK_N + 1)); fi; done
  mxcheck
  ham_list   # before the first repair: a repair with no HAM version yet can stop the step
  # row 1: literal backslashes in file names (OQL package)
  if [ "$DRY" = 1 ] || [ -n "$(find "$APP" -maxdepth 1 -name '*\\*' -print -quit)" ]; then
    try_fix "backslash paths" repair-row-1 CE0463 python3 "$B/repair/backslash_paths.py" "$APP" --apply
  fi
  # row 0: Java 11 setting after a 9 -> 10 convert, and after a 10.0 to 10.6 -> 10.24 convert (CHK-3: the 10.6 project says Java11 too)
  if { [ "$DRY" = 1 ] && { [ "$(major "$SOURCE")" -le 9 ] || { [ "$(major "$SOURCE")" = 10 ] && [ "$(minor "$SOURCE")" -le 6 ]; }; }; } ||
     { [ "$DRY" != 1 ] && has_code CE2513; }; then
    ham_none "the Java version setting (mxcli alter settings)"
    try_fix "JavaVersion Java21" repair-row-0 CE2513 mxcli_run -p "$MPR" -c "alter settings model JavaVersion = 'Java21'"
  fi
  # row 35: an expression text parameter that kept a source variable (9.24 ignored it, 10 says CE7005)
  if [ "$DRY" = 1 ] || has_code CE7005; then
    try_fix "expression parameter source" repair-row-35 CE7005 python3 "$B/repair/exprparam_source.py" "$APP" --apply
  fi
  # rows 2 and 3: always, before the first build
  rc=0; xo "$WORK/logs/sync-java.log" heavy sync "$TARGET" mx sync-java-dependencies "$MPR" || rc=$?
  if [ "$rc" != 0 ]; then
    # T2-9, T6-2, T7-8, T8-14: Gradle behind the proxy; the failed sync still lists the deps: resolve them with host Maven
    local vrc=0; x bash "$B/cloud/vendorlib_mvn.sh" "$APP" "$WORK/logs/sync-java.log" --apply || vrc=$?
    if [ "$vrc" = 0 ]; then note "mx sync-java-dependencies failed (exit $rc); vendorlib filled by vendorlib_mvn.sh (host Maven)"
    else note "mx sync-java-dependencies failed (exit $rc), vendorlib_mvn.sh exit $vrc (3 = version range to pin), recorded NOT RUN; the build decides"; fi
  fi
  # --updated-from-git: the 'step:' commits prove which modules moved; without it the old userlib copies they left behind
  # stay (WM1: pdfbox 2.0.24 next to vendorlib 3.0.7, javac failed in CommunityCommons Misc.java:643)
  rc=0; x python3 "$B/repair/jardedupe.py" "$APP" --updated-from-git || rc=$?
  x python3 "$B/repair/jardedupe.py" "$APP" --updated-from-git --apply || true
  commit_app "repair: sync java dependencies, jardedupe" repair repair-row-2-3 || note "jardedupe commit refused and undone (storage format)"
  # module roles an update ADDED, mapped by name (WM1: Atlas_Core 4's language selector needs Atlas_Core.User; unmapped,
  # every page on an Atlas layout failed "for security reasons" while mx check stayed clean). Guest role: never granted.
  if [ -f "$WORK/original.mpr" ]; then
    rm -f "$WORK/modroles.mdl" "$WORK/modroles.grants"
    local mg=(); ! ham_on || mg=(--grants "$WORK/modroles.grants")
    xo "$WORK/modroles.txt" python3 "$B/repair/modroles.py" "$MPR" --original "$WORK/original.mpr" --mdl "$WORK/modroles.mdl" ${mg[@]+"${mg[@]}"} || true
    if [ "$DRY" != 1 ] && ham_on && ! grep -q '^modroles: [0-9]' "$WORK/modroles.txt"; then ham_none "comparing the module roles of this app, the model file could not be read ($WORK/modroles.txt)"; fi
    if [ "$DRY" != 1 ] && [ -s "$WORK/modroles.mdl" ]; then
      rc=0
      if ham_on; then xo "$WORK/modroles-exec.out" "$B/heavy-lock.sh" grant-roles "$B/ham.sh" "$TARGET" grant-roles "$MPR" "$WORK/modroles.grants" || rc=$?
        [ "$rc" = 0 ] || { git_app checkout -q -- . ; git_app clean -fdq; }   # half a write is undone; the mxcli route keeps what it did
      else xo "$WORK/modroles-exec.out" mxcli_run exec "$WORK/modroles.mdl" -p "$MPR" || rc=$?; fi
      [ "$rc" = 0 ] || note "modroles: exec failed (exit $rc), see $WORK/modroles-exec.out"
      commit_app "repair: map module roles the updates added" repair repair-modroles || note "modroles commit refused and undone (storage format)"
    fi
    [ "$DRY" = 1 ] || note "$(tail -1 "$WORK/modroles.txt") (see $WORK/modroles.txt)"
  fi
  # row 4: missing or broken packages are noted (mx check reports what matters); DEPRECATED-11 builds clean but fails at
  # runtime on 11 (T7-29), so it stops here
  rc=0; xo "$WORK/missing_deps.txt" python3 "$B/repair/missing_deps.py" "$APP" --target "$TARGET" || rc=$?
  if [ "$DRY" != 1 ] && [ "$rc" = 1 ]; then
    note "missing_deps: $(grep -cE '^(MISSING|BROKEN)' "$WORK/missing_deps.txt" || true) missing or broken (see $WORK/missing_deps.txt)"
    # issue 24 (SNOW, Atlas_Core 4.7.0 needs FeedbackModule): a module an UPDATE made necessary is a person's decision, said before the
    # build goes on. Never installed here: it adds a module to the owner's app. missing_module_stop.py header has the design note.
    if grep -q '^MISSING module' "$WORK/missing_deps.txt"; then
      local msrc=0
      python3 "$B/repair/missing_module_stop.py" "$WORK/missing_deps.txt" "$WORK/plan.txt" --app "$APP" --ack "$WORK/missing-module-ack.txt" > "$WORK/missing-module.out" 2> /dev/null || msrc=$?
      if [ "$msrc" = 1 ]; then
        local mq mr mo=() mb
        mq=$(sed -n 's/^Q\t//p' "$WORK/missing-module.out"); mr=$(sed -n 's/^R\t//p' "$WORK/missing-module.out")
        mapfile -t mo < <(sed -n 's/^O\t//p' "$WORK/missing-module.out"); mb=$(sed -n 's/^B\t//p' "$WORK/missing-module.out")
        nj_meta person "$mq" "$mr" "${mo[@]}"; nj_add 13 "An updated module needs a module the app does not have (CE1613 after the update)" "$mb"
        nj_flush
      fi
    fi
    if grep -q '^DEPRECATED-11' "$WORK/missing_deps.txt"; then widget_routes; fi
  elif [ "$DRY" != 1 ] && [ "$rc" -ge 2 ]; then   # INVALID: nothing was checked, never read as "0 missing"
    note "missing_deps exit $rc: missing, broken and Charts 3.x packages not checked: $(grep -m1 'INVALID' "$WORK/missing_deps.txt" || tail -1 "$WORK/missing_deps.txt") (see $WORK/missing_deps.txt)"
  fi
  [ "$DRY" != 1 ] || widget_routes
  # row 5, row 6
  if [ "$DRY" = 1 ] || has_code CE0463 || ham_code CE0463; then try_fix "update-widgets" repair-row-5 CE0463 update_widgets; fi
  if [ "$DRY" = 1 ] || has_code CE6087 || ham_code CE6087; then
    try_dprops "design properties"
  fi
  # row 36: an app theme rule written for the Data Widgets 2 markup (display: block !important on .widget-datagrid .table)
  # overrides the Data Widgets 3 grid: every cell its own row, while mx check, build and smoke pass (cold 9.24 -> 10.24).
  # Theme only, so no mx check round: its own commit, the SAY line to the person, and a screen cause for the screens rung
  rc=0; xo "$WORK/gridlayout.out" python3 "$B/repair/gridlayout.py" "$APP" --causes "$WORK/screen-causes.txt" || rc=$?
  if [ "$DRY" != 1 ] && grep -q '^FIXED' "$WORK/gridlayout.out" 2> /dev/null; then
    commit_app "repair: data grid 2 layout (old theme rule commented out)" repair repair-row-36 || note "grid layout commit refused and undone (storage format)"
    say "        repair: $(sed -n 's/^SAY //p' "$WORK/gridlayout.out")"
  elif [ "$rc" != 0 ]; then note "gridlayout exit $rc (see $WORK/gridlayout.out): not repaired"; fi
  # removed Java API, 1:1 rewrites (javaapi.py, steps/repair.md row 40): on an 11 target, after the convert and the module updates.
  # Always the dry-run diff first. Written and committed as one change of its own (the test build is a copy, the commit reverts)
  # only on an ALLOW-list: Interview mode unattended/auto (the proposal lists it as "fixed by the toolkit"), UPG_JAVA_REWRITE=1, or
  # in interview mode a person's answer "let the toolkit rewrite ..." to the proposal's R18/R30 Java item in DECISIONS.md
  # (javaapi.py --approved: CONFIRMED/APPROVED/DECIDED, a named signer). A signed proposal alone, no Java item, any other answer or
  # a proposal signed before the item existed: the diff waits, and the note says what the owner must answer (PR #45 review).
  # Owner decision: the Java rewrite always needs an explicit answer; the line the sign-off writes from the recommendation
  # ("accepted with the sign-off of ...", proposal.py accept_answers) does not approve it.
  JAVA_WAITS=""
  if [ "$(major "$TARGET")" -ge 11 ]; then
    rc=0; xo "$WORK/java-rewrite.diff" python3 "$B/javaapi.py" "$APP" --rewrite || rc=$?
    [ "$DRY" != 1 ] || rc=1
    if [ "$rc" = 1 ]; then
      jok=0; jwhy=$(python3 "$B/javaapi.py" --approved "$WORK/DECISIONS.md" 2> /dev/null) && jok=1
      if [ "${UPG_JAVA_REWRITE:-0}" = 1 ] || interview_unattended || { [ "$DRY" != 1 ] && [ "$jok" = 1 ]; }; then
        # its own commit, so one revert undoes it: never on top of other changes, untracked files included (commit_app adds everything)
        if [ "$DRY" != 1 ] && [ -n "$(git_app status --porcelain 2> /dev/null)" ]; then
          note "javaapi.py: Java API rewrites not applied: the app has other uncommitted or untracked files, so they could not be one commit of their own; see $WORK/java-rewrite.diff"
        else
          x python3 "$B/javaapi.py" "$APP" --rewrite --apply || true
          if commit_app "repair: Java API rewrites (javaapi.py)" repair repair-row-40; then
            [ "$DRY" = 1 ] || note "fixed by the toolkit: $(sed -n 's/^javaapi: \([0-9]*\) mechanical rewrites.*/\1/p' "$WORK/java-rewrite.diff") Java calls rewritten, one commit of its own (see $WORK/java-rewrite.diff)"
          else
            # refused (storage format): put exactly the rewritten files back, then say whether they are back
            mapfile -t jfiles < <(sed -n 's#^+++ b/##p' "$WORK/java-rewrite.diff")
            [ "${#jfiles[@]}" = 0 ] || git_app checkout -q -- "${jfiles[@]}" 2> /dev/null || true
            if [ "${#jfiles[@]}" = 0 ] || git_app diff --quiet -- "${jfiles[@]}" 2> /dev/null; then
              note "Java rewrite commit refused (storage format): the ${#jfiles[@]} rewritten Java files are restored, the calls stay for a person, see $WORK/java-rewrite.diff"
            else note "Java rewrite commit refused (storage format) and the rewritten Java files could NOT be restored: check git -C $APP status (${jfiles[*]})"; fi
          fi
        fi
      elif [ "$DRY" = 1 ]; then say "  (the 1:1 Java rewrite waits for an explicit answer \"let the toolkit rewrite the mechanical calls\" to the proposal's Java item, signing alone does not approve it; Interview mode unattended/auto writes it)"
      else note "javaapi.py: mechanical Java API rewrites waiting, $jwhy (or UPG_JAVA_REWRITE=1); the diff is $WORK/java-rewrite.diff"
        case "$jwhy" in *"needs an explicit answer"*) JAVA_WAITS=${jwhy#not approved: } ;; esac; fi
    fi
  fi
  # all fixed rows done: where do we stand
  [ "$DRY" = 1 ] || { mxcheck; n=$(open_errors "$CHECK_LOG"); }
  # bounded loop (fix, recheck, again while it makes progress): a fixed row can expose the code of another one (L42), so the rows
  # whose code is still open run again, at most 2 more rounds, and the loop stops at the first round that lowers nothing
  if [ "$DRY" != 1 ] && [ "$n" != 0 ] && [ "${UPG_BUILD_ROUNDS:-2}" -gt 0 ]; then
    local brnd=0 bprev
    while [ "$brnd" -lt "${UPG_BUILD_ROUNDS:-2}" ] && [ "$n" != 0 ]; do
      brnd=$((brnd + 1)); bprev=$n
      if has_code CE0463; then try_fix "update-widgets (round $((brnd + 1)))" repair-row-5 CE0463 update_widgets; fi
      if has_code CE6087; then try_dprops "design properties (round $((brnd + 1)))"; fi
      mxcheck; n=$(open_errors "$CHECK_LOG")
      if [ "$n" -ge "$bprev" ]; then note "build loop round $((brnd + 1)): $bprev -> $n errors, no progress: stop"; break; fi
      note "build loop round $((brnd + 1)): $bprev -> $n errors"
    done
  fi
  ham_list   # the last list: what mx check still hides is said before the build goes on
  [ "$DRY" = 1 ] || [ "$n" != 0 ] || [ -z "$HAM_LOG" ] || [ "$(open_errors "$HAM_LOG")" = 0 ] ||
    note "mx check says 0 errors, HAM still lists $(open_errors "$HAM_LOG"): look at them before the sign-off, see $HAM_LOG"
  if [ "$DRY" != 1 ] && [ "$n" != 0 ]; then
    java_wait_nj "The Java item needs your explicit answer: the Java API rewrite was not applied"
    build_owner check "$CHECK_LOG"
    nj_meta_build; nj_add 10 "mx check: $n errors after convert + updates + the fixed repair rows" "Summary file: $CHECK_LOG
Codes: $(grep -oE '^\[error\] *\[C[EW][0-9]+\]' "$CHECK_LOG" | grep -oE 'C[EW][0-9]+' | sort | uniq -c | sort -rn | head -n 15 | tr '\n' ';')
Work the list with steps/repair.md (rows 4, 7-10 and own-document fixes; one commit per fix; checkdiff.py after each)."
    nj_meta info; nj_file 10 "First 20 error lines" "$CHECK_LOG" 20 '^\[error\]'
    grep -q '^\[where\]' "$CHECK_LOG" 2> /dev/null && { nj_meta info; nj_file 10 "Where they are (first 20)" "$CHECK_LOG" 20 '^\[where\]'; }
    [ -z "$HAM_LOG" ] || { nj_meta info; nj_file 10 "HAM lists $(open_errors "$HAM_LOG") errors at once (first 40); mx check can hide errors behind these $n. Repair the whole list in one round; the codes can differ" "$HAM_LOG" 40 '^\[(error|where)\]'; }
    if has_code CE1613 && grep -q '^  GONE' "$WORK/owngone.out" 2> /dev/null; then
      nj_meta info; nj_file 10 "Own documents use targets the module update dropped (CE1613; steps/repair.md row 28)" "$WORK/owngone.out" 20 '^(OWN|  GONE)'
    fi
    build_owner_ask
    nj_flush
  fi
  # mxbuild
  disk_gate build
  rc=0; xo "$WORK/build-$TARGET.log" heavy build "$TARGET" mxbuild --target=package -o "$(mda_new)" "$MPR" || rc=$?
  if [ "$rc" != 0 ] && modcase_fix "$WORK/build-$TARGET.log"; then   # LDMS: add-on cache folder case on Linux (repair row 34)
    rc=0; xo "$WORK/build-$TARGET.log" heavy build "$TARGET" mxbuild --target=package -o "$(mda_new)" "$MPR" || rc=$?
  fi
  if [ "$rc" != 0 ] && javabase_fix "$WORK/build-$TARGET.log"; then   # CR1: Java actions left on CustomJavaAction (java-api.tsv J16)
    rc=0; xo "$WORK/build-$TARGET.log" heavy build "$TARGET" mxbuild --target=package -o "$(mda_new)" "$MPR" || rc=$?
  fi
  n=0; [ "$DRY" = 1 ] || n=$(grep -c '^ERROR at' "$WORK/build-$TARGET.log" 2> /dev/null || true)
  # the stubs come from the model, built or not: committed before a stop too. Cold rfq rung 2: a javac stop left 18 stub files
  # uncommitted, and the rerun from update died in stepupdate ("uncommitted changes; commit or stash first", exit 4)
  commit_app "build: regenerated stubs" config build-stubs || note "stub commit refused and undone (storage format)"
  # (own exit variable inside stub_check: rc is mxbuild's and is read just below)
  local bf=0
  # (not written as the stop's own `if` line below: build_stop_image_control.sh cuts that block out by its first line)
  [ "$DRY" = 1 ] || { [ "$rc" = 0 ] && [ "$n" = 0 ] && [ -f "$(mda_new)" ]; } || bf=1
  stub_check "$bf"
  theme_compile_check "$bf"   # LC-7 (defined above step_build)
  change_ledger "$bf"   # LC-2 / backlog 163 (defined above step_build)
  if [ "$DRY" != 1 ] && { [ "$rc" != 0 ] || [ "$n" != 0 ] || [ ! -f "$(mda_new)" ]; }; then
    disk_cause "$WORK/build-$TARGET.log"
    java_wait_nj "The Java item needs your explicit answer: javac fails on the removed Java API calls the rewrite would fix"
    build_owner build "$WORK/build-$TARGET.log"
    nj_meta_build; nj_add 10 "mxbuild failed (exit $rc, $n ERROR at lines)" "Summary file: $WORK/build-$TARGET.log (a 30 s theme-compile timeout hides Sass errors: read $WORK/themecheck.out; javac errors: javafinal.py, kept-module API removals)"
    nj_meta info; nj_file 10 "First 20 error lines" "$WORK/build-$TARGET.log" 20 '^ERROR at|error:|ERROR'
    # issue 33: the image the build ran in (UPG_IMAGE10 left in env.sh once built 10.24 on JDK 11: "release version 21 not supported")
    grep -m1 '^mx10.sh: mxbuild image ' "$WORK/build-$TARGET.log" > "$WORK/build-image.txt" 2> /dev/null || true
    [ ! -s "$WORK/build-image.txt" ] || { nj_meta info; nj_add 10 "Build image" "$(sed 's/^mx10.sh: mxbuild image /The build ran in the image /' "$WORK/build-image.txt") (UPG_IMAGE10 overrides the default; a JDK 11 image for a 10.24 or newer build fails with \"release version 21 not supported\")"; }
    # cold CMM: a userlib fat jar's older Netty hid the class MendixSSO 10.6.2 needs; name the jar, not only the error
    if grep -q 'error: cannot find symbol' "$WORK/build-$TARGET.log" 2> /dev/null; then
      xo "$WORK/javacjar.out" python3 "$B/repair/javacjar.py" "$APP" "$WORK/build-$TARGET.log" || true
      if grep -q '^  HIDDEN BY' "$WORK/javacjar.out" 2> /dev/null; then
        nj_meta agent; nj_file 10 "An older copy of a class inside another jar hides what the code needs (steps/repair.md row 31)" "$WORK/javacjar.out" 20 '^(SYMBOL|  HAS|  HIDDEN BY)'
      fi
    fi
    nj_flush
  fi
  if [ "$DRY" != 1 ] && [ "$rc" = 0 ] && [ "$n" = 0 ] && [ -f "$(mda_new)" ]; then close_proved_rows; fi   # GM-38: a green build only
  # quick start (mandatory before the gate)
  local q
  q=$(fresh_name "${X}_quick"); copy_db "$X_FROZEN" "$q"
  rc=0; runenv; x env "${RUNENV[@]}" python3 "$B/runapp.py" quick new "$(mda_new)" "$TARGET" "$q" || rc=$?
  mark_used "$q" quickstart; drop_copy "$q"
  infra_rc "$rc" quick
  if [ "$rc" != 0 ]; then
    java_wait_nj "The Java item needs your explicit answer: the Java API rewrite was not applied"
    nj_meta agent; nj_add 10 "QUICK START FAIL" "The new app does not start. Fix before the gate (after-startup contract, constants, missing jars). Start log: $WORK/logs/runtime-new.log"
    nj_meta info; nj_file 10 "First 20 error lines" "$WORK/logs/runtime-new.log" 20 'ERROR|CRITICAL|Exception'
    nj_flush
  fi
  widget_routes_ok
}

# after: the new app on a fresh copy of the frozen DB, snapshot after. Scripts: runapp.py, snapshot.py
step_after() {
  local db rc=0
  db=$(fresh_name "${X}_after"); copy_db "$X_FROZEN" "$db"
  app_up newafter "$(mda_new)" "$TARGET" "$db" || { nj_meta agent; nj_file 10 "New app did not start on a copy of the frozen DB" "$WORK/logs/runtime-newafter.log" 20 'ERROR|CRITICAL|Exception'; nj_flush; }
  local ep_args=()
  [ ! -s "$WORK/endpoints.txt" ] || ep_args=(--endpoints "$WORK/endpoints.txt")
  x python3 "$B/snapshot.py" --label after --ledger "$WORK/db-ledger.txt" --psql "$(psql_str "$db")" \
    --app-url "http://localhost:$APP_PORT" "${ep_args[@]}" --log-cmd "docker logs ${UPG_NAME:-mig}-newafter" \
    --admin-url "http://localhost:$ADMIN_PORT" --admin-pass "$M2EE_PASS" --out "$WORK/after.json" || rc=$?
  app_down newafter
  [ "$rc" = 0 ] || die4 "snapshot after failed (exit $rc), log: $LOG"
}

# afterwalk: impact map, smoke walk of the NEW project against the baseline. Scripts: impact_map.py, smokewalk_gen.py, smoke_users.py, smokewalk.js
step_afterwalk() {
  local roles rc=0 db
  must python3 "$B/impact_map.py" "$WORK/original.mpr" "$MPR" --out "$WORK/impact.json" --md "$WORK/impact.md"
  must python3 "$B/smokewalk_gen.py" "$APP" -o "$WORK/plan-new.json"
  roles=""; [ "$DRY" = 1 ] || roles=$(roles_all "$WORK/plan-new.json" "$WORK/impact.json")
  [ "$DRY" = 1 ] && roles="Role1,Role2"
  user_args "$roles"
  local f; for f in test-setup.sql test-setup-users.sql; do   # the baseline walk must have had the same rows as this one
    if [ -f "$WORK/smoke-before.json" ] && [ "$WORK/$f" -nt "$WORK/smoke-before.json" ]; then note "$f is newer than smoke-before.json: the baseline walk ran without it; rerun basewalk before judging this walk"; fi
  done
  db=$(fresh_name "${X}_smoke_new"); copy_db "$X_FROZEN" "$db"; setup_sql_db "$db"
  app_up newwalk "$(mda_new)" "$TARGET" "$db" || { nj_meta agent; nj_file 10 "New app did not start for the smoke walk" "$WORK/logs/runtime-newwalk.log" 20 'ERROR|CRITICAL|Exception'; nj_flush; }
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --apply
  fixture_users_db "$db"
  local sla=(); [ ! -f "$WORK/log-allow.txt" ] || sla=(--log-allow "$WORK/log-allow.txt")   # the run's log allow file, as logdiff/data
  x node "$B/smokewalk.js" --plan "$WORK/plan-new.json" --url "http://localhost:$APP_PORT" "${UARGS[@]}" $(smoke_mf) --login-path "$(login_path)" \
    --compare "$WORK/smoke-before.json" --out "$WORK/smoke-after.json" --shots "$WORK/smoke-after-shots" ${sla[@]+"${sla[@]}"} || rc=$?
  app_down newwalk
  mark_used "$db" walk; drop_copy_if "$rc" "$db"
  if [ "$rc" != 0 ]; then
    nj_meta person "A step that passed on the old app fails or breaks on the new one. What should we do?" "fix" "fix|Fix the app, then rerun|The old app passes it, so the upgrade changed behaviour (steps/heal.md: heal the test, never the app)." "accept|Accept it as intended, in writing|A reason per line in the allow files (steps/gate.md)." "test|The test is wrong: fix the test|Only when the step fails the same way on the old app."; nj_file 12 "Smoke walk vs baseline (exit $rc: 1 = a PASS step regressed or broke, 2 = INVALID): a gate FAIL/INVALID, not a pass" "$LOG" 40 'REGRESS|FAIL|INVALID'
    nj_park
  fi
}

# Each run_journeys call gets --psql for the database the app runs on (F7, Purchase Request 10.24: without it every data
# rung was INVALID "no --psql / UPG_PSQL", though the pipeline made that database itself).
# --data-rung: the journeys always get --psql (F7), so the own-row check (a create's ${RUN_ID} row exists) is asked
heal_on() { [ "${UPG_HEAL:-1}" != 0 ]; }
# AD-1: run_journeys.py exit 75 = the app went down under the run (FSM 10.24 baseline: the runtime died after 53 min, 297
# journeys "did not run" and counted as baseline defects). Restart the app on the SAME database, as if it had not stopped,
# and run only the journeys left (--resume merges them into the same summary.json); at most UPG_RESUME_TRIES (2) times.
journeys_resume() { # journeys_resume NAME MDA FULLVER DB OUTFILE RC -- run_journeys command...  -> the last exit code
  local name=$1 mda=$2 ver=$3 db=$4 outf=$5 rc=$6 k=0; shift 7
  while [ "$rc" = 75 ] && [ "$k" -lt "${UPG_RESUME_TRIES:-2}" ]; do
    k=$((k + 1))
    note "the $name app went down during the journeys: restart on the same database, run the rest again ($k of ${UPG_RESUME_TRIES:-2})"
    app_down "$name"
    app_up "$name" "$mda" "$ver" "$db" || { note "the $name app did not start again: the journeys stay unfinished (INVALID)"; break; }
    [ "$k" != 1 ] || cp "$outf" "${outf%.out}.run0.out"
    rc=0; xo "${outf%.out}.resume$k.out" "$@" --resume || rc=$?
    cp "${outf%.out}.resume$k.out" "$outf"   # the last run judges the merged summary: the main file is the whole report
  done
  return "$rc"
}
# journeys: impact-picked set on the old app (before-picked) and the new app (after, --compare). Scripts: gen_journeys.py, run_journeys.py
step_journeys() {
  local roles rc=0 db create=() old
  old=$(mda_old)
  roles=""; [ "$DRY" = 1 ] || roles=$(roles_all "$WORK/plan-new.json" "$WORK/impact.json")
  [ "$DRY" = 1 ] && roles="Role1,Role2"
  # PR-F36: a rerun writes journeys-*.out and e2e-*/ in place; keep the previous run's evidence first (pipe-30 -> 31)
  [ "$DRY" = 1 ] || must bash "$B/archive_journeys.sh" "$WORK"
  [ "$DRY" = 1 ] || rm -rf "$WORK/heal.json" "$WORK/heal-plan.json" "$WORK/heal-done.json" "$WORK/heal" "$WORK/e2e-heal-old" "$WORK/e2e-heal-new"   # a fresh run: nothing was healed yet
  [ -f "$WORK/users.json" ] || [ "$DRY" = 1 ] || write_users "$roles" "$WORK/users.json"
  [ ! -f "$WORK/create-spec.json" ] || create=(--create "$WORK/create-spec.json")
  # F22 (Purchase Request 10.24, real run): without the action inventory every journeys run was coverage INVALID
  # ("no actions.json") and the journeys covered the impact set only. The denominator is the OLD model's actions
  local act=() SC=()
  if [ "$DRY" != 1 ]; then
    # PR-F26: an actions.json older than action_inventory.py is written again (a rerun from journeys on a fixed toolkit
    # kept the old one: navigation list hops without their item)
    [ -s "$WORK/actions.json" ] && [ "$WORK/actions.json" -nt "$B/action_inventory.py" ] \
      || must python3 "$B/action_inventory.py" "$WORK/original.mpr" --out "$WORK/actions.json"
    act=(--actions "$WORK/actions.json")
    scope_run
  fi
  local si=()   # UPG_STANDIN=1: the whole journeys run on the stand-in APIs (apimock.py), on the old and the new app alike, with the journeys it makes possible
  if [ -n "${UPG_STANDIN:-}" ] && [ "$DRY" != 1 ]; then si=(--standin); heal_standin_start; fi
  must python3 "$B/gen_journeys.py" "$WORK/impact.json" ${act[@]+"${act[@]}"} --out-dir "$WORK/journeys" --roles-with-users "$roles" --users "$WORK/users.json" --data-rung "${create[@]}" ${si[@]+"${si[@]}"} ${SC[@]+"${SC[@]}"}
  [ ! -d "$WORK/hand-journeys" ] || cp -R "$WORK/hand-journeys/." "$WORK/journeys/journeys/"   # hand-written journeys join the impact set too
  # PR-F25: confirmed user processes (process_journeys.py) were never compiled by the pipeline, so a hand-confirmed
  # "submit a purchase request" never ran. Exit 3 is either a process INVALID (stops below) or no confirmed process
  if [ -f "$WORK/processes.md" ] && [ "${#act[@]}" -gt 0 ]; then
    rc=0; xo "$WORK/processes.out" python3 "$B/process_journeys.py" "$WORK/processes.md" --actions "$WORK/actions.json" --out-dir "$WORK/journeys" --users "$WORK/users.json" || rc=$?
    [ "$rc" = 0 ] || [ "$rc" = 3 ] || die4 "process_journeys exit $rc: $WORK/processes.out"
    # PR-F34: an INVALID confirmed process compiles to no legs at all, so the journeys ran for hours without it
    # (pipe-29). Stop before the apps start: the fix is a line in processes.md
    if grep -q '^INVALID' "$WORK/processes.out"; then
      nj_meta agent; nj_file 11 "A confirmed process is INVALID: fix processes.md (or set the process to status: dropped), then rerun --from journeys" "$WORK/processes.out" 20 '^INVALID'
      nj_park
    fi
  fi
  fixtures_start
  # GF-50: a cap on the journeys: UPG_JOURNEYS_MAX=N and/or UPG_JOURNEYS_BUDGET_MIN=M. The new app is compared to the old run (--compare), and run_journeys.py defers there
  # every journey the old app deferred (parity), so the same journeys are walked on each side
  local cap=()
  [ -z "${UPG_JOURNEYS_MAX:-}" ] || cap+=(--max "$UPG_JOURNEYS_MAX")
  [ -z "${UPG_JOURNEYS_BUDGET_MIN:-}" ] || cap+=(--budget-min "$UPG_JOURNEYS_BUDGET_MIN")
  # The old app does not change between reruns: its walk of today is used again when everything it depends on is the same (the app, the frozen
  # database, users, settings, paths, walker). Off: UPG_JOURNEYS_REUSE_OLD=0. A time budget cuts at another path each run, so never with one.
  # keepd holds an untouched copy of that walk: the heal step writes its reruns into e2e-before-picked (heal.py merge)
  local keepd="$WORK/journeys-old-walk" same=OFF day kept
  local store="$keepd/walk.json" walk="$WORK/e2e-before-picked/before-picked"
  day=$(date +%Y-%m-%d)
  if [ "$DRY" != 1 ] && [ "${UPG_JOURNEYS_REUSE_OLD:-1}" != 0 ] && [ -z "${UPG_JOURNEYS_BUDGET_MIN:-}" ]; then
    say "old app: taking a fingerprint of the test database $X_FROZEN, to see whether today's walk still holds (a large database takes minutes)"
    mkdir -p "$keepd"; rm -f "$store.new"
    same=$(oldapp_inputs "$old" "$roles" "" "$store" "$WORK/journeys") || same=NEW
    [ -s "$keepd/before-picked/summary.json" ] || case "$same" in SAME*) same=NEW ;; esac
  fi
  [ "$DRY" = 1 ] || rm -f "$WORK/e2e-before-picked/reused.txt"
  case "$same" in CHANGED*) note "old app walked again: changed since the stored walk: ${same#CHANGED }" ;; esac
  if [ "${same%% *}" = SAME ]; then
    rm -rf "$walk"; mkdir -p "$WORK/e2e-before-picked"; cp -R "$keepd/before-picked" "$walk" || die4 "could not put the stored old-app walk back from $keepd"
    printf '%s\n' "${same#SAME }" > "$WORK/e2e-before-picked/reused.txt"
    rc=$(cat "$keepd/exit.txt" 2> /dev/null) || rc=0
    say "old app: not walked again, the result of ${same#SAME } still holds (UPG_JOURNEYS_REUSE_OLD=0 walks it)"
    note "old app result reused, walked on ${same#SAME }: the app, the test data, the users, the paths and the walker are the same. To walk it anyway: UPG_JOURNEYS_REUSE_OLD=0"
  else
    [ "$DRY" = 1 ] || rm -rf "$store" "$keepd/before-picked"
    db=$(fresh_name "${X}_smoke_jold"); copy_db "$X_FROZEN" "$db"; fixture_db "$db"
    app_up oldjp "$old" "$SOURCE" "$db" || die4 "old app did not start for before-picked (log: $LOG)"
    # PR-F32: each smoke user is its role's only holder, so a workflow that targets "all users with role X" picks it
    must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --sole-target --apply
    fixture_users_db "$db"
    local jb=(python3 "$B/run_journeys.py" "$WORK/journeys" --label before-picked --port "$APP_PORT" --psql "$(psql_str "$db")"
      --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" --work "$WORK/e2e-before-picked" --pause "$(journey_pause)" ${act[@]+"${act[@]}"} ${cap[@]+"${cap[@]}"})
    rc=0; xo "$WORK/journeys-before-picked.out" "${jb[@]}" || rc=$?
    local r0=$rc; rc=0; journeys_resume oldjp "$old" "$SOURCE" "$db" "$WORK/journeys-before-picked.out" "$r0" -- "${jb[@]}" || rc=$?
    app_down oldjp
    mark_used "$db" journeys; drop_copy_if "$rc" "$db"
    if [ "$same" != OFF ] && [ -f "$walk/summary.json" ]; then
      # walk.json, which makes it usable, is written last: a run killed in the middle of the copy leaves nothing a rerun would take
      rm -rf "$keepd/copying"
      if [ -s "$store.new" ] && cp -R "$walk" "$keepd/copying" && mv "$keepd/copying" "$keepd/before-picked" && echo "$rc" > "$keepd/exit.txt"; then
        kept=$(python3 "$B/oldapp_check.py" keep-walk --store "$store" --summary "$walk/summary.json" --day "$day" 2> /dev/null) || kept="not kept: unreadable"
      else kept="not kept: could not copy it (disk full?)"; fi
      [ "$kept" = kept ] || rm -rf "$store" "$keepd/before-picked" "$keepd/copying"
      note "old app walk, for a rerun today: $kept"
    fi
  fi
  [ "$rc" = 0 ] || note "before-picked journeys on the old app exit $rc (baseline defects are listed apart): $WORK/journeys-before-picked.out"
  # VNV-1: the full old-app pass in plain words, the gate's own share, per cause and what the owner must bring (information, never a stop)
  if [ "$DRY" != 1 ]; then
    local oc=0; xo "$WORK/oldapp-check-full.out" python3 "$B/oldapp_check.py" judge "$WORK/e2e-before-picked" --gen "$WORK/journeys" --work "$WORK" --pg "$PGC" --frozen "$X_FROZEN" --md "$WORK/oldapp-check-full.md" --json "$WORK/oldapp-check-full.json" || oc=$?
    [ "$oc" != 3 ] || note "$(head -n 1 "$WORK/oldapp-check-full.out") Causes and what the owner must bring: $WORK/oldapp-check-full.md"
  fi
  db=$(fresh_name "${X}_smoke_jnew"); copy_db "$X_FROZEN" "$db"; fixture_db "$db"
  app_up newjp "$(mda_new)" "$TARGET" "$db" || { nj_meta agent; nj_file 10 "New app did not start for the journeys" "$WORK/logs/runtime-newjp.log" 20 'ERROR|CRITICAL|Exception'; nj_flush; }
  # PR-F32: each smoke user is its role's only holder, so a workflow that targets "all users with role X" picks it
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --sole-target --apply
  fixture_users_db "$db"
  local sa=() ev=()
  [ ! -f "$WORK/shot-accept.txt" ] || sa=(--shot-accept "$WORK/shot-accept.txt")
  [ ! -f "$WORK/baseline-evidence.txt" ] || ev=(--baseline-evidence "$WORK/baseline-evidence.txt")   # BT-4: same file the gate reads
  [ ! -f "$WORK/regression-decisions.txt" ] || ev+=(--accept "$WORK/regression-decisions.txt")   # #392: the gate reads it too
  # WM1 2026-11-17: a journey that failed on the old app and feeds no later one is listed SKIPPED, not walked again (UPG_JOURNEYS_ALL=1 walks all)
  [ "${UPG_JOURNEYS_ALL:-0}" = 1 ] || ev+=(--skip-baseline-fail)
  local ja=(python3 "$B/run_journeys.py" "$WORK/journeys" --label after --port "$APP_PORT" --psql "$(psql_str "$db")"
    --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" --work "$WORK/e2e-after" --pause "$(journey_pause)" ${act[@]+"${act[@]}"} ${cap[@]+"${cap[@]}"}
    --compare "$WORK/e2e-before-picked" ${sa[@]+"${sa[@]}"} ${ev[@]+"${ev[@]}"})
  rc=0; xo "$WORK/journeys-after.out" "${ja[@]}" || rc=$?
  local r0=$rc; rc=0; journeys_resume newjp "$(mda_new)" "$TARGET" "$db" "$WORK/journeys-after.out" "$r0" -- "${ja[@]}" || rc=$?
  app_down newjp
  mark_used "$db" journeys; drop_copy_if "$rc" "$db"
  [ "${#si[@]}" = 0 ] || heal_standin_stop
  if [ "$rc" != 0 ] && heal_on; then
    # the heal step classifies every failing row next; the gate (diff step) still judges the journeys rung and stops on what is left
    note "journeys on the NEW app exit $rc: the heal step classifies the failing rows next (UPG_HEAL=0 stops here instead): $WORK/journeys-after.out"
  elif [ "$rc" != 0 ]; then
    local code=11
    # only SCREEN REVIEW lines and no FAIL/REGRESSION/INVALID journey: a comparison job (12), else a journey fix (11)
    if [ -f "$WORK/journeys-after.out" ] && grep -q 'SCREEN REVIEW' "$WORK/journeys-after.out" &&
       [ "$(grep -E 'REGRESSION|NOT IN BASELINE|INVALID|\bFAIL\b' "$WORK/journeys-after.out" | grep -vc 'SCREEN REVIEW' || true)" = 0 ]; then code=12; fi
    # a count, not `| grep -vq`: under pipefail an early-quitting grep -q made the first grep die of SIGPIPE, and `!` turned
    # that into "only SCREEN REVIEW lines" (stop 12) for a run that had FAIL lines
    nj_meta person "Journeys that passed on the old app fail or look different on the new one. What should we do?" "fix" "fix|Fix the app, then rerun the journeys|A REGRESSION or FAIL is a gate FAIL (steps/journeys.md)." "accept|Accept a changed screen, with a reason|Only for SCREEN REVIEW lines: write the reason in shot-accept.txt." "test|The journey is wrong: fix the journey|Only when it fails the same way on the old app."
    nj_file "$code" "Journeys on the NEW app (exit $rc): REGRESSION/FAIL is a gate FAIL, INVALID blocks DONE, SCREEN REVIEW needs both images opened and a reason in shot-accept.txt" "$WORK/journeys-after.out" 60 'REGRESSION|NOT IN BASELINE|INVALID|FAIL|SCREEN|todo|skipped|journeys:'
    nj_meta info; nj_add "$code" "Evidence" "summary: $WORK/e2e-after/after/summary.json ; plan: $WORK/journeys/plan.json ; screens: $WORK/e2e-after"
    nj_park
  fi
}

# heal: classify every failing row, heal what belongs to the TEST, rerun only the affected checks (max 2 rounds, stops when a round
# changes nothing). steps/heal.md. Scripts: heal.py, apimock.py, gen_journeys.py --standin, run_journeys.py --only, seed_pg.py.
# Policy: the app is never edited here; a row that may be a real defect of the upgrade stays open (heal.py nj, exit 12 from diff).
nats_on() { [ -n "${UPG_NATS:-}${UPG_HEAL_NATS:-}" ]; }   # UPG_NATS=1: the journeys and heal steps run with the test broker (steps/heal.md, test fixtures)
fixtures_start() { # the test broker (stand-in broker and auth) and the browser's trust for its certificate, before a journeys or heal run
  nats_on || return 0
  [ "$DRY" != 1 ] || return 0
  must env APP="$APP" UPG_NAME="${UPG_NAME:-mig}" python3 "$B/natsfixture.py" up --work "$WORK"
  export UPG_BROWSER_SPKI; UPG_BROWSER_SPKI=$(python3 "$B/natsfixture.py" spki --work "$WORK") || die4 "natsfixture.py spki failed"
}
fixture_db() { # fixture_db DB: the same test-setup rows in a database copy of the old and the new app (never in the frozen baseline)
  [ "$DRY" != 1 ] || return 0
  if nats_on; then must env UPG_NAME="${UPG_NAME:-mig}" python3 "$B/natsfixture.py" seed --work "$WORK" --psql "$(psql_str "$1")"; fi
  setup_sql_db "$1"
}
# AGO1: the smoke walks (basewalk, afterwalk) got no test-setup rows, so an app that needs one per user (a user linked to a
# station, else a blocking modal on every page) was walked on the modal. Only test-setup.sql: the test broker is not up there.
setup_sql_db() { # setup_sql_db DB: $WORK/test-setup.sql in a database copy (never in the frozen baseline)
  [ "$DRY" != 1 ] || return 0
  [ ! -f "$WORK/test-setup.sql" ] || must python3 "$B/setup_sql.py" --psql "$(psql_str "$1")" --file "$WORK/test-setup.sql"
}
# GH-250 (AGO1): about 20 copies in one run filled the Postgres container's VM disk. A copy a step has finished with is dropped
# right after it (walks, journeys, probe, quick start, restart control, heal, apidirect). Kept: X, X_frozen, and the snapshot
# copies X_base (step diff reads it: platform_drops.py) and X_after (the other side of a data FAIL a person reads); they are
# never passed here. Every drop or keep is a line in $WORK/db-copies.txt (action db step time [reason]); the ledger keeps the
# name, so fresh_name never hands it out again. UPG_KEEP_DB_COPIES=1 keeps every copy (debugging), listed the same way.
db_copies_log() { [ "$DRY" = 1 ] || printf '%s %s %s %s%s\n' "$1" "$2" "${STEP:-none}" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${3:+ $3}" >> "$WORK/db-copies.txt"; }
drop_copy() { # drop_copy DB...: only this run's ${X}_* copies; never X or a *_frozen database
  local d
  for d in "$@"; do
    case "$d" in ""|"$X"|*_frozen) db_copies_log kept "${d:--}" "never dropped (working or frozen database)"; continue ;; esac
    case "$d" in "${X}_base"*|"${X}_after"*) db_copies_log kept "$d" "never dropped (snapshot copy: step diff and a data FAIL read it)"; continue ;; esac
    case "$d" in "${X}_"*) ;; *) db_copies_log kept "$d" "not a copy of $X"; continue ;; esac
    if [ "${UPG_KEEP_DB_COPIES:-0}" = 1 ]; then db_copies_log kept "$d" "UPG_KEEP_DB_COPIES=1"; continue; fi
    if x docker exec "$PGC" dropdb -U mendix --if-exists "$d"; then db_copies_log dropped "$d"
    else db_copies_log kept "$d" "dropdb failed (step log $LOG): docker exec $PGC dropdb -U mendix $d"; fi
  done
}
# a walk or journeys copy is dropped only after a passing step: a FAIL keeps its copy for the person to look at
drop_copy_if() { if [ "$1" = 0 ]; then drop_copy "$2"; else db_copies_log kept "$2" "step FAIL: kept to investigate; drop when done: docker exec $PGC dropdb -U mendix $2"; fi; }
heal_drop() { drop_copy "$@"; }   # the heal copies are ~20 MB each and never read again
heal_twin() { # the restart control (steps/baseline.md item 4, PV-7): a second start of the OLD app on a fresh copy of the frozen DB
  if [ -f "$WORK/twin-old.md" ] && [ "$WORK/twin-old.md" -nt "$WORK/before.json" ]; then return 0; fi
  local db rc=0 ep_args=()
  db=$(fresh_name "${X}_restart"); copy_db "$X_FROZEN" "$db"
  app_up oldtwin "$(mda_old)" "$SOURCE" "$db" || { app_down oldtwin; heal_drop "$db"; die4 "old app did not start for the restart control (log: $LOG)"; }   # the copy is dropped on this exit too
  [ ! -s "$WORK/endpoints.txt" ] || ep_args=(--endpoints "$WORK/endpoints.txt")
  x python3 "$B/snapshot.py" --label restart --ledger "$WORK/db-ledger.txt" --psql "$(psql_str "$db")" \
    --app-url "http://localhost:$APP_PORT" ${ep_args[@]+"${ep_args[@]}"} --log-cmd "docker logs ${UPG_NAME:-mig}-oldtwin" \
    --admin-url "http://localhost:$ADMIN_PORT" --admin-pass "$M2EE_PASS" --out "$WORK/restart.json" || rc=$?
  app_down oldtwin
  mark_used "$db" restart
  heal_drop "$db"
  [ "$rc" = 0 ] || die4 "snapshot restart failed (exit $rc), log: $LOG"
  xo "$WORK/twin-old.out" python3 "$B/diff.py" "$WORK/before.json" "$WORK/restart.json" --md "$WORK/twin-old.md" || true
}
fixture_users_db() { # fixture_users_db DB: rows that point at the test users (a stored sign-in token), applied right after smoke_users.py made them
  [ "$DRY" != 1 ] || return 0
  [ ! -f "$WORK/test-setup-users.sql" ] || must python3 "$B/setup_sql.py" --psql "$(psql_str "$1")" --file "$WORK/test-setup-users.sql"
}
heal_standin_start() { # the same stand-in for the old and the new app (apimock.py), reachable from the containers
  local cls=()
  [ ! -f "$WORK/apimock-classify.txt" ] || cls=(--classify "$WORK/apimock-classify.txt")
  [ ! -d "$WORK/apimock-recorded" ] || cls+=(--recorded "$WORK/apimock-recorded")   # recorded bodies for the stand-in (apimock.py header)
  x python3 "$B/apimock.py" stop --state "$WORK/apimock" || true
  must env PORT_OFF="$PORT_OFF" python3 "$B/apimock.py" serve "$WORK/original.mpr" "$MPR" --state "$WORK/apimock" --public-host host.docker.internal --background ${cls[@]+"${cls[@]}"}
  : > "$WORK/state/heal-standin"
}
heal_standin_stop() { rm -f "$WORK/state/heal-standin"; x python3 "$B/apimock.py" stop --state "$WORK/apimock" || true; }
heal_gen() { # the journeys again, with --standin: an action whose only todo is an external call gets a journey
  local roles act=() create=() rc=0 SC=()
  roles=$(roles_all "$WORK/plan-new.json" "$WORK/impact.json")
  [ ! -s "$WORK/actions.json" ] || { act=(--actions "$WORK/actions.json"); scope_run; }
  [ ! -f "$WORK/create-spec.json" ] || create=(--create "$WORK/create-spec.json")
  must python3 "$B/gen_journeys.py" "$WORK/impact.json" ${act[@]+"${act[@]}"} --out-dir "$WORK/journeys" --roles-with-users "$roles" --users "$WORK/users.json" --data-rung ${create[@]+"${create[@]}"} --standin ${SC[@]+"${SC[@]}"}
  [ ! -d "$WORK/hand-journeys" ] || cp -R "$WORK/hand-journeys/." "$WORK/journeys/journeys/"   # hand-written journeys join the impact set too
  if [ -f "$WORK/processes.md" ] && [ "${#act[@]}" -gt 0 ]; then
    xo "$WORK/processes.out" python3 "$B/process_journeys.py" "$WORK/processes.md" --actions "$WORK/actions.json" --out-dir "$WORK/journeys" --users "$WORK/users.json" || rc=$?
  fi
}
heal_run_journeys() { # heal_run_journeys IDS_CSV BASE_DB: those journeys on the old app, then the new app (--compare), then merge
  local ids=$1 base=$2 roles db rc=0 act=() sa=() ev=()
  roles=$(roles_all "$WORK/plan-new.json" "$WORK/impact.json")
  [ ! -s "$WORK/actions.json" ] || act=(--actions "$WORK/actions.json")
  [ ! -f "$WORK/shot-accept.txt" ] || sa=(--shot-accept "$WORK/shot-accept.txt")
  [ ! -f "$WORK/baseline-evidence.txt" ] || ev=(--baseline-evidence "$WORK/baseline-evidence.txt")
  rm -rf "$WORK/e2e-heal-old" "$WORK/e2e-heal-new"
  db=$(fresh_name "${X}_smoke_jheal_old"); copy_db "$base" "$db"; fixture_db "$db"
  app_up healold "$(mda_old)" "$SOURCE" "$db" || die4 "old app did not start for the heal rerun (log: $LOG)"
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --sole-target --apply
  fixture_users_db "$db"
  rc=0; xo "$WORK/heal-journeys-old.out" python3 "$B/run_journeys.py" "$WORK/journeys" --label before-picked --only "$ids" --port "$APP_PORT" --psql "$(psql_str "$db")" \
    --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" --work "$WORK/e2e-heal-old" --pause "$(journey_pause)" ${act[@]+"${act[@]}"} || rc=$?
  app_down healold; mark_used "$db" heal; heal_drop "$db"
  db=$(fresh_name "${X}_smoke_jheal_new"); copy_db "$base" "$db"; fixture_db "$db"
  app_up healnew "$(mda_new)" "$TARGET" "$db" || { nj_meta agent; nj_file 10 "New app did not start for the heal rerun" "$WORK/logs/runtime-healnew.log" 20 'ERROR|CRITICAL|Exception'; nj_flush; }
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$roles" --sole-target --apply
  fixture_users_db "$db"
  rc=0; xo "$WORK/heal-journeys-new.out" python3 "$B/run_journeys.py" "$WORK/journeys" --label after --only "$ids" --port "$APP_PORT" --psql "$(psql_str "$db")" \
    --admin-port "$ADMIN_PORT" --admin-pass "$M2EE_PASS" --users "$WORK/users.json" --login-path "$(login_path)" --work "$WORK/e2e-heal-new" --pause "$(journey_pause)" ${act[@]+"${act[@]}"} \
    --compare "$WORK/e2e-heal-old" ${sa[@]+"${sa[@]}"} ${ev[@]+"${ev[@]}"} || rc=$?
  app_down healnew; mark_used "$db" heal; heal_drop "$db"
  must python3 "$B/heal.py" merge --work "$WORK" --old "$WORK/e2e-heal-old" --new "$WORK/e2e-heal-new"
}
heal_nats() { # UPG_HEAL_NATS=1: a local NATS broker (natsfixture.py) for the old and the new app, then the journeys that failed at the NATS dialog again (steps/heal.md)
  local plan ids names sdb e sn=()
  plan=$(python3 "$B/heal.py" nats-plan --work "$WORK") || die4 "heal.py nats-plan failed"
  ids=$(python3 -I -c 'import json,sys; print(",".join(json.loads(sys.argv[1])["rerun"]))' "$plan")
  names=$(python3 -I -c 'import json,sys; print(" ".join(json.loads(sys.argv[1])["seedname"]))' "$plan")
  [ -z "${UPG_HEAL_NATS_IDS:-}" ] || ids=$UPG_HEAL_NATS_IDS   # a probe: a few journey ids (comma list) instead of the plan; the seedname values stay (a probe on the plain base reports a test-data error dialog as a regression)
  [ -n "$ids" ] || { note "heal nats: no journey to run again"; return 0; }
  say "heal nats: $(printf '%s' "$ids" | tr ',' '\n' | grep -c .) journey(s) on a base with the broker's connection data"
  must env APP="$APP" UPG_NAME="${UPG_NAME:-mig}" python3 "$B/natsfixture.py" up --work "$WORK"
  export UPG_BROWSER_SPKI; UPG_BROWSER_SPKI=$(python3 "$B/natsfixture.py" spki --work "$WORK") || die4 "natsfixture.py spki failed"   # the test browser trusts the broker's certificate key only
  : > "$WORK/state/heal-nats"
  sdb=$(fresh_name "${X}_smoke_jnats"); copy_db "$X_FROZEN" "$sdb"
  must env UPG_NAME="${UPG_NAME:-mig}" python3 "$B/natsfixture.py" seed --work "$WORK" --psql "$(psql_str "$sdb")"
  if [ -n "$names" ]; then   # the seedname rows need their valid names on this base too (same values on both sides)
    for e in $names; do sn+=(--value "$e"); done
    [ ! -f "$WORK/seedname-set.txt" ] || sn+=(--set-file "$WORK/seedname-set.txt")
    must python3 "$B/seedname_fix.py" --psql "$(psql_str "$sdb")" "${sn[@]}"
  fi
  mark_used "$sdb" heal-seed
  heal_standin_start
  heal_run_journeys "$ids" "$sdb"
  heal_standin_stop
  heal_drop "$sdb"
  unset UPG_BROWSER_SPKI
  rm -f "$WORK/state/heal-nats"   # the broker keeps running until `natsfixture.py down`: a second round and the evidence need it
  must python3 "$B/heal.py" finalize --work "$WORK"
  say "$(python3 "$B/heal.py" summary --work "$WORK")"
}
heal_reshoot() { # UPG_HEAL_RESHOOT=1: the healed and likely-real rows again, so the compared runs hold their own screenshots (steps/heal.md)
  local plan ids snids snames sdb e sn=()
  plan=$(python3 "$B/heal.py" reshoot-plan --work "$WORK") || die4 "heal.py reshoot-plan failed"
  ids=$(python3 -I -c 'import json,sys; print(",".join(json.loads(sys.argv[1])["rerun"]))' "$plan")
  snids=$(python3 -I -c 'import json,sys; print(",".join(json.loads(sys.argv[1])["seedname_ids"]))' "$plan")
  snames=$(python3 -I -c 'import json,sys; print(" ".join(json.loads(sys.argv[1])["seedname"]))' "$plan")
  say "heal reshoot: $(printf '%s' "$ids" | tr ',' '\n' | grep -c .) journey(s) on the plain base, $(printf '%s' "$snids" | tr ',' '\n' | grep -c .) on the seedname base"
  heal_standin_start
  if [ -n "$ids" ]; then heal_run_journeys "$ids" "$X_FROZEN"; fi
  if [ -n "$snids" ]; then
    sdb=$(fresh_name "${X}_smoke_jseeded"); copy_db "$X_FROZEN" "$sdb"
    for e in $snames; do sn+=(--value "$e"); done
    [ ! -f "$WORK/seedname-set.txt" ] || sn+=(--set-file "$WORK/seedname-set.txt")
    must python3 "$B/seedname_fix.py" --psql "$(psql_str "$sdb")" "${sn[@]}"
    mark_used "$sdb" heal-seed
    heal_run_journeys "$snids" "$sdb"
    heal_drop "$sdb"
  fi
  heal_standin_stop
  must python3 "$B/heal.py" finalize --work "$WORK"
  say "$(python3 "$B/heal.py" summary --work "$WORK")"
}
step_heal() {
  heal_on || { note "heal is off (UPG_HEAL=0): failing rows go to the gate unclassified"; return 0; }
  if [ "$DRY" = 1 ]; then say "+ heal: restart control of the old app, heal.py plan (at most 2 rounds), apimock stand-in, reruns of the affected journeys, heal.py finalize"; return 0; fi
  if [ -n "${UPG_HEAL_RESHOOT:-}" ]; then fixtures_start; heal_reshoot; return 0; fi
  if [ -n "${UPG_HEAL_NATS:-}" ]; then heal_nats; return 0; fi
  fixtures_start
  local rnd n ids base seeds sdb al=() la=() e
  [ -f "$WORK/e2e-after/after/summary.pre-heal.json" ] || rm -f "$WORK/heal.json" "$WORK/heal-plan.json" "$WORK/heal-done.json"   # nothing merged yet: a fresh start
  must python3 "$B/heal.py" grids --model "$WORK/original.mpr" --out "$WORK/heal-grids.json"
  # the new model's modules and documents: a journey on a module removed on purpose (approved.txt "Mod.*") closes only when the
  # module is gone, and the cockpit names a page the new model no longer has (heal.py removed class). Not fatal: without it the approval alone closes
  rm -f "$WORK/heal-new-docs.json"; x python3 "$B/heal.py" docs --model "$MPR" --out "$WORK/heal-new-docs.json" || note "heal docs: the new model was not read (log: $LOG); removed rows go by approved.txt alone"
  [ ! -f "$WORK/allow.txt" ] || al=(--allow "$WORK/allow.txt")
  [ ! -f "$WORK/log-allow.txt" ] || la=(--log-allow "$WORK/log-allow.txt")
  local jm=(); [ -f "$WORK/module-jumps.txt" ] && jm=(--module-jumps "$WORK/module-jumps.txt")
  xo "$WORK/heal-pre-diff.out" python3 "$B/diff.py" "$WORK/before.json" "$WORK/after.json" --md "$WORK/heal-pre-diff.md" ${al[@]+"${al[@]}"} ${la[@]+"${la[@]}"} ${jm[@]+"${jm[@]}"} || true
  heal_twin
  for rnd in 1 2; do
    xo "$WORK/heal-plan-$rnd.out" python3 "$B/heal.py" plan --work "$WORK" --round "$rnd" || die4 "heal.py plan failed (log: $WORK/heal-plan-$rnd.out)"
    n=$(sed -n 's/^CHANGED //p' "$WORK/heal-plan-$rnd.out"); n=${n:-0}
    ids=$(python3 -I -c 'import json,sys; print(",".join(json.load(open(sys.argv[1]))["rerun"]))' "$WORK/heal-plan.json")
    [ "$n" != 0 ] && [ -n "$ids" ] || { note "heal round $rnd changed nothing: stop"; break; }
    if [ -n "$(python3 -I -c 'import json,sys; print(",".join(json.load(open(sys.argv[1]))["standin"]))' "$WORK/heal-plan.json")" ]; then
      heal_standin_start; heal_gen
    fi
    must python3 "$B/heal.py" patch --work "$WORK"
    base="$X_FROZEN"
    seeds=$(python3 -I -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1]))["seed"]))' "$WORK/heal-plan.json")
    snames=$(python3 -I -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("seedname", [])))' "$WORK/heal-plan.json")
    if [ -n "$seeds$snames" ]; then   # the same rows go into the base of BOTH reruns (a seed on one side would be a difference of its own)
      sdb=$(fresh_name "${X}_smoke_jseeded"); copy_db "$X_FROZEN" "$sdb"
      if [ -n "$seeds" ]; then
        local so=(); for e in $seeds; do so+=(--per-entity-override "$e=3"); done
        must python3 "$B/seed_pg.py" --psql "$(psql_str "$sdb")" --per-entity 0 "${so[@]}"
      fi
      if [ -n "$snames" ]; then   # seeded junk used as an entity/member name: valid names, same on both sides (steps/heal.md, seedname)
        local sn=(); for e in $snames; do sn+=(--value "$e"); done
        [ ! -f "$WORK/seedname-set.txt" ] || sn+=(--set-file "$WORK/seedname-set.txt")
        must python3 "$B/seedname_fix.py" --psql "$(psql_str "$sdb")" "${sn[@]}"
      fi
      mark_used "$sdb" heal-seed; base="$sdb"
    fi
    heal_run_journeys "$ids" "$base"
    [ "$base" = "$X_FROZEN" ] || heal_drop "$base"
    heal_standin_stop
  done
  must python3 "$B/heal.py" finalize --work "$WORK"
  say "$(python3 "$B/heal.py" summary --work "$WORK")"
}

# diff: build log, identity, constants, data diff, start log, smoke screens, and the stored journeys results (PRC-8), all through gate.sh (smoke, release ran or run elsewhere)
# ---- apidirect: every consumed REST call tested directly, on the old and the new app (bin/apidirect.py, steps/apis.md) ----
# Why: the apis rung counted an outside endpoint as tested only when a browser journey happened to trigger it (16 of 170 in a
# field run). A throwaway COPY of the old and of the new app gets a test-only module (a wrapper microflow per REST-calling
# microflow, never committed); the runtime's client API runs each wrapper against the SAME stand-in, in three runs (ok, 500,
# malformed), and the requests sent and the results read are compared. UPG_APIDIRECT=0 turns the step off.
apidirect_on() { [ "${UPG_APIDIRECT:-1}" != 0 ] && [ -f "$WORK/original.mpr" ] && [ -f "$WORK/apimock/inventory.json" ]; }
apidirect_user() { # apidirect_user ROLE FIELD: the test user of a role from users.json
  python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], {}).get(sys.argv[3], ""))' "$WORK/users.json" "$1" "$2" 2> /dev/null || true
}
apidirect_side() { # apidirect_side SIDE VER MDA: build the throwaway copy, run its wrappers, keep the results
  local side=$1 ver=$2 mda=$3 AD="$WORK/apidirect" db rc=0 role="${UPG_APIDIRECT_ROLE:-Administrator}" user pass base rec=()
  [ ! -f "$WORK/apidirect-recipes.json" ] || rec=(--recipes "$WORK/apidirect-recipes.json")   # inputs for calls whose inputs cannot be sampled (steps/apis.md)
  user=$(apidirect_user "$role" user); pass=$(apidirect_user "$role" pass)
  [ -n "$user" ] || { user="smoke_$(echo "$role" | tr 'A-Z ' 'a-z_')"; pass='Smoke-only-1!'; }
  xo "$AD/prepare-$side.out" python3 "$B/apidirect.py" prepare "$AD/calls-$side.json" --app "$AD/$side-src" --mxcli "${MXCLI:-$B/mxcli-container.sh}" --user-role "$role" ${rec[@]+"${rec[@]}"} || rc=$?
  [ "$rc" = 0 ] || { note "apidirect: the $side test module could not be prepared (exit $rc, $AD/prepare-$side.out)"; return 1; }
  rc=0; xo "$AD/build-$side.log" heavy "apid-build-$side" "$ver" mxbuild --target=package -o "$mda" "$AD/$side-src/$(basename "$MPR")" || rc=$?
  [ "$rc" = 0 ] || { note "apidirect: the $side test build failed (exit $rc, $AD/build-$side.log)"; return 1; }
  db=$(fresh_name "${X}_smoke_apid_$side"); copy_db "$X_FROZEN" "$db"; fixture_db "$db"
  app_up "apid$side" "$mda" "$ver" "$db" || { note "apidirect: the $side test app did not start"; heal_drop "$db"; return 1; }
  must python3 "$B/smoke_users.py" "$db" $(smoke_entity_args) --roles "$role" --sole-target --apply
  fixture_users_db "$db"
  base=$(cat "$WORK/apimock/ready" 2> /dev/null | sed 's#//[^:/]*:#//localhost:#')
  rc=0; xo "$AD/drive-$side.out" python3 "$B/apidirect.py" drive "$AD/calls-$side.json" --side "$side" --app-url "http://localhost:$APP_PORT" \
    --standin "$base" --out "$AD/results-$side.jsonl" --user "$user" --password "$pass" --log-cmd "docker logs ${UPG_NAME:-mig}-apid$side" || rc=$?
  app_down "apid$side"; mark_used "$db" apidirect; heal_drop "$db"
  [ "$rc" = 0 ] || { note "apidirect: the $side run stopped (exit $rc, $AD/drive-$side.out)"; return 1; }
}
apidirect_run() {
  local AD="$WORK/apidirect" cls=() rev side rc=0
  mkdir -p "$AD"; rm -f "$AD"/results-*.jsonl "$AD"/direct.json "$AD"/direct.md
  [ ! -f "$WORK/apimock-classify.txt" ] || cls=(--classify "$WORK/apimock-classify.txt")
  [ ! -d "$WORK/apimock-recorded" ] || cls+=(--recorded "$WORK/apimock-recorded")
  must python3 "$B/apidirect.py" inventory "$WORK/original.mpr" --side old --out "$AD/calls-old.json" ${cls[@]+"${cls[@]}"}
  must python3 "$B/apidirect.py" inventory "$WORK/original.mpr" "$MPR" --side new --out "$AD/calls-new.json" ${cls[@]+"${cls[@]}"}
  rev=$(git_app log --format=%H --grep='^original$' | tail -1)
  [ -n "$rev" ] || { note "apidirect: no 'original' commit to take the old app from"; return 0; }
  for side in old new; do rm -rf "$AD/$side-src"; mkdir -p "$AD/$side-src"; done
  must bash -c "git -C '$APP' archive '$rev' | tar -x -C '$AD/old-src'"
  must rsync -a --exclude .git --exclude deployment --exclude theme-cache "$APP/" "$AD/new-src/"
  heal_standin_start
  rc=0
  apidirect_side old "$SOURCE" "$AD/ad-old.mda" || rc=1
  apidirect_side new "$TARGET" "$AD/ad-new.mda" || rc=1
  x python3 "$B/apidirect.py" split-log --state "$WORK/apimock" --out "$AD/standin/requests.jsonl"
  heal_standin_stop
  rm -rf "$AD/old-src" "$AD/new-src" "$AD"/ad-*.mda
  if [ "$rc" = 0 ]; then
    must python3 "$B/apidirect.py" compare --state "$AD"
  else
    note "apidirect: a side did not run: no direct results (the apis rung shows the journey evidence only)"
  fi
}
step_apidirect() {
  if [ "$DRY" = 1 ]; then say "+ apidirect.py inventory/prepare/drive/compare: every consumed REST call on a throwaway copy of the old and the new app"; return 0; fi
  apidirect_on || { note "apidirect is off (UPG_APIDIRECT=0, or no original.mpr / stand-in inventory)"; return 0; }
  ham_none "the direct API test, which adds a test microflow to a copy (mxcli exec; UPG_APIDIRECT=0 leaves the test out)"
  apidirect_run
}
step_diff() {
  local rc=0 conf="$WORK/gate.conf" f k only="build,idcheck,const,data,logdiff,screens" bad
  local kv=("WORK=$WORK" "GATE_DIR=$WORK" "BUILD_LOG=$WORK/build-$TARGET.log" "OLD_MDA=$(mda_old)" "NEW_MDA=$(mda_new)")
  # GATE_DIR=$WORK: the evidence names stay as before and the screens rung finds $WORK/smoke-after-shots (afterwalk's)
  local allowf=allow.txt logallowf=log-allow.txt
  # the heal step's own lists (the person's file plus the rows the evidence accepted) replace the plain ones; they are
  # rebuilt here from the two sources, so a line written to allow.txt at a diff stop counts on `--from diff` without a heal rerun (TLT rung 2)
  local nm t
  for nm in allow log-allow; do
    [ -f "$WORK/$nm-effective.txt" ] || [ -f "$WORK/heal-$nm.txt" ] || continue
    : > "$WORK/$nm-effective.txt.new"
    for t in "$WORK/$nm.txt" "$WORK/heal-$nm.txt"; do
      [ ! -f "$t" ] || { cat "$t"; [ -z "$(tail -c1 "$t")" ] || echo; } >> "$WORK/$nm-effective.txt.new"
    done
    mv "$WORK/$nm-effective.txt.new" "$WORK/$nm-effective.txt"
  done
  [ ! -f "$WORK/allow-effective.txt" ] || allowf=allow-effective.txt
  local notesf=gate-notes.txt; [ ! -f "$WORK/gate-notes-effective.txt" ] || notesf=gate-notes-effective.txt   # the person's notes plus the heal's behaviour-change lines
  [ ! -f "$WORK/log-allow-effective.txt" ] || logallowf=log-allow-effective.txt
  # platform drops (System module) with no data in the baseline are approved by count, not by a person (WM1, FSM: 9->10
  # drops System.DataBrokerEntityMetadata; 0 rows); any other count stays open for a person
  local bdb; bdb=$(awk '$2 == "snapshot" && $3 == "before" { d = $1 } END { print d }' "$WORK/db-ledger.txt" 2> /dev/null || true)   # no ledger: awk exit 2 must not end the step under set -e
  if [ -n "$bdb" ] && [ -f "$(mda_old)" ] && [ -f "$(mda_new)" ]; then
    xo "$WORK/platform-drops.out" python3 "$B/platform_drops.py" "$(mda_old)" "$(mda_new)" --approved "$WORK/approved.txt" --psql "$(psql_str "$bdb")" || true
    [ "$DRY" = 1 ] || note "$(tail -1 "$WORK/platform-drops.out") (see $WORK/platform-drops.out)"
  fi
  for f in APPROVED=approved.txt CONST_OVERRIDES=env-values.json CONST_ALLOW=const-allow.txt ALLOW=$allowf LOG_ALLOW=$logallowf SMOKE_SHOT_ACCEPT=shot-accept.txt GATE_NOTES=$notesf HEAL_JSON=heal.json; do
    k=${f%%=*}; [ ! -f "$WORK/${f#*=}" ] || kv+=("$k=$WORK/${f#*=}")
  done
  # L55: the smoke rung judges the stored smoke results (no app); L56 is GATE_NOTES above
  if [ -f "$WORK/smoke-after.json" ] && [ -f "$WORK/smoke-before.json" ]; then
    kv+=("SMOKE_BEFORE=$WORK/smoke-before.json" "SMOKE_REJUDGE=1"); only="$only,smoke"
  fi
  # the apis rung: the stand-in's own check of what was requested (apimock.py check)
  if [ -f "$WORK/apimock/inventory.json" ]; then kv+=("APIMOCK=$WORK/apimock"); only="$only,apis"; fi
  [ ! -f "$WORK/apidirect/direct.json" ] || kv+=("APIDIRECT=$WORK/apidirect")
  # the release rung (steps/gate.md 10): triage wrote release-impact.md; without the key the rung reads "not selected" and the
  # grade stays INVALID although every row is closed (ORG, TLT). Selected here only to be judged; an open row still stops at step gate
  if [ -f "$WORK/release-impact.md" ]; then kv+=("RELEASE_IMPACT=$WORK/release-impact.md"); only="$only,release"; fi
  kv+=("BEFORE_JSON=$WORK/before.json" "AFTER_JSON=$WORK/after.json" "OLD_LOG=$WORK/logs/runtime-oldbase.log" "NEW_LOG=$WORK/logs/runtime-newafter.log" "SMOKE_BEFORE_SHOTS=$WORK/smoke-before-shots" "SMOKE_LOGIN_PATH=$(login_path)")
  # PRC-8: the journeys stage ran just before; judge its stored results again (gate.sh JOURNEYS_REJUDGE: no app, nothing
  # written) so the gate's Progress line counts the rung instead of "journeys: not measured yet" (Purchase Request run 4)
  if [ -f "$WORK/e2e-after/after/summary.json" ] && [ -d "$WORK/journeys" ] && [ -d "$WORK/e2e-before-picked" ]; then
    kv+=("JOURNEYS_DIR=$WORK/journeys" "JOURNEYS_BEFORE=$WORK/e2e-before-picked" "JOURNEYS_REJUDGE=1")
    [ ! -s "$WORK/actions.json" ] || kv+=("ACTIONS=$WORK/actions.json")
    [ ! -f "$WORK/shot-accept.txt" ] || kv+=("JOURNEY_SHOT_ACCEPT=$WORK/shot-accept.txt")
    # TC2: one approval ('Mod.* # reason' in approved.txt) also closes the journeys of that module: heal.py evidence adds a
    # REMOVED line (#336) per approved removal to the person's file; rebuilt on every gate run, so an edit at a stop counts
    rm -f "$WORK/baseline-evidence-effective.txt"; xo "$WORK/heal-evidence.out" python3 "$B/heal.py" evidence --work "$WORK" || true   # not written: the gate reads baseline-evidence.txt alone
    if [ -f "$WORK/baseline-evidence-effective.txt" ]; then kv+=("JOURNEY_EVIDENCE=$WORK/baseline-evidence-effective.txt")
    elif [ -f "$WORK/baseline-evidence.txt" ]; then kv+=("JOURNEY_EVIDENCE=$WORK/baseline-evidence.txt"); fi
    [ ! -f "$WORK/regression-decisions.txt" ] || kv+=("JOURNEY_ACCEPT=$WORK/regression-decisions.txt")   # #392: regressions a person accepted; nothing read the file
    [ ! -f "$WORK/effect-accept.txt" ] || kv+=("JOURNEY_EFFECT_ACCEPT=$WORK/effect-accept.txt")   # the journeys rung's effect REVIEWs had no written-accept path
    only="$only,journeys"
  fi
  # GF-52: a rerun of the diff step alone (--only diff) selects the rungs the gate itself lists, not just the ones whose stored
  # inputs happen to be here: release and journeys read "not selected (--only ...)" otherwise, which says nothing about what is missing.
  # Selected, an unconfigured rung says "not configured (no RELEASE_IMPACT given)"; that row is named in the notes, not a stop (unsel).
  local unsel=""
  if [ -n "${ONLY:-}" ]; then
    local ur; for ur in release journeys; do case ",$only," in *",$ur,"*) ;; *) only="$only,$ur"; unsel="$unsel $ur";; esac; done
  fi
  # PRC-4: the change ledger (gate.sh `Changes:` line) reads the app's git repo; the app is not always under $WORK/app
  # (Purchase Request run 4: the line never printed). Only a repo is named, like gate.sh's own $WORK/app default.
  [ ! -e "${APP:-/nonexistent}/.git" ] || kv+=("APP_REPO=$APP")
  if [ "$DRY" = 1 ]; then say "+ write $conf:"; printf '  %s\n' "${kv[@]}"; else printf '%s\n' "${kv[@]}" > "$conf"; fi
  local ga=(--config "$conf" --only "$only")
  [ "$DRY" != 1 ] || ga+=(--dry-run)
  [ "$DRY" = 1 ] || [ ! -f "$WORK/heal.json" ] || python3 "$B/heal.py" finalize --work "$WORK" > /dev/null 2>&1 || true   # the summary's heal line counts what was accepted since the last run
  xo "$WORK/gate.out" bash "$B/gate.sh" "${ga[@]}" || rc=$?
  [ "$DRY" != 1 ] || return 0
  # --only leaves smoke/journeys/release NOT RUN, which gate.sh counts as exit 2: judge the selected rungs' own rows
  local ob=${only//,release/}   # release is judged and stopped at step gate (release_impact.py --check), not here
  local ur; for ur in $unsel; do ob=${ob//,$ur/}; done   # GF-52: a rung selected only to be named is not a stop here
  bad=$(grep -E "^\| [0-9]+ \| (${ob//,/|}) \| (FAIL|INVALID|NOT RUN) " "$WORK/gate-summary.md" 2> /dev/null || true)
  if [ "$rc" = 1 ] || [ -n "$bad" ] || { [ "$rc" != 0 ] && [ "$rc" != 2 ]; } || [ ! -f "$WORK/gate-summary.md" ]; then
    local nw; nw=$(sed -n 's/^- journeys: .*; \([0-9][0-9]*\) failing journey(s) were never run on the old app.*/\1/p' "$WORK/gate-summary.md" 2> /dev/null | head -1 || true)   # no summary at all is a stop too, never a crash
    gate_open_nj_meta $(sed -n 's/.* \([0-9][0-9]*\) with REGRESSIONS to fix, \([0-9][0-9]*\) need a decision, \([0-9][0-9]*\) not measured yet.*/\1 \2 \3 '"${nw:-0}"'/p' "$WORK/gate-summary.md" 2> /dev/null | head -1 || true); nj_file 12 "$GATE_OPEN_TITLE" "$WORK/gate-summary.md" 40 'FAIL|REVIEW|INVALID|NOT RUN'
  fi
  if [ -f "$WORK/heal.json" ]; then   # rows that may be a real defect of the upgrade stay open, with options and a recommendation
    python3 "$B/heal.py" finalize --work "$WORK" > /dev/null 2>&1 || true
    local hn; hn=$(python3 "$B/heal.py" nj --work "$WORK" 2> /dev/null || true)
    local ho=("accept|Accept the change as intended, in writing|This answer writes nothing by itself. A data row is accepted on its own card, or in the chat with the id behind it in the list; any other row with a written line and a reason (steps/heal.md)." "old|The old behaviour was wrong: say so in writing|A reason per row.")
    [ -z "$(python3 "$B/heal.py" writes --work "$WORK" 2> /dev/null || true)" ] || ho=("accept|Accept every regression listed here as intended|Written with your name and reason, for exactly what failed now; another failure or a bigger loss asks again. For one of them, answer its own card."
      "old|The old behaviour was wrong, for every regression listed here|Written with your name and reason, for exactly what failed now.")
    case "$hn" in *real-regression*"likely-real: "*) ho=("${ho[@]/listed here/under real-regression}"); ho[0]="${ho[0]} The likely-real rows are not covered: a data row is accepted on its own card, or in the chat with the id behind it in the list; any other row needs its own look (steps/heal.md)." ;; esac
    [ -z "$hn" ] || { nj_meta person "Some checks may be real defects of the upgrade; no automatic fix applies. What should we do?" "fix" "fix|Fix the app, then rerun|The old version passes it, so a person must see why the new one does not." "${ho[@]}"; reg_writes; [ -z "$hn" ] || nj_add 12 "Heal: rows that may be real defects of the upgrade (no automatic fix)" "$hn"; }
  fi
  nj_park
}

# gate: release impact, kept modules, written verdict. Scripts: release_impact.py --check
step_gate() {
  local rc=0
  if [ -s "$WORK/plan.txt" ] && grep -qvE '^[[:space:]]*(#|$)' "$WORK/plan.txt" && [ ! -f "$WORK/module-jumps.txt" ] && [ "$DRY" != 1 ]; then
    nj_meta agent; nj_add 12 "Release impact INVALID: module rows missing" "plan.txt has updates but $WORK/module-jumps.txt does not exist, so release-impact.md has no module rows (steps/triage.md item 10). Write module-jumps.txt, rerun triage, then fill every row."
  fi
  xo "$WORK/release-impact.check" python3 "$B/release_impact.py" --check "$WORK/release-impact.md" || rc=$?
  [ "$rc" = 0 ] || { nj_meta agent; nj_file 12 "release_impact.py --check: open rows (exit $rc). Every row needs 'handled: <evidence>' or 'not relevant: <reason>' (INVALID until then)" "$WORK/release-impact.check" 30; }
  # NOT RUN items (mutant control, demo data replay) are never a pass: stop until a person ran them or wrote why not
  if [ "$DRY" != 1 ] && grep -q 'NOT RUN\|NOT replayed' "$WORK/state/notes.txt" 2> /dev/null && [ ! -f "$WORK/notrun-ack.txt" ]; then
    nj_meta info; nj_file 12 "Gate items NOT RUN by the pipeline (steps/baseline.md item 4: the mutant control must FAIL)" "$WORK/state/notes.txt" 20 'NOT RUN|NOT replayed'
    nj_meta person "Some final-check items were not run by the pipeline. What should we do?" "" "run|Run each item by hand|Record the result of each." "reason|Write why each does not apply|In notrun-ack.txt."; nj_add 12 "Decision" "Run each item by hand and record the result, or write the reason it does not apply, in $WORK/notrun-ack.txt; then rerun --from gate."
  fi
  nj_park
  # kept modules: complete except kept, unless a person acknowledged the list
  if [ "$DRY" != 1 ] && [ -s "$WORK/kept.txt" ] && [ ! -f "$WORK/kept-ack.txt" ]; then
    nj_meta info; nj_file 13 "upgrade complete except kept modules (never reported as upgraded)" "$WORK/kept.txt" 40
    nj_meta person "The upgrade is complete except the kept modules. What should we do?" "" "update|Update them by hand|steps/upgrade.md, playbooks/edited-modules.md." "ack|Acknowledge the list|Copy kept.txt to kept-ack.txt; the verdict then says complete except kept modules."; nj_add 13 "Decision" "Update them by hand (steps/upgrade.md, playbooks/edited-modules.md), or acknowledge the list: copy $WORK/kept.txt to $WORK/kept-ack.txt (then the verdict says 'complete except kept modules')."
    nj_park
  fi
  # held replays: the module is updated but its local edits are not back (replay_edits)
  if [ "$DRY" != 1 ]; then
    local hrc=0 ho="$WORK/replay-held-open.txt"
    if set_again gate; then python3 "$B/heldreplays.py" open --work "$WORK" --app "$APP" > "$ho" 2> "$WORK/heldreplays.err" || hrc=$?
    else hrc=1; cp "$WORK/set-again.out" "$WORK/heldreplays.err"; fi
    if [ "$hrc" != 0 ] && [ "$hrc" != 3 ]; then
      nj_meta agent; nj_file 13 "heldreplays.py failed (exit $hrc): it is unknown whether changes of the app are still missing" "$WORK/heldreplays.err" 20; nj_park
    elif [ "$hrc" = 3 ]; then
      # also over the SUMMARY.md of an earlier pass
      { printf '# Pipeline result %s -> %s: NOT PASSED, changes of the app are still missing\n\n' "$SOURCE" "$TARGET"; sed 's/^/    /' "$ho"; } > "$WORK/SUMMARY.md"
      if grep -qvE '^[^ ]+ set-again: |^    open: ' "$ho"; then
        nj_meta info; nj_file 13 "upgrade complete except held replays (the local edits of these modules are NOT in the app)" "$ho" 40
        # UPG_CLI=ham has no replay script to repair: what could not go back is set by hand, and its line closed
        if [ "${UPG_CLI:-mxcli}" = ham ]; then nj_meta person "The upgrade is complete except changes of the app that could not be put back. What should we do?" "" "fix|Set them again by hand|One line per change says what is missing; then close the module's line in replay-held-ack.txt." "ack|Acknowledge the loss in writing|Write <Module>: <reason> in replay-held-ack.txt, one line per module."; nj_add 13 "Decision" "Set the changes on the list again by hand and commit, or accept that they are gone. Either way write one line per module, <Module>: <what was done, or why it may go>, in $WORK/replay-held-ack.txt, then rerun --from build after a change by hand, else --from gate. A line that says 'putting its changes back failed' is tried again by a rerun --from update, as long as nobody changed the app since: do that first. For the other lines the update puts nothing more back. An ack counts for the module it names only."
        else nj_meta person "The upgrade is complete except held replays: their local edits are NOT in the app. What should we do?" "" "fix|Fix the replay and rerun from upgrade|Its log is named per line." "ack|Acknowledge the loss in writing|Write <Module>: <reason> in replay-held-ack.txt, one line per module."; nj_add 13 "Decision" "Fix the replay (its log is named per line) and rerun --from upgrade, or acknowledge the loss in writing: write one line per module, <Module>: <reason>, in $WORK/replay-held-ack.txt. An ack counts for the module it names only."; fi
      fi
      if grep -qE '^[^ ]+ set-again: ' "$ho"; then
        nj_meta agent; nj_file 13 "upgrade complete except changes that must be set again (a person asked for it, and they are NOT in the app)" "$ho" 40 '^[^ ]+ set-again: |^    open: '
        nj_meta agent; nj_add 13 "What to do" "Set every change on the list again (the commit before the module's update still has it), commit it with the module's name in the message (the toolkit's own commits do not count, except 'replay: <Module>'), write '<Module> set again in commit <sha>' in $WORK/replay-held-ack.txt, then rerun --from build. Only a person can say that they may go: '<Module> may go, by NAME via chat'."
      fi
      nj_park
    else rm -f "$ho"; fi
  fi
  handover_notes || true
  parked_any || write_summary   # auto: a parked item is never a PASS; park_finish asks them at the end
  record_runlog || true
}

# handover check (#212, backlog #157): every commit after the run-start marker has a Studio Pro version note under refs/notes/mx_metadata,
# or the Mendix portal refuses the pushed branch. Information only: never changes the verdict or the exit code; the list goes to
# $WORK/handover-notes.txt and the console, with the backfill command. Push with: bash $B/mxnote.sh push --app APP (branch and notes ref).
handover_notes() {
  [ "$DRY" != 1 ] || return 0
  git_app rev-parse --git-dir > /dev/null 2>&1 || return 0
  local rc=0
  bash "$B/mxnote.sh" check --app "$APP" > "$WORK/handover-notes.txt" 2>&1 || rc=$?
  if [ "$rc" = 0 ]; then say "handover: every commit after the base has an mx_metadata note; push with: bash $B/mxnote.sh push --app $APP"
  else echo "WARN    handover: commits without an mx_metadata note (the Mendix portal would refuse the pushed branch), see $WORK/handover-notes.txt"; sed 's/^/  /' "$WORK/handover-notes.txt"; fi
  return 0
}

write_summary() {
  [ "$DRY" != 1 ] || return 0
  {
    printf '# Pipeline result %s -> %s: gate PASS (fixed steps)\n\n' "$SOURCE" "$TARGET"
    printf 'No judgment stop remained. Evidence (all under %s):\n' "$WORK"
    printf -- '- build: check-*.log, build-%s.log, quick start log logs/runtime-new.log\n- gate: gate-summary.md (one row per rung)\n- identity: idcheck.md, idcheck-total.md\n- constants: constants.md\n- data: diff.md (before.json, after.json)\n- start log: logdiff.md\n- smoke walk: smoke-after.json, shotdiff-smoke.md\n- journeys: e2e-after/, journeys-after.out\n- release impact: release-impact.md (check clean)\n\n' "$TARGET"
    if [ -s "$WORK/kept.txt" ]; then printf 'upgrade complete except kept modules (acknowledged): see kept.txt\n\n'; fi
    if [ -s "$WORK/replay-held.txt" ]; then
      printf 'local edits the update replaced (replay-held.txt, replay-held-ack.txt):\n'
      { python3 "$B/heldreplays.py" open --work "$WORK" --app "$APP" || true; python3 "$B/heldreplays.py" closed --work "$WORK" --app "$APP" || true; } 2>&1 | sed 's/^/    /'; printf '\n'
    fi
    case "$(python3 "$B/proposal.py" --status --work "$WORK" 2> /dev/null)" in
      signed|none) ;;
      *) printf 'proposal not signed: %s/PROPOSAL.md has no Signed-off line (unattended run); the verdict is not an owner-approved upgrade.\n\n' "$WORK" ;;
    esac
    local ar; ar=$(python3 "$B/regaccept.py" list "$WORK" 2> /dev/null) || ar="Accepted regressions: not listed (regaccept.py failed)"
    [ -z "$ar" ] || printf '%s\n\n' "$ar"
    printf 'Read impact.md before you sign the verdict (high constants read at startup, flows no longer called at startup).\n\n'
    printf '## Not run / notes (never read these as passed)\n'
    cat "$WORK/state/notes.txt" 2> /dev/null || true
  } > "$WORK/SUMMARY.md"
  say "PASS    gate $SOURCE -> $TARGET: $WORK/SUMMARY.md"
  record_grade
}

# report step (steps/report.md): print the completion grade and write the run row to the run-local $WORK/history-row.md (UPG_HISTORY
# chooses another file). Never the toolkit checkout: runs/HISTORY.md changes only through a toolkit PR. Information only: a failure
# here never changes the pipeline result.
record_grade() {
  [ -f "$WORK/gate-summary.md" ] || return 0
  local kept; kept=$(grep -cvE '^[[:space:]]*(#|$)' "$WORK/kept.txt" 2> /dev/null || true)
  python3 "$B/grade.py" "$WORK/gate-summary.md" --history "${UPG_HISTORY:-$WORK/history-row.md}" ${UPG_RUN_ID:+--run "$UPG_RUN_ID"} \
    --app "${UPG_APP_NAME:-unnamed app}" --path "$SOURCE > $TARGET" --kept "${kept:-0}" 2>&1 | sed 's/^/  /' || true
}

# run log (steps/report.md): append this run's row to FIELD-RUNS.md with
# bin/runlog.py. GF-53: the row goes to $WORK/FIELD-RUNS.md (the run folder); the toolkit checkout is never written unless
# UPG_FIELD_RUNS=toolkit (its FIELD-RUNS.md) or a path says so. Never fails the run: the exit code and the gate verdict stay as they are. When runlog.py refuses (a run id
# already in the log, exit 3; a customer name, exit 4; no app code name, exit 2) the reason goes to the console, to the gate
# output (a `Run log:` line in gate-summary.md) and to NEEDS-JUDGMENT.md as an information section, and the run continues.
# App code name: app_code (UPG_APP_CODE, state/app-code, else a neutral app-<hex> from the .mpr name); type: UPG_APP_TYPE,
# else $WORK/state/app-type. UPG_RUN_ID sets the run id. The Time: line (step timing) is stamped into gate-summary.md first.
record_runlog() {
  RUNLOG_DONE=1
  [ -f "$WORK/gate-summary.md" ] || return 0
  local log="${UPG_FIELD_RUNS:-$WORK/FIELD-RUNS.md}" out rc=0 app typ="${UPG_APP_TYPE:-}" why
  [ "$log" != toolkit ] || log=$TK/FIELD-RUNS.md
  app=$(app_code)
  [ -n "$typ" ] || typ=$(head -n 1 "$WORK/state/app-type" 2> /dev/null || true)
  python3 -I "$B/runlog.py" --stamp-time --work "$WORK" > /dev/null 2>&1 || true
  out=$(python3 -I "$B/runlog.py" --work "$WORK" --log "$log" --require-app ${UPG_RUN_ID:+--run-id "$UPG_RUN_ID"} \
        ${app:+--app "$app"} ${typ:+--type "$typ"} 2>&1) || rc=$?
  if [ "$rc" = 0 ] && [ "$log" = "$WORK/FIELD-RUNS.md" ]; then
    echo "runlog: row added to $log (the run folder; the toolkit checkout was not touched). To put rows in the toolkit's own log, set UPG_FIELD_RUNS=toolkit and rerun the gate, then commit FIELD-RUNS.md through a toolkit PR."
  elif [ "$rc" = 0 ]; then
    echo "runlog: row added to $log. Commit FIELD-RUNS.md and CHANGES.md ($WORK/CHANGES.md) with explicit paths (git commit -- <paths>), then open a toolkit PR: the row is not in the toolkit until that PR is merged."
  else
    case "$rc" in
      3) why="the run id is already in the log (exit 3)" ;;
      4) why="the row holds a customer name (exit 4): set UPG_APP_CODE and UPG_APP_TYPE to code names" ;;
      2) why="runlog.py needs an app code name or a run id (exit 2): set UPG_APP_CODE (and UPG_APP_TYPE), or write it to $WORK/state/app-code" ;;
      *) why="" ;;
    esac
    why="${why:+$why: }$(printf '%s' "$out" | tr '\n' ' ' | cut -c1-300)"
    echo "WARN    runlog: no row added (runlog.py exit $rc): $why"
    if [ "$DRY" != 1 ]; then
      { printf '\nRun log: no row added to FIELD-RUNS.md (runlog.py exit %s). %s\n' "$rc" "$why"; } >> "$WORK/gate-summary.md" 2> /dev/null || true
      [ -f "$WORK/NEEDS-JUDGMENT.md" ] || printf '# NEEDS JUDGMENT: information only, the run result is unchanged\n\nwork: %s\n' "$WORK" >> "$WORK/NEEDS-JUDGMENT.md" 2> /dev/null || true
      {
        printf '\n## Run log not added (information; the exit code and the verdict are unchanged)\n\nFIELD-RUNS.md has no row for this run: %s\nFix the cause and run: python3 -I %s/runlog.py --work %s --log "%s" --app <CODE> --type <TEXT>\nThen commit FIELD-RUNS.md through a toolkit PR.\n' "$why" "$B" "$WORK" "$log"
      } >> "$WORK/NEEDS-JUDGMENT.md" 2> /dev/null || true
    fi
  fi
  return 0
}

# =====================================================================================================
# Driver
# =====================================================================================================
# One mxcli version per run (bin/mxcli_pin.sh has the why): triage records it in $WORK/state/mxcli-version, every later
# step that uses mxcli compares it and REFUSES (exit 3, on stderr) when the binary is another version. --from fetch|triage
# (or --only triage) re-records on purpose. A run that predates the pin records on its first checked step, and says so.
mxcli_pin() { # mxcli_pin STEP
  [ "$DRY" != 1 ] || return 0
  ! ham_on || return 0   # no mxcli runs, so there is no version to hold
  case "$1" in fetch|propose) return 0 ;; esac
  local sf="$WORK/state/mxcli-version" rc=0 reset=0
  if [ "$1" = triage ] && { [ "$FROM" = triage ] || [ "$FROM" = fetch ] || [ "$ONLY" = triage ]; }; then reset=1; fi
  if [ ! -s "$sf" ] || [ "$reset" = 1 ]; then
    if [ ! -s "$sf" ] && [ "$1" != triage ]; then
      say "WARN    mxcli version: no pin from triage (a run older than the pin); recording it now, the steps before $1 are unchecked"
    fi
    bash "$B/mxcli_pin.sh" record "$sf" || rc=$?
  else
    bash "$B/mxcli_pin.sh" check "$sf" || rc=$?
  fi
  [ "$rc" = 0 ] || { echo "upgrade-pipeline.sh: step '$1' not run: mxcli version pin (exit $rc)" >&2; exit 3; }
  return 0
}

run_step() { # run_step NAME
  STEP=$1; LOG="$WORK/logs/$STEP.log"
  decisions_apply
  if [ "$DRY" != 1 ] && [ -f "$WORK/state/$STEP.done" ] && [ "$ONLY" != "$STEP" ]; then
    printf '%-10s %s\n' "$STEP" "skipped (done $(cat "$WORK/state/$STEP.done"))"; return 0
  fi
  # GM-10: the app's git tree is checked at the start of every step after fetch (a worktree whose main clone was deleted mid-run)
  if [ "$STEP" != fetch ] && [ "$DRY" != 1 ] && [ -d "${APP:-}" ] && ! bash "$B/apptree.sh" "$APP"; then
    echo "upgrade-pipeline.sh: STOP before step '$STEP': the app's git tree is not usable (exit 3). Fix it, then rerun (finished steps are skipped)." >&2; exit 3
  fi
  mxcli_pin "$STEP"
  [ "$DRY" = 1 ] || { : > "$NJ_TMP"; rm -f "$WORK/parked/$STEP.md"; }   # a step that runs again parks afresh
  NJ_CODE=0
  case " convert update build after afterwalk journeys heal apidirect diff gate " in
    *" $STEP "*) if [ "$DRY" != 1 ] && [ -f "$WORK/PROPOSAL.md" ]; then proposal_recheck; fi ;;
  esac
  printf '%-10s %s\n' "$STEP" "running (log: $LOG)"
  # the journeys' progress line (bin/journeys_progress.py): into this step's log, a state file the page and the brief read, and the pace of earlier runs
  export UPG_PROGRESS_LOG="$LOG" UPG_PROGRESS_FILE="$WORK/state/journeys-progress.json" UPG_PACE_FILE="$WORK/state/journeys-pace.tsv"
  LOG_START=0; [ ! -f "$LOG" ] || LOG_START=$(wc -l < "$LOG" | tr -d ' ')   # a step log keeps earlier runs: nj_file quotes only this run
  timing_open "$STEP"
  cockpit_regen   # the page shows the step as running from its start, not only after it
  "step_$STEP"
  nj_flush
  timing_close 0 || true
  if [ "$DRY" != 1 ]; then date -u +%Y-%m-%dT%H:%M:%SZ > "$WORK/state/$STEP.done"; fi
  printf '%-10s %s\n' "$STEP" "done"
  cockpit_regen
}

# Cold WM1: a rung-1 rerun (the app rewound to the convert commit, --from update) kept rung2/state/{triage,baseline}.done,
# so rung 2 would compare 11 with a baseline of the rung-1 app the rerun had replaced. rung2/state/rung1-head is the app's
# HEAD when rung 2 last started on the $TARGET app. That commit no longer in the app's history, or the app back on $TARGET
# after rung 2 converted it, means rung 1 changed under rung 2: its markers (all but fetch) move to state/stale-<time>/.
rung2_stale() {
  local r2s="$WORK/rung2/state" mpr ver head old aside m n=0
  mpr=$(ls "$APP"/*.mpr 2> /dev/null | head -1); [ -n "$mpr" ] || return 0
  ver=$(python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("select _ProductVersion from _MetaData").fetchone()[0])' "$mpr" 2> /dev/null) || ver=""
  case "$ver" in "$TARGET2"|"$TARGET2".*) return 0 ;; esac   # rung 2 converted the app: its markers are its own
  head=$(git -C "$APP" rev-parse HEAD 2> /dev/null) || return 0
  old=$(cat "$r2s/rung1-head" 2> /dev/null || true)
  if { [ -n "$old" ] && ! git -C "$APP" merge-base --is-ancestor "$old" HEAD 2> /dev/null; } || [ -f "$r2s/convert.done" ]; then
    aside="$r2s/stale-$(date -u +%Y%m%dT%H%M%SZ)"
    for m in "$r2s"/*.done; do
      [ -f "$m" ] && [ "$(basename "$m")" != fetch.done ] || continue
      mkdir -p "$aside"; mv "$m" "$aside/"; n=$((n + 1))
    done
    [ "$n" = 0 ] || say "rung 2   the $TARGET app changed under rung 2 (rung 1 reran on another history): $n step marker(s) moved to $aside, rung 2 redoes them"
  fi
  printf '%s\n' "$head" > "$r2s/rung1-head"
}

# --from STEP never runs a step before STEP (DV-9: --from propose re-ran basewalk). A step before it that is not done is
# optional (heal, apidirect: skipped, logged) or a step the later ones build on (refused, nothing changed).
from_guard() {
  [ -n "$FROM" ] && [ -z "$ONLY" ] || return 0
  local s miss=() opt=()
  for s in "${STEPS[@]}"; do
    [ "$s" != "$FROM" ] || break
    [ -f "$WORK/state/$s.done" ] || case "$s" in heal|apidirect) opt+=("$s") ;; *) miss+=("$s") ;; esac
  done
  if [ "${#miss[@]}" -gt 0 ]; then
    local them=it; [ "${#miss[@]}" = 1 ] || them=them
    echo "upgrade-pipeline.sh: --from $FROM refused: ${miss[*]} not done, and $FROM builds on $them. Nothing was changed." >&2
    echo "  To run from the first step not done: rerun without --from (done markers skip the finished steps)." >&2
    echo "  To run just $FROM: --only $FROM. After a container restart: bin/cloud/resume.sh <run folder>." >&2
    exit 2
  fi
  [ "${#opt[@]}" = 0 ] || echo "from      --from $FROM skips ${opt[*]} (not done, optional)"
}

# ORG (issue 35): `--from update` on the LADDER command (the one with --to or --target2) restarts rung 1, but once rung 2 has converted the
# app folder to the final version rung 1's mx 10.24 check refuses it ("version 11.x of the mpr file is not supported", exit 10) after
# minutes of work. The rung-2 stop's own rerun line (rung2/NEEDS-JUDGMENT.md) carries --work <work>/rung2; refuse here and name it.
ladder_from_guard() {
  [ -n "$FROM" ] && [ -z "$ONLY" ] && [ -n "$TARGET2" ] && [ "$(basename "$WORK")" != rung2 ] || return 0
  [ -f "$WORK/rung2/state/convert.done" ] && [ -n "$APP_DIR_ARG" ] || return 0
  local mpr ver
  mpr=$(ls "$APP_DIR_ARG"/*.mpr 2> /dev/null | head -1); [ -n "$mpr" ] || return 0
  ver=$(python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("select _ProductVersion from _MetaData").fetchone()[0])' "$mpr" 2> /dev/null) || return 0
  case "$ver" in "$TARGET2"|"$TARGET2".*) ;; *) return 0 ;; esac
  echo "upgrade-pipeline.sh: --from $FROM refused on the ladder command: rung 2 has already converted $APP_DIR_ARG to $ver, and rung 1 ($SOURCE -> $TARGET) cannot run on it. Nothing was changed." >&2
  echo "  To resume rung 2: use the rerun line in $WORK/rung2/NEEDS-JUDGMENT.md (it carries --work $WORK/rung2 and the rung-2 --from)." >&2
  echo "  To redo rung 1: tag a backup (git -C $APP_DIR_ARG tag backup/<name>), git reset --hard to the convert commit, then rerun." >&2
  exit 2
}

main() {
  env_record   # GH-282: before any refusal, so a relaunch knows how the run was started
  ladder_from_guard
  from_guard
  preflight
  resolve_app
  decisions_apply   # resume: what was decided on the page or in chat while the run was stopped (before the stop file goes: a stop's answer is in its options)
  [ "$DRY" = 1 ] || rm -f "$WORK/NEEDS-JUDGMENT.md"
  if [ -n "$FROM" ] && [ "$DRY" != 1 ]; then
    # cold WM1: --from update with another mxcli cleared the .done of update..gate, and only then the pin refused; check first
    local ps=$FROM; case "$ps" in fetch) ps=triage ;; propose) ps=convert ;; esac
    mxcli_pin "$ps"
    local s found=0
    # cold rfq: --from triage --only triage cleared baseline..gate though only triage ran; a later --from build then redid
    # baseline, basewalk, propose and convert (a convert over the update commits). With --only, nothing past it is cleared.
    for s in "${STEPS[@]}"; do
      [ "$s" != "$FROM" ] || found=1; [ "$found" = 0 ] || rm -f "$WORK/state/$s.done"
      [ -z "$ONLY" ] || [ "$s" != "$ONLY" ] || break
    done
  fi
  local s reached=0
  for s in "${STEPS[@]}"; do
    [ -z "$ONLY" ] || [ "$s" = "$ONLY" ] || continue
    # --from: every step before FROM stays as it is (from_guard has checked them); also under --dry-run
    [ "$s" != "$FROM" ] || reached=1
    [ -z "$FROM" ] || [ -n "$ONLY" ] || [ "$reached" = 1 ] || continue
    if [ "$s" != fetch ]; then resolve_app; fi
    run_step "$s"
  done
  [ -z "$ONLY" ] || { park_finish; brief_say || true; exit 0; }
  # rung 2 (steps/upgrade.md rule: 10.24 first, then 11): the same pipeline, new app of rung 1 is the old app of rung 2
  if [ -n "$TARGET2" ]; then
    say "rung 2   $TARGET -> $TARGET2 in $WORK/rung2"
    local r2=("$SELF" --app-dir "$APP" --source "$TARGET" --target "$TARGET2" --work "$WORK/rung2"
              --old-mda "$(mda_new)" --seed-from "$X_FROZEN" --db "${X}_r2")
    [ "$DRY" != 1 ] || r2+=(--dry-run)
    if [ "$DRY" != 1 ]; then
      mkdir -p "$WORK/rung2/state"
      rung2_stale
      # one version per run: rung 2 inherits the pin of rung 1 (its triage then checks, not re-records)
      [ ! -s "$WORK/state/mxcli-version" ] || [ -s "$WORK/rung2/state/mxcli-version" ] || cp "$WORK/state/mxcli-version" "$WORK/rung2/state/mxcli-version"
      # one step file for both versions: rung 2 appends to the steps.jsonl of rung 1
      touch "$WORK/steps.jsonl"; [ -e "$WORK/rung2/steps.jsonl" ] || ln -s ../steps.jsonl "$WORK/rung2/steps.jsonl"
      for s in env-values.json create-spec.json localedits.args interview-mode.txt; do
        [ ! -f "$WORK/$s" ] || [ -f "$WORK/rung2/$s" ] || cp "$WORK/$s" "$WORK/rung2/$s"
      done
      rung2_cids "$WORK/plan.txt" "$WORK/rung2/localedits.args"
    fi
    exec env "RUN=$RUN" "UPG_PHASE=$(echo "$TARGET2" | cut -d. -f1-3)" "UPG_COCKPIT_OUT=$WORK/COCKPIT.html" "${r2[@]}"
  fi
  park_finish
  brief_say || true   # the brief is information: it never changes a stop's exit code
  exit 0
}
main
