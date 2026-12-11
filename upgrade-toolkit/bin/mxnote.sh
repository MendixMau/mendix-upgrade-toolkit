#!/bin/bash
# mxnote.sh: the ONE writer of the Studio Pro version note (git note under refs/notes/mx_metadata) on a commit of the app repo,
# plus the handover check and the push. Issue #212 / backlog #157: the Mendix portal reads each commit's Studio Pro version from
# that note; a commit made outside Studio Pro has none, and the portal refuses to build the pushed branch.
#
#   mxnote.sh write    --app DIR [--rev REV] [--version V]     note on REV (default HEAD); V default = the project's own version
#   mxnote.sh check    --app DIR [--base REV]                  every commit after the base has a usable note; exit 1 lists the rest
#   mxnote.sh backfill --app DIR --source V --target V [--base REV] [--convert REV]   write the missing notes
#   mxnote.sh push     --app DIR [--remote origin] [--branch B]   check, then push the branch AND refs/notes/mx_metadata
#
# The note, as the reporter of issue #212 gave it (one JSON object, one line):
#   {"BranchName":"<branch>","ModelerVersion":"<version>","ModelChanges":[],"RelatedStories":[],"SolutionVersion":"",
#    "MPRFormatVersion":"Version2","HasModelerVersion":true}
# Only these keys are written. They come from the issue, NOT from a Mendix document and not from a Team Server push of this
# toolkit; nothing else is added. ModelerVersion: the project's version at commit time (bin/mxversion.py of the app), so a commit
# before the convert carries the source version and the convert commit and every later one the target. Mendix 11 writes the plain
# version (three parts, the issue's 11.12.8): a version of major 11 or later is cut to its first three parts; Mendix 10 and
# older keep all four (10.24.24.119653). A project whose version cannot be read gets NO note and a message (never a guess).
# Base: the newest commit whose subject is "original" or starts "original:" / "rung start" (the run-start marker the pipeline
# makes; bin/changelog.py reads the same), else the root commit (--base overrides). The base itself needs no note.
# Convert commit (backfill): the first commit after the base with the trailer `Upgrade-Change: convert ...`; commits before it
# get --source, it and the later ones --target. No convert commit found: every missing note gets --source.
# Exit: 0 done / all notes present, 1 check found missing notes (or push refused for that), 2 input or git error.
# Producers: upgrade-pipeline.sh commit_app, stepupdate.sh commits, appcommit.sh (write, after each commit); the gate step runs
# check; the owner runs push. Consumer: Team Server / the Mendix portal.
set -u
REF=mx_metadata
here=$(cd "$(dirname "$0")" && pwd)
die() { echo "mxnote: $*" >&2; exit 2; }
cmd=${1:-}; [ $# -gt 0 ] && shift
app=.; rev=HEAD; ver=""; base=""; src=""; tgt=""; conv=""; remote=origin; branch=""
while [ $# -gt 0 ]; do
  case "$1" in
    --app) [ $# -ge 2 ] || die "--app needs a folder"; app=$2; shift 2;;
    --rev) [ $# -ge 2 ] || die "--rev needs a commit"; rev=$2; shift 2;;
    --version) [ $# -ge 2 ] || die "--version needs a version"; ver=$2; shift 2;;
    --base) [ $# -ge 2 ] || die "--base needs a commit"; base=$2; shift 2;;
    --source) [ $# -ge 2 ] || die "--source needs a version"; src=$2; shift 2;;
    --target) [ $# -ge 2 ] || die "--target needs a version"; tgt=$2; shift 2;;
    --convert) [ $# -ge 2 ] || die "--convert needs a commit"; conv=$2; shift 2;;
    --remote) [ $# -ge 2 ] || die "--remote needs a name"; remote=$2; shift 2;;
    --branch) [ $# -ge 2 ] || die "--branch needs a name"; branch=$2; shift 2;;
    -h|--help) awk 'NR>1{if(!/^#/)exit; print}' "$0"; exit 0;;
    *) die "unknown argument '$1'";;
  esac
done
g() { git -C "$app" "$@"; }
gn() { g -c "user.name=${GIT_AUTHOR_NAME:-upgrade-toolkit}" -c "user.email=${GIT_AUTHOR_EMAIL:-upgrade-toolkit@localhost}" "$@"; }
g rev-parse --git-dir > /dev/null 2>&1 || die "$app is not a git repository"

