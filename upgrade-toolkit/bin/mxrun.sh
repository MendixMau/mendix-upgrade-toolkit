#!/bin/zsh
[ -n "${BASH_VERSION:-}" ] && exec zsh "$0" "$@"  # a zsh script: `bash script.sh` re-runs it under zsh (E6-1)
# mxrun.sh [docker args... --] <image> <command...>: run a Linux Mendix tool in an amd64 container with the run folder and the toolsets
# mounted at THEIR OWN host paths (so absolute paths in arguments work unchanged) and the run folder also at /w (cwd).
# Env: UPG_ROOT   run folder (default: current folder). Project, work files and outputs must be under it.
#      UPG_TOOLS  folder with mxbuild-<ver>/, runtime-<ver>/, mxcli-linux (default: $UPG_ROOT/tools). Mounted read-only.
#      UPG_NAME   container name prefix (default upg); the container is --rm and named <prefix>-<pid>.
#      UPG_EXTRA  extra docker arguments (word-split), for example "-v /path:/path:ro". A value with spaces cannot go
#                 through it (JAVA_TOOL_OPTIONS: T2-9, T5-13): put it in UPG_ENV_FILE.
#      UPG_ENV_FILE  a docker --env-file (KEY=value per line; the value may hold spaces).
#      UPG_DRYRUN print the docker command instead of running it (controls).
#      UPG_RETRY_CRASH  N: a tool crash is retried up to N times before its result counts (NR2-15, NR2-17). A crash is rc 139
#                 (segfault, mxbuild 11.12.x under emulation: about 1 call in 3 on notification-service 10.24.8 to 11.12.6)
#                 or a non-zero rc whose output names "signal: aborted", AccessViolationException or "Segmentation fault".
#                 With N > 0 the output of the final attempt is shown when it ends (not live): mx10.sh and mx9.sh set 2
#                 (mx check, mxbuild, convert: all run to completion), mxcli-container.sh sets 2 for `fix` and `check`
#                 only. UPG_RETRY_CRASH=0 streams live, with no retry. UPG_RETRY_CRASH_SLEEP: base seconds of the backoff between tries
#                 (default 30; the wait before retry k is k times the base, so 30 s then 60 s; 0 in controls). GH-221: a crash
#                 that repeated on all tries within seconds passed on a rerun a minute later, so the retries wait. Each retry
#                 says "tool crash (rc N), retry k of N, waiting S s". When the last try also crashed the message says so, and on an
#                 arm64 host (UPG_HOST_ARCH replaces `uname -m`) that the amd64 tools run under emulation, a known cause.
#                 Loader flake (FM-2): a retry that follows a crash and dies in the model loader ("Object reference not set",
#                 "Collection was of a fixed size", rc not 0) on a model that is fine is the same emulation flake, not
#                 corruption: it is retried once more beyond N (said as "amd64 emulation flake, rerun").
#                 First-call loader crash (GH-221, backlog 106, APPE-9): `mx check` alone (read-only; a word `mx` or `.../mx`
#                 followed by `check`) that dies in the model loader with no earlier crash (rc not 0, rc 134 from a .NET
#                 unhandled exception included) AND with no "The app contains:" summary line is not a check result: it gets the
#                 same one extra try, after the backoff wait (said as "model loader exception on the first mx check, no check
#                 result"). A check that printed its summary (CE errors, a normal non-zero result) is never retried, and
#                 `mx convert`, mxbuild and every other command keep the old rule (NMR-7). If the rerun dies in the loader too
#                 it says so: the same exception on a clean rerun means a broken model (steps/repair.md row 29).
#                 Reader race (AGO1, a HYPOTHESIS): a non-zero rc whose output names BsonUnitBuilder (the project reader's
#                 Parallel.ForEach; mxbuild 11.12.8 failed 3 times in 'Reading project file' on an unchanged model, each time with
#                 a different .NET exception) counts as a crash too, said as "suspected .NET thread race under emulation".
#                 Not when the output says "Expected '$ID' as the first property of a storage object" (TCB-30): that is a unit
#                 whose $ID is BSON binary subtype 3, it fails the same on every try (and with DOTNET_PROCESSOR_COUNT=1), so it
#                 is not retried and the message names bin/repair/idsubtype.py.
# .NET under emulation (AGO1, a HYPOTHESIS, not proven beyond 7 builds): on an arm64 host the container also gets
#      DOTNET_PROCESSOR_COUNT=2 and DOTNET_TieredPGO=0 (next to DOTNET_EnableWriteXorExecute=0); with them the next three
#      mxbuild calls of the field run passed first time. UPG_DOTNET_TAME=0 leaves them out, =1 adds them on any host; a variable
#      UPG_EXTRA or UPG_ENV_FILE already names is left to the caller.
# Egress proxy (batch 1: T1-12, T3-7, T4-2, T6-6, T8-11: a containerised mxcli without the proxy failed every Marketplace
# call with "x509: certificate signed by unknown authority", and stepupdate recorded every module as KEPT):
#      HTTPS_PROXY / https_proxy set: passed on as HTTPS_PROXY and https_proxy, with NO_PROXY / no_proxy. A proxy on
#                 127.0.0.1 or localhost is reachable only with --network host, which is then added (unless the docker
#                 args or UPG_EXTRA already name a network).
#      UPG_CA     a CA bundle the container must trust: mounted read-only at /etc/upg/ca.crt, named by SSL_CERT_FILE.
#                 Without UPG_CA, and only when a proxy is set: the first existing of $SSL_CERT_FILE and
#                 /root/.ccr/ca-bundle.crt (the cloud container's agent-proxy bundle).
pre=()
if [[ $1 == -* ]]; then while [[ $# -gt 0 && $1 != -- ]]; do pre+=("$1"); shift; done; shift; fi
img=${1:?usage: mxrun.sh [docker args... --] <image> <command...>}; shift
given=${UPG_ROOT:-$PWD}; root=${given:A}
tools=${UPG_TOOLS:-$root/tools}; tools=${tools:A}
args=(--rm --platform linux/amd64 --name ${UPG_NAME:-upg}-$$ -e DOTNET_EnableWriteXorExecute=0 -v "$root":/w -v "$root":"$root" -w /w)
tame=${UPG_DOTNET_TAME:-}
[[ -z $tame ]] && case ${UPG_HOST_ARCH:-$(uname -m)} in arm64|aarch64) tame=1 ;; esac
if [[ $tame == 1 ]]; then  # AGO1: fewer .NET worker threads and no tiered PGO under amd64 emulation (hypothesis: a thread race)
  for kv in DOTNET_PROCESSOR_COUNT=2 DOTNET_TieredPGO=0; do
    k=${kv%%=*}
    [[ " ${UPG_EXTRA:-} " == *" $k="* ]] && continue
    [[ -n ${UPG_ENV_FILE:-} && -f $UPG_ENV_FILE ]] && grep -q "^$k=" "$UPG_ENV_FILE" && continue
    args+=(-e $kv)
  done
fi
[[ $given != $root && $given == /* ]] && args+=(-v "$root":"${given%/}")  # /var -> /private/var: both spellings work
case $tools/ in $root/*) ;; *) [[ -d $tools ]] && args+=(-v "$tools":"$tools":ro) ;; esac
px=${HTTPS_PROXY:-${https_proxy:-}}
if [[ -n $px ]]; then
  args+=(-e HTTPS_PROXY=$px -e https_proxy=$px)
  np=${NO_PROXY:-${no_proxy:-}}; [[ -n $np ]] && args+=(-e NO_PROXY=$np -e no_proxy=$np)
  ph=${px#*://}; ph=${ph##*@}; ph=${ph%%/*}; ph=${ph%:*}
  [[ $ph == (127.0.0.1|localhost) && " $pre ${UPG_EXTRA:-} " != *" --net"* ]] && args+=(--network host)
fi
ca=${UPG_CA:-}
[[ -n $ca && ! -f $ca ]] && { echo "mxrun.sh: UPG_CA=$ca is not a file" >&2; exit 2; }
if [[ -z $ca && -n $px ]]; then for c in ${SSL_CERT_FILE:-} /root/.ccr/ca-bundle.crt; do [[ -f $c ]] && { ca=$c; break; }; done; fi
[[ -n $ca ]] && args+=(-v "${ca:A}":/etc/upg/ca.crt:ro -e SSL_CERT_FILE=/etc/upg/ca.crt)
if [[ -n ${UPG_ENV_FILE:-} ]]; then
  [[ -f $UPG_ENV_FILE ]] || { echo "mxrun.sh: UPG_ENV_FILE=$UPG_ENV_FILE is not a file" >&2; exit 2; }
  args+=(--env-file "${UPG_ENV_FILE:A}")
fi
[[ -n $UPG_DRYRUN ]] && { print -r -- docker run $args $pre ${=UPG_EXTRA} $img "$@"; exit 0; }
if [[ ${UPG_RETRY_CRASH:-0} -gt 0 ]]; then
  o=$(mktemp) e=$(mktemp); tries=$UPG_RETRY_CRASH; prevcrash=0; flaked=0; firstload=0
  ro=0; for ((k = 1; k < $#; k++)); do [[ ${argv[k]:t} == mx && ${argv[k+1]} == check ]] && { ro=1; break; }; done  # GH-221: mx check
  for ((i = 0; i <= tries; i++)); do
    docker run $args $pre ${=UPG_EXTRA} $img "$@" > $o 2> $e; rc=$?
    crashed=0; [[ $rc == 139 ]] && crashed=1
    [[ $rc != 0 ]] && grep -Eq 'signal: aborted|AccessViolationException|Segmentation fault' $o $e && crashed=1
    race=0; [[ $crashed == 0 && $rc != 0 ]] && grep -q 'BsonUnitBuilder' $o $e && { race=1; crashed=1; }   # AGO1 (hypothesis)
    idsub=0; [[ $rc != 0 ]] && grep -Fq "Expected '\$ID' as the first property" $o $e && { idsub=1; race=0; crashed=0; }   # TCB-30: the model, not a race
    flake=0
    if [[ $crashed == 0 && $rc != 0 && $flaked == 0 ]] && grep -Eq 'Object reference not set|Collection was of a fixed size' $o $e; then
      if [[ $prevcrash == 1 ]]; then flake=1   # FM-2: a loader flake after a crash retry
      elif [[ $ro == 1 ]] && ! grep -q 'The app contains:' $o $e; then flake=2; firstload=1; fi   # GH-221: first-call, no result
      [[ $flake != 0 ]] && { flaked=1; tries=$((tries + 1)); }   # one extra try, once
    fi
    prevcrash=$crashed
    [[ ( $crashed == 1 || $flake != 0 ) && $i -lt $tries ]] || break
    wait=$(( ${UPG_RETRY_CRASH_SLEEP:-30} * (i + 1) ))
    if [[ $race == 1 ]]; then print -u2 "mxrun.sh: .NET exception in the project reader (BsonUnitBuilder, rc $rc): suspected .NET thread race under emulation, retry $((i + 1)) of $tries, waiting $wait s"
    elif [[ $flake == 1 ]]; then print -u2 "mxrun.sh: model loader exception after a crash retry (rc $rc): amd64 emulation flake, rerun $((i + 1)) of $tries"
    elif [[ $flake == 2 ]]; then print -u2 "mxrun.sh: model loader exception on the first mx check (rc $rc), no check result: possible amd64 emulation flake, rerun $((i + 1)) of $tries, waiting $wait s"
    else print -u2 "mxrun.sh: tool crash (rc $rc), retry $((i + 1)) of $tries, waiting $wait s"; fi
    sleep $wait
  done
  again=0; [[ $firstload == 1 && $flake == 0 && $rc != 0 ]] && ! grep -q 'The app contains:' $o $e && grep -Eq 'Object reference not set|Collection was of a fixed size' $o $e && again=1
  cat $o; cat $e >&2; rm -f $o $e
  [[ $idsub == 1 ]] && print -u2 "mxrun.sh: \"Expected '\$ID' as the first property\" (rc $rc) is a model unit whose \$ID is not BSON binary subtype 0, not a .NET race: not retried. List and fix them with bin/repair/idsubtype.py <app> (then --apply), mx check, and rerun"
  [[ $again == 1 ]] && print -u2 "mxrun.sh: mx check died in the model loader again on the rerun (rc $rc), no check result: if a clean rerun a minute later shows the same exception, the model is broken (steps/repair.md row 29)"
  if [[ $crashed == 1 ]]; then
    print -u2 "mxrun.sh: tool crash (rc $rc) on all $((i + 1)) tries: the tool itself crashed, most likely not a model error"
    case ${UPG_HOST_ARCH:-$(uname -m)} in arm64|aarch64) print -u2 "mxrun.sh: this host is arm64 running the amd64 tools under emulation, a known cause of rc 139 crashes; a rerun a minute later usually passes (UPG_RETRY_CRASH_SLEEP sets the wait between tries)";; esac
  fi
  exit $rc
fi
exec docker run $args $pre ${=UPG_EXTRA} $img "$@"
