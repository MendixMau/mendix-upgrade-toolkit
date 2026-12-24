#!/usr/bin/env bash
# doctor.sh [VERSION ...]: is this machine ready for an upgrade run? One line per check, each failure with its fix.
# Why (cold test WM1): a fresh clone on a Mac hit three setup failures and a five-hour silent hang before any tool named
# what was missing; toolcheck.sh --host covers only the Python modules and a few host tools, the rest failed mid-run.
#
# Checks: bash, git, python (UPG_PYTHON) with its modules (toolcheck.sh --host), mxcli (the run's container binary
# $UPG_TOOLS/mxcli-linux or the host one, and the Marketplace login), docker (CLI, daemon, the toolkit images), node and the
# Playwright module and Chromium for the walks, the mxbuild toolset per VERSION (toolcheck.sh), free disk (diskcheck.sh),
# and the old shared-checkout link (SETUP.md before the split). Reads env.sh values from the environment (source it first).
# Never prints a token. Never changes anything.
# Exit: 0 ready (WARN lines are fine), 1 one or more FAIL lines.
set -u
B=$(cd "$(dirname "$0")" && pwd)
PY=${UPG_PYTHON:-python3}; TOOLS=${UPG_TOOLS:-}; nfail=0; nwarn=0
ok()   { printf 'ok    %-11s %s\n' "$1" "$2"; }
warn() { printf 'WARN  %-11s %s\n      fix: %s\n' "$1" "$2" "$3"; nwarn=$((nwarn + 1)); }
fail() { printf 'FAIL  %-11s %s\n      fix: %s\n' "$1" "$2" "$3"; nfail=$((nfail + 1)); }
have() { command -v "$1" > /dev/null 2>&1; }
# bounded SECS CMD...: a probe that cannot hang (a stopped Docker Desktop makes `docker info` sit silent for minutes; the
# mxcli project toolkit's doctor bounds it the same way). perl ships with macOS; GNU timeout does not.
bounded() { local s=$1; shift; perl -e 'alarm shift; exec @ARGV or exit 127' "$s" "$@"; }

[ -n "$TOOLS" ] || echo "note: UPG_TOOLS is not set; for a run folder made by setup, source <run dir>/env.sh first (toolsets and the run's mxcli are then checked too)"

# platform: on Windows the toolkit runs inside WSL2, never in Git Bash. Field lessons from the mxcli project toolkit's
# doctor (Windows 11 laptops, Sep-Oct 2026): under Git Bash with Defender a process start cost 100-150 ms against ~2 ms
# on Linux, so script-heavy steps looked like hangs; a folder under /mnt/c pays the Windows filesystem bridge and the
# Defender scan on every file git, mxbuild and docker touch; OneDrive (Windows' default home of Documents and Desktop)
# syncs files while they are written. The project toolkit keeps Git Bash because it drives the Studio Pro window; this
# pipeline never does, and it needs zsh, bash 4.4 and Linux containers with Linux paths, so WSL2 is its Windows lane.
# Test hooks: UPG_UNAME_S (for uname -s), UPG_PROC_VERSION and UPG_MEMINFO (files standing in for /proc/version, /proc/meminfo).
uname_s=${UPG_UNAME_S:-$(uname -s)}; wsl=0
case $uname_s in
  MINGW*|MSYS*|CYGWIN*)
    fail platform "Git Bash or MSYS ($uname_s): the pipeline needs Linux (zsh, bash 4.4, Linux containers and paths)" \
      "run it in WSL2: in PowerShell wsl --install -d Ubuntu, then clone the toolkit inside Ubuntu (under ~, not /mnt/c); SETUP.md > Windows" ;;
  Linux)
    procv=${UPG_PROC_VERSION:-/proc/version}
    if grep -qi microsoft "$procv" 2> /dev/null; then
      # 4.19.x WSL2 kernels read ...-microsoft-standard; WSL1 reads 4.4.0-NNNNN-Microsoft
      if grep -qiE "wsl2|microsoft-standard" "$procv" || [ -n "${WSL_INTEROP:-}" ]; then wsl=2; ok platform "WSL2 (${WSL_DISTRO_NAME:-distro unknown})"
      else fail platform "WSL1: it has no Linux kernel, so Docker and the toolkit images cannot run" "in PowerShell: wsl --set-version ${WSL_DISTRO_NAME:-<distro>} 2"; fi
    fi ;;
