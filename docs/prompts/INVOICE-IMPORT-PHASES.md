# Phased plan: import parts from supplier PDFs into Part-DB

How to use this file: open a **new Claude Code session in this repository** for each phase and say
"Read CLAUDE.md, then do phase In of docs/prompts/INVOICE-IMPORT-PHASES.md". `CLAUDE.md` always applies; where this
file and `CLAUDE.md` disagree, `CLAUDE.md` wins. Background and reasons: `docs/prompts/ANALYSIS-INVOICE-IMPORT-2026-12-01.md`.

Every phase ends with a **hard stop** and the end-of-phase report from `CLAUDE.md` section 6. Do not start the next
phase until the owner says "go".

Ground rules specific to this plan:

- Work on a short branch off `deploy` (`feat/invoice-import-iN`), PR **inside the fork** with
  `gh pr create --repo <fork-owner>/Part-DB-server --base deploy`. Never commit to `master`. Never touch upstream.
- No upstream-tracked file is edited. `git diff --stat master...HEAD` lists only fork-only paths.
- `<old-app-repo>` is archived: read it (clone into a scratch folder outside this repository, e.g. `/tmp/old-app`),
  never push to it, never add it as a remote of this repository.
- No real invoice, document number, customer number, address or name in any tracked file, test or commit message.
  Real PDFs live only in `local/invoices/` (never tracked) and are used only for manual checks whose output is
  scrubbed before it appears in a report.
- The tool runs on the owner's Mac. Nothing new is installed on the server unless a phase says so explicitly.
- The owner is new to some of this: explain Python virtual environments, `pytest`, API tokens and the Part-DB import
  screen in plain language the first time they appear.

| Phase | What | Runs where | Touches the server |
|---|---|---|---|
| I0 | Decisions, ADR, fork layout for the tool | this repo | no |
| I1 | Spike: verify Part-DB's import and API behaviour on a throw-away local Part-DB | Mac | no |
| I2 | Port the parsers (Django-free package + tests, synthetic fixtures) | this repo | no |
| I3 | Stage 1: PDF -> Part-DB import CSV (command-line tool) | this repo + local Part-DB | no |
| I4 | First real use on the server (CSV route) and info-provider enrichment | owner + server UI | yes (data only, through the UI) |
| I5 | Stage 2: API importer (dry run, dedupe, add stock, attach PDF) | this repo + local Part-DB | no |
| I6 | Stage 2 on the server, contract test in the upgrade procedure | server (API) | yes (data only) |
| I7 | More suppliers and the part-import web app: see `PART-IMPORT-PHASES.md` | this repo + server | yes |

---

## I0: Decisions and fork layout (docs only)

Goal: the owner's decisions are recorded before any code is written.

1. Read `docs/prompts/ANALYSIS-INVOICE-IMPORT-2026-12-01.md`. Ask the owner the open questions 1, 3, 4, 5 and 6
   (question 2, the category tree, is settled in I1 after seeing Part-DB). Use multiple-choice questions with a
   recommended option.
2. Check that the proposed tool path (default `tools/invoice-import/`) is not used by upstream and not ignored:
   `git ls-tree -d upstream/master tools` (expect nothing), `git check-ignore -v tools/invoice-import/x` (expect nothing).
3. Write `docs/fork/decisions/00NN-invoice-import.md` (next free number): approach (fork-only Python tool, stage 1
   CSV, stage 2 API), rejected options with reasons (native PHP plugin needs a custom image and edits under `src/`;
   AI document provider is per part and sends data out), the tool path, the licence of the copied code (AGPL-3.0 like
   the fork, owner is the author of `<old-app-repo>`), and that `<old-app-repo>` stays archived.
4. Update `CLAUDE.md`: add the tool path to the fork-only paths in section 2 and to the layout in section 7; add a line
   to the decisions log (section 8). Update `docs/fork/README.md` with one paragraph and a link.
