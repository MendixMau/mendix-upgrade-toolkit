#!/usr/bin/env bash
# reuse_baseline_control.sh DIR CASE: rung 2's before-picked pass from rung 1's after-pass (backlog 146), on a fake run folder.
# Rung 1 (DIR/<case>) has journeys/ and e2e-after/ (stamped); rung 2 (DIR/<case>/rung2) has its own journeys/. Prints the
# script's output, its exit, and the seeded summary's reused ids, walked count, journey set check and copied screenshots.
#   all       every journey the same: exit 0, all reused
#   changed   one first-pass journey changed: exit 1, the rest reused, that one walked
#   invalid   one journey INVALID in rung 1: exit 1, walked again
#   data      a journey that needs data changed: exit 3, nothing reused
#   mda       the old app is another .mda: exit 3
#   seed      rung 2 seeded from another database: exit 3
#   nostamp   rung 1's after-pass has no stamp: exit 3
#   compare   as all, then rung 2's new app is compared with the seeded baseline (run_journeys --rejudge): the set pins, effects pair
set -u
T=$1; C=$2; here=$(cd "$(dirname "$0")" && pwd); B=$here/../bin
R=$T/$C; rm -rf "$R"; mkdir -p "$R"
jf() { # jf GEN ROLE ID [needs] [extra]
  mkdir -p "$1/journeys/$2"
  local n=""; [ "${4:-}" != needs ] || n=', "_path_needs": ["a row in a list"]'
  printf '{"id": "%s", "role": "%s", "steps": [{"open": "/p/%s"%s}]%s}\n' "$3" "$2" "$3" "${5:-}" "$n" > "$1/journeys/$2/$3.journey.json"
}
for g in "$R/journeys" "$R/rung2/journeys"; do
  jf "$g" User a-User; jf "$g" User b-User; jf "$g" Admin c-Admin; jf "$g" Admin d-Admin needs
done
printf 'new app bytes\n' > "$R/new-11.mda"
A=$R/e2e-after/after; mkdir -p "$A/shots-User" "$A/shots-Admin~data"
cat > "$A/summary.json" <<'J'
{"label": "after", "port": 8680, "data_backend": "postgres", "roles": {"User": {"login": "PASS"}},
 "screens": {"PASS": 3}, "journeys": {
 "a-User": {"role": "User", "verdict": "PASS", "effects": [{"n": 1, "changed": {"Mod.A": 1}}], "compare": "PASS", "screen": "PASS"},
 "b-User": {"role": "User", "verdict": "FAIL", "compare": "REGRESSION"},
 "c-Admin": {"role": "Admin", "verdict": "PASS"},
 "d-Admin": {"role": "Admin", "verdict": "PASS"}}}
J
for s in shots-User/a-User-step1.png shots-User/b-User-step1.png shots-User/x-User-step1.png "shots-Admin~data/d-Admin-step2.png"; do printf png > "$A/$s"; done
seed=upg_run_frozen; mda=$R/new-11.mda
case $C in
  changed) jf "$R/rung2/journeys" User b-User "" ', "click": "#save"' ;;
  invalid) python3 - "$A/summary.json" <<'P'
import json, sys
p = sys.argv[1]; s = json.load(open(p)); s["journeys"]["c-Admin"] = {"role": "Admin", "verdict": "INVALID", "why": "runner did not run"}
json.dump(s, open(p, "w"))
P
  ;;
  data) jf "$R/rung2/journeys" Admin d-Admin needs ', "click": "#go"' ;;
  mda) printf 'rebuilt by heal\n' > "$R/other.mda"; mda=$R/other.mda ;;
  seed) seed=upg_other_frozen ;;
esac
cmpcase=0; [ "$C" != compare ] || cmpcase=1
[ "$C" = nostamp ] || python3 "$B/reuse_baseline.py" stamp "$R/e2e-after" --mda "$R/new-11.mda" --seed upg_run_frozen > /dev/null
rc=0; python3 "$B/reuse_baseline.py" seed "$R/e2e-after" "$R/rung2/journeys" "$R/rung2/e2e-before-picked" --mda "$mda" --seed "$seed" || rc=$?
echo "exit: $rc"
S=$R/rung2/e2e-before-picked/before-picked/summary.json
if [ -f "$S" ]; then
  python3 - "$S" "$R/rung2/journeys" "$B" <<'P'
import json, sys
sys.path.insert(0, sys.argv[3]); import run_journeys as rj
s = json.load(open(sys.argv[1]))
print("reused:", " ".join(f"{k}={v['verdict']}" for k, v in sorted(s["journeys"].items())))
print("stripped:", "yes" if not any(k in v for v in s["journeys"].values() for k in ("compare", "screen")) and "screens" not in s else "no")
print("set:", "this rung" if s["journey_set"] == rj.journey_set(sys.argv[2]) else "other")
print("label:", s["label"], "walk", s["reused_from"]["walk"])
P
  echo "shots: $(cd "$(dirname "$S")" && find . -name '*.png' | sort | tr '\n' ' ')"
fi
if [ "$cmpcase" = 1 ]; then
  N=$R/rung2/e2e-after/after; mkdir -p "$N"
  python3 - "$R/rung2/journeys" "$B" "$N/summary.json" <<'P'
import json, sys
sys.path.insert(0, sys.argv[2]); import run_journeys as rj
j = {k: {"role": k.split("-")[1], "verdict": "PASS", "effects": [{"n": 1, "changed": {"Mod.A": 1}}]} for k in ("a-User", "b-User", "c-Admin", "d-Admin")}
json.dump({"label": "after", "journey_set": rj.journey_set(sys.argv[1]), "roles": {}, "journeys": j}, open(sys.argv[3], "w"))
P
  python3 "$B/run_journeys.py" "$R/rung2/journeys" --label after --work "$R/rung2/e2e-after" --compare "$R/rung2/e2e-before-picked" --rejudge --no-actions control 2>&1; echo "rejudge exit: $?"
fi
