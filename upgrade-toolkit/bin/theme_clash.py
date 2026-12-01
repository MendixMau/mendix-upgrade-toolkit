#!/usr/bin/env python3
"""theme_clash.py: does the app's own SCSS still bind to names the NEW Atlas Core defines? (plan item 9b, REVIEW layer)

An upgrade replaces themesource/atlas_core with a newer Atlas. The build can succeed while the app's own styling silently
stops applying: a variable it overrides or reads ($brand-primary), a mixin it @includes, a class it styles (.btn-x), or a
placeholder it @extends, was renamed or removed. This tool lists exactly those names.

  theme_clash.py snap <app-dir> [-o out.json] [--own M,..] [--vendor M,..]
        collect (a) the names Atlas defines and (b) the names the app's own styling uses, as JSON (stdout without -o)
  theme_clash.py diff <old> <new> [--own ..] [--vendor ..] [--client react|dojo]
        <old>/<new> are app dirs or snap JSON files. Judges the NEW app's uses against OLD vs NEW Atlas.

Output: one "CLASH <kind> <name>: used in <file>:<line>, defined in old Atlas <file>:<line>, gone in new Atlas" line per
clash, then "theme clash: N clashes (V variables, M mixins, C classes, X extends); Atlas <old> -> <new>".
A second kind, "dojo-table" (LAY-2, target on the React client; --client dojo switches it off): a Dojo mxui rule that
makes a layout container a CSS table ("display: table", "table-cell", "table-layout" on .mx-scrollcontainer-*,
.mx-templategrid-*, .mx-dataview-*, .mx-listview-*, .mx-tabcontainer-*, .mx-layoutcontainer-*), found in the app's own
styling OR in a vendor module's themesource (core_delta and a company design system carry copies of the old mxui theme).
Harmless on Dojo; on the React client the regions are flex items and a fixed table splits them evenly (LineApp:
the Task List gallery at half the page width, every journey and smoke shot still PASSed). Output line:
"CLASH dojo-table .mx-scrollcontainer-horizontal: display: table; table-layout: fixed in <file>:<line> (vendor module X)".
A third kind, "react-wrapper" (LAY-9): a padding 0 rule scoped under .mx-scrollcontainer-* that targets .mx-layoutgrid*
(React wraps the page in an extra scroll container region, so the rule also zeroes grids that were not nested on Dojo).
The summary line gains ", T dojo-table" / ", W react-wrapper" only when the count is above 0. Atlas modules are not scanned (they are the reference).
Exit 0 no clash, 1 clashes, 3 not compared (a side has no themesource/atlas_core: never "no clash"), 2 usage / bad input.

A fourth part (GH-215, BACKLOG 11): the DEFAULT VARIABLES Atlas changed that the app does not set. An app whose
theme/web/custom-variables.scss does not set $font-family-base, the radius, the colours or the top bar silently takes the new
Atlas's defaults (Atlas 3 to 4: font Open Sans to Poppins from Google Fonts, radius 5px to 8px, top bar 60px to 48px); the
screens rung reads that as content lost. diff prints, after the clash lines:
  DEFAULT <font|radius|colour|top bar|other> $name: Atlas <old> <old value> -> Atlas <new> <new value>: not set in custom-variables.scss
  EXTERNAL fonts.googleapis.com: <what asks for it, where>        (own line: a privacy or CSP matter, not a style one)
  atlas defaults: N changed ... (the counts)
Values are READ from the two Atlas trees (the default of a "$x: v !default;" line, first definition wins; a default that is
a chain of other variables is shown as written and, when every link is a plain value, resolved). Nothing is typed in here.
A $ref to a variable the app sets in custom-variables.scss is resolved to the APP's value (the formula is resolved, not copied
as written). Both sides use the app's CURRENT custom-variables.scss (the old tree has none of its own): the restore file is the old
Atlas look under the app's present settings, for applying to the new app.
A variable counts as changed when its default, resolved that way, differs between the two Atlas trees: so one that changes only
through a variable the app sets is listed, and one that differs between the trees but not for this app is not. One whose written default uses
another changed variable ("derived") is counted, not listed ONLY when that written default is identical in both trees: restoring
the changed variable restores it. A variable whose own formula or reference changed (darken(..., 10%) -> 30%, $a -> $b) is listed.
  --restore-out FILE   writes the Atlas <old> values of the listed variables as a custom-variables snippet FOR THE OWNER TO
                       APPLY (copy the lines into theme/web/custom-variables.scss). Never applied by this tool. A value that
                       could not resolve to a plain value is written as a comment, not as a guess. Only variables the app
                       does not set are in it.
  --causes FILE        (re)writes this tool's line in the screen-cause file shotdiff.py --causes reads (gate.sh passes
                       $WORK/screen-causes.txt when it exists), so a pixel REVIEW names the changed defaults as a likely cause.
Only the app's own theme/web/custom-variables.scss counts as "the app sets it" (a later $x: in main.scss does not override a
!default in Atlas). Exit 1 now also covers a listed default or an external font request new in the new Atlas.

WHAT IS "ATLAS" (collected from every *.scss under these dirs of the app):
  themesource/atlas_core, themesource/atlas_web_content, themesource/datawidgets*   (the datawidgets theme dir is Atlas's
  widget styling; datagrid, nanoflowcommons, workflowcommons etc. are vendor packages, not Atlas, and are not collected.)
  Defined names: "$x:" variable definitions (incl. !default), "@mixin x", class names in any selector (".x"), and
  placeholders ("%x" in a selector). Atlas version: themesource/atlas_core/.version (first line), else
  atlas_web_content/.version, else package.json "version" of atlas_core, else "unknown".

WHAT IS "THE APP'S OWN STYLING" (collected from every *.scss under):
  theme/web/ (custom-variables, exclusion-variables, main.scss ...) and themesource/<module>/web/ for every module that is
  neither Atlas nor vendor. A module is VENDOR when it has a .version file (a Marketplace package), or is one of the known
  Marketplace names below, or is named by --vendor. --own forces a module to count as own.

WHAT IS USED / DEFINED (per file, after comments and string contents are blanked; #{...} inside a string is kept):
  variables  "$x" occurrences, except a definition ("$x:" at the start of a statement) and mixin/function parameters
             and @each/@for loop variables of the same file (those are local). A name the app defines in its own files is
             never a clash (rule from the plan: the app's own variables are not clashes).
  mixins     "@include x" (and "@include x(...) {"). A mixin the app defines itself is not a clash.
  classes    ".x" in any selector of the app. An app selector that styles an Atlas class that was removed IS the case we
             want (the override is now inert), so app-defined selectors are not excluded for classes.
  extends    "@extend .x" (Atlas class) and "@extend %x" (Atlas placeholder); "!optional" ignored.
SCSS identifiers treat "_" and "-" as the same character, so variables, mixins and placeholders are compared with "_"
read as "-". CSS class names are compared as written.

LIMITS (honest): selectors built by interpolation (".col-#{$i}") and "&-suffix" selectors are not names and are skipped;
namespaced @use (ns.$x) is not parsed (this Atlas uses @import); @function names are not collected; a named argument
written on its own line inside @include is read as a definition. Runtime class names (mx-name-*, widget classes in
markup) are not visible here: a removed Atlas class that only the markup uses is not reported. This is a REVIEW list,
not a verdict on the rendered page.
"""
import argparse
import bisect
import json
import os
import re
import sys

