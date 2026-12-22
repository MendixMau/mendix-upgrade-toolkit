#!/usr/bin/env bash
# pwfind.sh: the Chromium the installed Playwright can really launch on this machine. Used by bin/cloud/setup.sh and
# bin/setup-container.sh (step playwright, cloud image) instead of assuming that a preinstalled browser is the right one.
# Why (T3, 11.18 field run): the cloud image held chromium-1243, Playwright 1.56.1 looks for 1194, setup skipped the
# download, said done, and the first walk would have found no browser. The download hosts answered 403 at the proxy.
#
#   pwfind.sh [DIR]       DIR holds node_modules/playwright (default ~/mendix-playwright). Prints "default" when a plain launch
#                         works (the pinned build), else the path to export as PW_EXECUTABLE. Exit 0; 1 when nothing launches
#                         (what was tried goes to stderr).
#   pwfind.sh --env FILE [DIR]   the same, and keeps the answer in FILE (env.sh) as `export PW_EXECUTABLE=...`; "default" and a
#                         line already there that works change nothing.
#   pwfind.sh --check FILE [DIR] exit 0 when what FILE says (its PW_EXECUTABLE, else the default) launches; prints nothing.
#
# Order: PW_EXECUTABLE of the shell, then the one in FILE (a person's choice comes first), the pinned build, then the browsers
# already installed: ${UPG_PW_OPT:-/opt/pw-browsers}, $PLAYWRIGHT_BROWSERS_PATH, the Playwright cache (newest build first),
# then chromium / google-chrome on PATH. Nothing is downloaded. Playwright guarantees only its pinned build, so a candidate
# counts only after it launched, opened a page and ran a script (UPG_PW_PROBE_SECS, 60 each).
set -u
B=$(cd "$(dirname "$0")" && pwd)
mode=find; file=""
case "${1:-}" in
  --env|--check) mode=${1#--}; file=${2:?usage: pwfind.sh $1 FILE [DIR]}; shift 2 ;;
  -h|--help) sed -n 2,20p "$0"; exit 0 ;;
esac
PWDIR=${1:-$HOME/mendix-playwright}

probe() { # probe EXE|"": launches, opens a page, runs a script
  local out
  out=$(cd "$PWDIR" 2> /dev/null && PW_EXECUTABLE=$1 PWL="$B/pwlaunch.js" bash "$B/bounded.sh" "${UPG_PW_PROBE_SECS:-60}" node -e '
    require("playwright").chromium.launch(require(process.env.PWL).pwLaunchOpts())
      .then(async b => { const p = await b.newPage(); const n = await p.evaluate(() => 6 * 7); await b.close(); console.log("probe " + n); process.exit(0); })
      .catch(e => { console.log(String(e && e.message || e)); process.exit(1); })' 2>&1)
  [ "$(tail -n 1 <<< "$out")" = "probe 42" ] && return 0
  why=$(grep -m1 . <<< "$out" | cut -c1-160)
  return 1
}
in_file() { [ -n "$file" ] && [ -f "$file" ] || return 0; ( unset PW_EXECUTABLE; set +u; . "$file" > /dev/null 2>&1; printf '%s' "${PW_EXECUTABLE:-}" ); }
candidates() {
  local d b
  for d in "${UPG_PW_OPT:-/opt/pw-browsers}" "${PLAYWRIGHT_BROWSERS_PATH:-}" "${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright"; do
    [ -n "$d" ] && [ -d "$d" ] || continue
    # chromium-<rev>/chrome-linux/chrome up to about rev 1200, chrome-linux64/chrome after it
    for b in $(ls -d "$d"/chromium-[0-9]* 2> /dev/null | sed 's/.*-//' | sort -rn); do ls "$d/chromium-$b"/chrome-linux*/chrome 2> /dev/null; done
    [ ! -f "$d/chromium" ] || echo "$d/chromium"
  done
  for b in chromium chromium-browser google-chrome google-chrome-stable; do command -v "$b" 2> /dev/null; done
}

why=""; have=$(in_file)
if [ "$mode" = check ]; then probe "$have"; exit $?; fi
[ -d "$PWDIR/node_modules/playwright" ] || { echo "pwfind: no Playwright module in $PWDIR" >&2; exit 1; }
found=""; tried=""
for own in "${PW_EXECUTABLE:-}" "$have"; do
  [ -n "$own" ] && [ -z "$found" ] || continue
  if probe "$own"; then found=$own; else echo "pwfind: PW_EXECUTABLE=$own does not launch ($why); looking for another" >&2; fi
done
if [ -z "$found" ]; then
  if probe ""; then found=default; else tried="  the build this Playwright pins: $why"; fi
fi
if [ -z "$found" ]; then
  while IFS= read -r c; do
    [ -x "$c" ] || continue
    if probe "$c"; then found=$c; break; fi
    tried="$tried
  $c: $why"
  done < <(candidates | awk '!s[$0]++')
fi
[ -n "$found" ] || { echo "pwfind: no Chromium launches with the Playwright in $PWDIR:
$tried" >&2; exit 1; }
if [ "$mode" = env ] && [ "$found" != "${have:-default}" ]; then
  # one line, replaced and never doubled; "default" removes a line whose browser no longer launches
  { [ ! -f "$file" ] || grep -v '^export PW_EXECUTABLE=' "$file"
    [ "$found" = default ] || printf 'export PW_EXECUTABLE=%q\n' "$found"; } > "$file.pw.$$" && mv "$file.pw.$$" "$file"
fi
echo "$found"
