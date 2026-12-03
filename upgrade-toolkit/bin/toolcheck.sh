#!/bin/zsh
[ -n "${BASH_VERSION:-}" ] && exec zsh "$0" "$@"  # a zsh script: `bash script.sh` re-runs it under zsh (E6-1)
# toolcheck.sh <toolset dir> [mx|mxbuild]: refuse an incomplete mxbuild toolset before a tool runs.
# Why (E4-20, E5b-1): shared toolsets had lost modeler/runtemplates/deployment and modeler/tools/node/node_modules
# (about 24k files; mxbuild.dll itself identical). mxbuild then fails late with a message that does not name the cause:
#   9.24 / 10.12  DirectoryNotFoundException .../deployment/dojo-web ("Prepare deployment" / "Clean up")
#   10.24         NoSuchFileException in copyDeploymentArtifacts
# Ten failed builds in E5b and three in E4 before the toolset was found to be incomplete.
# Complete = modeler/<tool> executable, modeler/runtemplates/deployment and modeler/tools/node/node_modules present.
# Exit: 0 complete; 2 incomplete for mxbuild (refused); mx (check, convert) does not need the deployment templates:
# a warning on stderr and exit 0. Fix: extract the CDN tarball (mxbuild-<full ver>.tar.gz) again into a fresh folder.
#
# toolcheck.sh --host: the host tools the scripts need, before a run starts (batch 1: T1-6, T1-19, T4-4, T6-7, T6-21).
#   python3 modules bson (pip package pymongo: idcheck, localedits, every MPR reader) and bcrypt (smoke_users): REFUSED,
#   exit 2, with the exact `python3 -m pip install X` (pip on PATH may belong to another Python, T1-6).
#   rsync: WARNING only, exit 0 (design_props_guard.sh falls back to cp -a; without rsync it used to say "applied" and
#   change nothing). Chromium missing (no /opt/pw-browsers, no playwright cache): WARNING with the install line, exit 0 (S3).
#   UPG_PYTHON replaces python3, UPG_PW_OPT replaces /opt/pw-browsers (controls).
if [[ ${1:-} == --host ]]; then
  py=${UPG_PYTHON:-python3}; bad=()
  # GF-8: the scripts are bash and need 4.4 or newer; macOS ships 3.2, where an empty array under set -u is an error and a run died
  # mid-triage. The bash on PATH is the one `#!/usr/bin/env bash` and `bash script` use. UPG_ASSUME_BASH=M.N stands in (controls).
  bv=${UPG_ASSUME_BASH:-$(bash -c 'echo ${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}' 2>/dev/null)}
  if [[ -n $bv ]] && (( ${bv%%.*} < 4 || (${bv%%.*} == 4 && ${bv#*.} < 4) )); then
    echo "toolcheck: REFUSED, bash $bv is too old (macOS ships 3.2; the scripts need 4.4 or newer). Install it with: brew install bash, then put it first on PATH: export PATH=\"\$(brew --prefix)/bin:\$PATH\" (add that line to ~/.zshrc), open a new terminal and check that 'bash --version' says 5.x" >&2
    exit 2
  fi
  # GH-219: a Python older than 3.10 is a WARNING only: a scan of every .py file found no syntax that needs 3.10 (all parse as 3.9),
  # and macOS's system python3 is 3.9. The reporter saw proposal.py and the cockpit fail on 3.9; no traceback yet. Turn this into a
  # refusal only with a real 3.9 traceback (cite its file:line here). UPG_ASSUME_PY=M.N stands in for the version (controls).
  pv=${UPG_ASSUME_PY:-$($py -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)}
  if [[ $pv == <->.<-> ]] && (( ${pv%%.*} < 3 || (${pv%%.*} == 3 && ${pv#*.} < 10) )); then
    echo "toolcheck: WARNING, python $pv is older than 3.10: one field run saw the proposal and the cockpit fail on 3.9 (macOS system python3). If they do, install a newer one (brew install python@3.12) and set UPG_PYTHON to it." >&2
  fi
  # GF-14: the app port (8080+PORT_OFF) and the admin port (8090+PORT_OFF) must be free before a run builds anything. Warning only:
  # a resumed run may hold them itself; the baseline step names the holder and stops before its build (runapp.py ports).
  for p in $(( 8080 + ${PORT_OFF:-0} )) $(( 8090 + ${PORT_OFF:-0} )); do
    command -v python3 > /dev/null && python3 -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1', int(sys.argv[1]))) == 0 else 1)" $p > /dev/null 2>&1 \
      && echo "toolcheck: WARNING, port $p is in use on this machine: the old app cannot start on it (name the holder: docker ps --filter publish=$p; or set PORT_OFF to use other ports)" >&2
  done
  for m in bson:pymongo bcrypt:bcrypt; do
    $py -c "import ${m%%:*}" > /dev/null 2>&1 || bad+=(${m#*:})
  done
  command -v rsync > /dev/null || echo "toolcheck: WARNING, no rsync: design_props_guard.sh copies back with cp -a (install rsync to use it)" >&2
  # C6: GNU timeout (or gtimeout) bounds a hung gate rung; gate.sh falls back to a bash watchdog, so WARNING only.
  if ! command -v timeout > /dev/null && ! command -v gtimeout > /dev/null; then
    echo "toolcheck: WARNING, no GNU timeout or gtimeout (macOS: brew install coreutils): gate.sh limits rungs with a bash watchdog instead" >&2
  fi
  # GNU sed expected: BSD sed (macOS) differs on -i, \+ and \n in replacements.
  if ! sed --version 2>/dev/null | grep -q GNU && ! command -v gsed > /dev/null; then
    echo "toolcheck: WARNING, sed is not GNU sed and no gsed (macOS: brew install gnu-sed): BSD sed differs on -i, \\+ and \\n" >&2
  fi
  # S3: Chromium for smokewalk.js / the journeys: /opt/pw-browsers in the cloud image, else playwright's own cache. Warning only.
  pwb=(${UPG_PW_OPT:-/opt/pw-browsers}(N/) ~/.cache/ms-playwright/chromium-*(N/) ~/Library/Caches/ms-playwright/chromium-*(N/))
  [[ -d ${PLAYWRIGHT_BROWSERS_PATH:-/nonexistent} ]] && pwb+=($PLAYWRIGHT_BROWSERS_PATH)
  (( ${#pwb} )) || echo "toolcheck: WARNING, no Chromium for Playwright (smokewalk and the journeys need it): cd ~/mendix-playwright && npx --yes playwright@1.56.1 install chromium" >&2
  if (( ${#bad} )); then
    echo "toolcheck: REFUSED, python modules missing for $($py -c 'import sys; print(sys.executable)' 2>/dev/null || echo $py): ${(j:, :)bad}. Install with: $py -m pip install ${(j: :)bad}" >&2
    exit 2
  fi
  echo "toolcheck: host OK ($py has pymongo/bson and bcrypt$(command -v rsync > /dev/null && echo ', rsync present'))"
  exit 0
fi
# toolcheck.sh --runtime <runtime dir> (GM-1): runtimelauncher.jar must exist and open as a zip (a truncated runtime tar.gz extracted
#   anyway showed a corrupt jar an hour into a run). REFUSED, exit 2, naming the jar and the fix. Also run on any toolset dir below:
#   a runtimelauncher.jar found inside it that does not open is REFUSED too. UPG_PYTHON replaces python3.
if [[ ${1:-} == --runtime ]]; then
  [[ -d ${2:-} ]] || { echo "toolcheck: usage: toolcheck.sh --runtime <runtime dir>" >&2; exit 2; }
  if out=$(${UPG_PYTHON:-python3} -I ${0:A:h}/zipcheck.py --find runtimelauncher.jar $2 2>&1); then echo "toolcheck: runtime OK ($2: runtimelauncher.jar opens)"; exit 0; fi
  echo "toolcheck: REFUSED, runtime $2 is unusable: $out. Delete the folder and its dl/mendix-<full ver>.tar.gz and rerun bin/setup-container.sh" >&2; exit 2
fi
# toolcheck.sh --image [image]: report whether the image holds the three libs mx10.sh preloads for 11.x on Apple Silicon
#   (M1: libuuid.so.1, libfreetype.so.6, libfontconfig.so.1 against the rc 139 segfaults of mxbuild 11.12.x under emulation).
#   Information only, exit 0 (a missing lib is skipped by mx10.sh); exit 2 when the image cannot be run. Default image UPG_IMAGE10 / mig-mx10.
if [[ ${1:-} == --image ]]; then
  img=${2:-${UPG_IMAGE10:-mig-mx10}}
  out=$(docker run --rm --platform linux/amd64 $img sh -c 'for l in libuuid.so.1 libfreetype.so.6 libfontconfig.so.1; do if [ -e /usr/lib/x86_64-linux-gnu/$l ]; then echo "have $l"; else echo "missing $l"; fi; done' 2>&1) || { echo "toolcheck: cannot run image $img: $out" >&2; exit 2; }
  have=(${(f)"$(print -r -- $out | sed -n 's/^have //p')"}); miss=(${(f)"$(print -r -- $out | sed -n 's/^missing //p')"})
  echo "toolcheck: image $img preload libs (11.x on arm64): present ${#have}/3${have:+ ($have)}${miss:+, missing: $miss (mx10.sh skips them)}"
  exit 0
fi
tb=${1:?usage: toolcheck.sh <toolset dir> [mx|mxbuild] | toolcheck.sh --host | toolcheck.sh --image [image]}; tool=${2:-mxbuild}
if [[ ! -x $tb/modeler/$tool && -f $tb/modeler/$tool.exe ]]; then  # BT-1: Mono-era Mendix 9 (before 9.20)
  echo "toolcheck: $tb is a Mono-era toolset (before 9.20): modeler/$tool.exe and no native launcher. Run: bash ${0:A:h}/mono-shim.sh $tb (bin/mx9.sh does it itself) and use the image e5-mx9-mono (bin/docker/Dockerfile.mx9-mono)" >&2; exit 2
fi
[[ -x $tb/modeler/$tool ]] || { echo "toolcheck: no $tb/modeler/$tool" >&2; exit 2; }
miss=()
[[ -d $tb/modeler/runtemplates/deployment ]] || miss+=(modeler/runtemplates/deployment)
[[ -d $tb/modeler/tools/node/node_modules ]] || miss+=(modeler/tools/node/node_modules)
# GM-1: a runtimelauncher.jar inside the toolset must open as a zip (none inside is fine: only the runtime tarball has one)
if ! command -v ${UPG_PYTHON:-python3} > /dev/null 2>&1; then
  echo "toolcheck: WARNING, no ${UPG_PYTHON:-python3}: the runtimelauncher.jar check is skipped" >&2
elif ! jout=$(${UPG_PYTHON:-python3} -I ${0:A:h}/zipcheck.py --find runtimelauncher.jar $tb 2>&1) && [[ $jout == *"is corrupt:"* ]]; then
  echo "toolcheck: REFUSED, corrupt runtime in $tb: $jout. Delete the folder and its dl tarball and rerun bin/setup-container.sh" >&2; exit 2
fi
(( ${#miss} )) || exit 0
msg="incomplete toolset ${tb}: missing ${(j:, :)miss}. mxbuild would fail late with dojo-web DirectoryNotFoundException (9.x, 10.12) or copyDeploymentArtifacts NoSuchFileException (10.24). Extract mxbuild-<full ver>.tar.gz again into a fresh folder."
v=${${tb:A:t}#mxbuild-}; [[ $v == [0-9]*.[0-9]*.[0-9]*.[0-9]* ]] || v='<full ver>'
msg="$msg Fetch (E6-2): curl -fLO https://cdn.mendix.com/runtime/mxbuild-$v.tar.gz && mkdir <fresh dir> && tar -xzf mxbuild-$v.tar.gz -C <fresh dir> (python3 \$B/mxversion.py <old dir> prints the full version)"
if [[ $tool == mxbuild ]]; then echo "toolcheck: REFUSED, $msg" >&2; exit 2; fi
echo "toolcheck: WARNING, $msg (mx can still run)" >&2; exit 0