esac
if [ "$wsl" = 2 ]; then
  for p in "$(cd "$B/../.." && pwd)" "${UPG_ROOT:-$HOME}" ${TOOLS:+"$TOOLS"}; do
    case $p in
      /mnt/[a-z]/*) fail wsl-path "$p is on the Windows disk: every file git, mxbuild and docker touch crosses to Windows and gets scanned by Defender" \
        "keep the clone and the runs in the WSL filesystem: git clone under ~, export UPG_ROOT=~/upgrade-runs" ;;
    esac
  done
  case $(command -v docker 2> /dev/null) in
    /mnt/*) warn wsl-docker "docker on PATH is the Windows docker.exe ($(command -v docker)), not the Linux CLI" \
      "Docker Desktop > Settings > Resources > WSL integration: turn it on for ${WSL_DISTRO_NAME:-this distro}, then open a new shell" ;;
  esac
  memkb=$(awk '/^MemTotal:/{print $2}' "${UPG_MEMINFO:-/proc/meminfo}" 2> /dev/null)
  # 12 GB: what SETUP.md gives the colima VM for mxbuild plus the runtimes of two Mendix versions. WSL2 takes half the
  # Windows RAM by default, so a 16 GB laptop gets 8.
  if [ -n "$memkb" ] && [ "$memkb" -lt $((11 * 1024 * 1024)) ]; then
    warn wsl-memory "WSL2 has $((memkb / 1024 / 1024)) GB of memory; mxbuild and two Mendix runtimes want about 12" \
      "in %UserProfile%\\.wslconfig put [wsl2] and memory=12GB on the next line, then in PowerShell: wsl --shutdown"
  fi
fi
# a file-sync folder (OneDrive, Dropbox, iCloud) rewrites files while mxbuild and git write them
case ${UPG_ROOT:-$HOME}/ in
  */OneDrive/*|*/"OneDrive - "*/*|*/CloudStorage/*|*/Dropbox/*|*/"Mobile Documents"/*)
    warn sync-path "UPG_ROOT ${UPG_ROOT:-$HOME} is inside a file-sync folder" "export UPG_ROOT=<a plain local folder>, e.g. ~/upgrade-runs" ;;
esac
# process start speed: the pipeline is thousands of short processes; an antivirus scanning each start (Defender under
# Git Bash: 100-150 ms, Linux and macOS: 1-5 ms) turns minutes into hours. 30 ms is the mxcli project toolkit's warn line.
tru=/bin/true; [ -x $tru ] || tru=/usr/bin/true
spawn=$(perl -MTime::HiRes=time -e 'my $t = time; system($ARGV[0]) for 1 .. 50; printf "%d", (time - $t) * 1000 / 50' "$tru" 2> /dev/null)
if [ -z "$spawn" ]; then :
elif [ "$spawn" -le "${UPG_SPAWN_WARN_MS:-30}" ]; then ok spawn "$spawn ms per process start"
else warn spawn "$spawn ms per process start (healthy is under 5): every pipeline step will be many times slower" \
  "usually an antivirus scanning each start; on Windows run in WSL2 with the run folder under ~, or ask IT for a Defender exclusion of that folder"; fi

# shell and git
if [ "${BASH_VERSINFO[0]}" -gt 4 ] || { [ "${BASH_VERSINFO[0]}" = 4 ] && [ "${BASH_VERSINFO[1]}" -ge 4 ]; }; then ok bash "$BASH_VERSION"
else warn bash "bash $BASH_VERSION (macOS ships 3.2; the pipeline and toolcheck refuse bash older than 4.4)" "brew install bash, then put it first on PATH: export PATH=\"\$(brew --prefix)/bin:\$PATH\""; fi
have zsh || fail zsh "no zsh (toolcheck.sh and several helpers are zsh scripts)" "install zsh (apt install zsh)"
if have git; then ok git "$(git --version | cut -d' ' -f3)"; else fail git "no git" "install git"; fi

# python and its modules
if have "$PY"; then
  ok python "$("$PY" -c 'import sys; print(sys.version.split()[0])') ($PY)"
  if out=$(bash "$B/toolcheck.sh" --host 2>&1); then ok host-tools "$(echo "$out" | grep -m1 'host OK' | cut -c1-90)"
  else fail host-tools "$(echo "$out" | grep -m1 -E 'REFUSED|missing' | cut -c1-120)" \
    "on macOS make a venv (PEP 668) from python 3.10 or newer (brew install python@3.12; the system python3 is 3.9 and builds a 3.9 venv): python3.12 -m venv ~/upg-venv && ~/upg-venv/bin/pip install pymongo bcrypt, then export UPG_PYTHON=~/upg-venv/bin/python"; fi
  echo "$out" | grep WARNING | sed 's/^toolcheck: //' | while IFS= read -r l; do printf 'WARN  %-11s %s\n' host-tools "$l"; done
else fail python "no $PY" "install python3, or set UPG_PYTHON"; fi

# UPG_CLI=ham: the Mendix CLI instead of mxcli, and the Marketplace key only from MENDIX_PAT (bin/marketplace.py)
if [ "${UPG_CLI:-}" = ham ]; then
  hb=${MENDIX_BIN:-$(command -v mendix 2> /dev/null || true)}; [ -n "$hb" ] || hb=$HOME/.local/bin/mendix
  if [ -x "$hb" ]; then ok mendix-cli "$hb (UPG_CLI=ham: no mxcli needed)"
  else fail mendix-cli "UPG_CLI=ham and no Mendix CLI (MENDIX_BIN, mendix on PATH, or ~/.local/bin/mendix)" "install it (SETUP.md, 'Without mxcli')"; fi
  if [ -n "${MENDIX_PAT:-}" ]; then ok login "Marketplace token from MENDIX_PAT (not shown)"
  else fail login "no MENDIX_PAT: module updates cannot download" "export MENDIX_PAT=<personal access token>"; fi
else
# mxcli: the binary the run uses and the login
mx=""; [ -n "$TOOLS" ] && [ -e "$TOOLS/mxcli-linux" ] && mx=$TOOLS/mxcli-linux
if [ -n "$mx" ]; then ok mxcli "run binary $mx ($(bash "$B/mxcli_pin.sh" show "$mx" 2> /dev/null | head -1 | cut -d" " -f1))"
elif have mxcli; then warn mxcli "no \$UPG_TOOLS/mxcli-linux; only the host mxcli ($(command -v mxcli))" "run bin/setup-container.sh, or source run/env.sh"
else fail mxcli "no mxcli (neither \$UPG_TOOLS/mxcli-linux nor mxcli on PATH)" "run bin/setup-container.sh <run dir> <versions> (SETUP.md)"; fi
# Field run TCX: a stale MENDIX_PAT in the shell beat a valid ~/.mxcli/auth.json, and every download said 401 "credential
# for profile default was rejected". With both present, say which one mxcli uses.
if [ -n "${MENDIX_PAT:-}" ] && [ -s "$HOME/.mxcli/auth.json" ]; then
  warn login "MENDIX_PAT is set and ~/.mxcli/auth.json exists: mxcli uses MENDIX_PAT, so a stale one gives 401 \"credential for profile default was rejected\" (tokens not shown)" "unset MENDIX_PAT to use auth.json, or export a valid one"
elif [ -n "${MENDIX_PAT:-}" ]; then ok login "Marketplace token from MENDIX_PAT (not shown)"
elif [ -s "$HOME/.mxcli/auth.json" ]; then ok login "Marketplace token from ~/.mxcli/auth.json (not shown)"
else fail login "no MENDIX_PAT and no ~/.mxcli/auth.json: module updates (marketplace update) cannot download" "export MENDIX_PAT=<personal access token> and rerun setup (step auth)"; fi
fi

# container runtime: docker OR podman. Podman is docker-CLI compatible (same `info`,
# `image inspect` syntax), so every check below runs through $RT instead of a hardcoded
# `docker` — a Podman-only machine (no licence for Docker Desktop) used to be told "no docker
# CLI" even though the pipeline's own images and commands work unchanged under podman.
# UPG_CONTAINER_RUNTIME=<name> forces one; default is docker first (incl. when it IS a podman
# shim, which is transparent and correct), else podman.
RT=${UPG_CONTAINER_RUNTIME:-}
if [ -z "$RT" ]; then
  if have docker; then RT=docker; elif have podman; then RT=podman; fi
fi
if [ -z "$RT" ]; then
  fail docker "no docker or podman CLI" "install Docker Desktop, colima (brew install colima docker && colima start), or Podman (brew install podman && podman machine init && podman machine start)"
elif ! bounded 8 "$RT" info > /dev/null 2>&1; then
  if [ "$RT" = podman ]; then
    fail docker "podman is installed but not answering within 8 s" "podman machine init (first time only), then podman machine start"
  elif [ "$wsl" = 2 ]; then
    fail docker "the docker daemon does not answer within 8 s (WSL2)" "start Docker Desktop on Windows with Settings > Resources > WSL integration on for ${WSL_DISTRO_NAME:-this distro}, or install Docker Engine inside the distro (sudo apt install docker.io, then sudo usermod -aG docker \$USER)"
  else
    fail docker "the docker daemon does not answer within 8 s (DOCKER_HOST=${DOCKER_HOST:-unset})" "start it: Apple Silicon colima with Rosetta (colima start -p upgrade --vm-type vz --vz-rosetta, then export DOCKER_HOST=unix://\$HOME/.colima/upgrade/docker.sock), or Docker Desktop"
  fi
elif [ "$RT" = podman ] && ! { have docker && bounded 8 docker info > /dev/null 2>&1; }; then
  # the pipeline scripts and the step docs call `docker` by name, so podman alone is not enough
  fail docker "podman answers but docker info does not: the pipeline calls docker" "install the docker shim (the podman-docker package) or alias docker to podman (put a docker symlink to podman on PATH), then rerun"
else
  ok docker "$RT daemon up ($(bounded 8 "$RT" info --format '{{.ServerVersion}} {{.Architecture}}' 2> /dev/null))"
  # Apple Silicon: the amd64 tools need Rosetta in the VM. Under qemu the Linux mxcli dies with SIGSEGV in triage
  # (cold test WM1: "unexpected fault address" in modelsdk decoding; the same commit built natively reads the app fine).
  # Podman's own VM (podman machine) runs amd64 under qemu with no Rosetta option on Apple Silicon at all, so this
  # check only applies to docker/colima; a podman user on Apple Silicon gets the SIGSEGV risk noted instead.
  if [ "$(uname -sm)" = "Darwin arm64" ]; then
    if [ "$RT" = podman ]; then
      warn rosetta "podman machine has no Rosetta profile on Apple Silicon: the Linux mxcli can crash (SIGSEGV) under qemu" \
        "prefer docker + colima with --vz-rosetta on Apple Silicon for this pipeline, or run natively (no container) where that's supported"
    else
      sock=${DOCKER_HOST:-}; [ -n "$sock" ] || sock=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2> /dev/null); sock=${sock#unix://}
      case $sock in
        */.colima/*/docker.sock)
          prof=$(basename "$(dirname "$sock")"); y=$(dirname "$sock")/colima.yaml
          if grep -q '^rosetta: true' "$y" 2> /dev/null; then ok rosetta "colima profile $prof runs amd64 through Rosetta"
          else fail rosetta "colima profile $prof has no Rosetta: amd64 runs under qemu and the Linux mxcli crashes (SIGSEGV)" \
            "use a Rosetta profile (colima start -p upgrade --vm-type vz --vz-rosetta) and point DOCKER_HOST at it"; fi ;;
        *)
          # AGO1-SETUP-2 (field run AGO1, Docker Desktop with Rosetta on): this was always a WARN. Now the probe dockerhost.sh runs (GF-6):
          # an amd64 container shows /proc/sys/fs/binfmt_misc/rosetta or a "VirtualApple" cpu under Rosetta, neither under qemu; the
          # AGO1 Mac showed only VirtualApple. The doctor changes nothing, so it pulls no image: it probes with an amd64 image already
          # there (setup step 4 pulls eclipse-temurin amd64) and says it cannot tell only when there is none.
          rimg=; for i in eclipse-temurin:21-jdk postgres:16 eclipse-temurin:11-jdk alpine:3 mirror.gcr.io/library/alpine:3; do
            [ "$(bounded 15 docker image inspect -f '{{.Architecture}}' "$i" 2> /dev/null)" = amd64 ] && { rimg=$i; break; }
          done
          if [ -z "$rimg" ]; then
            warn rosetta "cannot tell whether amd64 runs through Rosetta ($sock): no amd64 image here to probe with" "Docker Desktop: Settings > General > Use Rosetta for x86_64/amd64 emulation; setup step 4 (images) pulls one, then rerun the doctor"
          else
            rname=upg-rosetta-doctor-$$-$RANDOM   # named, so a probe that fails or times out can be removed (killing the CLI leaves the container)
            rrc=0; bounded 60 docker run --rm --name "$rname" --platform linux/amd64 --entrypoint sh "$rimg" -c 'test -e /proc/sys/fs/binfmt_misc/rosetta || grep -q VirtualApple /proc/cpuinfo' > /dev/null 2>&1 || rrc=$?
            [ "$rrc" = 0 ] || bounded 15 docker rm -f "$rname" > /dev/null 2>&1 || true
            if [ "$rrc" = 0 ]; then ok rosetta "amd64 runs through Rosetta (probe in $rimg; ${sock:-current docker})"
            else fail rosetta "amd64 does not run through Rosetta (probe in $rimg, exit $rrc): under qemu the Linux mxcli crashes (SIGSEGV), and dockerhost.sh stops the pipeline" \
              "Docker Desktop: Settings > General > tick Use Rosetta for x86_64/amd64 emulation, restart it; or colima start -p upgrade --vm-type vz --vz-rosetta"; fi
          fi ;;
      esac
    fi
  fi
  # T3 (11.18 field run): e5-mx9 builds Mendix 9 apps only, and cloud/setup.sh does not make it for another run, yet a 10 to 11 run
  # got a FAIL here. The versions come from the arguments, else env.sh; none known = the image is asked for as before.
  imgs=(mig-mx10 e5-mx9 postgres:16 eclipse-temurin:21-jdk); no9=""
  case " $* ${SOURCE_FULL:-} ${TARGET_FULL:-} ${TARGET2_FULL:-} " in
    *" 9."*) ;;
    *[0-9].*) imgs=(mig-mx10 postgres:16 eclipse-temurin:21-jdk); no9="; e5-mx9 not needed: no Mendix 9 in the versions given" ;;
  esac
  miss=(); for img in "${imgs[@]}"; do "$RT" image inspect "$img" > /dev/null 2>&1 || miss+=("$img"); done
  if [ ${#miss[@]} = 0 ]; then ok images "${imgs[*]} ($RT$no9)"
  else fail images "missing: ${miss[*]}" "UPG_SETUP_STEPS=images bash bin/setup-container.sh <run dir> <versions>"; fi
  # LV-3: only an app set to Java 25 needs these two, so a WARN; the source (first version) must be 11.14 or newer to be on it
  case "${SOURCE_FULL:-${1:-}}" in 11.1[4-9]*|11.[2-9][0-9]*)
    miss=(); for img in mig-mx10-j25 eclipse-temurin:25-jdk; do "$RT" image inspect "$img" > /dev/null 2>&1 || miss+=("$img"); done
    [ ${#miss[@]} = 0 ] || warn images "missing: ${miss[*]}; needed only when the app is set to Java 25" "UPG_SETUP_STEPS=images bash bin/setup-container.sh <run dir> <versions>" ;;
  esac
  # colima mounts only $HOME into its VM by default (mounts: [] in colima.yaml). A docker -v of a folder outside it, such
  # as /tmp, mounts an empty folder with no error (field run TCX). Warn when the run folder sits outside $HOME.
  csock=${DOCKER_HOST:-}; [ -n "$csock" ] || csock=$("$RT" context inspect --format '{{.Endpoints.docker.Host}}' 2> /dev/null); csock=${csock#unix://}
  case $csock in
    */.colima/*/docker.sock)
      cy=$(dirname "$csock")/colima.yaml
      if grep -q '^mounts: *\[\]' "$cy" 2> /dev/null || ! grep -q '^mounts:' "$cy" 2> /dev/null; then
        out=(); for v in UPG_ROOT WORKDIR; do d=${!v:-}; [ -n "$d" ] || continue
          case $d/ in "$HOME"/*) ;; *) out+=("$v=$d") ;; esac; done
        if [ ${#out[@]} = 0 ]; then ok mounts "colima mounts \$HOME; the run folders are under it"
        else warn mounts "colima mounts only \$HOME into its VM: ${out[*]} is outside it, so docker -v sees an empty folder there" "make the run folder under \$HOME (not /tmp), or add it to mounts: in $cy and restart colima"; fi
      fi ;;
  esac
fi

# walks: node, the Playwright module, Chromium
if ! have node; then fail node "no node (smokewalk.js and the journeys run on node)" "install node 20+"
else
  ok node "$(node --version)"
  pw=${UPG_PW_DIR:-$HOME/mendix-playwright}
  if [ ! -d "$pw/node_modules/playwright" ]; then fail playwright "no Playwright module in $pw" "UPG_SETUP_STEPS=playwright bash bin/setup-container.sh <run dir> <versions>"
  elif out=$(cd "$pw" && PWL="$B/pwlaunch.js" bounded 60 node -e "require('playwright').chromium.launch(require(process.env.PWL).pwLaunchOpts()).then(b=>b.close()).then(()=>console.log('ok'))" 2>&1) && [ "$out" = ok ]; then
    ok chromium "launches (Playwright in $pw${PW_EXECUTABLE:+; PW_EXECUTABLE=$PW_EXECUTABLE})"
  else fail chromium "Chromium does not launch: $(echo "$out" | grep -m1 -iE 'executable|error' | cut -c1-100)" \
    "bash $B/pwfind.sh names an installed Chromium that launches (export it as PW_EXECUTABLE in env.sh); else cd $pw && npx playwright install chromium; if that hangs, curl the zip from playwright.download.prss.microsoft.com (SETUP.md), or export PW_EXECUTABLE=<a Chromium already installed> (every walk and this probe use it)"; fi
fi

# toolsets per version
for v in "$@"; do
  if [ -z "$TOOLS" ]; then fail toolset "$v: UPG_TOOLS is not set" "source <run dir>/env.sh"; continue; fi
  if [ ! -d "$TOOLS/mxbuild-$v" ]; then fail toolset "$v: no $TOOLS/mxbuild-$v" "bash bin/setup-container.sh <run dir> $v (step toolsets)"
  elif out=$(zsh "$B/toolcheck.sh" "$TOOLS/mxbuild-$v" mxbuild 2>&1); then ok toolset "$v complete"
  else fail toolset "$v: $(echo "$out" | head -1 | cut -c1-110)" "extract mxbuild-$v.tar.gz again into a fresh folder"; fi
done

# disk
if out=$(bash "$B/diskcheck.sh" --need-mb 20000 "${UPG_ROOT:-$HOME}" 2>&1); then ok disk "$(df -h "${UPG_ROOT:-$HOME}" | awk 'NR==2{print $4" free"}')"
else warn disk "$(echo "$out" | head -1 | cut -c1-110)" "a two-rung run needs about 20 GB: free space or point UPG_ROOT at a bigger disk"; fi

# the old shared checkout (SETUP.md before the split): a link that points at a repo without upgrade-toolkit/
old=$HOME/Mendix/mxcli-project-toolkit
if [ -e "$old" ] && [ ! -d "$old/upgrade-toolkit" ]; then
  warn old-link "$old has no upgrade-toolkit/ (a checkout from before the split)" "use this clone's path; nothing needs to live at $old"
fi

echo "doctor: $nfail FAIL, $nwarn WARN"
[ "$nfail" = 0 ]
