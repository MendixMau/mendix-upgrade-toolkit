#!/usr/bin/env python3
"""integrations.py: the processes that cross the app's edge, as chains, and the end-to-end test the owner runs for each (TS-2).

    integrations.py APP [--exclude SYSTEM[=glob,...]] [--classify FILE] [--md integrations.md] [--json integrations.json]

Why (research/testing-scope.md part 1): many real processes start in another system (an order made in SAP, an item in
Teamcenter), pass an integration and continue in the app. The upgrade changes only the app, so the toolkit tests the
app's edge old against new (apimock, apidirect, restcontract), and the whole handshake is the owner's test in their
landscape. Single endpoints were already known; the CHAIN was not: which entry (a published service another system
calls, a scheduled event that polls, a page action that calls out) reaches which outside call, which entities that
writes, and which pages and roles show them. Without the chain the handoff said "test the integrations", not which.

Reads the OLD model only (mprmodel.py; nothing is started or written into the app). One flow per entry:
  inbound    a published REST, OData or web service: its handler microflows (or exposed entities) and their call tree
  scheduled  an enabled scheduled event: its microflow and call tree (no gate rung runs one: readiness.py)
  outbound   an outside call (apimock.py's inventory: rest, send, odata) that no inbound or scheduled flow already holds:
             the pages whose actions reach it, and the roles of those pages
Per flow: the outside calls in the tree with apimock's class (MOCKED, EXCLUDED, UNKNOWN), the entities written (create
actions, import mappings), the pages that show them and their user roles, what the toolkit covers, and one test line in
the owner's words for the handoff (templates/upgrade-handoff.md, "real-system closure tests").
Limits, said in the output: a call tree is followed through microflow references only (a Java action or a call by
name from data is not), and "shows" means the page document names the entity.
Exit: 0 written (also with 0 flows: "no flow crosses the edge" is a fact), 2 input error.
"""
import argparse, json, os, sys
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apimock  # noqa: E402  (the outside calls and their classes: one reader)
import mprmodel  # noqa: E402

DEPTH = 6          # call-tree depth followed from an entry
PAGES_SHOWN = 5    # pages listed per flow, the rest counted
FLOW_TYPES = ("Microflows$Microflow",)


def entities_of(m):
    out = set()
    for d in m.docs.values():
        if d.type == "DomainModels$DomainModel":
            for e in d.data.get("Entities") or []:
                if isinstance(e, dict) and e.get("Name"):
                    out.add(f"{d.module}.{e['Name']}")
    return out


def tree(m, start):
    """The microflows reached from `start` through references, `start` included, at most DEPTH levels."""
    seen, edge = {start}, [start]
    for _ in range(DEPTH):
        nxt = []
        for q in edge:
            for r in m.refs(q):
                d = m.docs.get(r)
                if d and d.type in FLOW_TYPES and r not in seen:
                    seen.add(r); nxt.append(r)
        edge = nxt
    return seen


def actions(x):
    if isinstance(x, dict):
        if isinstance(x.get("$Type"), str) and x["$Type"].startswith("Microflows$") and x["$Type"].endswith("Action"):
            yield x
        for v in x.values():
            yield from actions(v)
    elif isinstance(x, list):
        for v in x:
            yield from actions(v)


def writes(m, flows, ents):
    """Entities a set of microflows creates (create actions) or fills from a message (import mappings it calls)."""
    out = set()
    for q in flows:
        d = m.docs.get(q)
        if not d:
            continue
        for a in actions(d.data):
            if a["$Type"] in ("Microflows$CreateObjectAction", "Microflows$CreateChangeAction") and a.get("Entity") in ents:
                out.add(a["Entity"])
        for r in m.refs(q):
            md = m.docs.get(r)
            if md and md.type.startswith("ImportMappings$"):
                out |= {e for e in m.refs(r) if e in ents}
    return out


class Ctx:
    def __init__(self, m):
        self.m, self.ents = m, entities_of(m)
        self.callers = m.callers_index()
        self.mr2ur = mprmodel.module_role_to_user_roles(m)
        self.pages = [d.qn for d in m.docs.values() if d.type in ("Forms$Page", "Pages$Page")]

    def roles(self, page):
        return sorted({u for mr in self.m.page_roles(page) for u in self.mr2ur.get(mr, ())})

    def showing(self, ents):
        return sorted(p for p in self.pages if ents & self.m.refs(p))

    def pages_reaching(self, qn):
        """Pages from which `qn` is reached (a button calls it, or calls a flow that calls it), DEPTH levels up."""
        seen, edge, pages = {qn}, [qn], set()
        for _ in range(DEPTH):
            nxt = []
            for q in edge:
                for c in self.callers.get(q, ()):
                    if c in seen:
                        continue
                    seen.add(c)
                    t = self.m.docs[c].type if c in self.m.docs else ""
                    if t in ("Forms$Page", "Pages$Page"):
                        pages.add(c)
                    elif t in FLOW_TYPES + ("Forms$Snippet", "Pages$Snippet"):
                        nxt.append(c)
            edge = nxt
        return sorted(pages)


