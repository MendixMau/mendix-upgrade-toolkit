#!/usr/bin/env python3
"""javaversion.py <project dir | .mpr | .mda>: print the Java major version the app itself sets (11, 17, 21, 25).

Why (AGO1): a 9.24 project set to Java 21 failed its old-app build with "error: release version 21 not supported",
because mx9.sh built every Mendix 9 app on JDK 11 and runapp.py started every Mendix 9 runtime on JDK 11. The JDK is
picked by the Mendix version; the project's own setting must be able to raise it.

Where the setting lives:
  .mpr (v1 and v2)  Settings$ModelSettings, BSON string field JavaVersion = "Java11" | "Java17" | "Java21" ..., or on a
                    Mendix 11 model JavaMajorVersion = "21" | "25" (LV-3)
                    (read straight from the unit bytes: no bson module, no Studio Pro). A project that never set it has
                    no such field (the Mendix default, Java 11 on 9.x).
  .mda              model/metadata.json "JavaVersion" (a number; the Mendix Cloud buildpack reads the same key).
Exit 0 + the number on stdout; exit 1 = the app sets no Java version (use the Mendix-version default);
exit 2 = not a readable project or package.
"""
import glob, json, os, re, sqlite3, sys, zipfile

FIELD = re.compile(rb"\x02JavaVersion\x00.{4}Java(\d+)\x00", re.S)
# LV-3: a Mendix 11 model (after the JavaVersionFileConversion) holds JavaMajorVersion = "21" / "25" instead (seen on 11.12.7
# and 11.18.0-rc.5 models); without this the Java 25 setting of an 11.x app was never seen
FIELD11 = re.compile(rb"\x02JavaMajorVersion\x00.{4}(\d+)\x00", re.S)


def major(v):
    """'Java21', 'java-21', 21, '21' -> 21; anything else -> None."""
    m = re.search(r"(\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else None


def from_mpr(mpr):
    con = sqlite3.connect(f"file:{mpr}?mode=ro", uri=True)
    cols = [r[1] for r in con.execute("pragma table_info(Unit)")]
    if "Contents" in cols:  # MPR v1: the units are in the file
        blobs = (r[0] for r in con.execute("select Contents from Unit") if r[0])
    else:  # MPR v2: one file per unit under mprcontents/
        root = os.path.join(os.path.dirname(os.path.abspath(mpr)), "mprcontents")
        blobs = (open(f, "rb").read() for f in glob.glob(os.path.join(root, "**", "*.mxunit"), recursive=True))
    for b in blobs:
        m = FIELD.search(bytes(b)) or FIELD11.search(bytes(b))
        if m:
            return int(m.group(1))
    return None


def from_mda(mda):
    with zipfile.ZipFile(mda) as z:
        return major(json.loads(z.read("model/metadata.json")).get("JavaVersion"))


def java_version(path):
    """The app's Java major version, None when it sets none. Raises ValueError when path is no project or package."""
    if os.path.isdir(path):
        mprs = sorted(glob.glob(os.path.join(path, "*.mpr")))
        if not mprs:
            raise ValueError(f"no .mpr in {path}")
        path = mprs[0]
    try:
        if path.endswith(".mda"):
            return from_mda(path)
        return from_mpr(path)
    except (OSError, sqlite3.Error, zipfile.BadZipFile, KeyError, ValueError) as e:
        raise ValueError(f"{path}: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: javaversion.py <project dir | .mpr | .mda>")
    try:
        v = java_version(sys.argv[1])
    except ValueError as e:
        print(f"javaversion: {e}", file=sys.stderr); sys.exit(2)
    if v is None:
        sys.exit(1)
    print(v)
