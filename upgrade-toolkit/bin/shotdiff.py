#!/usr/bin/env python3
"""shotdiff.py: compare the old app's screenshots with the new app's, pair by pair, so a page that renders but shows
less than before cannot PASS.

Why: in run E4 a module update added a constant (default False) that hides most rows from the dashboard charts. The
menu journey reached the page and PASSed, constcheck listed the constant as INFO, every other rung was green. The old
and new screenshots of that page were side by side in the work folder and nobody compared them. Run E5b caught it by
looking.

  shotdiff.py OLD NEW [--accept accept.txt] [--threshold 0.06] [--lost 0.03] [--md out.md] [--json out.json]

OLD and NEW are two journey run folders (run_journeys.py <work>/<label>, holding shots-<Role>/*.png), two work folders
(one label folder inside each), or any two folders of PNG files. Screenshots pair by relative path; a trailing
"-NOT-REACHED" is not part of the name, so a step that was reached before and not after still pairs (and is INVALID).

Per pair the images are reduced to a grid of cells (grey level mean and spread per cell):
  changed   fraction of cells whose mean or spread moved by more than a small tolerance
  lost      fraction of cells that had content in OLD (spread above the flat level) and are flat in NEW
Verdicts:
  PASS      changed <= threshold and lost <= lost-limit and same page size
  REVIEW    more changed than that, or content lost, or the page size changed: look at both images and write down
            why the difference is expected (accept.txt), or treat it as a regression. Also REVIEW: the progress-bar
            detector fires on BOTH sides at the same row (within SAME_Y px) and the pair is under the thresholds
            ("indicator on both sides, images equal"; T5-18 a file-upload field, T6-15 a static line in a dashboard
            card): retaking cannot change it, so look at the pair once and accept it.
            Also REVIEW, "not comparable: DOM never settled" (GH-254): either side is named ...-UNSETTLED.png, the
            settle wait found no stable window because the DOM mutated all the time (a ticking widget; settle.js
            TICKING). The shot is taken at a fixed point between ticks, so neither PASS nor a loading INVALID is a
            real verdict: open both images and accept with what you saw (PASS*). Checked after LOADING, NOT-REACHED
            and ERROR SCREEN, which still win. Limit: a ticker slower than settle's 250 ms poll is not detected and
            its pair is compared as before.
  PASS*     a REVIEW, or a closable INVALID (STUCK, BASELINE DEFECT), accepted in accept.txt with a reason
  INVALID   a screenshot exists on one side only, or the NEW step was NOT-REACHED, or an image cannot be read,
            or there are no pairs at all, or either side was taken while the page was still loading (E6-17): the file
            is named ...-LOADING.png (smokewalk.js and the journey engine copy wait for the page to settle and mark it
            when it does not), or the image shows the Mendix progress bar on one side only, or on both sides of a pair
            that changed (a thin centred bar in an otherwise empty white box, see loading_marker). A loading screen
            says nothing about the page; take the shot again. A -LOADING pair, a progress-bar INVALID and a NEW-only
            NOT-REACHED pair can never be accepted. Closable by an accept line after a look (PASS*):
              STUCK            (a -STUCK on ONE side only, with images pixel-identical below the top 10 px, is PASS:
                               the theme's thin top bar fooled settle.js on one side, N1-8; both sides STUCK stays INVALID)
                               ...-STUCK.png on either side: settle.js saw the indicator stay while the DOM stood still
                               (an empty 10.6 Data grid 2, an error page, T7-22); it will not finish, retaking cannot help
              BASELINE DEFECT  the OLD step was NOT-REACHED (T1-24: NOT-REACHED on both sides used to PASS); fix the
                               plan, or accept it as a baseline defect (the report lists it apart)
              ERROR SCREEN     (AGO1) the visible text beside the shot (NAME.txt) shows the Mendix error message ("An error
                               occurred, please contact your system administrator", ERROR_TEXT) on BOTH sides: pixels and
                               text matched and the pair PASSed although neither side shows the page. Accept it only as a
                               baseline defect after a look. On the NEW side only it is INVALID and never accepted (the
                               error is new). A pair without both .txt sidecars is judged on pixels only and this check
                               cannot fire. Matched: a line that starts with "An error (has) occurred" (or "occured") and
                               ends there or goes on after punctuation straight after it. Limits: "An error occurred while
                               ..." (no punctuation straight after "occurred") is not caught; a Data grid 2 cell whose
                               whole text is "An error occurred" counts as the dialog (a known false positive); the
                               dialog's innerText layout is not yet proved against a captured real dialog.

accept.txt, one line per accepted pair (T7-28: pair NAMES repeat on every rung, an accept for rung 1 silently accepted
a different, broken rung-2 image):
  fnmatch-pattern-on-the-pair-name [@sha256:<12 hex of the NEW image>] # reason (required)
Every REVIEW and INVALID line prints the NEW image's hash ("new @sha256:..."). A pinned line matches only that image;
another NEW image of the same name is judged again ("pinned to another image"). An unpinned line still matches by
name, and its PASS* says "unpinned accept". Keep one accept file per rung.
Masked pin (B4T2-17: a page with per-run content, a created row's id or ${RUN_ID} text, rows an earlier journey added,
gets a new file hash every run, so a plain pin never holds twice and people fell back to unpinned accepts):
  fnmatch-pattern @mask:x,y,w,h[+x,y,w,h...] @sha256:<12 hex of the MASKED image> # reason
The rectangles (pixels, as read off the NEW image) are blanked and the hash is taken over the rest of the image (its
size included, so a page that grew does not match). Everything outside the mask stays pinned. Get the hash with
  shotdiff.py --hash NEW.png --mask x,y,w,h      (a mismatching masked line also prints this image's masked hash)
Bounded: the mask may cover at most MASK_MAX (25%) of the image, a larger one is refused for that pair, and a masked
PASS* says "masked accept: N% not pinned" and is counted apart ("N masked accepts"): weaker than a pin, stronger than
an unpinned line. A mask without a pin is an input error (it would be an unpinned accept).
Every STUCK line prints "ink OLD a% NEW b%", a one-sided STUCK PASS "ink n%" (B4N1-14): the share of grid cells below the top cell row with any content,
so a truly blank page (ink near 0) is told apart from a rendered one named -STUCK.
Visible text (NR1-25): a lost caption is a few pixels and a big regression ("Status" became "Select", a paging text
doubled: changed 4.8 %, PASS). smokewalk.js and the journey engine save the page's visible text next to each shot
(NAME.txt, document.body.innerText). When both sides of a pair have one, the words (letters only, so dates, counts and
ids do not count) are compared as a multiset: any word lost, new, or shown more or fewer times is a REVIEW whatever the
pixel share ("visible text changed: lost Status; new Select"). A pair without both files is judged on pixels only, as
before, and says nothing about text. Accepting works as for any REVIEW.
Content lost outranks a tone change (GF-54): a REVIEW whose lost share is at least LOST_SEVERE (5%; the review floor
--lost is 3%) is still the word REVIEW with the same exit code and the same "N% of the page had content before and is
empty now" text, so every caller that parses them is unchanged, but its detail starts "CONTENT LOST (x a-b%, y c-d% of
the page): ...", the row carries "severity": "content-lost" in --json, the "screens:" count line ends "(N content
lost)" (so the gate row and the cockpit say it too), and the report lists those pairs first, under a "CONTENT LOST:"
line that precedes the pair list. Accepting such a pair works as for any REVIEW. A cell counts as lost when it had
structure (spread above twice the flat level) and is flat now, unless the whole cell was only scaled: a backdrop or
brightness change multiplies the grey values, so the spread shrinks by the same factor as the mean (a light texture of
spread 10 under a backdrop of factor 0.3 has spread 3). A cell whose new spread is within half of (old spread x
new mean / old mean) is a tone change, not lost; real content disappearing leaves the spread near 0 whatever the mean
did. "CONTENT MOVED?" is a question, not a finding: when the cells that went from flat to structured ON THE ROWS OF THE LOST
CONTENT (the lost rows, one grid row either side) are within MOVED_BAND (15%, ASSUMED) of the lost share, about as much
content appeared where the lost content was, so the detail starts "CONTENT MOVED? (...)" and the row carries
"severity": "moved"; it stays a REVIEW (exit 1) but is not counted in "(N content lost)" or ranked first. It does not
prove a reflow: the same shares also read this way when a widget was swapped for a different one in the same place,
and it never says that nothing is missing. Open both images. Field: 6 layout-only pairs measured gained 22-25% against
lost 22-24% (moved); a table rendered as a list measured 7.6% gained against 5.4% lost (29% apart, still CONTENT LOST).
Only gained cells on the rows that lost content (+-MOVED_ROWS, not the span between two separate losses) count.
Gained content on other rows (a banner, a feedback button, a language selector added elsewhere) does not offset a loss:
a removed chart plus an unrelated banner below stays CONTENT LOST. Known misses, both quiet: a block that moved to
other rows (down the page) is not matched and reads CONTENT LOST, a false alarm; and a widget replaced in place by
something of the same size reads CONTENT MOVED?, so a real loss can hide behind that question mark. A darker replacement
with a faint leftover spread (2-4) can escape scaled() and read as moved or tone, never as lost.
Honest limits: LOST_SEVERE is a field-calibrated guess, not a derived number (one field page that lost a card
grid, a badge and a chart measured 17%; removing one of three charts on the control page measures about 6.7%, which
is why it is 5% and not the earlier 8%); a page that only moved a widget also loses cells at its old place. Which
widget is gone is not read from the pixels: the lost area names where to look; widgetrender.js needs a running app,
so it is not wired in here.
Exit: 0 = only PASS / PASS*, 1 = open REVIEW, 2 = INVALID.
"""
import argparse, fnmatch, hashlib, json, os, re, struct, sys, zlib