def system_of(e, consts):
    """A readable name for the system behind an endpoint: the excluded system, else the host of its URL, else its module."""
    if e.get("system"):
        return e["system"]
    for kind, val in e.get("routes") or []:
        url = val if kind == "literal" else ((consts.get(val) or {}).get("default") or "" if kind == "const" else "")
        host = urlparse(str(url).strip("'")).hostname if "://" in str(url) else None
        if host:
            return host
    return f"module {e.get('module') or e['doc'].split('.')[0]}"


COVER = {"MOCKED": "stand-in; apidirect compares what old and new send and read",
         "EXCLUDED": "excluded: the stand-in answers 503, nothing compared",
         "UNKNOWN": "not stood in: only the real system can test it",
         "UNCALLED": "not called by the model"}


def build(app, excludes, rules):
    m = mprmodel.Model.load(app)
    cx = Ctx(m)
    inv = apimock.build_inventory([app], excludes, rules, None)
    eps = [e for e in inv["endpoints"] if e["kind"] in ("rest", "send", "odata")]
    by_doc = {}
    for e in eps:
        by_doc.setdefault(e["doc"], []).append(e)
    flows, held = [], set()

    def calls_in(tr):
        return [e for q in sorted(tr) for e in by_doc.get(q, [])]

    def finish(f, tr, extra_writes=()):
        ws = writes(m, tr, cx.ents) | set(extra_writes)
        cs = calls_in(tr)
        held.update(e["id"] for e in cs)
        pages = cx.showing(ws)
        f.update(writes=sorted(ws), pages=pages, roles=sorted({r for p in pages for r in cx.roles(p)}),
                 calls=[{"id": e["id"], "system": system_of(e, inv["constants"]), "status": e["status"]} for e in cs])
        flows.append(f)

    for d in sorted((d for d in m.all_docs if "Published" in d.type and d.type.split("$")[0] in ("Rest", "WebServices")),
                    key=lambda d: d.qn):
        if d.module in m.modules and m.modules[d.module].get("from_appstore"):
            continue   # a Marketplace module's own service: not this app's integration
        kind = d.type.split("$")[1]
        handlers = sorted(r for r in m.refs(d.qn) if r in m.docs and m.docs[r].type in FLOW_TYPES)
        exposed = sorted(r for r in m.refs(d.qn) if r in cx.ents)
        tr = set().union(*(tree(m, h) for h in handlers)) if handlers else set()
        odata = "OData" in kind
        cover = ("$metadata diff old vs new; no client query runs" if odata else
                 "contract diff old vs new (restcontract); safe GETs probed; write operations never called" if "Rest" in kind else
                 "no live call; only the model diff (impact_map service changes)")
        f = {"kind": "inbound", "name": d.qn, "what": kind, "entry": handlers, "cover": cover}
        finish(f, tr, exposed if odata else ())
        f["test"] = (f"In the test landscape, let the system that calls {d.qn} send one real message to the NEW app"
                     + (f"; check the {', '.join(_short(f['writes']))} rows it creates" if f["writes"] else "")
                     + _where(f) + ". Same message to the old app first, same result expected.")
    for d in sorted(m.of_type("ScheduledEvents$ScheduledEvent"), key=lambda d: d.qn):
        if not d.data.get("Enabled") or (m.modules.get(d.module) or {}).get("from_appstore"):
            continue
        mf = d.data.get("Microflow") or ""
        tr = tree(m, mf) if mf in m.docs else set()
        f = {"kind": "scheduled", "name": d.qn, "what": "scheduled event", "entry": [mf] if mf else [],
             "cover": "no gate rung runs it (readiness.py: a decision per enabled event)"}
        finish(f, tr)
        if not f["calls"] and not f["writes"]:
            flows.pop()   # a clean-up job with no outside call and no rows a page shows: not an integration
            continue
        sysn = sorted({c["system"] for c in f["calls"]})
        f["test"] = (f"On the test environment, let {d.qn} run once (or trigger {mf} from the admin console)"
                     + (f" with {', '.join(sysn)} reachable" if sysn else "")
                     + (f"; check new or changed {', '.join(_short(f['writes']))} rows" if f["writes"] else "")
                     + _where(f) + ". Compare with one run on the old app.")
    for e in eps:
        if e["id"] in held:
            continue
        pages = cx.pages_reaching(e["doc"])
        sysn = system_of(e, inv["constants"])
        f = {"kind": "outbound", "name": e["id"], "what": f"{e['kind']} call", "entry": pages,
             "cover": COVER.get(e["status"], e["status"]), "writes": [], "pages": pages,
             "roles": sorted({r for p in pages for r in cx.roles(p)}),
             "calls": [{"id": e["id"], "system": sysn, "status": e["status"]}]}
        f["test"] = ((f"As {_or(f['roles'])}, on {_or(_short(pages[:3]))}, do the action that calls {sysn}" if pages else
                      f"Find the user action or job that runs {e['doc']} (no page reaches it in the model), run it")
                     + f"; check that {sysn} in the test landscape receives the call and the answer shows in the app. Old app first.")
        flows.append(f)
    return {"app": os.path.basename(os.path.abspath(app)), "flows": flows,
            "systems": sorted({c["system"] for f in flows for c in f["calls"]})}


