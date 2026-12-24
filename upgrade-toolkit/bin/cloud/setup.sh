#!/usr/bin/env bash
# setup.sh: make a Claude Code cloud container (Ubuntu 24.04 amd64) ready for upgrade-toolkit runs.
# Merged from the worker setups T1-T8 (T8 as base). Re-runnable: every step checks before it acts.
#
# Usage: MENDIX_PAT=... bash setup.sh --run-dir DIR --source FULLVER --target FULLVER [--target2 FULLVER]
#        [--only step[,step]] [--skip step[,step]] [--check]
# Full versions only: 10.24.26.123458 (4 parts). Exception: 11.x without build number (T7 used 11.15.0).
# --check only reports which steps are done: exit 0 if all done, 3 otherwise. Bad args: exit 2.
# Steps, in order: symlink zsh pydeps pkgs docker images build cacert mxcli toolsets mxlinks
#                  playwright journeys auth ham envsh
# MXCLI_REF (env, default the commit 78bdfa5; v0.28.0 is blocked, see SETUP.md): the mxcli tag, branch or commit the build step checks out and builds; the binary is stamped
# with it, `mxcli --version` is logged and must agree. One run uses one mxcli version (bin/mxcli_pin.sh, SETUP.md).
# Never run 'pkill -f setup.sh' from a shell whose own command line contains that string (T8).
set -euo pipefail

# UPG_CLI=ham: the run uses the Mendix CLI, so mxcli is neither built nor signed in (steps mxcli and auth count as done); step ham checks that the Mendix CLI is there
STEPS=(symlink zsh pydeps pkgs docker images build cacert mxcli toolsets mxlinks playwright journeys auth ham envsh)
CA_BUNDLE=/root/.ccr/ca-bundle.crt
RUN=""; SOURCE_FULL=""; TARGET_FULL=""; TARGET2_FULL=""
ONLY=""; SKIP=""; CHECK=0

# apt with a time box: 'dpkg --configure --pending' can hang after the package is unpacked; the binary works (T1)
apt_in() { timeout 180 apt-get install -y -q "$@" >/dev/null 2>&1 || true; }
apt_up() { timeout 120 apt-get update -q >/dev/null 2>&1 || true; }
log() { echo "[setup $(date -u +%H:%M:%S)] $*"; }
die() { echo "setup.sh: $*" >&2; exit 2; }

# Retry a network command: first try plus 3 retries after 2s, 4s, 8s (transient TLS timeouts: T5, T6, T7, T8).
retry() {
  local d
  for d in 2 4 8; do
    "$@" && return 0
    log "retry in ${d}s: $1 ${2:-}"   # one-word calls (retry mxcli_checkout) have no $2 under set -u
    sleep "$d"
  done
  "$@"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --run-dir) RUN=${2:-}; shift 2 ;;
    --source) SOURCE_FULL=${2:-}; shift 2 ;;
    --target) TARGET_FULL=${2:-}; shift 2 ;;
    --target2) TARGET2_FULL=${2:-}; shift 2 ;;
    --only) ONLY="$ONLY,${2:-}"; shift 2 ;;
    --skip) SKIP="$SKIP,${2:-}"; shift 2 ;;
    --check) CHECK=1; shift ;;
    -h|--help) sed -n 2,12p "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -n "$RUN" ] || die "--run-dir is required"
[ -n "$SOURCE_FULL" ] || die "--source is required"
[ -n "$TARGET_FULL" ] || die "--target is required"

