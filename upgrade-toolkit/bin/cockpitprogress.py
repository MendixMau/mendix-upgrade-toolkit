#!/usr/bin/env python3
"""cockpitprogress.py: what the run has just done, what runs now and what comes next, at the top of the cockpit.

Four parts, all from files the run already writes: the strip (the 14 steps under plain stage names, each done, now, next or
later, skipped, or not done when the run is past it), Just done (the last three finished steps with the result they recorded), Now (the running step, its minutes and a
live count) and Next (the name of the next step). cockpitmatrix.render puts them in the page. An open
page is replaced as a whole when the run writes it again, so these parts and the rest of the page never show two moments of the run.

Nothing here is predicted or worked out: a step that recorded no outcome of its own says that it finished and nothing more, a step
with no timing row shows no time, and no time left, approval or need for a person is ever said.

  cockpitprogress.py --work W        print the parts as text (for a look in the terminal and for the controls)
Exit: 0, 2 usage.
"""
import argparse, datetime, html, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cockpitpage as cp  # noqa: E402

E = html.escape
STAGES = [("Read app", ("fetch", "triage")), ("Record old app", ("baseline", "basewalk")), ("Plan", ("propose",)),
          ("Upgrade", ("convert", "update", "build")), ("Test", ("after", "afterwalk", "journeys", "heal", "diff", "gate"))]
STEPS = [s for _n, ss in STAGES for s in ss]
SHORT = {"fetch": "Unpack", "triage": "Scan", "baseline": "Start old", "basewalk": "Click old", "propose": "Plan", "convert": "Convert",
         "update": "Modules", "build": "Build", "after": "Start new", "afterwalk": "Click new", "journeys": "User paths", "heal": "Explain",
         "diff": "Compare", "gate": "Final check"}
DID = {"fetch": "Got the app ready", "triage": "Read the app", "baseline": "Recorded the old app's data", "basewalk": "Clicked through the old app",
       "propose": "Wrote the plan", "convert": "Converted the app", "update": "Went through the module updates", "build": "Built the new app",
       "after": "Started the new app on a copy of the old data", "afterwalk": "Clicked through the new app",
       "journeys": "Ran the user paths on the new app", "heal": "Looked at the test differences",
       "diff": "Compared old and new", "gate": "Ran the final check"}
ORDER = STEPS[:STEPS.index("diff")] + ["apidirect"] + STEPS[STEPS.index("diff"):]   # the pipeline's own order; apidirect is part of the Compare tile
# what the pipeline writes when a step did nothing (note() in upgrade-pipeline.sh), and what the page says for it
OFF = {"convert": (re.compile(r"project already at .*, convert skipped"), "The app was already on this version."),
       "heal": (re.compile(r"heal is off \("), "It was switched off for this run.")}


# ---- results: one function per step, "" when the run recorded none ----
def _n(x):
    return f"{x:,}"


def r_triage(work):
    led = cp.rj(os.path.join(work, "localedits.json"))   # written by triage itself; the same rule as the matrix row "Our own edits in modules"
    if not isinstance(led, list):
        return ""
    bad = sum(1 for m in led if m.get("domain_error") or m.get("files_error"))
    return f"{cp.pl(sum(1 for m in led if any(m.get(k) for k in ('domain', 'ui', 'logic', 'files'))), 'module')} with your own edits" + (f", {bad} could not be checked" if bad else "")


def _data(work, name):
    ent = ((cp.rj(os.path.join(work, name)) or {}).get("db") or {}).get("entities")
    if not isinstance(ent, dict):
        return ""
    rows = [v for v in ent.values() if v is not None]   # null: the entity has no table (snapshot.py)
    return f"{cp.pl(len(rows), 'table')}, {_n(sum(rows))} rows"


def _walk(work, name):
    t = (cp.rj(os.path.join(work, name)) or {}).get("totals")
    if not t:
        return ""
    ok, bad, inv, skip = (int(t.get(k) or 0) for k in ("PASS", "FAIL", "INVALID", "SKIPPED"))
    return ", ".join([f"{ok} of {cp.pl(ok + bad + inv, 'click')} worked"] + ([f"{skip} skipped"] if skip else []))