5. Add `local/invoices/` to the explanation of `local/` in `docs/fork/README.md` (still excluded via
   `.git/info/exclude`, which already covers `local/`).

Acceptance: ADR merged on `deploy`; `CLAUDE.md` lists the new path; `git diff --stat master...deploy` shows only
fork-only paths; no code yet.

---

## I1: Spike on a throw-away local Part-DB (research, nothing merged except a findings file)

Goal: replace every "not verified" in the analysis with evidence, so I3 and I5 can be written without guessing.

Set-up (explain each command): run the **same pinned image** as the server (`deploy/podman/group_vars/all.yml`,
tag and digest) on the Mac with Podman, SQLite instead of PostgreSQL, a throw-away volume, port bound to `127.0.0.1`
only. Put the commands in `local/spike/` (untracked). Log in as `admin` (initial password from the container log,
shown to the owner only, never in a report), change it.

Questions to answer, each with the command or screen that proves it:

1. **CSV import:** import `docs/assets/usage/import_export/part_import_example.csv`, then a hand-made CSV with the
   columns from the analysis' mapping table. Confirm: `name` required; `category`, `supplier`, `storage_location`
   created on the fly with "Create unknown data structures"; `price` is stored per 1 unit in the base currency;
   decimal separator accepted (`.` and/or `,`); `tags`, `notes`, `needs_review` land where expected; UTF-8 with
   umlauts and `µ` survives; delimiter `;` vs `,`.
2. **Duplicates:** import the same CSV twice. Expected: two parts with the same supplier part number. Record exactly
   what happens.
3. **REST API:** create a token (which scope is the minimum that can create parts, part lots, order details,
   attachments?). With `curl`, find a part by supplier part number and by MPN (which filter parameters work?),
   create a part with category, supplier order detail and price, add a part lot to an existing part, increase the
   amount of an existing lot, upload a PDF attachment and link it to a part. Save the minimal working request bodies
   (with fake data) for I5.
4. **Info providers:** enable the Reichelt provider (no key needed). For three supplier part numbers taken from a real
   document in `local/invoices/`, does "search by supplier part number" or the bulk info-provider import find the
   part and fill MPN, manufacturer, datasheet? Conrad provider: needs an API key: ask the owner whether one exists;
   if not, note it as "not tested".
5. **Category tree:** show the owner Part-DB's category screen and agree on the mapping from the German part types in
   `describe.py` (Widerstand, Kondensator, Spule, Drossel, Diode, LED, Transistor, Relais, Sicherung, Klemme,
   Buchsenleiste, Stiftleiste, Steckverbinder, Taster, Schalter, Quarz) to Part-DB category paths, plus a fallback
   category for "unknown". Same for packaging -> footprint names.
6. **Parsers on current documents:** in a scratch virtual environment, run the old parsers unchanged
   (`/tmp/old-app/parsers`, `pip install "pdfplumber>=0.11,<0.12"`) against each PDF in `local/invoices/`. Report per
   file only: supplier, layout, number of lines, number of warnings, pass/fail. No document numbers, no line content.

Deliverable: `docs/fork/invoice-import/spike-<date>.md` with the answers (fake data only), the final CSV column
mapping, the category/footprint mapping table, the minimal API requests, and a list of parser failures to fix in I2.
Tear down the local Part-DB and its volume afterwards.

Acceptance: every "not verified here" item of the analysis is answered or explicitly marked "not testable" with the
reason; the owner has approved the mapping tables.

---

## I2: Port the parsers into the fork

Goal: a Django-free, tested Python package in the fork, equal in behaviour to the old parsers.

1. Create `tools/invoice-import/` (path from I0) as a normal Python project: `pyproject.toml` (Python >= 3.11,
   dependency `pdfplumber>=0.11,<0.12`; dev extras `pytest`, `reportlab`), `README.md`, `LICENSE` note pointing to the
   fork's AGPL-3.0, package `partdb_invoice_import/`.