check_full() {  # $1 flag name, $2 version
  if [[ "$2" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then return 0; fi
  # T7: Mendix 11 toolsets on the CDN carry no build number (mendix-11.15.0.tar.gz)
  if [[ "$2" =~ ^1[1-9]\.[0-9]+\.[0-9]+$ ]]; then return 0; fi
  die "$1 '$2' is not a full version (need 4 parts, e.g. 10.24.26.123458); short versions do not match the CDN tarball names"
}
check_full --source "$SOURCE_FULL"
check_full --target "$TARGET_FULL"
[ -z "$TARGET2_FULL" ] || check_full --target2 "$TARGET2_FULL"

case "${UPG_CLI:-mxcli}" in mxcli|ham) ;; *) die "UPG_CLI=$UPG_CLI: unknown, use mxcli or ham" ;; esac
ham_on() { [ "${UPG_CLI:-mxcli}" = ham ]; }
valid_step() { local s; for s in "${STEPS[@]}"; do [ "$s" = "$1" ] && return 0; done; return 1; }
for s in $(echo "$ONLY,$SKIP" | tr ',' ' '); do valid_step "$s" || die "unknown step '$s' (steps: ${STEPS[*]})"; done
selected() {
  local s=$1
  if [ -n "${ONLY//,/}" ]; then case ",$ONLY," in *",$s,"*) ;; *) return 1 ;; esac; fi
  case ",$SKIP," in *",$s,"*) return 1 ;; esac
  return 0
}

ham_on && log "UPG_CLI=ham: this run needs no mxcli, so it is neither built nor signed in"
mkdir -p "$RUN" ~/Mendix
RUN=$(cd "$RUN" && pwd)
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
TK=$REPO/upgrade-toolkit   # the toolkit this setup.sh belongs to; no path under ~/Mendix is assumed (GF-1)
MXCLI=$RUN/tools/mxcli-linux
MXCLI_SRC=${MXCLI_SRC:-}   # empty: mxcli_src_default picks it in step_mxcli
# default: 78bdfa5, the build the pipeline ran on. v0.28.0 is blocked (SETUP.md, "Known problem of v0.28.0")
MXCLI_REF=${MXCLI_REF:-78bdfa51a2e0a84b971093ebd7b6b82e7596c950}
MXCLI_VER=$MXCLI_REF; [[ $MXCLI_REF =~ ^[0-9a-f]{40}$ ]] && MXCLI_VER=${MXCLI_REF:0:7}   # a full commit id reports as its 7-digit form
ANTLR_JAR=$HOME/.m2/repository/org/antlr/antlr4/4.13.2/antlr4-4.13.2-complete.jar
VERSIONS=("$SOURCE_FULL" "$TARGET_FULL")
[ -z "$TARGET2_FULL" ] || VERSIONS+=("$TARGET2_FULL")
SRC_MAJOR=${SOURCE_FULL%%.*}
mkdir -p "$RUN"/tools "$RUN"/work "$RUN"/dl

tgz_name() {  # $1 kind, $2 version
  if [ "$1" = mxbuild ]; then echo "mxbuild-$2.tar.gz"; else echo "mendix-$2.tar.gz"; fi
}
dir_full() { [ -d "$1" ] && [ -n "$(ls -A "$1" 2>/dev/null)" ]; }

# Which images this path needs. e5-mx9 only for 9.x sources (T7 skipped it: no 9.x on a 10.6 path).
need_mx9() { [ "$SRC_MAJOR" = 9 ]; }
# BT-1: the Mendix 9 mxbuild before 9.20 is Mono-era (modeler/mxbuild.exe): it needs the e5-mx9-mono image (Dockerfile.mx9-mono)
# and bin/mono-shim.sh on its toolset (step toolsets).
need_mono() { [ "$SRC_MAJOR" = 9 ] && [ "$(echo "$SOURCE_FULL" | cut -d. -f2)" -lt 20 ]; }
# Java 11 variant (mig-mx10-j11, CHK-1): a 10.0 to 10.6 source has Gradle 7.6 in its mxbuild (dies on JDK 21) and a runtime that wants Java 11; mx10.sh picks the image.
need_j11() { [ "$SRC_MAJOR" = 10 ] && [ "$(echo "$SOURCE_FULL" | cut -d. -f2)" -le 23 ]; }  # 10.9 bundles Gradle 7.6.3 as 10.6 does (DVS); 10.24 has Gradle 8.5
# Java 25 variant (mig-mx10-j25, LV-3): only a source of 11.14 or newer can hold an app already on Java 25. An app converted to 11.18 keeps
# its Java 21, so an 11.18 target alone does not cost this image; set Java 25 during a run and mx10.sh stops with the docker build command.
need_j25() { [ "$SRC_MAJOR" = 11 ] && [ "$(echo "$SOURCE_FULL" | cut -d. -f2)" -ge 14 ]; }
base_images() {
  echo "eclipse-temurin:21-jdk postgres:16"
  if need_mx9 || need_j11; then echo "eclipse-temurin:11-jdk"; fi
  if need_j25; then echo "eclipse-temurin:25-jdk"; fi   # LV-3: runapp.py starts a Java 25 app on it
}

