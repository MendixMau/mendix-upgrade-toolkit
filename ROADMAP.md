# Roadmap

Where the toolkit is going, in four themes. Every item in [BACKLOG.md](upgrade-toolkit/BACKLOG.md) belongs to one
of them. We review this page every quarter.

**Current goal:** every app PASS on Mendix 11.12 LTS. When 11.18 LTS ships, the goal moves to 11.18 LTS.

| Theme | What it means | Today | Goal | Owner |
|---|---|---|---|---|
| **New engine** | A faster upgrade route to Mendix 11 with fewer steps, which keeps your own edits to Marketplace modules | 2 of 7 stages built | All 7 stages, one app upgraded end to end on 11.12 LTS | Maurits |
| **Success rate** | Share of runs that end in PASS, counting only what can be tested | 5 of 36 runs. Most of the rest stop on test data, not on the upgrade | 1 in 2 runs | Maurits, co-owner wanted |
| **Key modules covered** | The Marketplace modules apps really use have upgrade notes in the brain | 122 of 412 modules have no notes | Every module used by a field app has notes | Maurits, co-owner wanted |
| **A brain that grows itself** | Release notes refreshed on a schedule, and every run sends back what it learned | By hand. Release notes last refreshed for 11.16.1 | A scheduled refresh for every new Mendix release, and learnings sent from every run | Maurits |

## Big changes start as a design page

Anything bigger than a few days of work starts as one short design page in `docs/design/`, opened as a draft pull
request before any code. The page answers four questions: what problem, what we build, what we leave out, how we
prove it works. Comments go on the draft PR. The new engine's design page opens there in late December.