NR = re.compile(r"-NOT-REACHED(?=\.png$)")
LOADING = re.compile(r"-LOADING(?=\.png$)")
STUCK = re.compile(r"-STUCK(?=\.png$)")
UNSETTLED = re.compile(r"-UNSETTLED(?=\.png$)")   # GH-254: settle.js found no stable window (ticking DOM)
BAND = 10              # px: top rows where the theme's thin top bar counts as a loading indicator (N1-8)
SAME_Y = 4             # px: the indicator row on both sides counts as the same place within this distance
PIN = re.compile(r"^(?P<pat>.*?)(?:\s+@mask:(?P<mask>\S+))?(?:\s+@sha256:(?P<sha>[0-9a-fA-F]{12,64}))?$")
MASK_MAX = 0.25        # B4T2-17: a masked pin may leave at most this share of the image unpinned
GRID_W = 48            # cells across; rows follow the aspect ratio
TOL_MEAN, TOL_SPREAD, FLAT = 14.0, 10.0, 4.0
MOVED_ROWS = 1         # GF-54 r3: grid rows around the lost rows in which gained cells count toward a reflow (cells are ~10 px)
MOVED_BAND = 0.15      # GF-54 r2: gained and lost shares within this fraction of the larger = a reflow (content moved, not gone); ASSUMED (field: 4 % apart = reflow, 29 % apart = real loss)
# AGO1 (walk-and-journeys 5): the Mendix client's generic error text, in the visible text beside a shot. "occured" too: the
# field report quoted the dialog with that spelling. The phrase must start a line of the text (the dialog body starts its own
# line in innerText) and either end it or be followed straight away by punctuation, after which anything may follow on that
# line ("..., please contact your system administrator. x", "... Details", "... Error code 500"). Not the dialog: a page that
# only mentions "error" (an "Error log" menu), a grid row "ops<TAB>Failed<TAB>An error occurred while sending the message",
# help text "if an error occurred during import, retry", and "An error occurred while ..." alone on a line (no punctuation
# straight after "occurred": not caught, also when a real dialog says so). Known false positive: a Data grid 2 cell whose
# whole text is "An error occurred". U+00A0 counts as a space. Not yet proved against a captured real dialog's innerText.
_SP = "[ \\t\\r\\u00a0]"
ERROR_TEXT = re.compile(rf"^{_SP}*an{_SP}+error{_SP}+(?:has{_SP}+)?occurr?ed(?:{_SP}*$|[,.;:!][^\n]*)", re.I | re.M)
LOST_SEVERE = 0.05     # GF-54: lost share at which a REVIEW is ranked above a tone change (floor --lost 0.03; field case 0.17, one chart of three ~0.067; a guess)