# ---- each step has chk_<name> (0 = done) and step_<name> ----

# GF-1: the link is ~/Mendix/mendix-upgrade-toolkit, not ~/Mendix/mxcli-project-toolkit (that is where the separate build toolkit is
# cloned). A path that exists and is another checkout is warned about and left alone; nothing depends on the link.
chk_symlink() { [ -e ~/Mendix/mendix-upgrade-toolkit ]; }
step_symlink() {
  ln -sfn "$REPO" ~/Mendix/mendix-upgrade-toolkit
}

chk_zsh() { command -v zsh >/dev/null; }
step_zsh() {  # every bin/*.sh is a zsh script
  apt_up
  apt_in zsh
  command -v zsh >/dev/null
}

# T1/T3/T4/T5/T7/T8: python3 -m pip, NOT pip3 (a different interpreter in this image)
chk_pydeps() { python3 -c 'import bson, bcrypt' 2>/dev/null && command -v antlr4 >/dev/null 2>&1; }
step_pydeps() {
  python3 -c 'import bson' 2>/dev/null || retry python3 -m pip install -q pymongo   # T3: bson readers
  python3 -c 'import bcrypt' 2>/dev/null || retry python3 -m pip install -q bcrypt  # T2, T8: test users
  command -v antlr4 >/dev/null 2>&1 || retry python3 -m pip install -q 'antlr4-tools==0.2.2'
}

# T4/T6: psql client for seed/snapshot; T2: design_props_guard.sh needs rsync; the controls need sqlite3;
# T6/T7: host Maven for vendorlib_mvn.sh (mx sync-java-dependencies fails behind the proxy)
chk_pkgs() { command -v psql >/dev/null && command -v rsync >/dev/null && command -v sqlite3 >/dev/null && command -v mvn >/dev/null; }
step_pkgs() {
  apt_up
  command -v psql >/dev/null || apt_in postgresql-client
  command -v rsync >/dev/null || apt_in rsync
  command -v sqlite3 >/dev/null || apt_in sqlite3
  command -v mvn >/dev/null || apt_in maven
  chk_pkgs
}

# GF-34: every docker probe is bounded (a hung CLI plugin made `docker info` wait 22 minutes); 124 = timed out
dprobe() { bash "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../bounded.sh" "${UPG_DOCKER_PROBE_SECS:-30}" docker info "$@"; }
chk_docker() { dprobe >/dev/null 2>&1; }
step_docker() {  # installed in the image but not running; works with overlayfs
  log "starting dockerd"
  # T3: nohup + subshell so it survives the calling shell
  (nohup dockerd > "$RUN/dockerd.log" 2>&1 &)
  for _ in $(seq 1 30); do dprobe >/dev/null 2>&1 && break; [ $? != 124 ] || break; sleep 1; done   # 124: the CLI hangs, waiting more will not help
  dprobe --format 'docker {{.ServerVersion}} {{.Driver}}' || { echo "setup: docker info failed or did not answer in ${UPG_DOCKER_PROBE_SECS:-30} s: if the docker CLI hangs, a CLI plugin is the usual cause; try DOCKER_CONFIG=<a folder without cli-plugins>" >&2; return 1; }
}

