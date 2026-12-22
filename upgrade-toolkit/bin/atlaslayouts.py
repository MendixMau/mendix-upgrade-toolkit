#!/usr/bin/env python3
"""atlaslayouts.py: the app's OWN layouts that lose Atlas 3 classes when the plan moves Atlas_Core to 4 (RA-5, issue #397 T24).

Why: a team copies Atlas 3's top bar into an own layout and changes it. No update touches that copy, so localedits and the theme checks
have nothing to say about it, the model still builds, and RA-5 (which only reads the text of plan items) had no item to match.
On Atlas 4 `justify-content-*` is gone and `flexcontainer` no longer grows: the right-hand group moves next to the menu and
can cover the logo. The field run found it at the gate, as 5 "content lost" screens and a journey.

  atlaslayouts.py <app.mpr | app dir> --app <app folder with theme/ and themesource/> --plan-file plan.txt [--plan-file ...]
                  [--cache DIR] [--json out.json]

Read: the web layouts of every module that is not from the Marketplace (Excluded and native layouts are skipped), the classes on them and
on their widgets, and Atlas_Core's SCSS on both sides: the installed version (the package in the cache, else the app's own
themesource/atlas_core when its .version is that version) and the plan's version (the package in the cache; nothing is downloaded).
  LAYOUT <Module.Name> (<n> page(s); copied from the Atlas 3 top bar | own layout)
    GONE <class>      Atlas 3 gives it a rule that places or sizes things, the plan's version does not define it (a lost colour is no finding)
    CHANGED <class>   both define it, but the plan's version drops its `flex` (the box no longer takes the free width)
A class the app itself defines (`.x { }` in theme/ or an own themesource module), or that another module of the app defines, is not
reported. Copied from the top bar = the layout has the class `layout-atlas-responsive-topbar` of Atlas_TopBar (most Atlas layouts have a
`region-topbar`). A layout no page uses is UNUSED, not a finding.
Nothing to do (exit 0) when the app is already on Atlas 4, when the plan does not bring 4, or when it has no own web layout. An app without
Atlas_Core (Atlas 2) whose plan brings 4 is NOT CHECKED: there is no Atlas 3 side to compare with.

Exit: 0 nothing found, 1 at least one LAYOUT, 3 NOT CHECKED (one side of Atlas_Core cannot be read: never clean), 2 input error.
LIMITS: it reads classes, not the drawn page; a copy whose classes all still exist is not reported; class names built by
interpolation (`.offset#{$x}`) count as defined; own pages and snippets are not read (RA-7).
"""
import argparse, json, os, re, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crosscalls  # noqa: E402  plan lines and content ids
import mprmodel  # noqa: E402
import theme_clash as tc  # noqa: E402

ATLAS = "Atlas_Core"
INTERP = re.compile(r"\.([A-Za-z_][\w-]*)#\{")
SIMPLE = re.compile(r"^\.(-?[A-Za-z_][\w-]*)$")
# a declaration that places or sizes a box; @extend and @include count too, what they bring is not read here
PLACES = re.compile(r"(display|flex|justify|align|place|order|gap|(row|column)-gap|grid|position|top|right|bottom|left|inset|float|clear|(min-|max-)?(width|height)|"
                    r"margin|padding|overflow|transform|vertical-align|box-sizing|white-space)(-[\w-]+)?\s*:|@(extend|include)\b")


class Css:
    """What a set of SCSS texts defines: class names, interpolated prefixes, the classes with a rule of their own, those
    whose own rule sets `flex`, and those a rule places or sizes."""

    def __init__(self, texts):
        self.names, self.prefixes, self.own, self.flex, self.places = set(), set(), set(), set(), set()
        for t in texts:
            code = tc.scss_code(t)
            self.names |= {n[1:] for n, _ in tc.analyse(t)["classes"]}
            self.prefixes |= set(INTERP.findall(code))
            stack = []
            for term, pre, _ in tc.statements(code):
                p = pre.strip()
                if stack and term in ";}":
                    if re.match(r"flex\s*:", p):
                        self.flex |= stack[-1][0]
                    if PLACES.match(p):
                        self.places |= stack[-1][1]
                if term == "{" and p.startswith("@") and stack:   # @media, @if: still the rule around it
                    stack.append(stack[-1])
                elif term == "{":
                    sel = [x.strip() for x in p.split(",")]
                    ms = [SIMPLE.match(x) for x in sel]
                    last = {c for x in sel for c in re.findall(r"\.(-?[A-Za-z_][\w-]*)", re.split(r"[\s>+~]+", x)[-1])}
                    stack.append(({m.group(1) for m in ms if m}, last))
                    self.own |= stack[-1][0]
                elif term == "}" and stack:
                    stack.pop()

    def built(self, c):
        """c may be a name the SCSS builds in a loop (`.col#{$suffix}-#{$i}`); its rule is not readable under that name."""
        return any(c.startswith(p) for p in self.prefixes)

    def has(self, c):
        return c in self.names or self.built(c)


def zip_scss(mpk):
    """The SCSS texts of themesource/atlas_core/ in a package; None when it is not there or cannot be read."""
    try:
        with zipfile.ZipFile(mpk) as z:
            return [z.read(n).decode("utf-8", "replace") for n in sorted(z.namelist())
                    if re.search(r"(^|/)themesource/atlas_core/", n, re.I) and n.endswith(".scss")
                    and not os.path.basename(n).startswith("._")] or None
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return None


def dir_scss(path):
    return [tc.read(p) for p in tc.scss_files(path)]


