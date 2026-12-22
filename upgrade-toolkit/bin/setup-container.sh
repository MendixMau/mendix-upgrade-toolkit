#!/usr/bin/env bash
# setup-container.sh: make a fresh Linux container (Claude Code cloud, Ubuntu 24.04 amd64) or laptop ready for an
# upgrade run. Re-runnable: every step checks before it acts.
#
#   MENDIX_PAT=... bash setup-container.sh [--plan] <run folder> <mendix version> [<mendix version> ...]
#   e.g. bash setup-container.sh ~/run1 9.24.3.8044 10.24.26.123458 11.15.0
#
# Versions are the full CDN names (Mendix 9/10 carry a build number; see https://cdn.mendix.com/?prefix=runtime/mxbuild-).
# Then: `source <run folder>/env.sh` and follow ../SKILL.md (GF-5: the one env file; upg-env.sh only sources it).
# The controls (`make fast`) also want a 10.24 toolset: add a 10.24.x version to the list (B4N1-3).
# Exit: 0 = ready; non-zero = NOT ready, the failing step says what is missing (B4T2-1, B4N1-3: python modules and rsync
#   used to be "installed" with `|| true` and the REFUSED toolcheck ran BEFORE the pip step, exit 0 either way).
# Env: UPG_PYTHON (default python3); UPG_MAVEN_MIRROR = an extra Maven repository base URL tried first for the ANTLR jar
#   (credentials never in the URL: they would show in ps and logs; put them in ~/.netrc, curl --netrc-optional reads it);
#   MXCLI_REF = the mxcli tag, branch or commit step 5 builds (default the commit 78bdfa5, never HEAD); the binary is stamped with it and
#   the pipeline pins the version it finds at triage (bin/mxcli_pin.sh).
#   UPG_SETUP_STEPS = comma list of steps to run (link,zsh,docker,images,antlr,mxcli,toolsets,host,playwright,auth,env,
#   check; default all; the controls run single steps).
# Outside the run folder (DV-1): a normal run first prints "This setup writes outside the run folder:", built from the variables
#   the steps use (MX_HOME, MXCLI_SRC, ANTLR_JAR, PW_DIR, ...); --plan prints only that list and exits 0 before anything is changed
#   (no folder is made, docker is only asked `docker info`).
# Docker that does not answer (GM-4, a hung Docker Desktop used to block setup for good): every SHORT docker call (info, image inspect)
#   is bounded by UPG_DOCKER_TIMEOUT seconds (default 20) and, on timeout, says "docker did not answer in 20 s: is the daemon hung?
#   restart Docker Desktop / dockerd" and stops setup (exit 1; --plan only reports it and goes on). The bound is `timeout` or `gtimeout`
#   when installed, else a background-and-kill fallback in plain bash 3.2 (macOS has no `timeout`). `docker pull` and `docker build` are
#   NOT bounded: they legitimately run for minutes, and a dead daemon is caught by the bounded calls before them.
#
# Why this file (SETUP-1): every batch-1 to batch-3 worker copied T1's runs/t1-purchase-request/setup.sh by hand and
# re-learned its traps. Each step below was needed in a real run (T1, T2, N1 JOURNAL.md):
#  1 ~/Mendix/mendix-upgrade-toolkit symlink (old-style link)       6 mxbuild + runtime per version from cdn.mendix.com
#  2 zsh (the bin/*.sh wrappers are zsh scripts), bash >= 4.4  7 python modules (pymongo for bson, bcrypt), rsync
#  3 dockerd (installed but not running in the cloud image)    8 Playwright module (Chromium is preinstalled there)
#  4 base images via mirror.gcr.io (Docker Hub 429), toolkit   9 mxcli marketplace auth from $MENDIX_PAT
#    images built with --network host                         10 env.sh: proxy + CA, UPG_PYTHON (runs right after 6, TCX)
#  5 mxcli built from source (rsync is installed first: its Makefile needs it; GitHub release downloads 403); the ANTLR jar pre-placed in ~/.m2 first: Maven Central
#    answers 429 from a shared egress IP and `make build` then fails (B4T2-1); mirror fallback
#  11 check: toolcheck.sh --host AFTER step 7; REFUSED or no rsync = exit 1 (B4T2-1, B4N1-3)
# The journey engine is vendored (../vendor/e2e): no other repo is cloned except mendixlabs/mxcli (public).
set -euo pipefail
PLAN=0; [ "${1:-}" = --plan ] && { PLAN=1; shift; }
[ $# -ge 2 ] || { sed -n 2,8p "$0" >&2; exit 2; }
if [ $PLAN = 1 ]; then  # --plan changes nothing: the run folder is not made
  case $1 in /*) R=$1;; *) R=$(pwd)/$1;; esac
else
  R=$(mkdir -p "$1" && cd "$1" && pwd)
fi
shift
TK=$(cd "$(dirname "$0")/.." && pwd); REPO=$(cd "$TK/.." && pwd)
log(){ echo "[setup $(date -u +%H:%M:%S)] $*"; }
# GM-4: bounded docker. upg_timeout SECS CMD...: CMD's exit code, or 124 when it was killed at SECS (bash 3.2: no declare -A, mapfile, GNU-only flags)
UPG_DOCKER_TIMEOUT=${UPG_DOCKER_TIMEOUT:-20}
upg_timeout() {
  local secs=$1 tmo="" c pid wd flag rc; shift
  for c in timeout gtimeout; do command -v "$c" >/dev/null 2>&1 && { tmo=$c; break; }; done
  if [ -n "$tmo" ]; then "$tmo" "$secs" "$@"; return $?; fi
  flag=$(mktemp "${TMPDIR:-/tmp}/upg-timeout.XXXXXX") || return 1; rm -f "$flag"
  "$@" & pid=$!
  # the watchdog installs its TERM trap first and kills its own sleep (jobs -p) on TERM, so a command that finishes in time leaves no orphaned `sleep $secs` behind
  ( trap 'kill $(jobs -p) 2>/dev/null; exit 0' TERM; sleep "$secs" & wait; : > "$flag"; pkill -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null ) >/dev/null 2>&1 & wd=$!
  rc=0; wait "$pid" 2>/dev/null || rc=$?
  kill "$wd" 2>/dev/null; wait "$wd" 2>/dev/null || true
  if [ -e "$flag" ]; then rm -f "$flag"; return 124; fi
  return $rc
}
dk() { upg_timeout "$UPG_DOCKER_TIMEOUT" docker "$@"; }
dk_hung_msg() { echo "setup: docker did not answer in ${UPG_DOCKER_TIMEOUT} s: is the daemon hung? restart Docker Desktop / dockerd, then rerun setup" >&2; }
dk_hung_die() { dk_hung_msg; exit 1; }
# have_image IMG: 0 = present, 1 = absent; a hung daemon stops setup (a pull or build against it would hang too)
have_image() { local rc=0; dk image inspect "$1" >/dev/null 2>&1 || rc=$?; [ "$rc" != 124 ] || dk_hung_die; [ "$rc" = 0 ]; }
want(){ [ -z "${UPG_SETUP_STEPS:-}" ] || [[ ",$UPG_SETUP_STEPS," == *",$1,"* ]]; }
PY=${UPG_PYTHON:-python3}
MX_HOME=$HOME/Mendix; TK_LINK=$MX_HOME/mendix-upgrade-toolkit   # step 1 (GF-1: not mxcli-project-toolkit, the build toolkit's own clone path)
MXCLI_SRC=${MXCLI_SRC:-$HOME/mendixlabs/mxcli}                   # step 5: the mxcli source build folder
MXCLI_REF=${MXCLI_REF:-78bdfa51a2e0a84b971093ebd7b6b82e7596c950}
MXCLI_HOSTBIN=$HOME/.local/bin/mxcli                             # step 5: only a Linux host with no mxcli gets this link
PW_DIR=$HOME/mendix-playwright                                   # step 8
# GH-247: playwright@1.56.1 drives exactly chromium and chromium-headless-shell revision 1194 (its playwright-core browsers.json);
#   a newer cached build is not guaranteed to speak its CDP, so it is never picked by default (PW_EXECUTABLE is the opt-in)
PW_VER=1.56.1; PW_REV=1194
# pw_cache_dir: the one folder Playwright itself looks in (its registry: PLAYWRIGHT_BROWSERS_PATH, else per platform)
pw_cache_dir() {
  case ${PLAYWRIGHT_BROWSERS_PATH:-} in
    0) echo "$PW_DIR/node_modules/playwright-core/.local-browsers";;
    ?*) echo "$PLAYWRIGHT_BROWSERS_PATH";;
    *) case $(uname -s) in Darwin) echo "$HOME/Library/Caches/ms-playwright";; *) echo "${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright";; esac;;
  esac
}
# pw_pinned_in DIR: both pinned builds there and completely installed (Playwright writes INSTALLATION_COMPLETE last)
pw_pinned_in() { [ -f "$1/chromium-$PW_REV/INSTALLATION_COMPLETE" ] && [ -f "$1/chromium_headless_shell-$PW_REV/INSTALLATION_COMPLETE" ]; }
# pw_std_dirs: the standard cache folders on this platform (macOS path only on Darwin), Playwright's own first
pw_std_dirs() {
  pw_cache_dir
  [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ] || [ "$PLAYWRIGHT_BROWSERS_PATH" = 0 ] || echo "$PLAYWRIGHT_BROWSERS_PATH"
  case $(uname -s) in Darwin) echo "$HOME/Library/Caches/ms-playwright";; *) echo "${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright"; echo "$HOME/.cache/ms-playwright";; esac
}
# TCX (field run TCX, macOS arm64): `npx playwright@1.56.1 install chromium` downloaded 100% and then hung in the unpack, twice
#   (setup's 900 s bound, then 1200 s by hand); the zip itself was fine (unzip -t clean). What worked: the same zip from the
#   Playwright CDN, unpacked with ditto, and Playwright's own marker files. pw_zip_install is that route, the fallback of step 8
#   on macOS (UPG_PW_ZIP_FALLBACK=0 turns it off; UPG_PW_CDN sets the CDN base, e.g. a mirror).
PW_CDN=${UPG_PW_CDN:-https://cdn.playwright.dev/dbazure/download/playwright}
pw_zip_install() {  # $1 = the cache dir, $2 = seconds per download; 0 = both pinned builds complete there afterwards
  local dir=$1 secs=$2 plat kind name d zip rc
  [ -n "$dir" ] || return 1
  case $(uname -m) in arm64|aarch64) plat=mac-arm64;; *) plat=mac;; esac
  for kind in chromium chromium_headless_shell; do
    d=$dir/$kind-$PW_REV
    [ ! -f "$d/INSTALLATION_COMPLETE" ] || continue
    name=chromium-$plat.zip; [ $kind = chromium ] || name=chromium-headless-shell-$plat.zip
    zip=$dir/$name.part; mkdir -p "$dir"; rm -f "$zip"
    rc=0; upg_timeout "$secs" curl -sS -f -L --retry 2 -o "$zip" "$PW_CDN/builds/chromium/$PW_REV/$name" || rc=$?
    if [ $rc != 0 ] || ! unzip -tq "$zip" >/dev/null 2>&1; then
      rm -f "$zip"; echo "setup: fallback: $PW_CDN/builds/chromium/$PW_REV/$name did not download whole (curl exit $rc)" >&2; return 1
    fi
    rm -rf "$d"; mkdir -p "$d"
    ditto -x -k "$zip" "$d" || { rm -rf "$d" "$zip"; echo "setup: fallback: ditto could not unpack $name" >&2; return 1; }
    rm -f "$zip"; : > "$d/DEPENDENCIES_VALIDATED"; : > "$d/INSTALLATION_COMPLETE"
    log "fallback: $kind-$PW_REV unpacked from $name with ditto"
  done
  pw_pinned_in "$dir"
}
MXCLI_AUTH=$HOME/.mxcli/auth.json                                # step 9
ANTLR_VER=4.13.2
ANTLR_JAR=$HOME/.m2/repository/org/antlr/antlr4/$ANTLR_VER/antlr4-$ANTLR_VER-complete.jar   # where antlr4-tools 0.2.2 looks first (the Maven cache)
# DV-1: every place the selected steps write outside the run folder, printed before anything changes (--plan prints only this)
outside_plan() {
  echo "This setup writes outside the run folder ($R):"
  want link && echo "  - $TK_LINK (old-style link to this clone; created only if absent) in $MX_HOME"
  want zsh && ! command -v zsh >/dev/null && echo "  - system packages: zsh (apt-get install)"
  if want docker; then
    prc=0; dk info >/dev/null 2>&1 || prc=$?
    if [ $prc = 0 ]; then echo "  - dockerd: already running, not started (docker images are added to its store)"
    elif [ $prc = 124 ]; then [ $PLAN = 0 ] || dk_hung_msg; echo "  - dockerd: did not answer in ${UPG_DOCKER_TIMEOUT} s (hung?); a real run stops here until it is restarted"
    else echo "  - dockerd: will be started (nohup dockerd; its log goes to the run folder)"; fi
  fi
  want images && echo "  - docker images in the docker store: eclipse-temurin:11-jdk, eclipse-temurin:21-jdk, postgres:16, mig-mx10, e5-mx9 (and e5-mx9-mono for Mendix 9 below 9.20, eclipse-temurin:25-jdk and mig-mx10-j25 when the first version is Mendix 11.14 or newer)"
  want antlr && [ ! -x "$R/tools/mxcli-linux" ] && echo "  - Maven cache: $ANTLR_JAR"
  if want mxcli && { [ ! -x "$R/tools/mxcli-linux" ] || [ "$(readlink -f "$R/tools/mxcli-linux")" = "$(readlink -f "$R/tools/mxcli-bin/mxcli" 2>/dev/null || echo -)" ]; }; then
    echo "  - mxcli source build folder: $MXCLI_SRC (git checkout of mendixlabs/mxcli; the binary itself lands in the run folder)"
    echo "  - Go caches of the mxcli build: ${GOMODCACHE:-$HOME/go/pkg/mod} (modules), ${GOCACHE:-$HOME/.cache/go-build} (build cache); GOTOOLCHAIN=auto may also download a Go toolchain into the module cache"
    [ -x "$R/tools/mxcli-linux" ] && echo "  - note: $R/tools/mxcli-linux is a build made here; if it is not MXCLI_REF ($MXCLI_REF) it is deleted and rebuilt (checked when the step runs)"
    command -v rsync >/dev/null || echo "  - system packages: rsync (apt-get install)"
    echo "  - python packages: antlr4-tools (pip, $PY)"
  fi
  want mxcli && [ "$(uname -s)" = Linux ] && ! command -v mxcli >/dev/null && { [ ! -e "$MXCLI_HOSTBIN" ] || [ -L "$MXCLI_HOSTBIN" ]; } && echo "  - $MXCLI_HOSTBIN (link to the run folder's mxcli, a Linux host with no mxcli)"
  want host && echo "  - python packages for $PY (pip): pymongo, bcrypt, pillow when missing; rsync (apt-get) when missing"
  want playwright && [ ! -d "$PW_DIR/node_modules/playwright" ] && echo "  - $PW_DIR (npm install playwright; npm cache ${npm_config_cache:-$HOME/.npm})"
  want playwright && [ ! -d "${UPG_PW_OPT:-/opt/pw-browsers}" ] && [ -z "${PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD:-}" ] && ! pw_pinned_in "$(pw_cache_dir)" && echo "  - Chromium $PW_REV in the Playwright browser cache ($(pw_cache_dir); npx playwright@$PW_VER install chromium)"
  want auth && [ -n "${MENDIX_PAT:-}" ] && [ ! -f "$MXCLI_AUTH" ] && command -v mxcli >/dev/null && echo "  - $MXCLI_AUTH (mxcli auth login)"
  return 0
}
# AGO1-SETUP-1: the scripts need bash 4.4 or newer (GF-8; step 11's toolcheck.sh --host refuses older). On a fresh Mac (bash 3.2) that
# refusal came only at the very end, after the images, the mxcli build and GBs of toolset downloads. Now step 2 stops on it, before
# anything long, and --plan says it up front; GNU timeout and GNU sed stay warnings, as in toolcheck. UPG_ASSUME_BASH=M.N stands in (controls).
bash_ver() { echo "${UPG_ASSUME_BASH:-$(bash -c 'echo ${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}' 2>/dev/null)}"; }
bash_too_old() {
  local v M m; v=$(bash_ver); [ -n "$v" ] || return 1
  M=${v%%.*}; m=${v#*.}; m=${m%%.*}
  [ "$M" -lt 4 ] || { [ "$M" = 4 ] && [ "$m" -lt 4 ]; }
}
BASH_FIX="brew install bash coreutils gnu-sed, then put Homebrew first on PATH: export PATH=\"\$(brew --prefix)/bin:\$PATH\" (add it to ~/.zshrc), open a new terminal, check that 'bash --version' says 5.x, and rerun"
host_prereqs() {   # prints what the host lacks; the bash line only when it is too old
  if bash_too_old; then echo "  - bash $(bash_ver) on PATH is too old (the scripts need 4.4 or newer; macOS ships 3.2): setup stops at step 2, before the long downloads. Fix first: $BASH_FIX"; fi
  command -v timeout >/dev/null 2>&1 || command -v gtimeout >/dev/null 2>&1 || echo "  - warning: no GNU timeout or gtimeout (macOS: brew install coreutils): gate.sh limits rungs with a bash watchdog instead"
  sed --version 2>/dev/null | grep -q GNU || command -v gsed >/dev/null 2>&1 || echo "  - warning: sed is not GNU sed and no gsed (macOS: brew install gnu-sed)"
  return 0
}
outside_plan
if [ $PLAN = 1 ] && want zsh; then
  hp=$(host_prereqs); [ -z "$hp" ] || { echo "Host tools to fix before setup (checked at step 2):"; echo "$hp"; }
fi
[ $PLAN = 0 ] || exit 0
mkdir -p "$R"/{tools,work,dl} "$MX_HOME"
# PEP 668 (field run TCX, Homebrew python 3.15 on macOS): a python whose stdlib holds EXTERNALLY-MANAGED refuses `pip install`
#   ("externally-managed-environment"); setup died at its first pip with no env.sh written. Now setup makes a venv in the run folder
#   from that python, uses it for every pip and check below, and env.sh exports UPG_PYTHON=<run>/venv/bin/python. A venv already
#   there is reused on a rerun without UPG_PYTHON (also for UPG_SETUP_STEPS=env alone). A python that is not externally managed
#   (a venv, the macOS system python, most container pythons) is used as it is. The probe must print "pep668-managed": a stand-in
#   or broken python that only exits 0 is never taken for one.
VENV=$R/venv
PEP668_PROBE='import os, sys, sysconfig; print("pep668-managed" if sys.prefix == sys.base_prefix and os.path.isfile(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED")) else "pip-ok")'
if [ -z "${UPG_PYTHON:-}" ] && [ -x "$VENV/bin/python" ]; then
  PY=$VENV/bin/python
elif { want host || want mxcli; } && [ "$("$PY" -c "$PEP668_PROBE" 2>/dev/null)" = pep668-managed ]; then
  if [ -x "$VENV/bin/python" ]; then log "$PY is externally managed (PEP 668): using the venv at $VENV"
  else
    log "$PY is externally managed (PEP 668: pip install refused): making a venv at $VENV"
    "$PY" -m venv "$VENV" && [ -x "$VENV/bin/python" ] || { rm -rf "$VENV"; echo "setup: REFUSED, $PY is externally managed (PEP 668) and '$PY -m venv $VENV' failed. Make one by hand: python3 -m venv ~/upg-venv, then export UPG_PYTHON=~/upg-venv/bin/python and rerun" >&2; exit 1; }
  fi
  PY=$VENV/bin/python
fi
[ "$PY" != "$VENV/bin/python" ] || { export PATH="$VENV/bin:$PATH"; log "python: $PY (venv; its bin first on PATH for antlr4-tools)"; }
antlr_jar() {  # B4T2-1: pre-place the jar; repo1.maven.org answers 429, so try mirrors; a non-zip answer (proxy page) is no jar
  local rel=org/antlr/antlr4/$ANTLR_VER/antlr4-$ANTLR_VER-complete.jar base bases=() tried=()
  if [ -s "$ANTLR_JAR" ] && [ "$(head -c 2 "$ANTLR_JAR")" = PK ]; then log "antlr jar present: $ANTLR_JAR"; return 0; fi
  if [ -n "${UPG_MAVEN_MIRROR:-}" ]; then
    case $UPG_MAVEN_MIRROR in
      *://*@*) echo "setup: REFUSED, UPG_MAVEN_MIRROR carries credentials in the URL (they would show in ps and logs); put them in ~/.netrc (machine <host> login <user> password <pw>) and give the plain URL" >&2; exit 2;;
    esac
    bases+=("${UPG_MAVEN_MIRROR%/}")
  fi
  bases+=(https://repo1.maven.org/maven2 https://maven-central.storage-download.googleapis.com/maven2 https://repo.maven.apache.org/maven2)
  mkdir -p "$(dirname "$ANTLR_JAR")"
  for base in "${bases[@]}"; do
    rm -f "$ANTLR_JAR.part"
    if curl -sS -f -L --retry 2 --netrc-optional -o "$ANTLR_JAR.part" "$base/$rel" && [ "$(head -c 2 "$ANTLR_JAR.part" 2>/dev/null)" = PK ]; then
      mv "$ANTLR_JAR.part" "$ANTLR_JAR"; log "antlr jar placed from $base"; return 0
    fi
    tried+=("$base"); log "antlr jar: $base failed (429, unreachable or not a jar), next"
  done
  rm -f "$ANTLR_JAR.part"
  echo "setup: REFUSED, antlr4-$ANTLR_VER-complete.jar could not be fetched from ${tried[*]}; put it at $ANTLR_JAR by hand (or set UPG_MAVEN_MIRROR) and rerun" >&2
  exit 1
}

# 1 toolkit path
if want link; then
  [ -e "$TK_LINK" ] || ln -sfn "$REPO" "$TK_LINK"
  # GF-1: a path that is another checkout is warned about, never replaced; no path in the docs depends on it
  if [ "$(readlink -f "$TK_LINK")" != "$(readlink -f "$REPO")" ]; then
    log "WARNING: $TK_LINK is not this repo (it is $(readlink -f "$TK_LINK"), this repo is $REPO): left alone. Nothing needs it: every path comes from where this script lives ($TK)"
  fi
  log "toolkit at $TK"
fi

# 2 zsh
if want zsh && ! command -v zsh >/dev/null; then
  apt-get update -q >/dev/null 2>&1 || true
  apt-get install -y -q zsh >/dev/null 2>&1 || true   # dpkg postinst may report an error; the binary still works
fi
command -v zsh >/dev/null || { echo "setup: zsh missing and apt-get could not install it" >&2; exit 1; }
if want zsh; then
  if bash_too_old; then echo "setup: REFUSED, bash $(bash_ver) on PATH is too old (the scripts need 4.4 or newer; macOS ships 3.2). Nothing long has run yet. $BASH_FIX" >&2; exit 1; fi
  host_prereqs | sed -n 's/^  - warning: /WARNING: /p' | while IFS= read -r l; do log "$l"; done
fi

# 3 docker daemon
if want docker; then
  irc=0; dk info >/dev/null 2>&1 || irc=$?
  [ $irc != 124 ] || dk_hung_die   # a daemon that is there but hung: starting a second dockerd would not help
  if [ $irc != 0 ]; then
    log "starting dockerd"
    (nohup dockerd > "$R/dockerd.log" 2>&1 &)
    for _ in $(seq 1 30); do dk info >/dev/null 2>&1 && break; sleep 1; done
  fi
  dk info --format 'docker {{.ServerVersion}} {{.Driver}}' || { [ $? != 124 ] || dk_hung_die; echo "setup: docker is not answering (dockerd did not start; log $R/dockerd.log)" >&2; exit 1; }
  # GF-6: the pipeline refuses a docker that runs amd64 under qemu (dockerhost.sh, exit 2 at its first call). Say so here, before
  # the images are pulled and built on it. Not Apple Silicon: dockerhost.sh prints the current DOCKER_HOST and exits 0.
  dh_rc=0; dh=$(bash "$TK/bin/dockerhost.sh" 2>&1) || dh_rc=$?
  if [ $dh_rc != 0 ]; then echo "setup: NOT READY: $dh" >&2; exit 2; fi
  [ -z "$dh" ] || [ "$dh" = "${DOCKER_HOST:-}" ] || { export DOCKER_HOST="$dh"; log "containers run on $dh (Rosetta)"; }
fi

# 4 images: Docker Hub answers 429 from a shared egress IP, so pull from a mirror and retag
# LV-3: a source (the first version) of 11.14 or newer can be on Java 25: mx10.sh builds it in mig-mx10-j25, runapp.py starts it on
# eclipse-temurin:25-jdk. A converted app keeps Java 21.
j25=""; if [ "${1%%.*}" = 11 ] && [ "$(echo "$1" | cut -d. -f2)" -ge 14 ]; then j25=eclipse-temurin:25-jdk; fi
want images && for img in eclipse-temurin:11-jdk eclipse-temurin:21-jdk postgres:16 $j25; do
  have_image $img && continue
  docker pull --platform linux/amd64 -q $img >/dev/null 2>&1 && continue   # S2: mxrun.sh runs linux/amd64; an arm64 pull (Apple Silicon) would not match
  for m in mirror.gcr.io/library public.ecr.aws/docker/library; do
    docker pull --platform linux/amd64 -q $m/$img >/dev/null 2>&1 && docker tag $m/$img $img && break
  done
  have_image $img || { echo "setup: could not pull $img" >&2; exit 1; }
done
# apt inside the build: plain http through the agent proxy is 405, direct port 80 works with --network host
want images && { have_image mig-mx10 || docker build --platform linux/amd64 -q --network host -t mig-mx10 -f "$TK/bin/docker/Dockerfile.mx10" "$TK/bin/docker"
have_image e5-mx9 || docker build --platform linux/amd64 -q --network host -t e5-mx9  -f "$TK/bin/docker/Dockerfile.mx9"  "$TK/bin/docker"
# BT-1: Mendix 9 before 9.20 has a Mono-era mxbuild: the same image plus Mono
for v in "$@"; do [ "${v%%.*}" = 9 ] && [ "$(echo "$v" | cut -d. -f2)" -lt 20 ] && { have_image e5-mx9-mono || docker build --platform linux/amd64 -q --network host -t e5-mx9-mono -f "$TK/bin/docker/Dockerfile.mx9-mono" "$TK/bin/docker"; break; }; done;
if [ -n "$j25" ]; then have_image mig-mx10-j25 || docker build --platform linux/amd64 -q --network host --build-arg JDK=25 -t mig-mx10-j25 -f "$TK/bin/docker/Dockerfile.mx10" "$TK/bin/docker"; fi; }

# rsync before the first thing that needs it: mxcli's Makefile calls it (step 5), design_props_guard.sh does (step 7). A fresh
# container has none: "make: rsync: No such file or directory", exit 2, at the mxcli build. Idempotent; step 11 still refuses a run without it.
ensure_rsync() {
  command -v rsync >/dev/null && return 0
  { apt-get update -q && apt-get install -y -q rsync; } >/dev/null 2>&1 || log "apt-get install rsync failed"
  command -v rsync >/dev/null && log "rsync installed"
  return 0
}
# 5 mxcli from source (public repo mendixlabs/mxcli; a release binary works too: put it at tools/mxcli-linux), at MXCLI_REF
# default: 78bdfa5, the build the pipeline ran on. v0.28.0 is blocked (SETUP.md, "Known problem of v0.28.0")
MXCLI_VER=$MXCLI_REF; [[ $MXCLI_REF =~ ^[0-9a-f]{40}$ ]] && MXCLI_VER=${MXCLI_REF:0:7}   # a full commit id reports as its 7-digit form
# ref_state BIN: 0 = BIN reports MXCLI_REF, 1 = another version, 2 = cannot tell (does not run here, e.g. a Linux binary on a Mac)
ref_state() {
  local v; v=$("$1" --version 2>/dev/null | head -1) || v=""
  [ -n "$v" ] || return 2
  case " $v " in *" $MXCLI_VER "*) return 0;; *) return 1;; esac
}
mxcli_checkout() {  # $1 = source dir: MXCLI_REF (tag, branch or commit) at depth 1, no HEAD
  mkdir -p "$1"; [ -d "$1/.git" ] || git -C "$1" init -q
  git -C "$1" remote get-url origin >/dev/null 2>&1 || git -C "$1" remote add origin https://github.com/mendixlabs/mxcli
  GIT_LFS_SKIP_SMUDGE=1 git -C "$1" fetch -q --depth 1 origin "$MXCLI_REF" && git -C "$1" checkout -q -f --detach FETCH_HEAD
}
# GF-3: the jar can be placed and still unreadable by the java the build runs (a wrapper that runs Java in a dev container cannot see
# ~/.m2). antlr4-tools starts the java found on PATH and ignores JAVA_HOME, so a working $JAVA_HOME/bin goes first on PATH here, for this
# smoke test and for the grammar/build steps after it; the test then runs the very java `command -v java` finds.
java_home_first() {
  if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ] && "$JAVA_HOME/bin/java" -version >/dev/null 2>&1; then
    export PATH="$JAVA_HOME/bin:$PATH"
  fi
}
antlr_smoke() {
  local j out; j=$(command -v java 2>/dev/null) || return 0   # no java: antlr4-tools fetches its own
  out=$("$j" -cp "$ANTLR_JAR" org.antlr.v4.Tool 2>&1) && return 0
  echo "setup: the java the build will use ($j) cannot read $ANTLR_JAR (java -cp ... org.antlr.v4.Tool failed: $(echo "$out" | grep -v "^Picked up" | head -1 | cut -c1-120)). Put a host JDK's bin folder (a JDK 17 or newer, not a wrapper that runs Java elsewhere) first on PATH, or set JAVA_HOME to that JDK (setup puts \$JAVA_HOME/bin first), and rerun" >&2
  exit 2
}
if want antlr || want mxcli; then java_home_first; fi
if want antlr && [ ! -x "$R/tools/mxcli-linux" ]; then antlr_jar; antlr_smoke; fi
if want mxcli; then
  # our own earlier build of another ref is rebuilt; a binary somebody put at tools/mxcli-linux is theirs: warned, not replaced
  if [ -x "$R/tools/mxcli-linux" ] && [ "$(readlink -f "$R/tools/mxcli-linux")" = "$(readlink -f "$R/tools/mxcli-bin/mxcli" 2>/dev/null || echo -)" ]; then
    ref_state "$R/tools/mxcli-linux" || [ $? = 2 ] || { log "tools/mxcli-linux is not $MXCLI_VER ($("$R/tools/mxcli-linux" --version 2>/dev/null | head -1)): rebuilding"; rm -f "$R/tools/mxcli-linux" "$R/tools/mxcli-bin/mxcli"; }
  fi
  if [ ! -x "$R/tools/mxcli-linux" ]; then
    ensure_rsync   # the Makefile's build copies with rsync
    src=$MXCLI_SRC
    mxcli_checkout "$src" || { echo "setup: could not fetch mxcli $MXCLI_REF from github.com/mendixlabs/mxcli" >&2; exit 1; }
    "$PY" -m pip install -q 'antlr4-tools==0.2.2'
    # S1: tools/mxcli-linux runs in the linux/amd64 container (mxcli-container.sh), so cross-build it even on a Mac.
    # GF-4: only the final go build carries GOOS/GOARCH. The prerequisites (grammar, sync-all, completions) `go run` a generator
    # that must run on THIS host; a linux/amd64 generator fails on a Mac with "exec format error". So they run natively first,
    # then `make build -o <each>` skips them (a GNU make 3.81 on macOS knows -o too).
    # `make build` runs the generate steps itself (prerequisites grammar = make -C mdl/grammar generate, sync-all, completions;
    # the checkout ships no generated parser). VERSION= stamps the binary: a depth-1 checkout has no tag to describe.
    (cd "$src" && export ANTLR4_TOOLS_ANTLR_VERSION=$ANTLR_VER GOTOOLCHAIN=auto && make grammar sync-all completions &&
      GOOS=linux GOARCH=amd64 make build -o grammar -o sync-all -o completions VERSION="$MXCLI_VER" BUILD_DIR="$R/tools/mxcli-bin")
    ln -sfn "$R/tools/mxcli-bin/mxcli" "$R/tools/mxcli-linux"
  fi
  rs=0; ref_state "$R/tools/mxcli-linux" || rs=$?
  case $rs in
    0) log "mxcli: $("$R/tools/mxcli-linux" --version 2>/dev/null | head -1) (MXCLI_REF=$MXCLI_REF)";;
    1) log "WARNING: tools/mxcli-linux reports '$("$R/tools/mxcli-linux" --version 2>/dev/null | head -1)', MXCLI_REF is $MXCLI_REF: the pipeline pins whatever it finds at triage (bin/mxcli_pin.sh)";;
    *) log "mxcli: tools/mxcli-linux does not run on this host ($(uname -s)); its version is checked inside the container";;
  esac
  # S1: the host mxcli is the user's own; only a Linux host with none gets this (Linux) binary, never a Mac or a host that has one
  if [ "$(uname -s)" = Linux ] && ! command -v mxcli >/dev/null && { [ ! -e "$MXCLI_HOSTBIN" ] || [ -L "$MXCLI_HOSTBIN" ]; }; then
    mkdir -p "$(dirname "$MXCLI_HOSTBIN")" && ln -sfn "$(readlink -f "$R/tools/mxcli-linux")" "$MXCLI_HOSTBIN"
  else
    log "host mxcli left alone ($(command -v mxcli || echo "none on PATH; $(uname -s) host")); the container uses $R/tools/mxcli-linux"
  fi
fi

# 6 toolsets per version
want toolsets && for v in "$@"; do
  for kind in mxbuild runtime; do
    tgz=$([ $kind = mxbuild ] && echo "mxbuild-$v.tar.gz" || echo "mendix-$v.tar.gz")
    # GM-1: a non-empty runtime dir is reused only when its runtimelauncher.jar opens as a zip; a truncated extract is redone
    if [ $kind = runtime ] && [ -n "$(ls -A "$R/tools/$kind-$v" 2>/dev/null)" ] && ! "$PY" -I "$TK/bin/zipcheck.py" --find runtimelauncher.jar "$R/tools/$kind-$v" >/dev/null 2>&1; then
      log "$kind-$v: no readable runtimelauncher.jar (corrupt or truncated extract): extracting again"
      rm -rf "$R/tools/$kind-$v"
    fi
    if [ -z "$(ls -A "$R/tools/$kind-$v" 2>/dev/null)" ]; then
      # GM-1: a cached tgz is reused only when gzip -t and tar -tzf read it to the end; else it is deleted and fetched again
      if [ -f "$R/dl/$tgz" ] && ! { gzip -t "$R/dl/$tgz" && tar -tzf "$R/dl/$tgz" >/dev/null; } 2>/dev/null; then
        log "$tgz in dl/ is truncated or corrupt: deleting it and downloading again"
        rm -f "$R/dl/$tgz"
      fi
      [ -f "$R/dl/$tgz" ] || { curl -sS -f -o "$R/dl/$tgz.part" "https://cdn.mendix.com/runtime/$tgz" && mv "$R/dl/$tgz.part" "$R/dl/$tgz"; } \
        || { rm -f "$R/dl/$tgz.part"; echo "setup: $tgz not on the CDN or the download failed (offline?); check the full version name and the network" >&2; exit 1; }
      if ! { gzip -t "$R/dl/$tgz" && tar -tzf "$R/dl/$tgz" >/dev/null; } 2>/dev/null; then
        rm -f "$R/dl/$tgz"; echo "setup: $tgz downloaded but is truncated or corrupt (deleted); rerun setup" >&2; exit 1
      fi
      mkdir -p "$R/tools/$kind-$v" && tar -xzf "$R/dl/$tgz" -C "$R/tools/$kind-$v"
      if [ $kind = runtime ] && ! "$PY" -I "$TK/bin/zipcheck.py" --find runtimelauncher.jar "$R/tools/$kind-$v" >&2; then
        rm -rf "$R/tools/$kind-$v" "$R/dl/$tgz"; echo "setup: $kind-$v extracted without a readable runtimelauncher.jar (removed with its tgz); rerun setup" >&2; exit 1
      fi
    fi
  done
  # BT-1: a Mono-era mxbuild (9.0 to 9.19) gets its mono shim
  [ ! -f "$R/tools/mxbuild-$v/modeler/mxbuild.exe" ] || [ -e "$R/tools/mxbuild-$v/modeler/mxbuild" ] || bash "$TK/bin/mono-shim.sh" "$R/tools/mxbuild-$v"
done

# 10 environment for the container wrappers (cloud: the agent proxy and its CA; harmless where they are absent)
# TCX: written as soon as the toolsets are placed, before the late steps (pip, Chromium, auth): one of those failing used to leave a
#   run folder with every tool downloaded and no env.sh, so the pipeline could not start. A failed later step still exits non-zero.
ca=/root/.ccr/ca-bundle.crt
# GF-5: ONE env file, <run>/env.sh, the one upgrade-pipeline.sh sources (bin/cloud/setup.sh writes it too). This script owns only the
# block between the two marker lines; the rest of an existing env.sh (written by bin/cloud/setup.sh) is kept. upg-env.sh stays as a
# one-line file that sources it, for run folders and notes that name it.
BEG='# >>> setup-container.sh (rewritten on every run; edit outside these lines) >>>'; END='# <<< setup-container.sh <<<'
if want env; then
  {
    echo "$BEG"
    echo "export UPG_ROOT=$R UPG_TOOLS=$R/tools WORKDIR=$R/work"
    if [ -f $ca ]; then
      echo "export UPG_EXTRA=\"--network host -e HTTPS_PROXY=\${HTTPS_PROXY:-} -e SSL_CERT_FILE=/etc/upg-ca.crt -v $ca:/etc/upg-ca.crt:ro\""
    fi
    echo "export UPG_SESSION_TIMEOUT=30000"
    [ "$PY" = python3 ] || echo "export UPG_PYTHON=$PY"   # TCX: the venv (PEP 668) or the caller's UPG_PYTHON; the pipeline honours it
    # FR-2: the pipeline stops at triage with "brain: none found" on a fresh box; the release-note brain ships in this repo
    b=$(python3 "$TK/bin/brainpath.py" 2>/dev/null || true)
    [ -z "$b" ] && [ -d "$REPO/brain/baseline/versions" ] && b=$REPO/brain
    [ -n "$b" ] && echo "export UPG_BRAIN=$b"
    echo "$END"
  } > "$R/env.block.$$"
  # the block goes FIRST: env.sh is sourced top to bottom, so bin/cloud/setup.sh's lines (its UPG_EXTRA carries https_proxy and NO_PROXY) win over ours
  { cat "$R/env.block.$$"; [ ! -f "$R/env.sh" ] || awk -v b="$BEG" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$R/env.sh"; } > "$R/env.sh.$$" &&
    mv "$R/env.sh.$$" "$R/env.sh"
  rm -f "$R/env.block.$$"
  printf '# GF-5: the one env file is env.sh\n. "%s/env.sh"\n' "$R" > "$R/upg-env.sh"
fi

# 7 python modules ($PY -m pip: plain pip may install into another python), rsync (design_props_guard). A failure here is
#   not hidden: step 11 runs toolcheck.sh --host afterwards and exits non-zero (B4T2-1, B4N1-3)
if want host; then
  for m in bson:pymongo bcrypt:bcrypt PIL:pillow; do
    "$PY" -c "import ${m%%:*}" >/dev/null 2>&1 || "$PY" -m pip install -q "${m#*:}" || log "pip install ${m#*:} failed"
  done
  ensure_rsync
fi

# 8 Playwright module for smokewalk.js and the journeys (browsers: /opt/pw-browsers in the cloud image)
if want playwright && [ ! -d "$PW_DIR"/node_modules/playwright ]; then
  npm_out=$(mkdir -p "$PW_DIR" && cd "$PW_DIR" && npm init -y 2>&1 >/dev/null && \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=${PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD:-1} npm install -q playwright@1.56.1 2>&1) && [ -d "$PW_DIR"/node_modules/playwright ] || {
    echo "setup: NOT READY: npm install playwright@1.56.1 failed in $PW_DIR: $(grep -m1 -i 'err' <<< "$npm_out" || tail -n 1 <<< "$npm_out")" >&2; exit 1; }
fi
# T3 (11.18 field run): the cloud image's Chromium need not be the pinned build (1243 against 1194), so prove that one launches
#   and keep it in env.sh as PW_EXECUTABLE, outside the setup block; nothing launches = NOT READY
if want playwright && [ -d "${UPG_PW_OPT:-/opt/pw-browsers}" ]; then
  if pwx=$(bash "$TK/bin/pwfind.sh" --env "$R/env.sh" "$PW_DIR"); then
    if [ "$pwx" = default ]; then log "Chromium launches (the build playwright@$PW_VER pins)"; else log "Chromium launches: PW_EXECUTABLE=$pwx (kept in $R/env.sh)"; fi
  else
    echo "setup: NOT READY: no installed Chromium launches (above): cd $PW_DIR && npx --yes playwright@$PW_VER install chromium, or export PW_EXECUTABLE=<a Chromium>, then rerun with UPG_SETUP_STEPS=playwright" >&2; exit 1
  fi
fi
# S3: no /opt/pw-browsers (not the cloud image) = no Chromium: fetch it, unless the caller set PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD
# GH-247: no download when the pinned revision is already in Playwright's own cache folder; pinned only in another standard folder
#   = no download and a NEXT-STEP to point PLAYWRIGHT_BROWSERS_PATH at it. Other (newer) revisions are named, never used. The
#   download is bounded (UPG_PW_INSTALL_TIMEOUT, 900 s): a stall behind a proxy stops with the proxy variables and the manual route.
if want playwright && [ ! -d "${UPG_PW_OPT:-/opt/pw-browsers}" ]; then
  pwc=$(pw_cache_dir); pwo=""
  if ! pw_pinned_in "$pwc"; then
    while IFS= read -r d; do [ "$d" != "$pwc" ] && pw_pinned_in "$d" && { pwo=$d; break; }; done < <(pw_std_dirs) || true
  fi
  pwn=$(pw_std_dirs | sort -u | while IFS= read -r d; do for b in "$d"/chromium-[0-9]*; do
    [ -f "$b/INSTALLATION_COMPLETE" ] && [ "$b" != "$d/chromium-$PW_REV" ] && echo "$b"; done; done | sort -u | tr '\n' ' '; true)
  if pw_pinned_in "$pwc"; then
    log "Chromium $PW_REV (pinned by playwright@$PW_VER) already in $pwc: no download"
  elif [ -n "$pwo" ]; then
    log "NEXT-STEP: Chromium $PW_REV (pinned by playwright@$PW_VER) is in $pwo, not where Playwright looks ($pwc): export PLAYWRIGHT_BROWSERS_PATH=$pwo (nothing downloaded)"
  else
    [ -z "$pwn" ] || log "note: cached Chromium builds other than $PW_REV: ${pwn% }; not used: playwright@$PW_VER is tested only with $PW_REV. Opt-in, at your risk (CDP drift): export PW_EXECUTABLE=<the chrome binary inside one of them>"
    if [ -n "${PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD:-}" ]; then
      log "NEXT-STEP: Chromium not installed (PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD is set): cd $PW_DIR && npx --yes playwright@$PW_VER install chromium"
    else
      pwt=${UPG_PW_INSTALL_TIMEOUT:-900}
      log "no /opt/pw-browsers: installing Chromium $PW_REV into $pwc (stops after $pwt s, UPG_PW_INSTALL_TIMEOUT)"
      pwrc=0; (cd "$PW_DIR" && upg_timeout "$pwt" npx --yes playwright@$PW_VER install chromium) || pwrc=$?
      if [ $pwrc != 0 ] && [ "$(uname -s)" = Darwin ] && [ "${UPG_PW_ZIP_FALLBACK:-1}" != 0 ]; then
        log "npx playwright install did not finish (exit $pwrc): fallback, the pinned zips from $PW_CDN unpacked with ditto"
        if pw_zip_install "$pwc" "$pwt"; then pwrc=0; log "Chromium $PW_REV (pinned by playwright@$PW_VER) placed in $pwc by the fallback"; fi
      fi
      if [ $pwrc != 0 ]; then
        if [ $pwrc = 124 ]; then echo "setup: the Chromium download did not finish in $pwt s (stalled?)" >&2; else echo "setup: the Chromium download failed (exit $pwrc)" >&2; fi
        echo "setup: behind a proxy, export HTTPS_PROXY (and HTTP_PROXY, NO_PROXY; NODE_EXTRA_CA_CERTS for its CA) and rerun with UPG_SETUP_STEPS=playwright" >&2
        [ ! -e "$pwc/__dirlock" ] || echo "setup: $pwc/__dirlock is left by an interrupted install and makes the next one hang at 100%: delete it only when pgrep -fl playwright shows nothing" >&2
        echo "setup: manual route: cd $PW_DIR && npx --yes playwright@$PW_VER install chromium; or, opt-in, export PW_EXECUTABLE=<an installed Chromium or Chrome> (not the pinned $PW_REV: it may not work with playwright@$PW_VER)" >&2
        exit $pwrc
      fi
    fi
  fi
fi

# 9 marketplace auth (host and container both read ~/.mxcli/auth.json); the token never lands in a file here, nor on a
#   command line (ps shows argv to every user): `mxcli auth login` without --token reads it from stdin (B4T2-1)
if want auth && [ -n "${MENDIX_PAT:-}" ] && [ ! -f "$MXCLI_AUTH" ] && ! command -v mxcli >/dev/null; then
  log "NEXT-STEP: no host mxcli on PATH: install one, then: printf %s \"\$MENDIX_PAT\" | mxcli auth login"
elif want auth && [ -n "${MENDIX_PAT:-}" ] && [ ! -f "$MXCLI_AUTH" ]; then
  printf '%s\n' "$MENDIX_PAT" | mxcli auth login >/dev/null
fi
want auth && [ ! -f "$MXCLI_AUTH" ] && log "WARNING: no MENDIX_PAT and no $MXCLI_AUTH: Marketplace downloads and module updates will fail"

# 11 check, AFTER step 7 (B4T2-1: it ran before the pip step and printed REFUSED for modules installed a step later;
#   B4N1-3: REFUSED and no rsync were only printed, exit 0)
if want check; then
  UPG_PYTHON=$PY bash "$TK/bin/toolcheck.sh" --host || { echo "setup: NOT READY: toolcheck.sh --host refused (above); install what it names and rerun" >&2; exit 1; }
  command -v rsync >/dev/null || { echo "setup: NOT READY: rsync missing (apt-get install rsync failed); design_props_guard.sh needs it" >&2; exit 1; }
  ls -d "$R"/tools/mxbuild-10.24.* >/dev/null 2>&1 || log "NOTE: no 10.24 toolset in $R/tools: the controls (make fast) want one; rerun with a 10.24.x version added"
fi
log "done: source $R/env.sh, then follow $TK/SKILL.md"