pull_one() {  # $1 image; Docker Hub answers 429 from the shared egress IP (T1): mirrors, then retag
  local img=$1 m
  for m in mirror.gcr.io/library public.ecr.aws/docker/library; do
    if retry docker pull -q "$m/$img" >/dev/null 2>&1; then docker tag "$m/$img" "$img"; return 0; fi
  done
  return 1
}
chk_images() {
  local img
  dprobe >/dev/null 2>&1 || return 1
  for img in $(base_images); do docker image inspect "$img" >/dev/null 2>&1 || return 1; done
}
step_images() {
  local img
  for img in $(base_images); do
    docker image inspect "$img" >/dev/null 2>&1 || pull_one "$img" || { log "cannot pull $img"; return 1; }
  done
}

chk_build() {
  dprobe >/dev/null 2>&1 || return 1
  docker image inspect mig-mx10 >/dev/null 2>&1 || return 1
  if need_mx9; then docker image inspect e5-mx9 >/dev/null 2>&1 || return 1; fi
  if need_j11; then docker image inspect mig-mx10-j11 >/dev/null 2>&1 || return 1; fi
  if need_j25; then docker image inspect mig-mx10-j25 >/dev/null 2>&1 || return 1; fi
  if need_mono; then docker image inspect e5-mx9-mono >/dev/null 2>&1 || return 1; fi
}
step_build() {
  # apt inside the build: plain http through the agent proxy is 405, direct port 80 works with --network host (T1)
  docker image inspect mig-mx10 >/dev/null 2>&1 ||
    retry docker build -q --network host -t mig-mx10 -f "$TK/bin/docker/Dockerfile.mx10" "$TK/bin/docker"
  if need_mx9; then
    docker image inspect e5-mx9 >/dev/null 2>&1 ||
      retry docker build -q --network host -t e5-mx9 -f "$TK/bin/docker/Dockerfile.mx9" "$TK/bin/docker"
  fi
  if need_j11; then
    docker image inspect mig-mx10-j11 >/dev/null 2>&1 ||
      retry docker build -q --network host -t mig-mx10-j11 -f "$TK/bin/docker/Dockerfile.mx10-j11" "$TK/bin/docker"
  fi
  if need_j25; then
    docker image inspect mig-mx10-j25 >/dev/null 2>&1 ||
      retry docker build -q --network host --build-arg JDK=25 -t mig-mx10-j25 -f "$TK/bin/docker/Dockerfile.mx10" "$TK/bin/docker"
  fi
  if need_mono; then
    docker image inspect e5-mx9-mono >/dev/null 2>&1 ||
      retry docker build -q --network host -t e5-mx9-mono -f "$TK/bin/docker/Dockerfile.mx9-mono" "$TK/bin/docker"
  fi
}

# T6/T8: the container mxcli fails with x509 unknown authority at the Marketplace (agent proxy CA).
# Fix written to env.sh: UPG_EXTRA mounts the bundle and points the container at it (T3, T6),
# and UPG_UPDATE_CMD (T8) runs the marketplace update with the host mxcli instead.
chk_cacert() { [ -s "$CA_BUNDLE" ]; }
step_cacert() { log "no CA bundle at $CA_BUNDLE: container Marketplace calls will fail with x509 errors"; return 1; }