norm() { # the version as the note carries it: major 11 and later plain (three parts), older all parts
  local v=$1 major=${1%%.*}
  case $major in ''|*[!0-9]*) printf '%s' "$v"; return;; esac
  # LV-4: a pre-release keeps its tag (11.18.0-rc.5, not the 11.18.0-rc a cut on dots gave; what Studio Pro writes for an RC is unproven)
  case $v in *-rc.*) printf '%s' "$v"; return;; esac
  if [ "$major" -ge 11 ]; then printf '%s' "$v" | cut -d. -f1-3; else printf '%s' "$v"; fi
}
json() { # json VERSION: the note body
  python3 -c 'import json, sys; print(json.dumps({"BranchName": sys.argv[1], "ModelerVersion": sys.argv[2], "ModelChanges": [], "RelatedStories": [], "SolutionVersion": "", "MPRFormatVersion": "Version2", "HasModelerVersion": True}, separators=(",", ":")))' \
    "$(g symbolic-ref --short -q HEAD || true)" "$1"
}
put() { # put REV VERSION: write (or replace) the note
  local full; full=$(g rev-parse --verify -q "$1^{commit}") || die "no such commit: $1"
  gn notes --ref=$REF add -f -m "$(json "$(norm "$2")")" "$full" > /dev/null 2>&1 || die "git notes failed on $1"
}
usable() { # usable REV: the commit has a note that is a JSON object with a non-empty ModelerVersion
  g notes --ref=$REF show "$1" 2> /dev/null | python3 -c 'import json, sys
try: d = json.load(sys.stdin); sys.exit(0 if isinstance(d, dict) and isinstance(d.get("ModelerVersion"), str) and d["ModelerVersion"] != "" else 1)
except Exception: sys.exit(1)'
}
find_base() {
  [ -z "$base" ] || { g rev-parse --verify -q "$base^{commit}" || die "--base $base is not a commit"; return; }
  local h s r=""
  while read -r h s; do
    case $s in original|original:*|"rung start"*) r=$h; break;; esac
  done < <(g log --format='%H %s' 2> /dev/null)
  [ -n "$r" ] || r=$(g rev-list --max-parents=0 HEAD | tail -n 1)
  printf '%s' "$r"
}
missing() { # missing BASE: commits after BASE with no usable note, oldest first
  local c; for c in $(g rev-list --reverse "$1..HEAD"); do usable "$c" || echo "$c"; done
}

case $cmd in
  write)
    if [ -z "$ver" ]; then
      ver=$(python3 "$here/mxversion.py" "$app" 2> /dev/null) || ver=""
      [ -n "$ver" ] || { echo "mxnote: no Studio Pro version found in $app: NO note written on $rev (handover check will list it)" >&2; exit 0; }
    fi
    put "$rev" "$ver"; echo "mxnote: note on $(g rev-parse --short "$rev") ModelerVersion $(norm "$ver")";;
  check)
    b=$(find_base) || exit 2
    total=$(g rev-list --count "$b..HEAD"); n=0
    for c in $(missing "$b"); do n=$((n+1)); echo "MISSING $(g log -1 --format='%h %s' "$c")"; done
    echo "handover: $total commit(s) after the base $(g rev-parse --short "$b"), $n without a usable $REF note"
    if [ "$n" -gt 0 ]; then
      echo "  fix: bash $here/mxnote.sh backfill --app $app --source <version before the convert> --target <target version>"
      exit 1
    fi;;
  backfill)
    [ -n "$src" ] || die "backfill needs --source (the version before the convert)"
    b=$(find_base) || exit 2
    if [ -z "$conv" ]; then
      conv=$(g log --reverse --format=%H --grep='^Upgrade-Change: convert ' "$b..HEAD" | head -n 1)
    else conv=$(g rev-parse --verify -q "$conv^{commit}") || die "--convert $conv is not a commit"; fi
    [ -z "$conv" ] || [ -n "$tgt" ] || die "backfill needs --target (a convert commit exists)"
    list=$(missing "$b"); n=0; seen=0
    for c in $(g rev-list --reverse "$b..HEAD"); do
      [ "$c" != "$conv" ] || seen=1
      case " $(echo $list) " in *" $c "*) ;; *) continue;; esac
      if [ "$seen" = 1 ]; then put "$c" "$tgt"; else put "$c" "$src"; fi; n=$((n+1))
    done
    echo "mxnote: backfilled $n note(s) (source ${src}${tgt:+, target $tgt}${conv:+, convert commit $(g rev-parse --short "$conv")})";;
  push)
    b=$(find_base) || exit 2
    if [ -n "$(missing "$b")" ]; then
      echo "mxnote: push refused: commits after the base have no $REF note (the portal would refuse the branch). Run: mxnote.sh check --app $app" >&2; exit 1
    fi
    [ -n "$branch" ] || branch=$(g symbolic-ref --short -q HEAD) || die "detached HEAD: name the branch with --branch"
    # The remote may already hold notes (Studio Pro writes them): fetch them aside and merge, else the push is not a fast-forward.
    if g fetch -q "$remote" "+refs/notes/$REF:refs/notes/$REF-remote" > /dev/null 2>&1; then
      gn notes --ref=$REF merge -s ours "refs/notes/$REF-remote" > /dev/null 2>&1 || { g update-ref -d "refs/notes/$REF-remote"; die "merge of the remote refs/notes/$REF failed"; }
      g update-ref -d "refs/notes/$REF-remote"
    fi
    g push --atomic "$remote" "$branch" "refs/notes/$REF:refs/notes/$REF" || die "git push of $branch and refs/notes/$REF failed (never forced; nothing was half-pushed)"
    echo "mxnote: pushed $branch and refs/notes/$REF to $remote";;
  *) die "usage: mxnote.sh write|check|backfill|push --app DIR ... (-h for the rest)";;
esac
