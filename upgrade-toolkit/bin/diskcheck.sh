#!/usr/bin/env bash
# diskcheck.sh [--need-mb N] [--log FILE] PATH: say plainly when the disk, not the app, is the problem (BT-10).
# Why (batch-templates DOCGEN): the old-app build wrote app/deployment (858 MB) onto a full disk and mxbuild reported
# "An error occurred while creating the deployment package"; the stop read as an app defect and the cause was found by df.
# Exit 0 = enough room and no out-of-space line in the log. Exit 1 = DISK FULL: free MB below --need-mb (default 2000),
# or FILE holds "No space left on device" / ENOSPC. The message names the cause and the fix.
# UPG_FREE_MB replaces the df reading (controls). Called by bin/cloud/upgrade-pipeline.sh before baseline, convert and build,
# and again when a build fails (so a disk-full stop is named as such). Producer of the call: those mandatory steps.
# --pg CONTAINER --copy-of DB (AGO1): before `createdb -T DB <copy>` in the shared Postgres container. The copies live on the
#   container VM's disk (Docker Desktop's disk image), not on the host disk df sees: after about 20 copies (walks, journeys,
#   baselines, restart control; 0.2 to 1.8 GB each) Postgres went into a restart loop ("could not write lock file
#   postmaster.pid: No space left on device"). Free MB in the container's data folder must cover the size of DB plus a margin
#   (--need-mb, default 1024). Exit 1 = PG DISK FULL with the largest databases and the fix; exit 0 = room enough.
#   UPG_PG_FREE_MB / UPG_PG_DB_MB replace the two readings (controls). A reading that fails (no container) passes: the createdb
#   itself then says what is wrong.
need=""; log=""; path=""; pg=""; tmpl=""
while [ $# -gt 0 ]; do
  case "$1" in --need-mb) need=${2:-}; shift 2 ;; --log) log=${2:-}; shift 2 ;; --pg) pg=${2:-}; shift 2 ;; --copy-of) tmpl=${2:-}; shift 2 ;; *) path=$1; shift ;; esac
done
if [ -n "$pg" ]; then
  [ -n "$tmpl" ] || { echo "usage: diskcheck.sh --pg CONTAINER --copy-of DB [--need-mb N]" >&2; exit 2; }
  data=/var/lib/postgresql/data
  free=${UPG_PG_FREE_MB:-$(docker exec "$pg" df -Pm "$data" 2> /dev/null | awk 'NR==2{print $4}')}
  size=${UPG_PG_DB_MB:-$(docker exec "$pg" psql -U mendix -tAc "SELECT pg_database_size('$tmpl')/1048576" 2> /dev/null | tr -d ' ')}
  case "$free$size" in '' | *[!0-9]*) echo "disk unknown: could not read the free space of $pg or the size of $tmpl"; exit 0 ;; esac
  want=$((size + ${need:-1024}))
  if [ "$free" -lt "$want" ]; then
    echo "PG DISK FULL: only ${free} MB are free in the Postgres container $pg ($data), a copy of $tmpl (${size} MB) needs about ${want} MB. This is the container VM's disk, not the app and not the host disk: Postgres stops with \"No space left on device\" (postmaster.pid) when it runs out."
    if [ -z "${UPG_PG_FREE_MB:-}" ]; then
      echo "Largest databases in $pg (MB):"
      docker exec "$pg" psql -U mendix -tAc "SELECT datname || ' ' || pg_database_size(datname)/1048576 FROM pg_database WHERE NOT datistemplate ORDER BY pg_database_size(datname) DESC LIMIT 10" 2> /dev/null | sed 's/^/  /'
    fi
    echo "Fix: drop the copies of finished runs and the walk, journey and probe copies this run marked used (work/db-ledger.txt; never a *_frozen baseline): docker exec $pg dropdb -U mendix <name>; or give the container VM a larger disk (Docker Desktop: Settings > Resources > Disk usage limit; colima: --disk). Then rerun the same command."
    exit 1
  fi
  echo "pg disk ok: ${free} MB free in $pg, copy of $tmpl needs about ${want} MB"
  exit 0
fi
need=${need:-2000}
[ -n "$path" ] || { echo "usage: diskcheck.sh [--need-mb N] [--log FILE] PATH | --pg CONTAINER --copy-of DB [--need-mb N]" >&2; exit 2; }
if [ -n "${UPG_FREE_MB:-}" ]; then free=$UPG_FREE_MB
else free=$(df -Pm "$path" 2> /dev/null | awk 'NR==2{print $4}'); fi
free=${free:-0}
why=""
if [ -n "$log" ] && [ -f "$log" ] && grep -Eiq 'No space left on device|ENOSPC|not enough space on the disk' "$log"; then
  why="the log holds an out-of-space error (No space left on device)"
elif [ "$free" -lt "$need" ]; then
  why="only ${free} MB are free on the disk holding $path, this step needs about ${need} MB"
fi
if [ -n "$why" ]; then
  echo "DISK FULL: $why. This is the host, not the app: a build that fails with \"An error occurred while creating the deployment package\" on a full disk says nothing about the app."
  echo "Fix: free about $((need / 1000 + 1)) GB (finished run folders under work/run/, tools of finished runs, docker system prune, the shipped deployment/ folder of the app), or use a disk with 4 GB or more free per app, then rerun the same command (it resumes at this step)."
  exit 1
fi
echo "disk ok: ${free} MB free"