# The built binary must be the pinned ref: a binary built from HEAD earlier (or from another MXCLI_REF) is rebuilt.
mxcli_is_ref() { "$1" --version 2>/dev/null | head -1 | grep -qE "(^| )${MXCLI_VER//./\\.}( |\$)"; }
# /opt is root-only on macOS and for a non-root user (cold rfq run: "mkdir: /opt/mendixlabs: Permission denied"):
# fall back to the home folder, as setup-container.sh does. $1 is the base folder, /opt/mendixlabs by default.
mxcli_src_default() {
  local d=${1:-/opt/mendixlabs}/mxcli
  if mkdir -p "$d" 2>/dev/null && [ -w "$d" ]; then echo "$d"; else echo "$HOME/mendixlabs/mxcli"; fi
}
mxcli_checkout() {  # the ref (tag, branch or commit) at depth 1 into $MXCLI_SRC
  mkdir -p "$MXCLI_SRC"; [ -d "$MXCLI_SRC/.git" ] || git -C "$MXCLI_SRC" init -q
  git -C "$MXCLI_SRC" remote get-url origin >/dev/null 2>&1 || git -C "$MXCLI_SRC" remote add origin https://github.com/mendixlabs/mxcli
  GIT_LFS_SKIP_SMUDGE=1 git -C "$MXCLI_SRC" fetch -q --depth 1 origin "$MXCLI_REF" &&
    git -C "$MXCLI_SRC" checkout -q -f --detach FETCH_HEAD
}
# cold predictive-maintenance run on a Mac: mxcli-linux pointed at the Mac build, mxcli-container.sh mounted it into the
# linux/amd64 container and the first module update died, "cannot execute binary file: Exec format error" (exit 126).
# On a host that is not Linux, tools/mxcli-linux is a second, cross-built binary; mxcli-bin/mxcli stays the host one.
# linux_mxcli_ok BIN: an ELF file stamped with the pinned ref (it can't run here to say so).
linux_mxcli_ok() { [ "$(head -c 4 "$1" 2>/dev/null | od -An -c | tr -d ' \n')" = 177ELF ] && LC_ALL=C grep -aqF "$MXCLI_VER" "$1"; }
host_linux() { [ "$(uname -s)" = Linux ]; }
chk_mxcli() {
  ham_on && return 0
  [ -x "$RUN/tools/mxcli-bin/mxcli" ] && [ -L "$MXCLI" ] && [ -e "$MXCLI" ] && [ -L ~/.local/bin/mxcli ] && mxcli_is_ref "$RUN/tools/mxcli-bin/mxcli" &&
    { host_linux || linux_mxcli_ok "$MXCLI"; }
}
mxcli_make() {  # the pinned ref checked out and built for this host into mxcli-bin (make runs the generators too)
  [ -n "$MXCLI_SRC" ] || MXCLI_SRC=$(mxcli_src_default)
  log "mxcli source: $MXCLI_SRC"
  # GitHub release downloads are 403 at the egress proxy (T1): build from source, at the pinned ref (not HEAD)
  retry mxcli_checkout
  command -v antlr4 >/dev/null 2>&1 || retry python3 -m pip install -q 'antlr4-tools==0.2.2'
  # T2/T8: repo1.maven.org answers 429; antlr4-tools looks in ~/.m2 first, so pre-place the jar from the GCS mirror
  if [ ! -s "$ANTLR_JAR" ]; then
    mkdir -p "$(dirname "$ANTLR_JAR")"
    retry curl -sS -f -o "$ANTLR_JAR.part" https://maven-central.storage-download.googleapis.com/maven2/org/antlr/antlr4/4.13.2/antlr4-4.13.2-complete.jar ||
      retry curl -sS -f -o "$ANTLR_JAR.part" https://repo.maven.apache.org/maven2/org/antlr/antlr4/4.13.2/antlr4-4.13.2-complete.jar
    mv "$ANTLR_JAR.part" "$ANTLR_JAR"
  fi
  # `make build` runs the generate steps itself (its prerequisites: grammar = make -C mdl/grammar generate, sync-all,
  # completions; the checkout ships no generated parser). VERSION= stamps the binary with the ref: a depth-1 checkout has no
  # tag to `git describe`, and sync-all leaves the tree "dirty".
  (cd "$MXCLI_SRC" && ANTLR4_TOOLS_ANTLR_VERSION=4.13.2 GOTOOLCHAIN=auto make build VERSION="$MXCLI_VER" BUILD_DIR="$RUN/tools/mxcli-bin")
}
step_mxcli() {
  # cold rfq run: mxcli-bin linked to another run's tools, and a Linux build that can't report its version on a Mac;
  # the old rm -f deleted the other run's binary through the link. Never build into a link, never delete a binary.
  if [ -L "$RUN/tools/mxcli-bin" ]; then
    log "REFUSED, $RUN/tools/mxcli-bin is a link to $(readlink "$RUN/tools/mxcli-bin"): another run's mxcli is not rebuilt from here"
    return 1
  fi
  if [ -x "$RUN/tools/mxcli-bin/mxcli" ] && ! mxcli_is_ref "$RUN/tools/mxcli-bin/mxcli"; then
    local aside="$RUN/tools/mxcli-bin/mxcli.not-$MXCLI_VER.$(date +%Y%m%d%H%M%S)"
    log "mxcli in $RUN/tools/mxcli-bin is not $MXCLI_VER ($("$RUN/tools/mxcli-bin/mxcli" --version 2>/dev/null | head -1)): moved to $aside, rebuilding"
    mv "$RUN/tools/mxcli-bin/mxcli" "$aside"
  fi
  local made=""
  [ -x "$RUN/tools/mxcli-bin/mxcli" ] || { mxcli_make; made=1; }
  local lin="$RUN/tools/mxcli-bin/mxcli"
  if ! host_linux; then
    # the generators `make build` runs (go run ./cmd/gen-completions) must run on this host, so make builds the host binary
    # and the container one is a plain cross build of the same, already generated, tree
    lin="$RUN/tools/mxcli-bin/mxcli-linux-amd64"
    if ! linux_mxcli_ok "$lin"; then
      [ -n "$made" ] || mxcli_make
      (cd "$MXCLI_SRC" && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOTOOLCHAIN=auto go build -ldflags "-s -w -X main.Version=$MXCLI_VER" -o "$lin" ./cmd/mxcli)
    fi
    linux_mxcli_ok "$lin" || { log "$lin is not a Linux build of $MXCLI_VER"; return 1; }
  fi
  ln -sfn "$lin" "$MXCLI"
  mkdir -p ~/.local/bin && ln -sfn "$RUN/tools/mxcli-bin/mxcli" ~/.local/bin/mxcli
  log "mxcli: $("$RUN/tools/mxcli-bin/mxcli" --version 2>/dev/null | head -1) (MXCLI_REF=$MXCLI_REF)"
  host_linux || log "container mxcli: $MXCLI -> $lin (linux/amd64 cross build, $(uname -s) host)"
  mxcli_is_ref "$RUN/tools/mxcli-bin/mxcli" || { log "mxcli --version does not report $MXCLI_VER"; return 1; }
}

