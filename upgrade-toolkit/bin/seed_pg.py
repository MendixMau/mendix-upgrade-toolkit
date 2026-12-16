#!/usr/bin/env python3
"""Seed every persistent entity of a Mendix app on PostgreSQL with N synthetic objects, plus association pairs.

Generic: driven only by the runtime's own mapping tables (mendixsystem$entity, $attribute, $association,
$entityidentifier). No model access needed. Purpose: give a data-survival upgrade test something to survive.
Values are synthetic ("s<short>x<seq>", unique per entity even across specializations that share a unique
column such as System.User.Name; 1000+seq, fixed dates). Hashed-string columns stay NULL (valid "empty").

Enumerations (T6R-13): valid enum values are not in the database, they are in the model. With --mpr <App.mpr> an enum
column gets the enumeration's values in turn, row k the k-th (read with mprmodel.py). An enum attribute with a unique
validation rule (a master table with one row per value) takes each value once across the entity and its specializations, and
never a value a row already holds (read from the database first),
so such an entity gets at most as many rows as the enumeration has values, listed on stderr (TCL-6: every row got the
FIRST value, "duplicate key value violates unique constraint", and the baseline seed stopped). Without --mpr, or for an enum attribute the model does not
name, the column stays NULL and the summary says how many and which, so an empty enum is never silent (a NULL status
emptied the T6R DepartmentManager dashboard; batch 1 and T6R both needed a hand-written enumfill.py).
FileDocuments (T6R-13): a seeded FileDocument row has no file in the runtime's file store; a page that shows it throws
FileNotFoundInStorageException (T6R DepartmentManager home, fixed by hand with "delete department images"). Objects of
System.FileDocument and every specialization (System.Image, ...) are therefore NOT seeded by default and are named in
the summary; --with-filedocuments seeds them anyway (rows with hascontents=false), for a test that needs the rows.

Integers and parsed strings (issue #251, AGO1): an Integer column gets a small value, 1..100 (it was 1000+seq: a queue
config's thread priority got 1102 and after-startup threw "Thread priority (1102) must be <= 10", so the old app did not
start); an Integer or Long attribute whose name carries a hint gets that hint's range (INT_HINTS: *priority* 1..10, *percent*
1..100, *month* 1..12, *weekday*/*dayofweek* 1..7, *hour* 1..23, *minute*/*second* 1..59). With --mpr, a String attribute
the model reads as a number (an expression parseInteger/parseDecimal/parseLong/parseFloat($x/.../<Attr>) anywhere in the
model) gets digits instead of "s<short>x<seq>" (pages threw "Not parsable to Decimal"); matched by attribute name, listed
on stderr. Autonumber and other Long columns keep their unique values. Singletons (one config row) are BACKLOG 79 / MC-14.

Run it with the app STOPPED (the runtime caches id sequences), then start the app again.

  seed_pg.py --psql "docker exec -i mig-pg psql -U mendix -d mydb" [--mpr app/App.mpr] [--per-entity 3] [--skip-module M]
             [--seed-module M] [--per-entity-override Module.Entity=N] [--seed-singletons] [--seed-system] [--with-filedocuments] [--dry-run]

Never seeded unless asked (N3-7, T7-9, T7R-3, T6-3: junk rows broke the baseline start or the old app's admin login):
 - System module objects and associations (Language, UserRole, Session, ChangeHash, TaskQueueToken ...: the runtime
   owns them; a seeded System.Language made the old app fail to start). --skip-module ADDS to this; --seed-system lifts it.
 - singletons: an entity whose own table holds exactly 1 row when the seed runs (run it after the first start), such
   as a configuration object read with "retrieve first"; seeding more made the admin login fail with "multiple
   instances". Listed on stderr as "singleton: ...". Specializations of System entities (Account, images) are never
   singletons: a fresh app holds exactly one admin Account. --seed-singletons lifts it.
 - SSO configuration modules (CONFIG_MODULES: SAML20, OIDC): their after-startup flows read and migrate their own config
   rows, and a synthetic row with a NULL boolean stopped the old app's start (TCL-7: SAML20 3.6.5
   MigrateIDPEncrptionSetting, "No connecting flow found ... gateway value: null"). Listed on stderr; --seed-module M
   (repeatable) seeds one anyway.
 --per-entity-override Module.Entity=N (repeatable) sets the count for one entity and wins over both rules.

Mendix object id = (short_id << 48) | sequence; object_sequence is the NEXT id the runtime hands out (inclusive: BT-5, TOUR 9.4: ids 2..6 seeded and object_sequence 6 made the first create collide on id 6), so it is set one past the last seeded id.
A specialization gets one row per inheritance level with the same id; the root table's submetaobjectname = leaf entity.
The mapping is read through pgmap.py (E2E-9: one reader for seeding and the journey data rungs). Association storage
comes from the mapping row, never from the column name alone: a row pgmap cannot place (table and column storage
disagree) is skipped with a warning, not seeded on a guess.
"""
import argparse, os, re, shlex, subprocess, sys, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pgmap


