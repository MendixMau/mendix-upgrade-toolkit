#!/bin/zsh
[ -n "${BASH_VERSION:-}" ] && exec zsh "$0" "$@"  # a zsh script: `bash script.sh` re-runs it under zsh (E6-1)
# mx10.sh <ver> <mx|mxbuild> args...: Linux mxbuild 10.x/11.x tool (mx check, mx convert, mxbuild) in an amd64 container.
#   <ver> names $UPG_TOOLS/mxbuild-<ver> (for example 10.24.16). Image: UPG_IMAGE10 (default mig-mx10, bin/docker/Dockerfile.mx10;
#   for a 10.0 to 10.6 default mig-mx10-j11, Dockerfile.mx10-j11: the Gradle 7.6 in mxbuild 10.6 dies on JDK 21 with
#   "Unsupported class file major version 65", and the 10.6 runtime itself refuses anything but Java 11 ("Java 11 is required"),
#   so the OLD app of a 10.6 source never built or started, CHK-1; any other 10.x whose toolset bundles Gradle 7.x, e.g. 10.9, gets the
#   same image, DVS; 10.7 to 10.23 otherwise unchanged).
#   LV-3: an 11.x project set to Java 25 (app setting from 11.14, the default for new apps) builds in mig-mx10-j25 (Dockerfile.mx10
#   with JDK=25); without the image it stops (exit 3) with the docker build command. mx check and convert are not affected.
#   mxbuild: says `mx10.sh: mxbuild image <img>` on stderr first (the pipeline's build stop prints it);
#   refused on an incomplete toolset (toolcheck.sh); --java-home/--java-exe-path and HOME=/tmp are added.
#   11.x on an arm64 host (Docker emulating amd64): the tool is started through a small sh that sets LD_PRELOAD to those of
#   libuuid.so.1, libfreetype.so.6, libfontconfig.so.1 (in /usr/lib/x86_64-linux-gnu) that EXIST in the image (M1: mxbuild
#   11.12.x segfaulted, rc 139, intermittently in mx check / rename-design-properties; with the preload every later call
#   passed). Not applied on amd64 hosts, with UPG_PRELOAD=0, or when UPG_EXTRA already sets LD_PRELOAD; UPG_PRELOAD=1 forces
#   it. UPG_HOST_ARCH replaces `uname -m` (controls). toolcheck.sh --image reports which libs the image has.
#   rc 139 (or "signal: aborted") is retried twice before it counts (NR2-15; UPG_RETRY_CRASH=0 turns it off, output then shows when the
#   call ends). Paths: any absolute path under UPG_ROOT (default: current folder) works as on the host. See mxrun.sh.
#   Example: UPG_ROOT=~/runs/acme mx10.sh 10.24.16 mx check ~/runs/acme/app/App.mpr
#   A bare subcommand is accepted (FM-11): `mx10.sh 11.12.6 check app.mpr` runs `mx check app.mpr` (a first word that is no
#   binary of the toolset, while mx is, gets mx put in front; it is said on stderr).
v=${1:?usage: mx10.sh <ver> <mx|mxbuild> args...}; tool=${2:?}; shift 2
root=${UPG_ROOT:-$PWD}; tools=${UPG_TOOLS:-${root:A}/tools}
if [[ $tool != (mx|mxbuild) && ! -e $tools/mxbuild-$v/modeler/$tool && -x $tools/mxbuild-$v/modeler/mx ]]; then
  echo "mx10.sh: '$tool' is no tool of mxbuild-$v, running: mx $tool ..." >&2; set -- $tool "$@"; tool=mx
fi
[[ -x $tools/mxbuild-$v/modeler/$tool ]] || { echo "mx10.sh: no $tools/mxbuild-$v/modeler/$tool" >&2; exit 2; }
tb=$tools/mxbuild-$v; tb=${tb:A}  # toolset may be a symlink to a shared folder: mount its real path
${0:A:h}/toolcheck.sh "$tb" "$tool" || exit 2   # E4-20 / E5b-1: refuse an incomplete toolset before mxbuild runs
if [[ $tool == mxbuild ]]; then  # E4-4: the container JDK and a writable HOME, unless the caller set them
  [[ " $* " == *" --java-home="* ]] || set -- --java-home=/opt/java/openjdk --java-exe-path=/opt/java/openjdk/bin/java "$@"
  [[ " ${UPG_EXTRA:-} " == *"HOME="* ]] || export UPG_EXTRA="${UPG_EXTRA:-} -e HOME=/tmp"
fi
run=($tb/modeler/$tool)
arch=${UPG_HOST_ARCH:-$(uname -m)}
if [[ $v == 11.* && ${UPG_PRELOAD:-} != 0 && " ${UPG_EXTRA:-} " != *"LD_PRELOAD="* && ( $arch == (arm64|aarch64) || ${UPG_PRELOAD:-} == 1 ) ]]; then
  run=(sh -c 'p=; for l in libuuid.so.1 libfreetype.so.6 libfontconfig.so.1; do [ -e /usr/lib/x86_64-linux-gnu/$l ] && p="$p:/usr/lib/x86_64-linux-gnu/$l"; done; [ -n "$p" ] && export LD_PRELOAD=${p#:}; exec "$@"' sh $run)  # M1
fi
export UPG_RETRY_CRASH=${UPG_RETRY_CRASH:-2}
img=${UPG_IMAGE10:-mig-mx10}
if [[ -z ${UPG_IMAGE10:-} && $v == 10.* ]]; then  # CHK-1: mxbuild 10.6 (Gradle 7.6) and its runtime want JDK 11
  m=${v#10.}; m=${m%%.*}
  [[ $m -le 6 ]] && img=mig-mx10-j11
  [[ -n $(print -l $tb/modeler/tools/gradle/lib/gradle-wrapper-shared-7.*(N)) ]] && img=mig-mx10-j11  # DVS: 10.9 bundles Gradle 7.6.3 too (dies on JDK 21)
fi
if [[ $tool == mxbuild && -z ${UPG_IMAGE10:-} && $img == mig-mx10 ]]; then  # LV-3: an 11.x project set to Java 25 builds on JDK 25 (javac 21: "release version 25 not supported")
  for a in "$@"; do [[ $a == *.mpr ]] || continue
    jv=$(python3 ${0:A:h}/javaversion.py "$a" 2> /dev/null)
    if [[ $jv == <-> && $jv -gt 21 ]]; then
      img=mig-mx10-j$jv; echo "mx10.sh: the project sets Java $jv: mxbuild image $img" >&2
      if [[ -z ${UPG_DRYRUN:-} ]] && ! docker image inspect $img > /dev/null 2>&1; then
        dk=${0:A:h}/docker  # "ERROR" is what the pipeline's stop lists from the log
        echo "mx10.sh: ERROR: the project sets Java $jv and needs the image $img: docker build --platform linux/amd64 --network host --build-arg JDK=$jv -t $img -f ${(qq)dk}/Dockerfile.mx10 ${(qq)dk}" >&2; exit 3
      fi
    fi
    break
  done
fi
[[ $tool == mxbuild ]] && echo "mx10.sh: mxbuild image $img" >&2  # issue 33: a build stop names the image next to its first error line (an inherited UPG_IMAGE10 once built 10.24 on JDK 11)
exec ${0:A:h}/mxrun.sh -v "$tb":"$tb":ro -- $img $run "$@"