chk_toolsets() {
  local v kind
  for v in "${VERSIONS[@]}"; do
    for kind in mxbuild runtime; do dir_full "$RUN/tools/$kind-$v" || return 1; done
  done
}
step_toolsets() {
  local v kind tgz
  cd "$RUN/tools"
  for v in "${VERSIONS[@]}"; do
    for kind in mxbuild runtime; do
      dir_full "$kind-$v" && continue
      tgz=$(tgz_name "$kind" "$v")
      # T6: download to .part and extract into .tmp, so an interrupted run never leaves a half toolset
      [ -f "$tgz" ] || { retry curl -sS -f -o "$tgz.part" "https://cdn.mendix.com/runtime/$tgz" && mv "$tgz.part" "$tgz"; }
      rm -rf "$kind-$v.tmp" && mkdir -p "$kind-$v.tmp"
      tar -xzf "$tgz" -C "$kind-$v.tmp"
      rm -rf "$kind-$v" && mv "$kind-$v.tmp" "$kind-$v"
      rm -f "$tgz"   # T2/T7: disk allowance is ~30 GB, drop tarballs
    done
    # BT-1: a Mono-era mxbuild (9.0 to 9.19) gets its mono shim
    [ ! -f "mxbuild-$v/modeler/mxbuild.exe" ] || [ -e "mxbuild-$v/modeler/mxbuild" ] || bash "$TK/bin/mono-shim.sh" "$RUN/tools/mxbuild-$v"
  done
}