2. Copy from `<old-app-repo>`: `parsers/__init__.py`, `conrad.py`, `reichelt.py`, `formats.py`, `describe.py`
   into `partdb_invoice_import/parsers/`. Record the source commit hash of `<old-app-repo>` in the package README.
   Keep the code as close to the original as possible; change only imports.
3. Port the parser-related tests (`tests_conrad*.py`, `conrad_fixtures.py`, `tests_describe.py`,
   `tests_german_formats.py`, the parser tests in `tests.py`) from Django's `TestCase` to `pytest`.
   **Replace every document number, order number or other value that may come from a real document with synthetic
   values** (e.g. `I-000001`, `P0000001`, `9700000001`). Add a synthetic Reichelt fixture generator like the Conrad
   one if a Reichelt test needs a PDF.
4. Fix the parser failures found in I1 step 6, each with a synthetic test that reproduces the layout.
5. Make the user-facing messages bilingual-ready: keep the German messages (the documents are German) but give every
   error a stable code (e.g. `CONRAD_NO_TAX_BLOCK`) so the CLI can show English text later.
6. A `Makefile` target or script: create the virtual environment, run `pytest`, run the pre-commit hook on the new files.

Acceptance: `pytest` green; the number of ported tests is reported against the original count (about 115 test
functions in total, of which the parser-related ones are ported); `gitleaks` and the token hook pass; `git grep -nE
"I-[0-9]{5,}|P[0-9]{6,}"` finds only synthetic values; no Django import anywhere in the tool.

---

## I3: Stage 1, PDF -> Part-DB import CSV

Goal: one command turns one or more supplier PDFs into a CSV that "Tools -> Import parts" accepts.

1. CLI `partdb-invoice-import csv <pdf>... [--supplier auto|conrad|reichelt] [--location "Shelf->Box 3"]
   [--category-map map.yaml] [--out import.csv] [--delimiter ;]`.
2. Mapping exactly as approved in I1 (columns, category and footprint tables in a tracked, editable
   `mappings/default.yaml`, overridable from `local/`). `needs_review=1` for every row. Tags
   `import:<supplier>` and `doc:<document number>`; notes carry supplier, document number, date, file name and all
   parser warnings.
3. Safety: refuse to write the CSV if a parser raised an error; write it with warnings but print them clearly and
   put them in the notes. Print a summary table (lines, total quantity, net total vs. document total).
4. Merge several PDFs into one CSV; the same supplier part number on two documents becomes two rows (one part lot
   each) unless `--merge-same-spn` is given.
5. Tests: golden-file tests from the synthetic PDFs to the expected CSV; a test that the header names match the
   column list documented upstream in `docs/usage/import_export.md` (read the file, so an upstream rename is caught
   on the next sync).
6. End-to-end check on a throw-away local Part-DB (same set-up as I1): import the generated CSV, show the owner the
   result screen.
7. Docs: `tools/invoice-import/README.md` (install, use, what the CSV contains, the duplicate limitation) and a short
   section in `docs/fork/README.md`.

Acceptance: CSV from synthetic Conrad layout A, layout B and Reichelt imports without errors into the pinned Part-DB
version; prices, quantities, supplier part numbers verified on screen; the duplicate limitation is documented.

---

## I4: First real use on the server (CSV route) and enrichment

Goal: the owner imports real documents into the deployed Part-DB and knows the routine.

Owner-driven, Claude guides. No deploy change.

1. Back up first: confirm the nightly database dump of `partdb` exists (gateway) or take one through the documented
   procedure (`docs/fork/deployment.md`).
2. Create the agreed categories, the suppliers `Conrad` and `Reichelt` and storage locations in the UI (or let the
   import create them, as decided in I1).
3. Run the tool on one real document from `local/invoices/`, import with "Mark all imported parts as needs review"
   and "Abort on validation error". Check the parts.
