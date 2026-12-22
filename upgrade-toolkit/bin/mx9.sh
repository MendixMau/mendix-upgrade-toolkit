#!/bin/zsh
[ -n "${BASH_VERSION:-}" ] && exec zsh "$0" "$@"  # a zsh script: `bash script.sh` re-runs it under zsh (E6-1)
# mx9.sh <ver> <mx|mxbuild> args...: Linux mxbuild 9.x tool in an amd64 container with JDK 11 (what a 9.24 app needs).
#   <ver> names $UPG_TOOLS/mxbuild-<ver> (for example 9.24.32). Image: UPG_IMAGE9 (default e5-mx9, bin/docker/Dockerfile.mx9;
#   e5-mx9-mono, Dockerfile.mx9-mono, for a Mono-era toolset before 9.20: bin/mono-shim.sh writes its launchers, BT-1).
#   Paths, toolset check and mxbuild defaults as in mx10.sh / mxrun.sh.
#   AGO1: mxbuild of a project set to Java 17 or 21 (Settings JavaVersion, read by javaversion.py from the .mpr argument) runs in
#   e5-mx9-j<N> (Dockerfile.mx9 with --build-arg JDK=<N>): on JDK 11 it failed with "error: release version 21 not supported".
#   Said on stderr; a missing image stops with exit 3 and the docker build line. UPG_IMAGE9 still wins.
v=${1:?usage: mx9.sh <ver> <mx|mxbuild> args...}; tool=${2:?}; shift 2
root=${UPG_ROOT:-$PWD}; tools=${UPG_TOOLS:-${root:A}/tools}
# BT-1: a Mono-era toolset (9.0 to 9.19: modeler/<tool>.exe, no native launcher) gets its mono shim and runs in e5-mx9-mono
if [[ -f $tools/mxbuild-$v/modeler/$tool.exe && ! -e $tools/mxbuild-$v/modeler/$tool ]]; then
  bash ${0:A:h}/mono-shim.sh $tools/mxbuild-$v >&2 || exit 2
fi
[[ -x $tools/mxbuild-$v/modeler/$tool ]] || { echo "mx9.sh: no $tools/mxbuild-$v/modeler/$tool" >&2; exit 2; }
img=${UPG_IMAGE9:-e5-mx9}
if grep -qs mono-shim $tools/mxbuild-$v/modeler/$tool; then
  img=${UPG_IMAGE9:-e5-mx9-mono}
  if [[ -z $UPG_DRYRUN ]] && ! docker image inspect $img > /dev/null 2>&1; then
    dk=${0:A:h}/docker  # "ERROR" is what the pipeline's stop lists from the log
    echo "mx9.sh: ERROR: $tools/mxbuild-$v is a Mono-era toolset (before 9.20) and needs the image $img: docker build --platform linux/amd64 --network host -t $img -f ${(qq)dk}/Dockerfile.mx9-mono ${(qq)dk}" >&2; exit 3
  fi
fi
if [[ $tool == mxbuild && -z ${UPG_IMAGE9:-} && $img == e5-mx9 ]]; then  # AGO1: the project's own Java version raises the JDK
  for a in "$@"; do [[ $a == *.mpr ]] || continue
    jv=$(python3 ${0:A:h}/javaversion.py "$a" 2> /dev/null)
    if [[ $jv == <-> && $jv -gt 11 ]]; then
      img=e5-mx9-j$jv; echo "mx9.sh: the project sets Java $jv: mxbuild image $img" >&2
      if [[ -z $UPG_DRYRUN ]] && ! docker image inspect $img > /dev/null 2>&1; then
        dk=${0:A:h}/docker
        echo "mx9.sh: ERROR: the project sets Java $jv and needs the image $img: docker build --platform linux/amd64 --network host --build-arg JDK=$jv -t $img -f ${(qq)dk}/Dockerfile.mx9 ${(qq)dk}" >&2; exit 3
      fi
    fi
    break
  done
fi
tb=$tools/mxbuild-$v; tb=${tb:A}  # toolset may be a symlink to a shared folder: mount its real path
${0:A:h}/toolcheck.sh "$tb" "$tool" || exit 2   # E4-20 / E5b-1: refuse an incomplete toolset before mxbuild runs
if [[ $tool == mxbuild ]]; then  # E4-4: the container JDK and a writable HOME, unless the caller set them
  [[ " $* " == *" --java-home="* ]] || set -- --java-home=/opt/java/openjdk --java-exe-path=/opt/java/openjdk/bin/java "$@"
  [[ " ${UPG_EXTRA:-} " == *"HOME="* ]] || export UPG_EXTRA="${UPG_EXTRA:-} -e HOME=/tmp"
fi
export UPG_RETRY_CRASH=${UPG_RETRY_CRASH:-2}  # NR2-15: rc 139 retry, see mxrun.sh
exec ${0:A:h}/mxrun.sh -v "$tb":"$tb":ro -- $img $tb/modeler/$tool "$@"