def _paths(work, name):
    import cockpitmatrix as cm
    m = cm.JLINE.search(cp.rd(os.path.join(work, name)) or "")
    if not m:
        return ""
    ok, bad, inv = map(int, m.groups())
    skip = re.match(r", (\d+) SKIPPED", m.string[m.end():])
    return ", ".join([f"{ok} of {cp.pl(ok + bad + inv, 'user path')} passed"] + ([f"{bad} failed"] if bad else [])
                     + ([f"{inv} could not be judged"] if inv else []) + ([f"{skip.group(1)} not run"] if skip and int(skip.group(1)) else []))


def r_basewalk(work):
    return ", ".join(x for x in (_walk(work, "smoke-before.json"), _paths(work, "journeys-base.out")) if x)


def r_convert(work):
    t = cp.rd(os.path.join(work, "convertcheck.out")) or ""
    m, e = re.search(r"^CONVERTED \S+ -> (\S+)", t, re.M), re.search(r"^\s+(\d+) errors, ", t, re.M)
    return (f"now on Mendix {m.group(1)}" + (f", {cp.pl(int(e.group(1)), 'model error')}" if e else "")) if m else ""


def r_heal(work):
    rows = (cp.rj(os.path.join(work, "heal.json")) or {}).get("rows")
    return cp.pl(len(rows), "difference") if isinstance(rows, list) else ""


# only from a file the step itself writes (step_<name> in upgrade-pipeline.sh); a step that is not here says "finished". The final check is
# not here: the count in gate-summary.md is written by the comparison
RESULT = {"triage": r_triage, "baseline": lambda w: _data(w, "before.json"), "basewalk": r_basewalk, "convert": r_convert,
          "after": lambda w: _data(w, "after.json"), "afterwalk": lambda w: _walk(w, "smoke-after.json"),
          "journeys": lambda w: _paths(w, "journeys-after.out"), "heal": r_heal}


def result(work, step):
    """The step's result in numbers. A half-written or odd file is no result: the page must draw in any case."""
    try:
        return RESULT[step](work) if step in RESULT else ""
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OSError):
        return ""