def _short(qns):
    return [q.split(".", 1)[-1] for q in qns]


def _or(xs):
    return " or ".join(xs) if xs else "any role"


def _where(f):
    if not f["pages"]:
        return ""
    more = f" (+{len(f['pages']) - 3} more pages)" if len(f["pages"]) > 3 else ""
    return f", and that they show on {_or(_short(f['pages'][:3]))}{more}" + (f" for {_or(f['roles'])}" if f["roles"] else "")


def md(r):
    fl = r["flows"]
    n = {k: sum(1 for f in fl if f["kind"] == k) for k in ("inbound", "scheduled", "outbound")}
    out = [f"# Integrations: processes that cross the app's edge ({r['app']})", "",
           f"{len(fl)} flows: {n['inbound']} inbound (another system calls the app), {n['scheduled']} scheduled "
           f"(the app polls or pushes on a timer), {n['outbound']} outbound from a page. Outside systems: "
           f"{', '.join(r['systems']) or 'none found'}.", "",
           "The upgrade changes only the app. The toolkit tests the app's side of each flow, old against new; the "
           "test line is the end-to-end check the owner runs in their test landscape (handoff, real-system closure tests).", ""]
    if not fl:
        out += ["No flow crosses the app's edge in the model: no published service, no enabled scheduled event with an "
                "outside call or written rows, no outside call.", ""]
    out += ["| # | Flow | Entry | Outside calls | Writes | Shown on (roles) | Toolkit covers | Owner's end-to-end test |",
            "|---|---|---|---|---|---|---|---|"]
    for i, f in enumerate(fl, 1):
        calls = "; ".join(f"{c['system']} ({c['status']})" for c in f["calls"]) or "none"
        pages = ", ".join(_short(f["pages"][:PAGES_SHOWN])) + (f" +{len(f['pages']) - PAGES_SHOWN}" if len(f["pages"]) > PAGES_SHOWN else "")
        shown = (pages + (f" ({', '.join(f['roles'])})" if f["roles"] else "")) or "no page names it"
        out.append(f"| F{i} | {f['kind']}: {f['name']} | {', '.join(_short(f['entry'])) or '-'} | {calls} | "
                   f"{', '.join(_short(f['writes'])) or '-'} | {shown} | {f['cover']} | {f['test']} |")
    out += ["", "Limits: call trees follow microflow references only (a Java action or a call by name from data is not "
            "followed); \"shown on\" means the page document names the entity. A flow the model cannot see (a file drop, "
            "a mail box, a database another system writes into) is not here: add it to the handoff by hand.", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    ap.add_argument("--exclude", action="append")
    ap.add_argument("--classify")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args()
    if not os.path.exists(a.app):
        print(f"integrations: {a.app}: not found", file=sys.stderr); sys.exit(2)
    r = build(a.app, apimock.parse_excludes(a.exclude), apimock.read_classify(a.classify))
    text = md(r)
    if a.md:
        open(a.md, "w").write(text)
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1)
    n = {k: sum(1 for f in r["flows"] if f["kind"] == k) for k in ("inbound", "scheduled", "outbound")}
    print(f"integrations: {len(r['flows'])} flows ({n['inbound']} inbound, {n['scheduled']} scheduled, {n['outbound']} outbound); "
          f"systems: {', '.join(r['systems']) or 'none'}" + (f"; {a.md}" if a.md else ""))


if __name__ == "__main__":
    main()
