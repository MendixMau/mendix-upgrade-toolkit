#!/usr/bin/env bash
# modroles_control.sh: bin/repair/modroles.py on a fake model (WM1 2026-11-17: Atlas_Core 4's new module roles unmapped,
# every page on an Atlas layout failed "for security reasons"). Prints the script's output; run-controls.sh greps it.
# GH-216: "modroles_control.sh ctx MODEL" runs it on fixtures/models/MODEL.json (a built model, modules Shop and Atlas_Core)
# with a fake mxcli that lists the module roles of that spec as new, so each UNMATCHED role prints its context and VERDICT.
set -euo pipefail
B=$(cd "$(dirname "$0")/../bin" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/app"; : > "$T/app/App.mpr"; : > "$T/original.mpr"
if [ "${1:-}" = ctx ]; then
  python3 "$(dirname "$0")/lib/mkmodel.py" "$(dirname "$0")/fixtures/models/$2.json" "$T/m" > /dev/null
  cp "$T/m/App.mpr" "$T/app/App.mpr"
  git -C "$T/app" init -q; git -C "$T/app" -c user.name=c -c user.email=c@c commit -q --allow-empty -m "step: Atlas_Core 4.1.0 (stepupdate)"
  cat > "$T/mxcli" <<'EOF2'
#!/usr/bin/env bash
mpr=$2 q=$4
roles() { printf '| Qualified Name | Module | Role |\n|---|---|---|\n'; for r in "$@"; do printf '| %s | x | x |\n' "$r"; done; }
case "$q" in
  "show module roles")
    if [[ $mpr == *original.mpr ]]; then roles Shop.Clerk Shop.Admin
    else roles Shop.Clerk Shop.Admin Atlas_Core.Reader Atlas_Core.Designer Atlas_Core.Reviewer Atlas_Core.Auditor Atlas_Core.Clerk; fi ;;
  "show user roles") printf '| Name | Module Roles |\n|---|---|\n| Clerk | 1 |\n| Admin | 2 |\n' ;;
  "describe user role Clerk") echo "  ModuleRoles: (Shop.Clerk)," ;;
  "describe user role Admin") echo "  ModuleRoles: (Shop.Admin, Shop.Clerk)," ;;
  "describe app security") echo "Guest User Role: " ;;
esac
EOF2
  chmod +x "$T/mxcli"
  if [ "${3:-}" = strip-rule-roles ]; then  # an access rule in a shape the reader does not know (no AllowedModuleRoles key)
    python3 - "$T/app/App.mpr" <<'PY'
import sqlite3, sys, bson
con = sqlite3.connect(sys.argv[1]); n = 0
for uid, blob in con.execute("select UnitID, Contents from Unit").fetchall():
    d = bson.decode(blob)
    if d.get("$Type") == "DomainModels$DomainModel":
        for e in [x for x in d.get("Entities") or [] if isinstance(x, dict)]:
            for r in e.get("AccessRules") or []:
                if isinstance(r, dict): r.pop("AllowedModuleRoles", None); n += 1
        con.execute("update Unit set Contents=? where UnitID=?", (bson.encode(d), uid))
con.commit(); assert n, "no rule stripped"
PY
  fi
  python3 "$B/repair/modroles.py" "$T/app/App.mpr" --original "$T/original.mpr" --mxcli "$T/mxcli" --mdl "$T/out.mdl"
  [ ! -f "$T/out.mdl" ] || sed 's/^/mdl: /' "$T/out.mdl"
  exit 0
fi
git -C "$T/app" init -q; git -C "$T/app" -c user.name=c -c user.email=c@c commit -q --allow-empty -m "step: Atlas_Core 4.1.0 (stepupdate)"
git -C "$T/app" -c user.name=c -c user.email=c@c commit -q --allow-empty -m "step: Widgets 2.0.0 (stepupdate)"
cat > "$T/mxcli" <<'EOF'
#!/usr/bin/env bash
# fake: -p MPR -c QUERY
mpr=$2 q=$4
roles() { printf '| Qualified Name | Module | Role |\n|---|---|---|\n'; for r in "$@"; do printf '| %s | x | x |\n' "$r"; done; }
case "$q" in
  "show module roles")
    if [[ $mpr == *original.mpr ]]; then roles Administration.Administrator Administration.User Legacy.Viewer
    else roles Administration.Administrator Administration.User Legacy.Viewer Atlas_Core.Administrator Atlas_Core.User \
         Atlas_Core.Designer Widgets.Reader Other.User; fi ;;
  "show user roles") printf '| Name | Module Roles |\n|---|---|\n| Administrator | 2 |\n| User | 1 |\n| Anonymous | 1 |\n' ;;
  "describe user role Administrator") echo "  ModuleRoles: (Administration.Administrator, Administration.User)," ;;
  "describe user role User") echo "  ModuleRoles: (Administration.User)," ;;
  "describe user role Anonymous") echo "  ModuleRoles: (Administration.User)," ;;
  "describe app security") echo "Guest User Role: Anonymous" ;;
esac
EOF
chmod +x "$T/mxcli"
python3 "$B/repair/modroles.py" "$T/app/App.mpr" --original "$T/original.mpr" --mdl "$T/out.mdl" --mxcli "$T/mxcli"
[ ! -f "$T/out.mdl" ] || sed 's/^/mdl: /' "$T/out.mdl"