4. Enrichment: run the bulk info-provider import (Reichelt provider; Conrad if a key exists) on the imported parts,
   filtered by tag `doc:<number>`. Note what it fills and what it gets wrong.
5. Write `docs/fork/invoice-import/routine.md`: the steps above as a checklist, plus "how to undo an import"
   (filter by tag, delete the parts; or restore the dump).

Acceptance: at least one real document per supported supplier imported and reviewed; routine written; report
contains no real document data.

---

## I5: Stage 2, API importer

Goal: re-buying a part adds stock instead of creating a duplicate, and the invoice PDF is kept with the parts.

1. Configuration from `local/invoice-import.toml` (untracked): Part-DB base URL (`https://<server-host>/part-db/`),
   token read from the macOS Keychain or an environment variable, never from a tracked file, never printed.
2. CLI `partdb-invoice-import plan <pdf>...` (dry run, the default): for each line find an existing part (order:
   supplier + supplier part number, then MPN, then nothing), and print the plan per line: `NEW part`,
   `ADD LOT to part #id`, `ADD STOCK to lot #id`, `CONFLICT` (several matches). Writes nothing.
3. `partdb-invoice-import apply <pdf>... --location ...`: executes exactly the shown plan after a confirmation
   prompt; creates parts with order detail and net price; adds a new price entry when the price changed; uploads the
   PDF once as an attachment (attachment type "Invoice", created if missing) and links it to every part on the
   document; tags as in I3. Idempotent: running `apply` twice on the same document detects the `doc:<number>` tag and
   refuses unless `--force`.
4. Use only the request shapes proven in I1. Wrap the API in one small client module so a future upstream change is
   fixed in one place.
5. Tests: unit tests with a fake HTTP layer; an integration test against the throw-away local Part-DB (pinned image)
   that runs plan, apply, apply again (refused), and a second document with an overlapping part (stock added, no
   duplicate).

Acceptance: integration test green against the pinned version; the dry run is the default; no token in any log or
report; `--help` documents every option.

---

## I6: Stage 2 on the server and upgrade safety

1. Owner creates a dedicated Part-DB user `importer` with edit rights on parts (and attachments), and a token with
   the minimum scope found in I1. Token goes into the Keychain on the Mac only.
2. Dry run against the server with a real document; owner reviews the plan; then apply.
3. Add a contract check to the upgrade procedure in `docs/fork/upgrade.md`: before raising the pinned image tag, run
   the I3 golden-file test and the I5 integration test against the **new** image locally; upgrade only when both
   pass. Mention it in `deploy/podman/` only if a Makefile target makes it one command
   (`make -C deploy/podman invoice-import-contract IMAGE=...`).
4. Update `routine.md` (API route becomes the default, CSV route stays as a fallback).

Acceptance: one real document applied through the API with no duplicate parts; upgrade doc updated; report scrubbed.

---

## I7: Optional extensions (each needs its own owner "go" and, where it adds a service, an ADR)

**Planned in detail on 2026-12-07 in `PART-IMPORT-PHASES.md`** (phases PI0-PI10: Reichelt invoices, Mouser,
DigiKey, ELV, and the web app `part-import` at `/part-import/`). The notes below are the original outline.

- More suppliers: Reichelt invoices, Mouser, DigiKey, ELV. Each = one parser module, one synthetic fixture, tests,
  registry entry. Mouser and DigiKey also offer CSV order exports, which may be simpler than PDFs: check first.
- Web front end: a small rootless container (upload PDF, show the plan, apply) behind the gateway at its own path,
  using the importer user's token as a Podman secret. Needs a request document for `<gateway-repo>` (route) like
  `GATEWAY-REQUEST-PART-DB.md`, and authentication in front of it. Planned (owner, I0, ADR 0006); built after stage 2
  is in use.
- KiCad BOM: Part-DB already imports KiCad BOMs into projects (`docs/usage/bom_import.md`); no work needed in the tool.
