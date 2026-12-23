#!/usr/bin/env python3
"""hamcheck.py: the JSON of `mendix app check -j` as the lines `mx check` prints (bin/ham.sh calls it).

  hamcheck.py CHECK.json EXIT      EXIT = the exit code of the check: 0 no errors, 1 errors

  [error] [CE7710] "The selected nanoflow 'A.B' no longer exists." at Call a nanoflow
  The app contains: 11 errors.
  Where (mendix app check):
  [where] CE7710 Atlas_Core / Snippet 'FeedbackWidget': Call a nanoflow

One [error] line per error, one [where] line per place, as checkwhere.py writes them.
Exit: 0 = printed, 2 = the JSON is unreadable or does not agree with itself or with EXIT; no summary line is printed then.
"""
import json, sys


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        d = json.load(open(sys.argv[1], encoding="utf-8"))
        errs, total = d.get("errors") or [], d["total-problems"]
        rows = [(e["code"], " ".join(e["message"].split()), e.get("locations") or []) for e in errs]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"hamcheck: unreadable result ({type(e).__name__}: {e})"); sys.exit(2)
    if total != len(rows) or bool(rows) != (sys.argv[2] == "1"):
        print(f"hamcheck: the result does not agree with itself: {len(rows)} errors listed, {total} counted, exit {sys.argv[2]}"); sys.exit(2)
    for code, msg, locs in rows:
        at = next((x.get("element-name") for x in locs if x.get("element-name")), None)
        print(f'[error] [{code}] "{msg}"' + (f" at {at}" if at else ""))
    print(f"The app contains: {len(rows)} errors.")
    where = [f"[where] {c} {x.get('module-name', '?')} / {x.get('document-name', '?')}: {x.get('element-name', '?')}"
             for c, _, locs in rows for x in locs]
    if where:
        print("Where (mendix app check):\n" + "\n".join(where))


if __name__ == "__main__":
    main()