ATLAS_NAMES = ("atlas_core", "atlas_web_content")
KNOWN_VENDOR = {"administration", "appswitchermodule", "feedbackmodule", "communitycommons", "webactions", "deeplink",
                "datagrid", "workflowcommons", "nanoflowcommons", "encryption", "mendixsso", "atlas_ui_resources"}
SCHEMA = 1


def is_atlas_module(name):
    return name in ATLAS_NAMES or name.startswith("datawidgets")


def norm(name):
    """SCSS treats '_' and '-' as the same character in variable, mixin and placeholder names."""
    return name.replace("_", "-")


def _blank(ch):
    return "\n" if ch == "\n" else " "


def scss_code(text):
    """Same-length copy of text with comments and string contents blanked (newlines kept, so offsets and line numbers
    still match the file). Quotes stay. #{...} inside a string is kept (it is code). url(...) contents are blanked."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        if two == "/*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join(_blank(ch) for ch in text[i:j]))
            i = j
            continue
        if two == "//":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append("".join(_blank(ch) for ch in text[i:j]))
            i = j
            continue
        if c in "\"'":
            out.append(c)
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                if text.startswith("#{", j):
                    k = text.find("}", j)
                    k = n - 1 if k < 0 else k
                    out.append(text[j:k + 1])
                    j = k + 1
                    continue
                if text[j] == "\\" and j + 1 < n:
                    out.append(_blank(text[j]) + _blank(text[j + 1]))
                    j += 2
                    continue
                out.append(_blank(text[j]))
                j += 1
            if j < n and text[j] == c:
                out.append(c)
                j += 1
            i = j
            continue
        if text[i:i + 4].lower() == "url(" and not (i and (text[i - 1].isalnum() or text[i - 1] in "-_")):
            k = i + 4
            while k < n and text[k] in " \t":
                k += 1
            if k < n and text[k] not in "\"'":
                j = text.find(")", k)
                j = n if j < 0 else j
                out.append(text[i:k] + "".join(_blank(ch) for ch in text[k:j]))
                i = j
                continue
        out.append(c)
        i += 1
    code = "".join(out)
    assert len(code) == len(text)
    return code


def statements(code):
    """Split code into (terminator, prelude, offset). Terminator is '{', '}', ';' or 'end'. Braces of #{...} are not
    terminators."""
    start, interp, i, n = 0, 0, 0, len(code)
    while i < n:
        ch = code[i]
        if ch == "{" and i and code[i - 1] == "#":
            interp += 1
        elif ch == "}" and interp:
            interp -= 1
        elif not interp and ch in "{};":
            yield ch, code[start:i], start
            start = i + 1
        i += 1
    yield "end", code[start:], start


VALUE_RE = re.compile(r"^\$([\w-]+)\s*:")
COMMENT_RE = re.compile(r"/\*.*?\*/|(?<![:\w\"'])//[^\n]*", re.S)
SWITCH_RE = re.compile(r"@if\s+\$font-family-import\s*!=\s*false")
EXTERNAL_RE = re.compile(r"https?://(fonts\.googleapis\.com|fonts\.gstatic\.com)[^\s'\")]*")


def blank_comments(text):
    """Same-length copy with comments blanked; strings kept (a URL in a string is what EXTERNAL_RE looks for)."""
    return COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def clean_value(raw):
    """The written value of a '$x: value !default' statement: comments, !default / !global and spacing off."""
    v = COMMENT_RE.sub(" ", raw)
    v = re.sub(r"\s*!(?:default|global)\b", "", v)
    return re.sub(r"\s+", " ", v).strip()


PARAM_RE = re.compile(r"[(,]\s*\$([\w-]+)")
DEF_RE = re.compile(r"(?:^|(?<=[;{}]))\s*\$([\w-]+)\s*:", re.M)
VAR_RE = re.compile(r"\$([\w-]+)")
CLASS_RE = re.compile(r"\.(-?[A-Za-z_][\w-]*)(?![\w#{-])")
PH_RE = re.compile(r"%(-?[A-Za-z_][\w-]*)")
EXT_RE = re.compile(r"([.%])(-?[A-Za-z_][\w-]*)")


def analyse(text):
    """Facts of one SCSS file. Every line number is 1-based."""
    code = scss_code(text)
    starts = [0] + [m.end() for m in re.finditer("\n", code)]

    def ln(off):
        return bisect.bisect_right(starts, off)

    f = {"var_defs": [], "var_uses": [], "mixin_defs": [], "mixin_uses": [], "classes": [], "placeholders": [],
         "extends": [], "var_values": []}
    defpos = set()
    for m in DEF_RE.finditer(code):
        dollar = m.start(1) - 1
        defpos.add(dollar)
        f["var_defs"].append((norm(m.group(1)), ln(dollar)))
    locals_ = set()
    for term, pre, off in statements(code):
        p = pre.strip()
        if not p:
            continue
        base = off + len(pre) - len(pre.lstrip())
        if term == "{":
            if p.startswith("@mixin"):
                m = re.match(r"@mixin\s+([\w-]+)", p)
                if m:
                    f["mixin_defs"].append((norm(m.group(1)), ln(base)))
                locals_.update(norm(x) for x in PARAM_RE.findall(p))
            elif p.startswith("@function"):
                locals_.update(norm(x) for x in PARAM_RE.findall(p))
            elif p.startswith(("@each", "@for")):
                head = re.split(r"\s(?:in|from)\s", p, maxsplit=1)[0]
                locals_.update(norm(x) for x in VAR_RE.findall(head))
            elif p.startswith("@include"):
                m = re.match(r"@include\s+([\w-]+)", p)
                if m:
                    f["mixin_uses"].append((norm(m.group(1)), ln(base)))
            elif p.startswith("@"):
                pass  # @media, @if, @keyframes, @font-face: no selector of their own
            else:
                for m in CLASS_RE.finditer(p):
                    f["classes"].append(("." + m.group(1), ln(base + m.start())))
                for m in PH_RE.finditer(p):
                    f["placeholders"].append(("%" + norm(m.group(1)), ln(base + m.start())))
        else:
            vm = VALUE_RE.match(p) if term == ";" else None
            if vm:
                f["var_values"].append((vm.group(1), clean_value(COMMENT_RE.sub(" ", text[off:off + len(pre)]).split(":", 1)[1]), ln(base)))   # comments off first: one before the first variable may hold a colon
            if p.startswith("@extend"):
                for m in EXT_RE.finditer(p[len("@extend"):]):
                    key = m.group(1) + (m.group(2) if m.group(1) == "." else norm(m.group(2)))
                    f["extends"].append((key, ln(base)))
            elif p.startswith("@include"):
                m = re.match(r"@include\s+([\w-]+)", p)
                if m:
                    f["mixin_uses"].append((norm(m.group(1)), ln(base)))
    for m in VAR_RE.finditer(code):
        off = m.start()
        if off in defpos:
            continue
        name = norm(m.group(1))
        if name in locals_:
            continue
        f["var_uses"].append((name, ln(off)))
    f["locals"] = sorted(locals_)
    return f


DOJO_CLASS_RE = re.compile(r"\.(mx-(?:scrollcontainer|templategrid|dataview|listview|tabcontainer|layoutcontainer)(?:-[\w-]+)?)")
DOJO_DECL_RE = re.compile(r"^\s*(display|table-layout)\s*:\s*([^;!}]+)", re.I)
PAD_DECL_RE = re.compile(r"^\s*(padding(?:-[a-z]+)?)\s*:\s*([^;!}]+)", re.I)
# React wraps the page in an extra scroll container region: a rule scoped under .mx-scrollcontainer-* that zeroes the padding
# of .mx-layoutgrid* also hits grids that were not nested on Dojo (LAY-9)
WRAP_CHAIN_RE = re.compile(r"\.mx-scrollcontainer-[\w-]+[^{}]*\.mx-layoutgrid")
TABLE_DISPLAY = {"table", "table-cell", "table-row", "table-row-group", "table-header-group", "table-footer-group",
                 "table-column", "table-column-group", "table-caption", "inline-table"}


def dojo_table_rules(text):
    """Rules that make a Dojo layout container a CSS table: [(class, selector, 'display: table; ...', line)]. One row per
    rule (its selector line), the offending declarations joined."""
    code = scss_code(text)
    starts = [0] + [m.end() for m in re.finditer("\n", code)]
    ln = lambda off: bisect.bisect_right(starts, off)
    stack, rules, order, flexed = [], {}, [], set()

    def decl(pre):
        if not stack:
            return
        pm = PAD_DECL_RE.match(pre)
        if pm:
            chain = " ".join(x[0] for x in stack if not x[0].startswith("@"))
            if WRAP_CHAIN_RE.search(chain) and re.match(r"^0(px)?(\s+0(px)?)*$", pm.group(2).strip().lower()):
                key = stack[-1][1]
                if key not in rules:
                    rules[key] = [".mx-layoutgrid", re.sub(r"\s+", " ", stack[-1][0]), [], key, "react-wrapper"]
                    order.append(key)
                rules[key][2].append(f"{pm.group(1).lower()}: {pm.group(2).strip().lower()}")
            return
        m = DOJO_DECL_RE.match(pre)
        if not m:
            return
        prop, val = m.group(1).lower(), m.group(2).strip().lower()
        if prop == "display" and val not in TABLE_DISPLAY:   # display: flex / block on the same rule is the fix, not a clash
            flexed.add(stack[-1][1])
            return
        chain = " ".join(x[0] for x in stack if not x[0].startswith("@"))
        cm = DOJO_CLASS_RE.search(chain)
        if not cm:
            return
        key = stack[-1][1]
        if key not in rules:
            rules[key] = [cm.group(1), re.sub(r"\s+", " ", stack[-1][0]), [], key, "dojo-table"]
            order.append(key)
        rules[key][2].append(f"{prop}: {val}")

    for term, pre, off in statements(code):
        p = pre.strip()
        if term == "{":
            base = off + len(pre) - len(pre.lstrip())
            stack.append((p, ln(base)))
        elif term == "}":
            if p:
                decl(pre)
            if stack:
                stack.pop()
        elif p:
            decl(pre)
    return [(rules[k][0] if rules[k][0].startswith(".") else "." + rules[k][0], rules[k][1], "; ".join(rules[k][2]), rules[k][3], rules[k][4])
            for k in order if k not in flexed or rules[k][4] != "dojo-table"]


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def scss_files(root):
    out = []
    for dp, dn, fn in os.walk(root):
        dn.sort()
        for x in sorted(fn):
            if x.endswith(".scss") and not x.startswith("._"):   # ._x.scss: macOS AppleDouble metadata, not SCSS
                out.append(os.path.join(dp, x))
    return out


def atlas_version(app):
    ts = os.path.join(app, "themesource")
    for mod in ("atlas_core", "atlas_web_content"):
        p = os.path.join(ts, mod, ".version")
        if os.path.isfile(p):
            first = read(p).strip().splitlines()
            if first and first[0].strip():
                return first[0].strip()
    pj = os.path.join(ts, "atlas_core", "package.json")
    if os.path.isfile(pj):
        try:
            v = json.loads(read(pj)).get("version")
            if v:
                return str(v)
        except ValueError:
            pass
    return "unknown"


def classify(app, own_force, vendor_force):
    """-> (atlas modules, own modules, vendor modules) found under themesource/ and theme/."""
    ts = os.path.join(app, "themesource")
    atlas, own, vendor = [], [], []
    if os.path.isdir(ts):
        for name in sorted(os.listdir(ts)):
            p = os.path.join(ts, name)
            if not os.path.isdir(p):
                continue
            if is_atlas_module(name):
                atlas.append(name)
            elif name in own_force:
                own.append(name)
            elif name in vendor_force or name.lower() in KNOWN_VENDOR or os.path.exists(os.path.join(p, ".version")):
                vendor.append(name)
            else:
                own.append(name)
    return atlas, own, vendor


def snap_dir(app, own_force=(), vendor_force=()):
    app = os.path.abspath(app)
    if not os.path.isdir(app):
        raise SystemExit(f"theme_clash: not a directory: {app}")
    atlas_mods, own_mods, vendor_mods = classify(app, set(own_force), set(vendor_force))
    rel = lambda p: os.path.relpath(p, app).replace(os.sep, "/")

    A = {"present": "atlas_core" in atlas_mods, "version": atlas_version(app), "modules": atlas_mods, "files": 0,
         "variables": {}, "mixins": {}, "classes": {}, "placeholders": {}, "values": {}, "external": [], "font_switch": None}
    for mod in atlas_mods:
        for path in scss_files(os.path.join(app, "themesource", mod)):
            A["files"] += 1
            text = read(path)
            f = analyse(text)
            r = rel(path)
            for name, val, line in f["var_values"]:
                A["values"].setdefault(norm(name), {"name": name, "value": val, "where": f"{r}:{line}"})
            blanked = blank_comments(text)
            sw = SWITCH_RE.search(blanked)
            if sw and not A["font_switch"]:
                A["font_switch"] = f"{r}:{blanked.count(chr(10), 0, sw.start()) + 1}"
            for m in EXTERNAL_RE.finditer(blanked):
                A["external"].append({"host": m.group(1), "url": m.group(0), "where": f"{r}:{blanked.count(chr(10), 0, m.start()) + 1}"})
            for name, line in f["var_defs"]:
                A["variables"].setdefault(name, f"{r}:{line}")
            for name, line in f["mixin_defs"]:
                A["mixins"].setdefault(name, f"{r}:{line}")
            for name, line in f["classes"]:
                A["classes"].setdefault(name, f"{r}:{line}")
            for name, line in f["placeholders"]:
                A["placeholders"].setdefault(name, f"{r}:{line}")

    P = {"files": [], "own_modules": own_mods, "vendor_modules": vendor_mods,
         "defined": {"variables": set(), "mixins": set(), "placeholders": set()}, "custom_vars": {}, "other_assigned": {},
         "uses": {"variables": {}, "mixins": {}, "classes": {}, "extends": {}}}
    own_roots = [os.path.join(app, "theme", "web")] + [os.path.join(app, "themesource", m, "web") for m in own_mods]
    for root in own_roots:
        for path in scss_files(root):
            r = rel(path)
            P["files"].append(r)
            f = analyse(read(path))
            if r == "theme/web/custom-variables.scss":   # the one file whose $x: wins over an Atlas !default (GH-215)
                P["custom_vars"].update({norm(n): v for n, v, _ in f["var_values"]})
            else:   # assigned in another own file: still listed (a later $x: does not replace an Atlas !default), with a note
                for n, _, ln_ in f["var_values"]:
                    P["other_assigned"].setdefault(norm(n), f"{r}:{ln_}")
            P["defined"]["variables"].update(n for n, _ in f["var_defs"])
            P["defined"]["mixins"].update(n for n, _ in f["mixin_defs"])
            P["defined"]["placeholders"].update(n for n, _ in f["placeholders"])
            for name, line in f["var_uses"]:
                P["uses"]["variables"].setdefault(name, []).append(f"{r}:{line}")
            for name, line in f["mixin_uses"]:
                P["uses"]["mixins"].setdefault(name, []).append(f"{r}:{line}")
            for name, line in f["classes"]:
                P["uses"]["classes"].setdefault(name, []).append(f"{r}:{line}")
            for key, line in f["extends"]:
                P["uses"]["extends"].setdefault(key, []).append(f"{r}:{line}")
    P["defined"] = {k: sorted(v) for k, v in P["defined"].items()}
    V = {"variable": {}, "mixin": {}, "class": {}, "placeholder": {}}
    for mod in vendor_mods:
        for path in scss_files(os.path.join(app, "themesource", mod)):
            r = rel(path)
            f = analyse(read(path))
            for name, line in f["var_defs"]:
                V["variable"].setdefault(name, f"{r}:{line}")
            for name, line in f["mixin_defs"]:
                V["mixin"].setdefault(name, f"{r}:{line}")
            for name, line in f["classes"]:
                V["class"].setdefault(name, f"{r}:{line}")
            for name, line in f["placeholders"]:
                V["placeholder"].setdefault(name, f"{r}:{line}")
    P["vendor_defined"] = V
    T = []   # Dojo table rules in own styling (theme/web, own modules) and in vendor modules; never in Atlas
    for root, label in ([(r, "own") for r in own_roots] + [(os.path.join(app, "themesource", m), "vendor " + m) for m in vendor_mods]):
        for path in scss_files(root):
            for cls, sel, props, line, kind in dojo_table_rules(read(path)):
                T.append({"class": cls, "selector": sel, "props": props, "where": f"{rel(path)}:{line}", "module": label, "kind": kind})
    P["dojo_table"] = T
    return {"schema": SCHEMA, "source": app, "atlas": A, "app": P}


def load_side(arg, own_force, vendor_force):
    if os.path.isfile(arg) and arg.endswith(".json"):
        with open(arg, encoding="utf-8") as fh:
            snap = json.load(fh)
        if snap.get("schema") != SCHEMA:
            raise SystemExit(f"theme_clash: {arg} is not a schema {SCHEMA} snapshot")
        return snap
    return snap_dir(arg, own_force, vendor_force)


def diff(old, new, client="react"):
    """-> (clash rows, not_compared message or None)."""
    if not old["atlas"]["present"] or not new["atlas"]["present"]:
        missing = [s for s, sn in (("old", old), ("new", new)) if not sn["atlas"]["present"]]
        return None, "theme clash: not compared (no themesource/atlas_core in " + " and ".join(
            f"{s} app {old['source'] if s == 'old' else new['source']}" for s in missing) + ")"
    oa, na, app = old["atlas"], new["atlas"], new["app"]
    vend = app.get("vendor_defined", {})
    rows = []
    for name, locs in sorted(app["uses"]["variables"].items(), key=lambda kv: kv[0]):
        if name in oa["variables"] and name not in na["variables"] and name not in app["defined"]["variables"]:
            rows.append(("variable", "$" + name, locs, oa["variables"][name], vend.get("variable", {}).get(name)))
    for name, locs in sorted(app["uses"]["mixins"].items()):
        if name in oa["mixins"] and name not in na["mixins"] and name not in app["defined"]["mixins"]:
            rows.append(("mixin", name, locs, oa["mixins"][name], vend.get("mixin", {}).get(name)))
    for key, locs in sorted(app["uses"]["classes"].items()):
        if key in oa["classes"] and key not in na["classes"]:
            rows.append(("class", key, locs, oa["classes"][key], vend.get("class", {}).get(key)))
    for key, locs in sorted(app["uses"]["extends"].items()):
        table_old = oa["classes"] if key.startswith(".") else oa["placeholders"]
        table_new = na["classes"] if key.startswith(".") else na["placeholders"]
        own = key in app["defined"]["placeholders"]   # app-defined placeholders are the app's own, never a clash
        if key in table_old and key not in table_new and not own:
            hint = vend.get("class" if key.startswith(".") else "placeholder", {}).get(key)
            rows.append(("extend", key, locs, table_old[key], hint))
    if client == "react":
        for t in app.get("dojo_table", []):
            rows.append((t.get("kind", "dojo-table"), t["class"], [t["where"]], t["props"], t["module"]))
    return rows, None


def resolve(values, name, depth=0):
    """The written default of NAME with every $ref replaced by that variable's own written default (same snapshot), as text.
    No Sass evaluation: a function call or a var(--x) stays as written, and a $ref with no default stays a $ref."""
    ent = values.get(norm(name))
    if ent is None:
        return None
    val = ent["value"]
    if depth > 12:
        return val

    def sub(m):
        r = resolve(values, m.group(1), depth + 1)
        return m.group(0) if r is None else r
    return re.sub(r"\$([\w-]+)", sub, val)


COLOUR_VALUE_RE = re.compile(r"^(#[0-9a-f]{3,8}|(?:rgb|hsl)a?\(|(?:lighten|darken|mix|rgba|transparentize)\()", re.I)


def category(name, value):
    n = name.lower()
    if "topbar" in n and ("height" in n or "minimal" in n) or n.startswith("header-height"):
        return "top bar"
    if "radius" in n:
        return "radius"
    if re.search(r"font-(family|size|weight|style)|line-height|font-import", n):
        return "font"
    if re.search(r"height|width|padding|margin|logo|shadow|screen-", n):
        return "other"
    if re.search(r"colou?r|(^|-)bg(-|$)|brand|gray|grey|background", n) or COLOUR_VALUE_RE.match(value or ""):
        return "colour"
    return "other"


CATS = ("font", "radius", "colour", "top bar", "other")


def default_changes(old, new):
    """-> dict: changed (list of rows not set by the app), overridden (rows the app sets), derived (count), external (list of
    (kind, text)), or None when a side has no values (an older snapshot)."""
    oa, na = old["atlas"], new["atlas"]
    if "values" not in oa or "values" not in na:
        return None
    custom = new["app"].get("custom_vars", {})
    # shown and restored values resolve a $ref the app sets (custom-variables.scss) to the APP's value: that is how the app looked
    oav = {**oa["values"], **{k: {"name": k, "value": v, "where": "app"} for k, v in custom.items()}}
    nav = {**na["values"], **{k: {"name": k, "value": v, "where": "app"} for k, v in custom.items()}}
    diffs = {}   # every variable whose default differs FOR THIS APP: with the app's own settings laid over Atlas on both sides
    for key, nv in na["values"].items():
        ov = oa["values"].get(key)
        if ov is None:
            continue
        # a variable the app sets itself keeps the Atlas-only test (the overlay would make it equal): it feeds the "set by the app" count
        a, b = (oa["values"], na["values"]) if key in custom else (oav, nav)
        if resolve(a, key) != resolve(b, key):
            diffs[key] = (ov, nv)
    changed, overridden, derived = [], [], 0
    for key, (ov, nv) in sorted(diffs.items()):
        refs = {norm(r) for r in re.findall(r"\$([\w-]+)", ov["value"] + " " + nv["value"])}
        if ov["value"] == nv["value"] and refs & set(diffs):   # same text, only a changed variable it uses moved: restoring that one restores this one
            derived += 1
            continue
        row = {"name": ov["name"], "key": key, "old": ov["value"], "old_resolved": resolve(oav, key), "new": nv["value"],
               "new_resolved": resolve(nav, key), "cat": category(ov["name"], resolve(oav, key)),
               "old_where": ov["where"], "new_where": nv["where"]}
        row["also"] = new["app"].get("other_assigned", {}).get(key)
        (overridden if key in custom else changed).append(row)
    changed.sort(key=lambda r: CATS.index(r["cat"]))   # "other" last: the four named categories read first
    ext = []
    ohosts = {e["host"] for e in oa.get("external", [])}
    off = custom.get("font-family-import") == "false"   # Atlas skips the import then (main.scss @if $font-family-import != false)
    for e in na.get("external", []):
        ext.append(("off" if off else "still" if e["host"] in ohosts else "new", e))
    return {"changed": changed, "overridden": overridden, "derived": derived, "external": ext, "switch": na.get("font_switch"),
            "custom": {k: v for k, v in custom.items()}}


def shown(raw, res):
    return raw if res is None or res == raw or "$" in res else f"{raw} (= {res})"


def fmt_default(r, oldv, newv):
    return (f"DEFAULT {r['cat']} ${r['name']}: Atlas {oldv} {shown(r['old'], r['old_resolved'])} -> Atlas {newv} "
            f"{shown(r['new'], r['new_resolved'])}: not set in theme/web/custom-variables.scss"
            + (f" (info: the app also assigns it in {r['also']}, so it may already look right there)" if r.get("also") else ""))


def fmt_external(kind, e, oldv, newv, custom, switch=None):
    where = f"{e['where']}: {e['url']}"
    ov = custom.get("font-family-import")
    tail = f"; Atlas {newv} skips the import when $font-family-import is false ({switch})" if switch else ""
    if kind == "off":
        return (f"EXTERNAL {e['host']}: Atlas {newv} defines an external font request at {where}; theme/web/custom-variables.scss "
                f"sets $font-family-import: false, so the import is skipped{tail}")
    if ov is not None:
        tail += f"; theme/web/custom-variables.scss sets $font-family-import to {ov}: check that it turns the request off"
    if kind == "new":
        return (f"EXTERNAL {e['host']}: Atlas {newv} defines an external font request at {where} (Atlas {oldv}: none); the "
                f"browser fetches the font from that host: a privacy or CSP matter, not a style one{tail}")
    return f"EXTERNAL {e['host']}: Atlas {newv} (and Atlas {oldv}) define a request to it at {where}{tail}"


def write_restore(path, d, oldv, newv):
    lines = [f"// Atlas {oldv} default values of the variables Atlas {newv} changed and this app's theme/web/custom-variables.scss",
             "// does not set. Written by theme_clash.py for the app owner to review and apply; nothing applies this file.",
             f"// Values are read from the Atlas {oldv} sources in the app, not typed in. To restore the old look, copy the lines",
             "// you want into theme/web/custom-variables.scss (that file is read before Atlas, so these win over its !default).",
             ""]
    n = 0
    for r in d["changed"]:
        res = r["old_resolved"]
        if res is not None and "$" not in res:
            lines.append(f"${r['name']}: {res};")
            n += 1
        else:
            lines.append(f"// not written (could not resolve to a value: a reference nothing defines, or a cycle): ${r['name']}: {r['old']};")
    if any(k == "new" for k, _ in d["external"]) and d["switch"]:
        lines += ["", f"// Optional, not an Atlas {oldv} value: stops the external font request (see the EXTERNAL line of the diff).",
                  "// $font-family-import: false;"]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return n


TAG = "[theme_clash]"


def write_causes(path, say):
    keep = []
    try:
        keep = [ln for ln in open(path).read().splitlines() if TAG not in ln]
    except OSError:
        pass
    with open(path, "w") as fh:
        fh.write("\n".join(keep + [f"* # {say} {TAG}"]) + "\n")


def drop_causes(path):
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return
    keep = [ln for ln in lines if TAG not in ln]
    if len(keep) != len(lines):
        with open(path, "w") as fh:
            fh.write("\n".join(keep) + ("\n" if keep else ""))


def fmt_clash(kind, name, locs, where, vendor_hint=None):
    if kind == "react-wrapper":
        mod = "own styling" if vendor_hint == "own" else f"{vendor_hint} module"
        return (f"CLASH react-wrapper {name}: {where} in {locs[0]} ({mod}); the React client wraps the page in an extra scroll "
                f"container region, so a rule scoped under .mx-scrollcontainer-* also hits grids that were not nested on Dojo: "
                f"scope it to the nested grid or look at the page")
    if kind == "dojo-table":   # where = the declarations, vendor_hint = "own" or "vendor <module>"
        mod = "own styling" if vendor_hint == "own" else f"{vendor_hint} module"
        return (f"CLASH dojo-table {name}: {where} in {locs[0]} ({mod}); the React client lays this container out with "
                f"flexbox, so a table rule splits or squeezes it: override with display: flex or remove the rule")
    more = f" (+{len(locs) - 1} more uses)" if len(locs) > 1 else ""
    hint = f" (still defined in new vendor module {vendor_hint}: check it does not carry the style)" if vendor_hint else ""
    return f"CLASH {kind} {name}: used in {locs[0]}{more}, defined in old Atlas {where}, gone in new Atlas{hint}"


def cmd_snap(a):
    snap = snap_dir(a.app, a.own, a.vendor)
    text = json.dumps(snap, indent=1, sort_keys=True) + "\n"
    if a.o:
        with open(a.o, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"wrote {a.o}")
    else:
        sys.stdout.write(text)
    A, P = snap["atlas"], snap["app"]
    print(f"info: atlas {A['version']} present={A['present']} files={A['files']} variables={len(A['variables'])} "
          f"mixins={len(A['mixins'])} classes={len(A['classes'])} placeholders={len(A['placeholders'])} "
          f"modules={','.join(A['modules']) or '-'}", file=sys.stderr)
    print(f"info: app own styling files={len(P['files'])} modules={','.join(P['own_modules']) or '-'} "
          f"vendor-skipped={','.join(P['vendor_modules']) or '-'} uses: variables={len(P['uses']['variables'])} "
          f"mixins={len(P['uses']['mixins'])} classes={len(P['uses']['classes'])} "
          f"extends={len(P['uses']['extends'])}", file=sys.stderr)
    return 0


def cmd_diff(a):
    old = load_side(a.old, a.own, a.vendor)
    new = load_side(a.new, a.own, a.vendor)
    rows, msg = diff(old, new, a.client)
    if msg:
        print(msg)
        return 3
    for kind, name, locs, where, hint in rows:
        print(fmt_clash(kind, name, locs, where, hint))
    cnt = {k: sum(1 for r in rows if r[0] == k) for k in ("variable", "mixin", "class", "extend", "dojo-table", "react-wrapper")}
    tail = (f", {cnt['dojo-table']} dojo-table" if cnt["dojo-table"] else "") + (f", {cnt['react-wrapper']} react-wrapper" if cnt["react-wrapper"] else "")
    print(f"theme clash: {len(rows)} clashes ({cnt['variable']} variables, {cnt['mixin']} mixins, "
          f"{cnt['class']} classes, {cnt['extend']} extends{tail}); Atlas {old['atlas']['version']} -> "
          f"{new['atlas']['version']}")
    print(f"info: old Atlas {len(old['atlas']['variables'])} variables, {len(old['atlas']['mixins'])} mixins, "
          f"{len(old['atlas']['classes'])} classes, {len(old['atlas']['placeholders'])} placeholders; new Atlas "
          f"{len(new['atlas']['variables'])} variables, {len(new['atlas']['mixins'])} mixins, "
          f"{len(new['atlas']['classes'])} classes, {len(new['atlas']['placeholders'])} placeholders; new app uses "
          f"{len(new['app']['uses']['variables'])} variables, {len(new['app']['uses']['mixins'])} mixins, "
          f"{len(new['app']['uses']['classes'])} classes, {len(new['app']['uses']['extends'])} extend targets "
          f"in {len(new['app']['files'])} own files")
    ov, nv = old["atlas"]["version"], new["atlas"]["version"]
    d = default_changes(old, new)
    if d is None:
        print("atlas defaults: not compared (a snapshot predates default values: snap it again)")
        return 1 if rows else 0
    for r in d["changed"]:
        print(fmt_default(r, ov, nv))
    for kind, e in d["external"]:
        print(fmt_external(kind, e, ov, nv, d["custom"], d["switch"]))
    bycat = ", ".join(f"{c} {sum(1 for r in d['changed'] if r['cat'] == c)}" for c in CATS if any(r["cat"] == c for r in d["changed"]))
    print(f"atlas defaults: {len(d['changed'])} changed and not set by the app" + (f" ({bycat})" if bycat else "")
          + f", {len(d['overridden'])} changed and set by the app (not listed), {d['derived']} follow another changed one (not listed); "
          f"Atlas {ov} -> {nv}")
    if a.restore_out:
        n = write_restore(a.restore_out, d, ov, nv)
        print(f"restore file: {a.restore_out} ({n} of {len(d['changed'])} variables written, for you to apply; not applied)")
    if a.causes and not d["changed"]:
        drop_causes(a.causes)   # a line left by an earlier run would claim changed defaults that are no longer there
    if a.causes and d["changed"]:
        cats = ", ".join(c for c in CATS if any(r["cat"] == c for r in d["changed"]))
        write_causes(a.causes, f"Atlas {ov} -> {nv} changed {len(d['changed'])} default variables this app's theme does not set ({cats}): "
                               "a different font, corner radius, colour or top bar height is the cause, not lost content "
                               "(theme_clash.py diff lists them)")
    new_ext = any(k == "new" for k, _ in d["external"])
    return 1 if (rows or d["changed"] or new_ext) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snap")
    s.add_argument("app")
    s.add_argument("-o", metavar="OUT.json")
    d = sub.add_parser("diff")
    d.add_argument("old", help="old app dir or snap json")
    d.add_argument("new", help="new app dir or snap json")
    d.add_argument("--client", choices=("react", "dojo"), default="react",
                   help="client the NEW app runs on (default react: the Dojo table rules are then reported)")
    d.add_argument("--restore-out", metavar="FILE", help="write the old Atlas values of the listed default variables here, for the owner to apply (never applied)")
    d.add_argument("--causes", metavar="FILE", help="(re)write this tool's line in a screen-cause file for shotdiff.py --causes")
    for p in (s, d):
        p.add_argument("--own", type=lambda x: set(filter(None, x.split(","))), default=set(),
                       help="modules to treat as the app's own styling even if vendor-looking")
        p.add_argument("--vendor", type=lambda x: set(filter(None, x.split(","))), default=set(),
                       help="modules to treat as vendor (never judged)")
    a = ap.parse_args(argv)
    try:
        return cmd_snap(a) if a.cmd == "snap" else cmd_diff(a)
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