# T8: host mxcli finds toolsets in ~/.mxcli/mxbuild/<full version>
chk_mxlinks() {
  local v
  for v in "${VERSIONS[@]}"; do [ -L ~/.mxcli/mxbuild/"$v" ] || return 1; done
}
step_mxlinks() {
  local v
  mkdir -p ~/.mxcli/mxbuild
  for v in "${VERSIONS[@]}"; do ln -sfn "$RUN/tools/mxbuild-$v" ~/.mxcli/mxbuild/"$v"; done
}

# T3 (11.18 field run): the image's Chromium need not be the build this Playwright pins (1243 against 1194), and the download
# hosts are blocked at the proxy. Done means a browser launched: pwfind.sh finds the installed one that does and keeps it in
# env.sh as PW_EXECUTABLE (step envsh keeps that line).
chk_playwright() { [ -d ~/mendix-playwright/node_modules/playwright ] && bash "$TK/bin/pwfind.sh" --check "$RUN/env.sh"; }
step_playwright() {
  if [ ! -d ~/mendix-playwright/node_modules/playwright ]; then
    mkdir -p ~/mendix-playwright
    (cd ~/mendix-playwright && { [ -f package.json ] || npm init -y >/dev/null; } &&
      PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 retry npm install -q playwright@1.56 >/dev/null 2>&1) || { log "npm install playwright failed"; return 1; }
  fi
  local pw
  pw=$(bash "$TK/bin/pwfind.sh" --env "$RUN/env.sh") || {
    log "no installed Chromium launches: cd ~/mendix-playwright && npx playwright install chromium, or export PW_EXECUTABLE=<a Chromium> and rerun with --only playwright"; return 1; }
  if [ "$pw" = default ]; then log "Chromium launches (the build Playwright pins)"; else log "Chromium launches: PW_EXECUTABLE=$pw (kept in $RUN/env.sh)"; fi
}

# The journey engine is vendored (vendor/e2e/VENDORED.md); run_journeys.py copies it, no clone. The old step rm -rf'd
# ~/Mendix/mxcli-project-toolkit (the old link) and cloned a repo without upgrade-toolkit (cold rfq run).
chk_journeys() { [ -s "$TK/vendor/e2e/journey-runner.js" ]; }
step_journeys() { log "journey engine missing at $TK/vendor/e2e: this toolkit checkout is incomplete"; return 1; }

chk_auth() { ham_on || { [ -x "$MXCLI" ] && "$MXCLI" auth status >/dev/null 2>&1; }; }
step_auth() {  # T3/T4/T8: non-interactive login with the PAT
  if [ -z "${MENDIX_PAT:-}" ]; then log "MENDIX_PAT not set: skipping mxcli auth login"; return 0; fi
  retry "$MXCLI" auth login --token "$MENDIX_PAT" >/dev/null 2>&1
}

# the Mendix CLI is not installed from here (Mendix's own script does it, SETUP.md). Looked up as bin/ham.sh does
ham_cmd() { local c=${MENDIX_BIN:-}; [ -n "$c" ] || c=$(command -v mendix 2>/dev/null) || c=$HOME/.local/bin/mendix; [ -x "$c" ] && echo "$c"; }
chk_ham() { ham_on || return 0; ham_cmd >/dev/null; }
step_ham() { log "UPG_CLI=ham, but no Mendix CLI: install it (SETUP.md, 'Without mxcli') or set MENDIX_BIN"; return 1; }

chk_envsh() { [ -s "$RUN/env.sh" ] && grep -q "SOURCE_FULL=\"$SOURCE_FULL\"" "$RUN/env.sh" &&
  grep -q "TARGET_FULL=\"$TARGET_FULL\"" "$RUN/env.sh" && grep -q "TARGET2_FULL=\"$TARGET2_FULL\"" "$RUN/env.sh"; }