# ---- where the run is ----
def took(work):
    """{step: (minutes, attempts)} of the last time the step was done: its passing row in timing.tsv and the stopped tries right before it."""
    out, open_ = {}, {}
    for ln in (cp.rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines()[1:]:
        f = ln.split("\t")
        if len(f) < 4:
            continue
        m, n = open_.get(f[0], (0, 0))
        m, n = m + cp.mins(f[1], f[2]), n + 1
        if f[3].strip() == "0":
            out[f[0]] = (m, n)
            open_.pop(f[0], None)
        else:
            open_[f[0]] = (m, n)
    return out


def mins_say(m):
    return f"{m} min" if m else "less than a minute"


def skipped(work, done):
    """{step: why} for the steps with a done marker that did nothing, as the run wrote it down."""
    import cockpitmatrix as cm
    out = {}
    rows = [ln.split("\t") for ln in (cp.rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines()[1:]]
    for s, (pat, why) in OFF.items():
        if not done[s]:
            continue
        log = os.path.join(work, "logs", s + ".log")
        last = ((cp.rd(log) or "").strip().splitlines() or [""])[-1]
        start = next((cm.parse_iso(f[1]) for f in reversed(rows) if len(f) > 3 and f[0] == s), None)
        # the notes keep earlier attempts too: they count when the last attempt wrote nothing to the step's log
        quiet = not os.path.exists(log) or (start is not None and os.path.getmtime(log) < start.replace(tzinfo=datetime.timezone.utc).timestamp())
        if pat.search(last) or (quiet and re.search(rf"^{s}: {pat.pattern}", cp.rd(os.path.join(work, "state", "notes.txt")) or "", re.M)):
            out[s] = why
    return out


# the label run_journeys.py writes in its progress file, and the steps that walk under it
WALKS = {"before": ("basewalk",), "before-picked": ("journeys", "heal"), "after": ("journeys", "heal")}


def live_count(work, run):
    """'2 of 4 user paths done' while the running step walks them (state/journeys-progress.json); "" when that walk is over or not this step's."""
    d = cp.rj(os.path.join(work, "state", "journeys-progress.json"))
    try:
        label = str(d["label"]) if d else ""
        mine = run["step"] in WALKS.get(label, ("basewalk",) if label.startswith("look") else ())
        if not mine or d.get("finished") or int(d["started"]) <= run["since"]:
            return ""
        return f"{int(d['done'])} of {cp.pl(int(d['total']), 'user path')} done"
    except (ValueError, TypeError, AttributeError, KeyError):
        return ""


def lower(t):
    return t if t.startswith("REST") else t[:1].lower() + t[1:]


def state(work, waits=False):
    """Every step with its state, time and result; the one the run is at; the next one. waits: the page's "Do this now" card holds a question."""
    import cockpitmatrix as cm
    run, times = cp.running(work), took(work)
    done = {s: (cp.rd(os.path.join(work, "state", s + ".done")) or "").strip() for s in ORDER}
    nj = re.match(r"# NEEDS JUDGMENT: step (\w+), exit (\d+)", cp.rd(os.path.join(work, "NEEDS-JUDGMENT.md")) or "")
    fail = None if run or nj else cp.failed_step(work)
    at, kind = (run["step"], "now") if run else (nj.group(1), "paused") if nj else (fail[0], "failed") if fail else ("", "")
    if at not in ORDER:
        at, kind = "", ""
    skip = {s: why for s, why in skipped(work, done).items() if s != at}
    # the next step is the first one not done after the one the run is at, or after the last one done; one before that was passed over: not done
    far = ORDER.index(at) if at else max((i for i, s in enumerate(ORDER) if done[s]), default=-1)
    nxt = next((s for s in ORDER[far + 1:] if s in STEPS and not done[s]), "")
    last = max([far] + [i for i, s in enumerate(ORDER) if done[s]])
    parked = cm.parked_count(work)   # answers the run went on without
    hold = not run and bool(at or waits or parked)   # a stop, a failure or a question: "Do this now" says what comes before any step, on the strip too
    tile = "diff" if at == "apidirect" else at   # the REST replay is the first part of the comparison; it is said under Now, not as a 15th tile
    st = {s: kind if s == tile else "skipped" if s in skip else "done" if done[s] else
          "next" if s == nxt and not hold else "open" if ORDER.index(s) < last else "later" for s in STEPS}
    tries = {f[0]: f[3].strip() for f in (ln.split("\t") for ln in (cp.rd(os.path.join(work, "state", "timing.tsv")) or "").splitlines()[1:]) if len(f) > 3}
    fin = sorted((s for s in STEPS if st[s] == "done"), key=lambda s: (cm.parse_iso(done[s]) or cm.datetime.datetime.min, STEPS.index(s)), reverse=True)
    L = cm.ladder(work)
    v = next((i for i, x in enumerate(L) if i and (os.path.basename(os.path.abspath(work)) == "rung2") == (i == 2)), 0) if len(L) > 2 else 0
    return {"run": run, "at": at, "kind": kind, "fail": fail, "next": nxt, "st": st, "fin": fin, "done": done, "took": times,
            "res": {s: result(work, s) for s in fin}, "count": live_count(work, run) if run else "",
            "parked": parked, "skip": skip, "hold": hold, "tries": tries,
            "ver": (f"Mendix {cm.vshort(L[v]['v'])}, version {v} of {len(L) - 1}" if v else "")}


def n_done(S):
    """How many steps are done, for the strip and for the status sentence (cockpitmatrix.brief): a skipped step and one that runs again are not."""
    return sum(1 for s in STEPS if S["st"][s] == "done")


def skipped_say(S):
    """'2 skipped', the same words in the strip and in the status sentence; "" when no step was skipped."""
    n = sum(1 for s in STEPS if S["st"][s] == "skipped")
    return f"{n} skipped" if n else ""


# ---- markup ----
MARK = {"done": "✓", "now": "", "paused": "II", "failed": "!", "next": "", "later": "", "open": "", "skipped": "–"}


def did(S, s):
    r = S["res"].get(s)
    return f"<b>{E(DID[s])}</b>" + (f": {E(r)}" if r else ": finished")


def when(S, s, tries=False):
    """'2 min · 15:41 UTC': how long and when, each only when the run wrote it down. The page's script turns the clock time into local time."""
    t, d = S["took"].get(s), S["done"].get(s) or ""
    m = re.match(r"\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}):\d{2}Z$", d)
    out = [f"<span class=\"nw\">{E(cp.dur(t[0]))}{f' in {t[1]} tries' if tries and t[1] > 1 else ''}</span>"] if t else []
    if m:
        out.append(f'<time data-utc="{E(d)}">{m.group(1)} UTC</time>')
    return " · ".join(out)


def h_strip(work, S):
    n, out, panels = 0, [], []
    for name, steps in STAGES:
        li = []
        for s in steps:
            n += 1
            st = S["st"][s]
            word = "not done" if st == "open" else (cp.dur(S["took"][s][0]) if s in S["took"] else "done") if st == "done" else st
            num = MARK[st] or str(n)
            li.append(f'<li><button type="button" class="pt {st}" data-step="{s}" aria-expanded="false" aria-controls="pd-{s}" '
                      f'aria-label="Step {n}: {E(SHORT[s])}, {"not done" if st == "open" else st}{", " + E(word) if word not in (st, "done", "not done") else ""}">'
                      f'<i aria-hidden="true">{num}</i><b>{E(SHORT[s])}</b><small>{E(word)}</small></button></li>')
            if st == "done":
                txt = f"<p>{did(S, s)}.</p>" + (f"<p class=\"pm\">{when(S, s, True)}</p>" if when(S, s) else "")
            elif st == "now":
                txt = f'<p><b>{E(S["run"]["text"])}</b>.</p><p class="pm">It runs now.</p>'
            else:
                say = {"paused": "The run is paused at this step.", "failed": "This step failed.", "next": "This is the next step.", "later": "Not done yet.",
                       "open": "Not done." + (f" Its last attempt ended with exit {S['tries'][s]}." if S["tries"].get(s, "0") != "0" else ""),
                       "skipped": "Skipped. " + S["skip"].get(s, "")}[st]
                txt = f"<p><b>{E(cp.STEP_TEXT[s])}</b>.</p><p class=\"pm\">{E(say)}</p>"
            panels.append(f'<div class="pd" id="pd-{s}" hidden><span class="pk">Step {n} of {len(STEPS)}</span>{txt}</div>')
        out.append(f'<div class="pg" style="--n:{len(steps)}"><span class="pk">{E(name)}</span><ol>{"".join(li)}</ol></div>')
    nd, no = n_done(S), sum(1 for s in STEPS if S["st"][s] == "open")
    tile = "diff" if S["at"] == "apidirect" else S["at"]
    head = f"Step {STEPS.index(tile) + 1} of {len(STEPS)}" if tile else f"All {len(STEPS)} steps done" if nd == len(STEPS) else f"{nd} of {len(STEPS)} steps done"
    sub = " · ".join(x for x in (f"{nd} done" if tile else "", skipped_say(S), f"{no} not done" if no else "", S["ver"]) if x)
    return f'<div class="ph"><h2>{head}</h2><span>{E(sub)}</span></div><div class="ps">{"".join(out)}</div>{"".join(panels)}'


def h_done(S):
    li = [f'<li data-step="{s}"><span>{did(S, s)}</span>{"<small>" + when(S, s) + "</small>" if when(S, s) else ""}</li>' for s in S["fin"]]
    if not li:
        return '<h3>Just done</h3><p class="pm">No step has finished yet.</p>'
    more = f'<details class="pall"><summary>Show all {len(li)}</summary><ol>{"".join(li[3:])}</ol></details>' if len(li) > 3 else ""
    return f'<h3>Just done</h3><ol>{"".join(li[:3])}</ol>{more}'


def h_now(S, live):
    r, at = S["run"], S["at"]
    if r:
        tech = f"step {E(r['step'])}<span data-live-tool>" + (f" · now in {E(r['tool'])}" if r["tool"] else "") + "</span>"   # no line of the log: it can say anything, also about approval or time left
        old = "" if live else " when this page was written"   # a copy has no clock to follow the run with
        return (f'<h3>Now</h3><p class="pr"><span class="pulse" aria-hidden="true"></span><b>{E(r["text"])}</b></p>'
                f'<p class="pm"><strong data-live-mins>{mins_say(r["mins"])}</strong>{old}<span data-live-count>{" · " + E(S["count"]) if S["count"] else ""}</span></p>'
                f'<details class="ptech"><summary>Technical detail</summary><small>{tech}</small></details>')
    if S["kind"] == "failed":
        return f'<h3>Now</h3><p class="pr fail"><b>This step failed: {E(lower(cp.STEP_TEXT.get(at, at)))}</b></p><p class="pm">Nothing is running. What to do is under "Do this now".</p>'
    if S["kind"] == "paused":
        return f'<h3>Now</h3><p class="pr"><b>Paused at this step: {E(lower(cp.STEP_TEXT.get(at, at)))}</b></p><p class="pm">Nothing is running. What it waits for is under "Do this now".</p>'
    if S["next"]:
        return '<h3>Now</h3><p class="pr"><b>No step is running right now</b></p>'
    return '<h3>Now</h3><p class="pr"><b>Nothing is running</b></p>'


def h_next(S):
    """The name of the next step, nothing about how it will go. What waits in the "Do this now" card comes first."""
    card, items = 'See "Do this now".', cp.pl(S["parked"], "open item")
    if S["parked"] and not S["at"]:
        b, pm = f"Answer the {items}", card
    elif S["hold"]:
        b, pm = card.rstrip("."), ""
    else:
        b = (cp.STEP_TEXT[S["next"]] if S["next"] else "This is the last step" if S["at"] == ORDER[-1] else
             "The later steps are done already" if S["at"] else "The last step is done")
        pm = (f"{items} so far. {card}" if S["parked"] else "") if S["at"] else card
    return f'<h3>Next</h3><p class="pr"><b>{E(b)}</b></p>' + (f'<p class="pm">{E(pm)}</p>' if pm else "")


def parts(work, live=True, waits=False):
    S = state(work, waits)
    return {"strip": h_strip(work, S), "done": h_done(S), "now": h_now(S, live), "next": h_next(S)}


def section(work, live=False, act=None):
    waits = (act or {}).get("kind") in ("ask", "handoff")
    p = parts(work, live, waits)
    return (f'<section class="prog" id="prog" data-running="{E((cp.running(work) or {}).get("step", ""))}" aria-label="Progress of the run">\n'
            + "\n".join(f'<div class="p{k}" data-part="{k}">{v}</div>' for k, v in p.items())
            + "\n</section>")


CSS = r"""
.prog{--eo:cubic-bezier(.23,1,.32,1);display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px 24px;padding:18px 22px;border-radius:16px;background:var(--panel);border:1px solid var(--line)}
.prog .pstrip{grid-column:1/-1;min-width:0}
.prog p{margin:0}.prog time,.prog .nw{white-space:nowrap}.prog h2{font-size:20px}.prog h3{margin:0 0 4px;font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.prog .ph{display:flex;gap:10px;align-items:baseline;justify-content:space-between;margin-bottom:8px}.prog .ph span,.prog .pm,.prog small{font-size:13px;color:var(--muted)}
.prog .pk{display:block;font-size:12px;color:var(--muted);white-space:nowrap}
.prog .ps{display:flex;flex-wrap:wrap;gap:8px 10px}.prog .pg{flex:var(--n) 1 calc(var(--n)*46px);min-width:0}
.prog ol{list-style:none;margin:0;padding:0}.prog .pg ol{display:flex;gap:4px;margin-top:3px}.prog .pg li{flex:1 1 0;min-width:44px}
.prog .pt{font:inherit;color:var(--fg);width:100%;min-height:46px;height:100%;padding:4px 2px;border:1px solid var(--line);border-radius:9px;background:var(--bg);display:grid;justify-items:center;align-content:center;gap:1px;cursor:pointer;text-align:center;transition:transform .14s var(--eo)}
.prog .pt:active{transform:scale(.97)}.prog .pt:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (hover:hover) and (pointer:fine){.prog .pt:hover{border-color:var(--accent)}}
.prog .pt i{font-style:normal;font-size:14px;line-height:1.2;font-weight:700;font-variant-numeric:tabular-nums}.prog .pt b{font-size:12px;font-weight:600;line-height:1.2}.prog .pt small{font-size:11px;line-height:1.2;color:inherit;white-space:nowrap}
.prog .pt.done{background:var(--okbg);border-color:transparent}.prog .pt.done i{color:var(--ok)}
.prog .pt.now{background:var(--accent);border-color:var(--accent);color:var(--panel)}
.prog .pt.next{border-color:var(--accent);background:var(--accentbg)}.prog .pt.later,.prog .pt.open{color:var(--muted)}
.prog .pt.paused{background:var(--waitbg);border:2px solid var(--wait)}.prog .pt.failed{background:var(--badbg);border:2px solid var(--bad)}.prog .pt.failed i{color:var(--bad)}
.prog .pt[aria-expanded=true]{box-shadow:0 0 0 2px var(--panel),0 0 0 4px var(--accent)}
.prog .pd{margin-top:10px;padding:10px 12px;border-radius:10px;background:var(--bg);font-size:14.5px;overflow-wrap:anywhere}
.prog .pdone li{padding:5px 0;font-size:15px;line-height:1.35;overflow-wrap:anywhere}.prog .pdone li+li,.prog details ol{border-top:1px solid var(--line)}.prog .pdone li small{display:block}
.prog .pr{display:flex;gap:9px;align-items:baseline;font-size:16px;line-height:1.35;overflow-wrap:anywhere}.prog .pr.fail b{color:var(--bad)}
.prog .pulse{flex:none;width:10px;height:10px;border-radius:50%;background:var(--accent);animation:nrp 1.4s ease-in-out infinite}
.prog strong{color:var(--fg);font-variant-numeric:tabular-nums}
.prog summary{cursor:pointer;font-size:13px;color:var(--accent);min-height:44px;display:flex;align-items:center}.prog summary:focus-visible{outline:2px solid var(--accent)}.prog .ptech small{display:block;overflow-wrap:anywhere}
@keyframes nrp{0%,100%{opacity:1}50%{opacity:.25}}
@media (prefers-reduced-motion:reduce){.prog .pulse{animation:none}.prog .pt{transition:none}}
@media (max-width:900px){.prog{grid-template-columns:minmax(0,1fr);gap:12px;padding:14px}.prog .ps{gap:6px 8px}.prog .pg{flex:1 1 calc(var(--n)*76px)}.prog .pg ol{flex-wrap:wrap;margin-top:1px}.prog .pg li{flex:1 1 72px}.prog .pt{align-content:center;min-height:44px;padding:2px}.prog .pt b{font-size:11.5px;overflow-wrap:anywhere}.prog .pt.done small,.prog .pt.later small{display:none}.prog .pdone li small{display:inline;margin-left:6px}}
"""

# tap a step to see what it did; the clock times in the reader's own time zone. Works on a copy of the page too
JS = r"""
(()=>{const P=document.getElementById("prog");if(!P)return;
const pick=s=>{P.querySelectorAll(".pt").forEach(b=>{const on=b.dataset.step===s;b.setAttribute("aria-expanded",on);document.getElementById(b.getAttribute("aria-controls")).hidden=!on});P.dataset.sel=s||""};
const local=()=>P.querySelectorAll("time[data-utc]").forEach(t=>{const d=new Date(t.dataset.utc);if(!isNaN(d))t.textContent=d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})});
P.addEventListener("click",e=>{const b=e.target.closest(".pt");if(b)pick(b.getAttribute("aria-expanded")==="true"?"":b.dataset.step)});
window.upgProg={pick,local};local()})();
"""

# --live: the page changes as a whole, when it is written again (cockpitpage.LIVE_JS reloads it); this keeps what the reader had open over that reload
LIVE_JS = r"""
(function(){var P=document.getElementById("prog"),K="cockpit-prog";if(!P)return;
try{var k=JSON.parse(sessionStorage.getItem(K)||"null");sessionStorage.removeItem(K);if(k){P.querySelectorAll("details").forEach(function(d){d.open=k.o.indexOf(d.className)>=0;});if(k.s)window.upgProg.pick(k.s);}}catch(e){}
window.upgKeep=function(){try{sessionStorage.setItem(K,JSON.stringify({s:P.dataset.sel||"",o:[].map.call(P.querySelectorAll("details[open]"),function(d){return d.className;})}));}catch(e){}};})();
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    if not os.path.isdir(a.work):
        print(f"cockpitprogress: no work folder {a.work}", file=sys.stderr)
        return 2
    S = state(a.work)
    print("strip: " + " ".join(f"{s}={S['st'][s]}" for s in STEPS))
    for k, h in parts(a.work).items():
        if k != "strip":
            t = re.sub(r"</(h3|p|li|small|summary|span)>", "\n", h)
            print(f"{k}: " + " | ".join(html.unescape(x.strip()) for x in re.sub(r"<[^>]+>", "", t).splitlines() if x.strip()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
