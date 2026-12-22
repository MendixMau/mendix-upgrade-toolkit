#!/usr/bin/env python3
"""idsubtype.py: model units whose $ID is not stored as BSON binary subtype 0. Run it before `mx convert` (TCB-30).

  idsubtype.py <app dir|.mpr> [--apply]

Why (field run TCB-30, a connector app 10.24 -> 11.12): a hand-written repair tool wrote new object ids as
`Binary(uuid, 3)` (BSON binary subtype 3, "UUID old"). Studio Pro writes every $ID as subtype 0 (generic). mx check on
10.24 passed the model, but `mx convert` to 11 failed with
  Expected '$ID' as the first property of a storage object, but got '$ID'
which reads like a reader bug. mxrun.sh took it for the BsonUnitBuilder thread race and retried three times; a rerun
with DOTNET_PROCESSOR_COUNT=1 failed the same way, which ruled the race out. The cause was in the model, not the tool.

Each unit is read (MPR v1 Contents and v2 mprcontents). Every `$ID` whose value is BSON binary with a subtype other
than 0 is counted:
  ID-SUBTYPE <Module>.<Doc>: n $ID value(s) stored as BSON binary subtype S
Dry run unless --apply. With --apply only the subtype byte of those values is set to 0, in place: the unit keeps its
length and every other byte. It is written only when the patched unit decodes to the original with exactly those $ID
values changed to subtype 0 (otherwise REFUSED, exit 2, nothing more is written). ContentsHash is updated. Commit the
app before --apply and run mx check after. Tools that copy or create units must write $ID as subtype 0 (plain bytes
in pymongo).
Exit: 0 = every $ID is subtype 0 (or --apply fixed them all), 1 = found (dry run), 2 = input error or unsafe unit.
"""
import argparse, os, sys

try:
    import bson
    from bson.binary import Binary
except ImportError:
    print("idsubtype: INVALID, needs the 'bson' module (pip install pymongo)")
    sys.exit(2)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from copy_mappings import Mpr  # noqa: E402

KEY = b"\x05$ID\x00"   # element type 0x05 (binary), name "$ID"


def odd_ids(o, out):
    """Collect (subtype) of every $ID stored as binary with a subtype other than 0."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "$ID" and isinstance(v, Binary) and v.subtype != 0:
                out.append(v.subtype)
            else:
                odd_ids(v, out)
    elif isinstance(o, list):
        for v in o:
            odd_ids(v, out)
    return out


def normal(o):
    """The unit as it should be: every $ID as plain bytes (subtype 0)."""
    if isinstance(o, dict):
        return {k: (bytes(v) if k == "$ID" and isinstance(v, Binary) else normal(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [normal(v) for v in o]
    return o


def patch(raw):
    b, i = bytearray(raw), 0
    while True:
        i = b.find(KEY, i)
        if i < 0:
            return bytes(b)
        st = i + len(KEY) + 4   # int32 length, then the subtype byte
        if st < len(b) and b[st] != 0:
            b[st] = 0
        i = st


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    try:
        m = Mpr(a.project)
    except (ValueError, OSError) as e:
        print(f"idsubtype: INVALID, {e}")
        return 2
    found = []
    for uid in sorted(m.rows):
        d = m.decode(uid)
        if d is None:
            continue
        subs = odd_ids(d, [])
        if subs:
            name = f"{m.module_of(uid) or '?'}.{d.get('Name') or d.get('$Type')}"
            found.append((uid, name, d, subs))
            for s in sorted(set(subs)):
                print(f"ID-SUBTYPE {name}: {subs.count(s)} $ID value(s) stored as BSON binary subtype {s}")
    n = sum(len(s) for _, _, _, s in found)
    if not found:
        print(f"idsubtype: every $ID is subtype 0 ({len(m.rows)} unit(s))")
        return 0
    if not a.apply:
        print(f"idsubtype: {n} $ID value(s) in {len(found)} unit(s) not subtype 0; mx convert to 11 fails on them "
              f"(\"Expected '$ID' as the first property of a storage object\"). Commit, rerun with --apply, then mx check")
        return 1
    for uid, name, d, _ in found:
        new = patch(m.rows[uid][1])
        try:
            ok = bson.decode(new) == normal(d) and not odd_ids(bson.decode(new), [])
        except Exception:
            ok = False
        if not ok:
            print(f"REFUSED {name}: the patched unit does not decode to the original with subtype-0 ids; not written")
            return 2
        m.write(uid, new)
    print(f"idsubtype: {n} $ID value(s) in {len(found)} unit(s) set to subtype 0; written. Run mx check, then the convert")
    return 0


if __name__ == "__main__":
    sys.exit(main())
