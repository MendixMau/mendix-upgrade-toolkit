# Version knowledge (release notes to structured change records)

Studio Pro patch-level change records for the upgrade topic: what changed per patch, with a source link on every row.
All input is public (docs.mendix.com release notes).

## Pipeline (Studio Pro)

| step | script | input | output |
|---|---|---|---|
| 1 | `extract_sp.py` | `content/en/docs/releasenotes/studio-pro/{9,10,11}/*.md` of a clone of github.com/mendix/docs (sparse and blobless is enough) | `sp-changes.jsonl` |
| 2 | `build_matrix.py` | `sp-changes.jsonl` (and `module-changes.jsonl` when present) | `matrix/*.md` reviewable tables |

Refresh: `DOCS=/path/to/docs-clone ./refresh_versions.sh` (needs the `anthropic` package and `ANTHROPIC_API_KEY`).
Step 1 is incremental: only patch sections whose version is not yet in `sp-changes.jsonl` are extracted; `--force` rebuilds.
Incremental mode skips a version once it is in `sp-changes.jsonl`, so later edits to the docs for that patch are missed; run `--force` (rewrites the whole file) from time to time.
Copy the resulting `matrix/studio-pro-upgrade-*.md` into `../brain/baseline/versions/` (the script does).

## Record shape

`version, release_date, lts, mts, change_type` (breaking, deprecation, removal, requirement, known-issue, fix, improvement,
feature, security), `upgrade_relevant, area, affected[], text, tickets[], fixed_in, source` (docs anchor), `model`.

## Provenance

Records with `"model": "claude-haiku-4-5-20251001"` came from `extract_sp.py`. Records with `"model": "session-agent"` (the
19 patches 9.24.45, 9.24.46, 10.24.27 to 10.24.30, 11.6.12 to 11.6.14, 11.12.6 to 11.12.9, 11.15.0 (1 record), 11.16.0, 11.16.1,
11.17.0, 11.17.1, 11.18.0; 528 records) were written by
an AI agent session reading each bullet, following the `SYSTEM` prompt of `extract_sp.py`, because no API key was available.
Each comes from a real bullet with its real anchor. The change_type on Improvements and Fixes bullets is a judgment call;
Breaking, Deprecation and Known Issues types follow the section heading. Extraction is unreviewed.

## Marketplace module tables

`refresh_modules.py` keeps `../brain/baseline/versions/modules/*.md`, `modules-compat.md`, `modules-index.md` and `SUMMARY.md` up to date:

1. `python3 refresh_modules.py gaps` lists every module table that is behind the Marketplace (needs `MENDIX_PAT`).
2. `python3 refresh_modules.py fetch 117187 116540` adds the missing versions of these modules to `module-changes-new.jsonl` and prints their release notes.
3. A person or an agent session reads the notes and adds one change record per bullet (record shape: `refresh_modules.py --help`).
4. `python3 refresh_modules.py apply` writes them into the tables. It refuses a version nobody read, and running it again changes nothing.

Module records carry the module's Marketplace link as `source`; the release notes are on that page, per version.

The tables were first built by `fetch_marketplace.py` and `extract_modules.py` into `module-changes.jsonl`. Those are not in the repo, so
`build_matrix.py` run here still produces empty module tables: never copy its module files into the brain.