def classes_of(x):
    """[(widget name, class)] over a layout, its regions and its widgets, in document order."""
    out = []
    if isinstance(x, dict):
        ap = x.get("Appearance")
        if isinstance(ap, dict):
            out += [(x.get("Name") or "", c) for c in str(ap.get("Class") or "").split()]
        for k, v in x.items():
            if k != "Appearance":
                out += classes_of(v)
    elif isinstance(x, list):
        for v in x:
            out += classes_of(v)
    return out


def own_layouts(model):
    own = {n for n, v in model.modules.items() if not v.get("from_appstore")}
    return [d for d in model.all_docs if d.type == "Forms$Layout" and d.module in own and not d.data.get("Excluded")
            and (d.data.get("Content") or {}).get("$Type") != "Forms$NativeLayoutContent"]


def users(model, layouts):
    """{layout: number of pages and layouts, not excluded, that are built on it}."""
    n = {q: 0 for q in layouts}
    for d in model.all_docs:
        if d.type in ("Forms$Page", "Forms$Layout") and not d.data.get("Excluded"):
            for q in set(mprmodel.strings(d.data)) & (set(n) - {f"{d.module}.{d.data.get('Name')}"}):
                n[q] += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("model")
    ap.add_argument("--app", required=True)
    ap.add_argument("--plan-file", action="append", required=True)
    ap.add_argument("--cache", default=os.environ.get("UPG_CACHE") or os.path.expanduser("~/.cache/upgrade-toolkit/mpk"))
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        plan = dict(x for f in a.plan_file for x in crosscalls.read_first_words(f, True))   # a later file wins: where the module ends
        ids = crosscalls.plan_ids(a.plan_file)
        model = mprmodel.Model.load(a.model)
    except (OSError, SystemExit) as e:
        print(f"atlaslayouts: {e}", file=sys.stderr)
        return 2
    core = model.modules.get(ATLAS) or {}
    old, new = core.get("version") or "", plan.get(ATLAS, "")
    res = {"installed": old, "plan": new, "layouts": [], "unused": [], "not_checked": ""}

    def done(rc, line):
        print("atlaslayouts: " + line)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1)
        return rc

    if (crosscalls.major(old) or 0) >= 4:
        return done(0, f"Atlas_Core is already {old}: nothing to check")
    if (crosscalls.major(new) or 0) < 4:
        return done(0, f"the plan does not move Atlas_Core to 4 (installed {old or 'unknown'}, plan {new or 'none'}): nothing to check")
    lays = {f"{d.module}.{d.data.get('Name')}": d for d in own_layouts(model)}
    if not lays:
        return done(0, "the app has no own web layout: nothing to check")

    if not core:
        res["not_checked"] = f"the app has no Atlas_Core (Atlas 2 or its own theme) and the plan brings {new}"
        return done(3, f"NOT CHECKED: {res['not_checked']}; {len(lays)} own layout(s) not judged: {', '.join(sorted(lays))}")
    cid = core.get("package_id") or ids.get(ATLAS)
    pkg = lambda v: os.path.join(a.cache, f"{cid}-{v}.mpk")
    ts = os.path.join(a.app, "themesource")
    before = zip_scss(pkg(old))
    if before is None and old and tc.atlas_version(a.app) == old:
        before = dir_scss(os.path.join(ts, "atlas_core")) or None
    after = zip_scss(pkg(new))
    missing = [v or "?" for v, t in ((old, before), (new, after)) if t is None]
    if missing:
        res["not_checked"] = f"the SCSS of Atlas_Core {' and '.join(missing)} cannot be read (no package in the cache)"
        return done(3, f"NOT CHECKED: {res['not_checked']}; {len(lays)} own layout(s) not judged: {', '.join(sorted(lays))}")
    before, after = Css(before), Css(after)
    atlas, own, vendor = tc.classify(a.app, set(), set())
    app = Css(t for p in [os.path.join(a.app, "theme")] + [os.path.join(ts, m) for m in own] for t in dir_scss(p))
    other = Css(t for m in atlas + vendor if m != "atlas_core" for t in dir_scss(os.path.join(ts, m)))

    used = users(model, set(lays))
    for q, d in sorted(lays.items()):
        rows, cl = {}, classes_of(d.data)
        for w, c in cl:
            if c in app.own or not before.has(c):
                continue
            if not after.has(c) and not other.has(c):
                kind = "GONE" if c in before.places or c not in before.names else ""
            else:
                kind = "CHANGED" if c in before.flex and c in after.own and c not in after.flex and not after.built(c) else ""
            if kind:
                rows.setdefault((kind, c), []).append(w or "region")
        if not rows:
            continue
        if not used[q]:
            res["unused"].append(q)
            print(f"UNUSED {q}: uses {', '.join(c for _, c in rows)}, but no page is built on it")
            continue
        top = any(c == "layout-atlas-responsive-topbar" for _, c in cl)
        res["layouts"].append({"layout": q, "pages": used[q], "topbar": top,
                               "gone": sorted(c for k, c in rows if k == "GONE"), "changed": sorted(c for k, c in rows if k == "CHANGED"),
                               "widgets": {c: ws for (_, c), ws in rows.items()}})
        print(f"LAYOUT {q} ({used[q]} page(s); {'copied from the Atlas 3 top bar' if top else 'own layout'})")
        for (k, c), ws in sorted(rows.items(), reverse=True):
            print(f"  {k} {c} on {', '.join(ws)}" + (f": Atlas_Core {new} does not define it" if k == "GONE" else f": Atlas_Core {new} drops its flex, it no longer takes the free width"))
    n = len(res["layouts"])
    return done(1 if n else 0, f"{n} of {len(lays)} own web layout(s) use classes that Atlas_Core {old} -> {new} drops or changes")


if __name__ == "__main__":
    sys.exit(main())