def find_root(p):
    """A work folder holds one label folder (with shots-*); a label folder holds shots-*; else the folder itself."""
    p = os.path.abspath(p)
    if not os.path.isdir(p):
        sys.exit(f"shotdiff: INVALID, no folder {p}")
    if any(d.startswith("shots-") for d in os.listdir(p)):
        return p
    labels = [d for d in sorted(os.listdir(p)) if os.path.isdir(os.path.join(p, d))
              and any(x.startswith("shots-") for x in os.listdir(os.path.join(p, d)))]
    if len(labels) == 1:
        return os.path.join(p, labels[0])
    if len(labels) > 1:
        sys.exit(f"shotdiff: INVALID, {p} holds several run labels {labels}; name one")
    return p


def shots(root):
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in ("engine", "artifacts", "node_modules")]
        for f in fns:
            if f.lower().endswith(".png"):
                full = os.path.join(dp, f)
                rel = os.path.relpath(full, root)
                key = UNSETTLED.sub("", STUCK.sub("", LOADING.sub("", NR.sub("", rel))))
                out[key] = (full, bool(NR.search(rel)), bool(LOADING.search(rel)), bool(STUCK.search(rel)),
                            bool(UNSETTLED.search(rel)))
    return out


def _png_grey(path):
    """Minimal PNG reader (8-bit, non-interlaced, grey/RGB/RGBA/grey+alpha) for hosts without PIL."""
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        n, = struct.unpack(">I", data[pos:pos + 4]); typ = data[pos + 4:pos + 8]; body = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or inter:
                raise ValueError("only 8-bit non-interlaced PNG")
            bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
        elif typ == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat); stride = w * bpp
    prev = bytearray(stride); rows = []
    for y in range(h):
        f = raw[y * (stride + 1)]; line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0; b = prev[i]; c = prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append([line[x * bpp] if bpp <= 2 else (line[x * bpp] * 3 + line[x * bpp + 1] * 6 + line[x * bpp + 2]) // 10
                     for x in range(w)])
        prev = line
    return w, h, rows


def grey(path):
    try:
        from PIL import Image
        im = Image.open(path).convert("L")
        return im.size[0], im.size[1], im
    except ImportError:
        w, h, rows = _png_grey(path)
        return w, h, rows