def q(psql, sql):
    r = subprocess.run(shlex.split(psql) + ["-tA", "-F", "\t", "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, text=True)
    if r.returncode: sys.exit(f"psql failed: {r.stderr[:2000]}")
    return [l.split("\t") for l in r.stdout.splitlines() if l]


def lit(v):
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"


def enum_values(mpr):
    """({(Module.Entity, Attribute): [enumeration values]}, {(Module.Entity, Attribute) with a unique rule}) from the model.
    Row k of an entity gets the k-th value, cycling (T6R-13 gave every row the first value: an enum column with a unique
    validation, one row per enum value as in a master table, then failed on "duplicate key value violates unique constraint")."""
    import mprmodel
    m = mprmodel.Model.load(mpr)
    dicts = lambda x: [v for v in (x or []) if isinstance(v, dict)]
    values = {d.qn: [v.get("Name") for v in dicts(d.data.get("Values")) if v.get("Name")] or None
              for d in m.of_type("Enumerations$Enumeration")}
    out, unique = {}, set()
    for d in [x for x in m.docs.values() if x.type == "DomainModels$DomainModel"]:
        for e in dicts(d.data.get("Entities")):
            qn = f"{d.module}.{e.get('Name')}"
            for at in dicts(e.get("Attributes")):
                t = at.get("NewType") or at.get("Type") or {}
                if isinstance(t, dict) and t.get("$Type", "").endswith("EnumerationAttributeType"):
                    out[(qn, at.get("Name"))] = values.get(t.get("Enumeration"))
            for r in dicts(e.get("ValidationRules")):   # the rule sits on the entity and names its attribute Module.Entity.Attr
                if str((r.get("RuleInfo") or {}).get("$Type", "")).endswith("UniqueRuleInfo"):
                    unique.add((qn, str(r.get("Attribute") or "").rsplit(".", 1)[-1]))
    return out, {k for k in unique if out.get(k)}


# (name substring, low, high): first match wins, so the longer names come first (issue #251)
INT_HINTS = [("priority", 1, 10), ("percent", 1, 100), ("weekday", 1, 7), ("dayofweek", 1, 7), ("month", 1, 12),
             ("hour", 1, 23), ("minute", 1, 59), ("second", 1, 59)]
PARSED = re.compile(r"parse(?:Integer|Decimal|Long|Float)\s*\(\s*\$[A-Za-z_]\w*(?:\s*/\s*[A-Za-z_][\w.]*)*\s*/\s*([A-Za-z_]\w*)\s*[,)]")


def int_hint(name):
    low = (name or "").lower()
    return next(((lo, hi) for k, lo, hi in INT_HINTS if k in low), None)


def parsed_attrs(mpr):
    """Attribute names the model reads with parseInteger/parseDecimal/parseLong/parseFloat($x/.../<Attr>) (issue #251)."""
    import mprmodel
    m = mprmodel.Model.load(mpr)
    return {mt.group(1) for d in m.all_docs for t in mprmodel.strings(d.data) if "parse" in t for mt in PARSED.finditer(t)}


# TCL-7: Marketplace configuration modules whose after-startup flows read their own rows; synthetic ones stop the start
CONFIG_MODULES = {"SAML20", "OIDC"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--psql", required=True)
    ap.add_argument("--per-entity", type=int, default=3)
    ap.add_argument("--skip-module", action="append", default=[], help="do not create leaf objects of this module (ancestors still filled); System is always skipped")
    ap.add_argument("--per-entity-override", action="append", default=[], metavar="Module.Entity=N", help="objects for one entity (wins over the skip rules)")
    ap.add_argument("--seed-singletons", action="store_true", help="also seed entities that hold exactly 1 row")
    ap.add_argument("--seed-system", action="store_true", help="also seed System module objects and associations")
    ap.add_argument("--seed-module", action="append", default=[], help=f"seed this configuration module anyway (default skipped: {', '.join(sorted(CONFIG_MODULES))})")
    ap.add_argument("--keep-system-user", action="store_true", default=True)
    ap.add_argument("--mpr", help="the app's .mpr: enum columns get the enumeration's values in turn (else NULL, reported)")
    ap.add_argument("--with-filedocuments", action="store_true", help="also seed FileDocument specializations (rows without files)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg_skip = CONFIG_MODULES - set(a.seed_module)
    skip = set(a.skip_module) | cfg_skip | (set() if a.seed_system else {"System"})
    psql, n = a.psql, a.per_entity
    override = {}
    for o in a.per_entity_override:
        k, _, v = o.rpartition("=")
        if not k or not v.isdigit(): sys.exit(f"--per-entity-override wants Module.Entity=N, got {o!r}")
        override[k] = int(v)

    try:
        ents = pgmap.entities(psql)
        ident = {r[0]: [int(r[1]), int(r[2])] for r in q(psql, 'select id, short_id, object_sequence from "mendixsystem$entityidentifier"')}
        attrs = pgmap.attributes(psql)
        cols = pgmap.columns(psql)
        assocs = pgmap.associations(psql, ents)
    except pgmap.PsqlError as e:
        sys.exit(f"psql failed: {str(e)[:2000]}")

    def chain(eid):  # leaf .. root
        out = []
        while eid and eid in ents:
            out.append(eid); eid = ents[eid]["super"]
        return out

    enums, uenums, parsed = {}, set(), set()
    if a.mpr:
        if not os.path.isfile(a.mpr): sys.exit(f"seed_pg: --mpr {a.mpr}: no such file")
        enums, uenums = enum_values(a.mpr)
        parsed = parsed_attrs(a.mpr)
    enum_null, enum_set, hinted, numstr = set(), set(), set(), set()
    fd_root = next((k for k, e in ents.items() if e["name"] == "System.FileDocument"), None)
    fd_skipped = []
    unknown = sorted(set(override) - {e["name"] for e in ents.values()})
    if unknown: sys.exit(f"--per-entity-override: no such persistent entity: {', '.join(unknown)}")

    def count_for(eid):
        e = ents[eid]
        if e["name"] in override: return override[e["name"]]
        return 0 if e["name"].split(".")[0] in skip else n

    # singletons: entities about to be seeded whose own table holds exactly 1 row (one query, -- rowcounts marks it)
    single = set()
    if not a.seed_singletons:
        cand = [eid for eid, e in ents.items() if eid in ident and e["name"] not in override and count_for(eid)
                and e["table"] in cols and ents[chain(eid)[-1]]["name"].split(".")[0] != "System"]  # users, files: never
        if cand:
            sql = "-- rowcounts\n" + "\nunion all\n".join(f'select {lit(eid)}, count(*) from "{ents[eid]["table"]}"' for eid in cand) + ";"
            single = {r[0] for r in q(psql, sql) if r[0] in cand and r[1] == "1"}
        for eid in sorted(single, key=lambda x: ents[x]["name"]):
            print(f"singleton: {ents[eid]['name']} holds 1 row: not seeded (--seed-singletons or --per-entity-override to seed it)", file=sys.stderr)

    def val(typ, length, seq, col, short=0, name=None):
        h = int_hint(name) if typ in (3, 4) else None
        if h: return h[0] + seq % (h[1] - h[0] + 1)          # a range the name implies (issue #251: priority 1102 > 10)
        if typ == 0: return 1000 + seq                       # autonumber
        if typ == 3: return 1 + seq % 100                    # integer: small (distinct within a 100-object batch)
        if typ == 4: return 100000 + seq                     # long
        if typ == 5: return f"{seq}.25"                       # decimal
        if typ == 10:                                         # boolean; never make a synthetic user anonymous (runtimes clean those up at startup)
            return "false" if col in ("isanonymous", "blocked", "webserviceuser") else ("true" if seq % 2 else "false")
        if typ == 20: return f"2025-01-{1 + seq % 28:02d} 10:00:00"
        if typ == 30:
            if "password" in col: return None                 # hashed strings: leave empty
            if col == "__uuid__": return str(uuid.uuid4())    # file UUIDs must be unique across ALL FileDocument specializations
            if name in parsed: s = str(seq); return s[-length:] if length and len(s) > length else s   # parsed as a number (issue #251)
            s = f"s{short}x{seq}"                              # unique across entities (two User specializations both had "s2")
            return s[-length:] if length and len(s) > length else s
        return None                                           # 40 enum: set from --mpr in the row loop; 50 binary: NULL

    # a unique enum column takes each value once, across every specialization that shares its table, and never a value a row
    # already holds (the app's first start may have made some): the values left cap the entity (3 values seed 3 rows, not 5)
    ufree, ucapped, utab = {}, [], {}
    for eid, e in ents.items():
        for name, col, typ, _ in attrs.get(eid, []):
            if typ == 40 and (e["name"], name) in uenums and col in cols.get(e["table"], ()): utab[(e["name"], name)] = (e["table"], col)
    if utab:
        sql = "-- enumvalues\n" + "\nunion all\n".join(f'select {lit(k[0])}, {lit(k[1])}, "{c}" from "{t}" where "{c}" is not null'
                                                        for k, (t, c) in sorted(utab.items())) + ";"
        held = {}
        for r in q(psql, sql): held.setdefault((r[0], r[1]), set()).add(r[2])
        ufree = {k: [v for v in enums[k] if v not in held.get(k, ())] for k in utab}
    stmts, created, seq_by_leaf = [], {}, {}
    for eid, e in ents.items():
        cnt = count_for(eid) if e["name"] in override or eid not in single else 0
        if not cnt or eid not in ident: continue
        if fd_root and fd_root in chain(eid) and not a.with_filedocuments:
            fd_skipped.append(e["name"]); continue
        ucols = [(ents[lv]["name"], name) for lv in chain(eid) for name, _, _, _ in attrs.get(lv, []) if (ents[lv]["name"], name) in ufree]
        if ucols:
            left = min(len(ufree[c]) for c in ucols)
            if left < cnt:
                ucapped.append(f'{e["name"]} {left} of {cnt} ({", ".join(".".join(c) for c in ucols)})'); cnt = left
            if not cnt: continue
        short, seq0 = ident[eid]
        ids = []
        for k in range(cnt):
            seq = seq0 + 1 + k
            oid = (short << 48) | seq
            ids.append(oid)
            levels = list(reversed(chain(eid)))                # root first (FKs point upwards)
            for lv in levels:
                t = ents[lv]["table"]
                row = {"id": oid}
                if lv == levels[0] and "submetaobjectname" in cols.get(t, ()): row["submetaobjectname"] = e["name"]
                for name, col, typ, length in attrs.get(lv, []):
                    if col in cols.get(t, ()) and col not in ("id", "submetaobjectname"):  # System.User/FileDocument expose submetaobjectname as an attribute; never overwrite it
                        v = val(typ, length, seq, col, short, name)
                        if typ in (3, 4) and int_hint(name): hinted.add(f'{ents[lv]["name"]}.{name}')
                        if typ == 30 and name in parsed and v is not None: numstr.add(f'{ents[lv]["name"]}.{name}')
                        if typ == 40:
                            key = (ents[lv]["name"], name); v = enums.get(key)
                            if v and key in ufree: v = ufree[key][k]               # the next free value of a unique column
                            elif v: v = v[k % len(v)]                               # row k gets the k-th value, cycling
                            (enum_null if v is None else enum_set).add(f'{ents[lv]["name"]}.{name}')
                        if v is not None: row[col] = v
                if t == "system$filedocument":
                    row.update({k2: v2 for k2, v2 in {"hascontents": "false", "size": -1, "deleteafterdownload": "false"}.items() if k2 in cols.get(t, ())})
                stmts.append(f'INSERT INTO "{t}" ({", ".join(chr(34) + c + chr(34) for c in row)}) VALUES ({", ".join(lit(v) for v in row.values())});')
        created[eid] = ids
        for c in ucols: ufree[c] = ufree[c][cnt:]
        stmts.append(f'UPDATE "mendixsystem$entityidentifier" SET object_sequence = {seq0 + cnt + 1} WHERE id = {lit(eid)};')

    # objects usable on each side of an association: own objects plus objects of any specialization
    def objs(eid):
        out = list(created.get(eid, []))
        for other, ids in created.items():
            if other != eid and eid in chain(other): out += ids
        return out

    npairs = 0
    for A in assocs:
        name, table, pid, cid, pcol, ccol = A["name"], A["table"], A["parent"], A["child"], A["pcol"], A["ccol"]
        if name.split(".")[0] in skip: continue
        if A["storage"] is None:
            print(f"seed_pg: association {name} not seeded: {A['why']}", file=sys.stderr); continue
        P, C = objs(pid), objs(cid)
        if not P or not C: continue
        if A["storage"] == "column":                           # column storage: FK column on the owner's table
            for i, p in enumerate(P[:n]):
                stmts.append(f'UPDATE "{table}" SET "{ccol}" = {C[i % len(C)]} WHERE id = {p};'); npairs += 1
        else:
            for i in range(min(n, len(P))):
                c = C[(i + (1 if pid == cid else 0)) % len(C)]
                stmts.append(f'INSERT INTO "{table}" ("{pcol}", "{ccol}") VALUES ({P[i]}, {c}) ON CONFLICT DO NOTHING;'); npairs += 1

    sql = "BEGIN;\n" + "\n".join(stmts) + "\nCOMMIT;\n"
    print(f"entities seeded: {len(created)}, objects: {sum(map(len, created.values()))}, association pairs: {npairs}, statements: {len(stmts)}", file=sys.stderr)
    print(f"enum columns with a value from the model: {len(enum_set)}" + (f"; LEFT NULL: {len(enum_null)} ({', '.join(sorted(enum_null))})"
          + ("" if a.mpr else ": pass --mpr <App.mpr>") if enum_null else ""), file=sys.stderr)
    if ucapped: print(f"unique enum columns, one row per enumeration value (fewer than --per-entity): {'; '.join(ucapped)}", file=sys.stderr)
    if hinted: print(f"integer columns in a range their name implies: {len(hinted)} ({', '.join(sorted(hinted))})", file=sys.stderr)
    if numstr: print(f"string columns the model parses as numbers, given digits: {len(numstr)} ({', '.join(sorted(numstr))})", file=sys.stderr)
    cfg_seen = sorted({e["name"].split(".")[0] for e in ents.values() if e["name"].split(".")[0] in cfg_skip and e["name"] not in override})
    if cfg_seen:
        print(f"configuration modules NOT seeded (their after-startup reads their own rows; --seed-module M to seed one): {', '.join(cfg_seen)}", file=sys.stderr)
    if fd_skipped:
        print(f"FileDocument entities NOT seeded (no file in the file store; --with-filedocuments to seed rows anyway): "
              f"{len(fd_skipped)} ({', '.join(sorted(fd_skipped))}); file storage not exercised by this data", file=sys.stderr)
    if a.dry_run: print(sql); return
    q(psql, sql)
    print("seed committed", file=sys.stderr)


if __name__ == "__main__":
    main()