step_envsh() {
  # GF-5: env.sh is the one env file; the block bin/setup-container.sh keeps in it (brain, proxy CA) survives a rewrite here
  local keep="" pw=""
  [ ! -f "$RUN/env.sh" ] || pw=$(grep '^export PW_EXECUTABLE=' "$RUN/env.sh" | tail -n 1 || true)   # T3: step playwright's, or a person's
  [ ! -f "$RUN/env.sh" ] || keep=$(awk '/^# >>> setup-container.sh/{k=1} k{print} /^# <<< setup-container.sh/{k=0}' "$RUN/env.sh")
  # the kept block goes FIRST: env.sh is sourced top to bottom, and this script's UPG_EXTRA (https_proxy, NO_PROXY) must win over the one in the block
  if [ -n "$keep" ]; then printf '%s\n' "$keep" > "$RUN/env.sh"; else : > "$RUN/env.sh"; fi
  cat >> "$RUN/env.sh" <<ENVEOF
# Generated by setup.sh. Source it before running the toolkit: . $RUN/env.sh
# Toolkit root (the checkout setup.sh ran from); upgrade-pipeline.sh uses its own location, not this
export TK="$TK"
# Run folder: tools/, work/, app copies
export RUN="$RUN"
export UPG_ROOT="$RUN"
export UPG_TOOLS="$RUN/tools"
# Full versions of the path
export SOURCE_FULL="$SOURCE_FULL"
export TARGET_FULL="$TARGET_FULL"
export TARGET2_FULL="$TARGET2_FULL"
# Linux mxcli built from source
export MXCLI="$MXCLI"
export UPG_MXCLI="$MXCLI"
case ":\$PATH:" in *":\$HOME/.local/bin:"*) ;; *) export PATH="\$HOME/.local/bin:\$PATH" ;; esac
# T6/T8: the container mxcli fails the Marketplace TLS handshake behind the agent proxy (x509 unknown authority).
# Extra docker args for mxrun.sh: proxy env plus the proxy CA bundle mounted and trusted.
# Verified by T3 and T6 (T4 used the mount and SSL_CERT_FILE only).
export UPG_EXTRA="--network host -e HTTPS_PROXY=\${HTTPS_PROXY:-} -e https_proxy=\${HTTPS_PROXY:-} -e NO_PROXY=localhost,127.0.0.1 -v $CA_BUNDLE:/etc/ssl/certs/ccr-ca.crt:ro -e SSL_CERT_FILE=/etc/ssl/certs/ccr-ca.crt"
# T8: run the Marketplace update with the host mxcli (toolsets via ~/.mxcli/mxbuild/<full>), not in the container.
# stepupdate.sh requires the command to end with the mxcli call.
# Not exported by default: the toolkit default (container mxcli) works once UPG_EXTRA carries the CA. Uncomment to use T8's route.
# export UPG_UPDATE_CMD="$MXCLI marketplace update {cid} --to {version} --module {module} -p {mpr}"
# T7: nothing to split; mx10.sh/mx9.sh add -e HOME=/tmp to UPG_EXTRA themselves unless HOME= is already in it.
ENVEOF
  if [ -n "$pw" ]; then printf '%s\n' "# the Chromium the walks and journeys launch (bin/pwfind.sh)" "$pw" >> "$RUN/env.sh"; fi
}

# ---- run ----
if [ "$CHECK" = 1 ]; then
  pending=0
  for s in "${STEPS[@]}"; do
    selected "$s" || continue
    if "chk_$s" 2>/dev/null; then log "check $s: done"; else log "check $s: NOT done"; pending=1; fi
  done
  [ "$pending" = 0 ] && exit 0
  exit 3
fi

failed=()
for s in "${STEPS[@]}"; do
  selected "$s" || { log "skip $s"; continue; }
  if "chk_$s" 2>/dev/null; then log "ok $s (already done)"; continue; fi
  log "run $s"
  set +e; ( set -e; "step_$s" ); rc=$?; set -e
  if [ "$rc" != 0 ]; then log "FAILED $s (exit $rc)"; failed+=("$s"); fi
done

if [ ${#failed[@]} -gt 0 ]; then log "failed steps: ${failed[*]}"; exit 1; fi
log "done"