def cells(path, rows_n=None):
    """Return (width, height, grid of (mean, spread)) with GRID_W cells across."""
    w, h, img = grey(path)
    cw = w / GRID_W
    rn = rows_n or max(1, round(h / cw))
    ch = h / rn
    grid = []
    try:
        from PIL import Image  # noqa: F401
        px = img.load()
        get = lambda x, y: px[x, y]
    except ImportError:
        get = lambda x, y: img[y][x]
    step = max(1, int(min(cw, ch) // 6))
    for r in range(rn):
        row = []
        for c in range(GRID_W):
            x0, x1 = int(c * cw), max(int(c * cw) + 1, int((c + 1) * cw))
            y0, y1 = int(r * ch), max(int(r * ch) + 1, int((r + 1) * ch))
            vals = [get(x, y) for y in range(y0, min(y1, h), step) for x in range(x0, min(x1, w), step)]
            m = sum(vals) / len(vals)
            sd = (sum((v - m) ** 2 for v in vals) / len(vals)) ** 0.5
            row.append((m, sd))
        grid.append(row)
    return w, h, grid


def loading_marker(path):
    """Row of a Mendix progress bar in the image, or None (E6-17).

    The page-load progress indicator is a white box near the top, horizontally centred, holding one thin bar (a light
    track with a dark moving part) and nothing else. Measured on the E6 MonitoringDashboard smoke shot: box 250x42,
    bar 2 px high and 216 px wide at the page centre, dark part 54 px. A page divider is wider than the box or has no
    dark part, and real content is not surrounded by an empty white box, so this does not fire on finished pages."""
    w, h, img = grey(path)
    try:
        from PIL import Image  # noqa: F401
        px = img.load()
        get = lambda x, y: px[x, y]
    except ImportError:
        get = lambda x, y: img[y][x]
    cx = w // 2
    x0, x1 = max(0, cx - 220), min(w, cx + 220)
    for y in range(12, min(h, 1600) - 16):
        row = [get(x, y) for x in range(x0, x1)]
        x = 0
        while x < len(row):
            if row[x] > 250:
                x += 1; continue
            e = x
            while e < len(row) and row[e] <= 250:
                e += 1
            a, b = x0 + x, x0 + e          # run [a, b)
            x = e
            if not (100 <= b - a <= 400) or abs((a + b) // 2 - cx) > 60:
                continue
            if sum(1 for v in row[a - x0:b - x0] if v < 200) < 15:
                continue
            t = 1
            while t < 5 and y + t < h and sum(1 for xx in range(a, b) if get(xx, y + t) <= 250) > (b - a) // 2:
                t += 1
            if t > 4:
                continue
            pad = [yy for yy in list(range(y - 12, y - 2)) + list(range(y + t + 2, min(h, y + t + 12)))]
            if all(get(xx, yy) >= 252 for yy in pad for xx in range(a, b, 2)):
                return y
    return None


def equal_below_band(a, b, band=BAND):
    """True when both images have the same size and every pixel below the top `band` rows is identical (N1-8: the
    theme's thin top bar is the only place a loading indicator may differ between two shots of the same page)."""
    wa, ha, ia = grey(a)
    wb, hb, ib = grey(b)
    if (wa, ha) != (wb, hb):
        return False
    try:
        from PIL import Image  # noqa: F401
        return ia.tobytes()[band * wa:] == ib.tobytes()[band * wa:]
    except ImportError:
        return ia[band:] == ib[band:]


WORD = re.compile(r"[^\W\d_]{2,}")


def text_diff(old_png, new_png):
    """None when either side has no NAME.txt sidecar, else (lost, new): word lists (with 'xN' for a repeat count) from
    comparing the visible words of both pages as a multiset (NR1-25)."""
    import collections
    po, pn = old_png[:-4] + ".txt", new_png[:-4] + ".txt"
    if not (os.path.isfile(po) and os.path.isfile(pn)):
        return None
    cnt = lambda p: collections.Counter(w.lower() for w in WORD.findall(open(p, encoding="utf-8", errors="replace").read()))
    a, b = cnt(po), cnt(pn)
    fmt = lambda c: [w + (f" x{n}" if n > 1 else "") for w, n in sorted(c.items())]
    return fmt(a - b), fmt(b - a)


def error_text(png):
    """The error message in the visible text beside a shot (NAME.txt), else None; None too when there is no sidecar."""
    p = png[:-4] + ".txt"
    if not os.path.isfile(p):
        return None
    m = ERROR_TEXT.search(open(p, encoding="utf-8", errors="replace").read())
    return re.sub(r"\s+", " ", m.group(0)).strip()[:80] if m else None


def scaled(om, osd, nm, nsd):
    """GF-54: True when the cell was only toned: its spread shrank by about the factor its mean moved by (a darkening
    backdrop multiplies every grey value, so a low-contrast texture of spread 10 at x0.3 has spread 3 and is still
    there). Vanished content leaves the spread near 0 whatever the mean did."""
    if om < 1:
        return False
    expect = osd * nm / om
    return expect >= 1.0 and abs(nsd - expect) <= 0.5 * expect


def compare(old, new):
    ow, oh, og = cells(old)
    nw, nh, ng = cells(new)
    rows = min(len(og), len(ng))
    changed = lost = gained = total = 0
    lr, lc, gr = [], [], []
    for r in range(rows):
        for c in range(GRID_W):
            (om, osd), (nm, nsd) = og[r][c], ng[r][c]
            total += 1
            if abs(om - nm) > TOL_MEAN or abs(osd - nsd) > TOL_SPREAD:
                changed += 1
            if osd > FLAT * 2 and nsd <= FLAT and not scaled(om, osd, nm, nsd):
                lost += 1
                lr.append(r); lc.append(c)
            elif osd <= FLAT and nsd > FLAT * 2:   # GF-54: flat before, structured now (the mirror of lost)
                gained += 1
                gr.append(r)
    extra = abs(len(og) - len(ng)) * GRID_W   # rows on one side only count as changed
    total += extra; changed += extra
    # GF-54 r3: a reflow puts the content back on the same rows (or the lost box spans the page); gained cells on rows
    # well away from every lost row (a banner or button added elsewhere) are not the lost content coming back
    lrs = {x + d for x in lr for d in range(-MOVED_ROWS, MOVED_ROWS + 1)}   # the rows that lost content, +-MOVED_ROWS
    near = sum(1 for r in gr if r in lrs)
    return {"old_size": [ow, oh], "new_size": [nw, nh], "changed": round(changed / total, 4) if total else 1.0,
            "lost": round(lost / total, 4) if total else 0.0,
            "gained": round(gained / total, 4) if total else 0.0,
            "gained_near": round(near / total, 4) if total else 0.0,
            "lost_box": [round(100 * min(lc) / GRID_W), round(100 * (max(lc) + 1) / GRID_W),
                         round(100 * min(lr) / rows), round(100 * (max(lr) + 1) / rows)] if lr else None}


def parse_mask(text):
    """'x,y,w,h[+x,y,w,h...]' -> [(x, y, w, h)] (B4T2-17); ValueError on anything else."""
    out = []
    for part in text.split("+"):
        v = [int(t) for t in part.split(",")]
        if len(v) != 4 or min(v) < 0 or v[2] == 0 or v[3] == 0:
            raise ValueError(f"mask {part!r}: want x,y,w,h with w and h above 0")
        out.append(tuple(v))
    return out


def masked_sha(path, mask):
    """(sha256 hex over the image with the mask rectangles blanked, share of the image masked) (B4T2-17). Always the
    plain decoder, never PIL: the hash must not depend on which grey conversion the host has."""
    w, h, rows = _png_grey(path)
    cover = [[False] * w for _ in range(h)]
    for x, y, mw, mh in mask:
        for yy in range(min(y, h), min(y + mh, h)):
            r, c = rows[yy], cover[yy]
            for xx in range(min(x, w), min(x + mw, w)):
                r[xx] = 0; c[xx] = True
    masked = sum(sum(c) for c in cover)
    d = hashlib.sha256(f"{w}x{h}:".encode())
    for r in rows:
        d.update(bytes(r))
    return d.hexdigest(), masked / float(w * h)


def ink(path):
    """Share of grid cells below the top cell row that hold any content (spread above FLAT), B4N1-14."""
    _, _, g = cells(path)
    body = [c for row in g[1:] for c in row]
    return sum(1 for _, sd in body if sd > FLAT) / len(body) if body else 0.0


def read_accept(path):
    """Lines 'pattern [@mask:...] [@sha256:<hex>] # reason' -> [(pattern, pinned hash or None, reason, mask or None)]."""
    accept = []
    for line in open(path):
        if line.strip() and not line.lstrip().startswith("#"):
            pat, _, why = line.partition("#")
            if not why.strip():
                sys.exit(f"shotdiff: {path}: {pat.strip()!r} has no reason; write '# why this change is expected'")
            m = PIN.match(pat.strip())
            if "@" in m.group("pat"):   # a mistyped pin (short hash, no space) became part of the pattern: never matches
                sys.exit(f"shotdiff: {path}: {pat.strip()!r}: the pin must be ' @sha256:<12 to 64 hex>' as printed on "
                         "the pair's line (a mask goes before it: ' @mask:x,y,w,h @sha256:<hash>')")
            mask = None
            if m.group("mask"):
                if not m.group("sha"):
                    sys.exit(f"shotdiff: {path}: {pat.strip()!r}: a mask needs the masked pin ' @sha256:<hash>' "
                             "(shotdiff.py --hash NEW.png --mask ...): a mask alone would be an unpinned accept")
                try:
                    mask = parse_mask(m.group("mask"))
                except ValueError as e:
                    sys.exit(f"shotdiff: {path}: {pat.strip()!r}: {e}")
            accept.append((m.group("pat").strip(), (m.group("sha") or "").lower() or None, why.strip(), mask))
    return accept


def sha(path):
    """First 12 hex of the sha256 of the image file: what an accept line pins (T7-28)."""
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]
    except OSError:
        return "?"


def match_accept(key, h, accept, path=None):
    """(reason or None, note). A pinned line matches only the image it was written for; an unpinned one says so; a
    masked one (B4T2-17) matches the image outside its mask and says how much it leaves unpinned."""
    other, notes = None, []
    for pat, pin, why, *rest in accept:
        mask = rest[0] if rest else None
        if not fnmatch.fnmatch(key, pat):
            continue
        if pin is None:
            return why, f"unpinned accept: add @sha256:{h} to the line"
        if mask:
            try:
                mh, share = masked_sha(path, mask)
            except Exception as e:  # noqa: BLE001  an unreadable image never matches a masked pin
                notes.append(f"masked line not applied: {e}"); continue
            if share > MASK_MAX:
                notes.append(f"mask covers {share:.0%} of the image, more than {MASK_MAX:.0%}: refused"); continue
            if mh.startswith(pin):
                return why, f"masked accept: {share:.1%} not pinned"
            notes.append(f"masked line pinned to another image @sha256:{pin}; this image masked @sha256:{mh[:12]}")
            continue
        if h.startswith(pin) or pin.startswith(h):
            return why, ""
        other = other or pin
    if other:
        notes.insert(0, f"accept line pinned to another image @sha256:{other}")
    if notes:
        return None, "; ".join(notes) + ", look at this pair again"
    return None, ""


def run(ro, rn, threshold=0.06, lost=0.03, accept=()):
    """Pair and judge every screenshot under the two roots; returns rows {pair, verdict, detail, sha, changed, lost}."""
    so, sn = shots(ro), shots(rn)
    res = []
    for key in sorted(set(so) | set(sn)):
        row = {"pair": key}
        res.append(row)
        if key not in sn:
            row.update(verdict="INVALID", detail="no NEW screenshot (journey or step missing after the upgrade)")
            continue
        h = row["sha"] = sha(sn[key][0])

        def judge(verdict, detail, closable):
            """An open verdict. REVIEW, STUCK and BASELINE DEFECT are closable: an accept line makes them PASS*."""
            hit, note = match_accept(key, h, accept, sn[key][0])
            if hit and closable:
                row.update(verdict="PASS*", detail=f"{detail} (accepted: {hit})" + (f" [{note}]" if note else ""))
                row["unpinned"] = note.startswith("unpinned")
                row["masked"] = note.startswith("masked accept")
            elif hit:
                row.update(verdict=verdict, detail=f"{detail}; new @sha256:{h} [accept line refused: this pair can "
                                                   "never be accepted]")
            else:
                row.update(verdict=verdict, detail=f"{detail}; new @sha256:{h}" + (f" [{note}]" if note else ""))

        if key not in so:
            judge("INVALID", "no OLD screenshot: run the same journey on the old app first", False)
            continue
        o, n = so[key], sn[key]
        if n[1] and not o[1]:
            judge("INVALID", "NEW step NOT-REACHED, OLD reached it", False)
            continue
        if o[2] or n[2]:
            side = " and ".join(s for s, v in (("OLD", o[2]), ("NEW", n[2])) if v)
            judge("INVALID", f"{side} screenshot taken while the page was still loading (-LOADING): "
                             "take it again once the page has settled", False)
            continue
        if o[1]:   # T1-24: NOT-REACHED on the OLD side says nothing about the page, on either side
            judge("INVALID", "BASELINE DEFECT: OLD step NOT-REACHED" + (" and NEW too" if n[1] else ", NEW reached it")
                  + ": fix the plan, or accept it as a baseline defect after a look", True)
            continue
        eo, en = error_text(o[0]), error_text(n[0])
        if eo or en:   # AGO1: the same error on both sides matched on pixels and text and PASSed; it shows no page
            if eo and en:
                judge("INVALID", f'ERROR SCREEN: OLD and NEW both show "{en}": neither side shows the page; fix the '
                                 "error, or accept it as a baseline defect after a look", True)
            elif en:
                judge("INVALID", f'ERROR SCREEN: NEW shows "{en}", OLD does not: the error is new', False)
            else:
                judge("INVALID", f'ERROR SCREEN: OLD shows "{eo}", NEW does not: the baseline shot shows no page to '
                                 "compare with; fix the baseline, or accept it after a look", True)
            continue
        if o[4] or n[4]:
            # GH-254: the DOM never stood still (a ticking widget): the shot is a chance moment, not a settled page
            side = " and ".join(s for s, v in (("OLD", o[4]), ("NEW", n[4])) if v)
            try:
                cg = f"; changed {compare(o[0], n[0])['changed']:.1%} (not a verdict)"
            except Exception:
                cg = ""
            judge("REVIEW", f"not comparable: DOM never settled ({side} -UNSETTLED: settle.js saw the DOM mutate in "
                            f"every poll, no stable window; the walk or journey log has the rate){cg}: open both "
                            "images and accept with what you saw", True)
            continue
        if o[3] != n[3]:
            # N1-8: STUCK on one side only. settle.js reads the theme's thin top bar as an indicator, so the same page
            # can be named -STUCK on one side and settled on the other. Pixel-identical below the top BAND rows
            # means both sides show the same page: not judged per side. Any other content: still INVALID STUCK.
            try:
                same = equal_below_band(o[0], n[0])
            except Exception:
                same = False
            if same:
                try:   # B4N1-14: say how much of the page is there, so a blank page under the bar is visible
                    ik = f", ink {ink(n[0]):.1%}"
                except Exception:
                    ik = ", ink ?"
                row.update(verdict="PASS", detail=f"{'OLD' if o[3] else 'NEW'} named -STUCK, other side settled; images "
                                                  f"equal below the top {BAND} px (indicator only{ik})")
                continue
        if o[3] or n[3]:
            side = " and ".join(s for s, v in (("OLD", o[3]), ("NEW", n[3])) if v)
            try:   # B4N1-14: a rendered page and a blank one look alike in a verdict line; the ink share tells them apart
                ik = f"; ink OLD {ink(o[0]):.1%} NEW {ink(n[0]):.1%}"
            except Exception:
                ik = "; ink ?"
            judge("INVALID", f"STUCK: {side} loading indicator never went away while the page stood still (empty grid, "
                             f"error page): open both images, then accept with what you saw, or repair{ik}", True)
            continue
        try:
            yo, yn = loading_marker(o[0]), loading_marker(n[0])
            m = compare(o[0], n[0])
        except Exception as e:
            row.update(verdict="INVALID", detail=f"cannot read: {e}")
            continue
        row.update(m)
        why = []
        if m["old_size"] != m["new_size"]:
            why.append(f"page size {m['old_size'][0]}x{m['old_size'][1]} -> {m['new_size'][0]}x{m['new_size'][1]}")
        if m["changed"] > threshold:
            why.append(f"{m['changed']:.0%} of the page changed")
        if m["lost"] > lost:
            why.append(f"{m['lost']:.0%} of the page had content before and is empty now")
        if yo is not None or yn is not None:
            bar = " and ".join(f"{s} (progress bar at y={y})" for s, y in (("OLD", yo), ("NEW", yn)) if y is not None)
            if yo is not None and yn is not None and abs(yo - yn) <= SAME_Y and not why:
                # T5-18 / T6-15: the same "bar" at the same place on two equal images is page content, not loading
                judge("REVIEW", f"indicator on both sides, images equal: {bar}, changed {m['changed']:.1%}: "
                                "open both images; accept when the page is complete, take both again when it is a "
                                "loading screen", True)
            else:
                judge("INVALID", f"loading indicator in the {bar} screenshot: the page had not finished loading; "
                                 "take it again", False)
            continue
        td = text_diff(o[0], n[0])
        if td and (td[0] or td[1]):
            cut = lambda ws: ", ".join(ws[:8]) + (f" (+{len(ws) - 8} more)" if len(ws) > 8 else "")
            why.append("visible text changed: " + "; ".join(x for x in (f"lost {cut(td[0])}" if td[0] else "",
                                                                       f"new {cut(td[1])}" if td[1] else "") if x))
        if not why:
            row.update(verdict="PASS", detail=f"changed {m['changed']:.1%}, lost {m['lost']:.1%}"
                                              + (", text same" if td is not None else ""))
        else:
            severe = m["lost"] >= LOST_SEVERE and m["lost"] > lost and m.get("lost_box")
            detail = "; ".join(why)
            moved = bool(severe) and abs(m["gained_near"] - m["lost"]) <= MOVED_BAND * max(m["gained_near"], m["lost"])
            if severe:
                bx = m["lost_box"]
                detail = (f"CONTENT MOVED? (x {bx[0]}-{bx[1]}%, y {bx[2]}-{bx[3]}% of the page; {m['gained_near']:.0%} gained as "
                          f"{m['lost']:.0%} was lost on the same rows; not proof of a reflow, open both images and check nothing is missing): " if moved else
                          f"CONTENT LOST (x {bx[0]}-{bx[1]}%, y {bx[2]}-{bx[3]}% of the page): ") + detail
            judge("REVIEW", detail, True)
            if severe and row["verdict"] == "REVIEW":
                row["severity"] = "moved" if moved else "content-lost"
    return res


def read_causes(path):
    """'pattern # cause' lines; a missing file is no causes (the gate passes it only when it exists)."""
    out = []
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return out
    for ln in lines:
        pat, _, cause = ln.partition("#")
        if pat.strip() and cause.strip() and not ln.lstrip().startswith("#"):
            out.append((pat.strip(), re.sub(r"\s*\[[\w-]+\]$", "", cause.strip())))   # writer tag "[gridlayout]" off
    return out


def add_causes(res, causes):
    """An open REVIEW on pixels only (layout moved, text the same) names every matching known cause, so the person is
    pointed at the repair instead of a bare '17% changed' (cold run: every Data grid 2 cell on its own row, text equal).
    A REVIEW with a visible text change is a different kind of difference and gets no cause."""
    for r in res:
        if r["verdict"] != "REVIEW" or "visible text changed" in r["detail"]:
            continue
        hit = []
        for pat, cause in causes:
            if fnmatch.fnmatch(r["pair"], pat) and cause not in hit:
                hit.append(cause)   # every matching cause is named: two writers (gridlayout, keptstyle) can both own a pixel REVIEW
        if hit:
            r["cause"] = "; ".join(hit)
            r["detail"] += f" -> likely cause: {r['cause']}"


def counts_line(res):
    """'screens: N PASS, N PASS*, N REVIEW, N INVALID' (+ unpinned accepts): the line the gate cites (T1-26, T4-17)."""
    c = {k: sum(1 for r in res if r["verdict"] == k) for k in ("PASS", "PASS*", "REVIEW", "INVALID")}
    up = sum(1 for r in res if r.get("unpinned"))
    mk = sum(1 for r in res if r.get("masked"))
    cl = sum(1 for r in res if r.get("severity") == "content-lost")
    extra = [f"{up} unpinned accepts"] * bool(up) + [f"{mk} masked accepts"] * bool(mk) + [f"{cl} content lost"] * bool(cl)
    return c, "screens: " + ", ".join(f"{v} {k}" for k, v in c.items()) + (f" ({', '.join(extra)})" if extra else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", nargs="?"); ap.add_argument("new", nargs="?")
    ap.add_argument("--hash", metavar="PNG", help="print the pin for PNG (with --mask: the masked pin, B4T2-17) and exit")
    ap.add_argument("--mask", help="with --hash: x,y,w,h[+x,y,w,h...] rectangles to leave out of the pin")
    ap.add_argument("--accept", help="'fnmatch-pattern [@sha256:<hash>] # reason', one per line: an expected REVIEW "
                                     "(or a looked-at STUCK / BASELINE DEFECT pair) becomes PASS*")
    ap.add_argument("--threshold", type=float, default=0.06, help="changed-cell fraction above which a pair is REVIEW")
    ap.add_argument("--lost", type=float, default=0.03, help="lost-content fraction above which a pair is REVIEW")
    ap.add_argument("--causes", help="'fnmatch-pattern # cause', one per line (repair/gridlayout.py writes one): a known "
                                     "layout cause the toolkit found, named on each open pixel REVIEW of a matching pair")
    ap.add_argument("--md"); ap.add_argument("--json")
    a = ap.parse_args()
    if a.hash:
        try:
            if a.mask:
                mh, share = masked_sha(a.hash, parse_mask(a.mask))
                if share > MASK_MAX:
                    sys.exit(f"shotdiff: mask covers {share:.0%} of {a.hash}, more than {MASK_MAX:.0%}: pin less away")
                print(f"@mask:{a.mask} @sha256:{mh[:12]}  ({share:.1%} of the image not pinned)")
            else:
                print(f"@sha256:{sha(a.hash)}")
        except (OSError, ValueError, KeyError) as e:
            sys.exit(f"shotdiff: {a.hash}: {e}")
        sys.exit(0)
    if not (a.old and a.new):
        ap.error("OLD and NEW are required (or --hash PNG)")
    ro, rn = find_root(a.old), find_root(a.new)
    res = run(ro, rn, a.threshold, a.lost, read_accept(a.accept) if a.accept else [])
    if not res:
        print(f"shotdiff: INVALID, no screenshots under {ro} or {rn}", file=sys.stderr); sys.exit(2)
    if a.causes:
        add_causes(res, read_causes(a.causes))
    order = {"INVALID": 0, "REVIEW": 1, "PASS*": 2, "PASS": 3}
    res.sort(key=lambda r: (order[r["verdict"]], r.get("severity") != "content-lost", r["pair"]))
    counts = {k: sum(1 for r in res if r["verdict"] == k) for k in order}
    lines = [f"# shotdiff {ro} -> {rn}", "", f"pairs {len(res)}: " + " | ".join(f"{k} {v}" for k, v in counts.items()), ""]
    cl = [r for r in res if r.get("severity") == "content-lost"]
    if cl:
        lines += [f"CONTENT LOST: {len(cl)} open pair(s) had content before and are empty now (listed first among the REVIEW "
                  "pairs, ahead of any tone or layout change): " + ", ".join(r["pair"] for r in cl[:8])
                  + (f" (+{len(cl) - 8} more)" if len(cl) > 8 else ""), ""]
    lines += [f"{r['verdict']:7} {r['pair']}  {r['detail']}" for r in res]
    lines += ["", counts_line(res)[1]]
    if any(r.get("unpinned") for r in res):
        lines += ["unpinned accepts match every image of that name, on every rung: add the @sha256 the pair printed; a page "
                  "with per-run content (a created row's id) takes a masked pin: shotdiff.py --hash NEW.png --mask x,y,w,h "
                  "(B4T2-17)"]
    if counts["REVIEW"] or any(r["verdict"] == "INVALID" and ("STUCK" in r["detail"] or "BASELINE DEFECT" in r["detail"] or "ERROR SCREEN: OLD" in r["detail"])
                               for r in res):
        lines += ["", "REVIEW / STUCK / BASELINE DEFECT / ERROR SCREEN: open both images. Expected: add "
                      "'pattern @sha256:<new hash> # what you saw' to this rung's accept file (per-run content: "
                      "'pattern @mask:x,y,w,h @sha256:<masked hash>', see --hash). "
                      "Otherwise it is a regression (empty chart, missing rows, lost widget): repair it."]
    out = "\n".join(lines)
    print(out)
    if a.md:
        open(a.md, "w").write(out + "\n")
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)
    sys.exit(2 if counts["INVALID"] else 1 if counts["REVIEW"] else 0)


if __name__ == "__main__":
    main()
