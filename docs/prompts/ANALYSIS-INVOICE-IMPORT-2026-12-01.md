# Feasibility: import parts from supplier PDFs (invoices, order confirmations) into Part-DB

Date: 2026-12-01. Part-DB analysed: `deploy` branch, upstream version 2.21.3 (`VERSION`).
Source of the parsers: `<fork-owner>/<old-app-repo>` (archived, read only, last commit "docs/retire").
Tokens (`<fork-owner>`, `<old-app-repo>`, ...) are explained in `CLAUDE.md`, section 1.

## Verdict

**Feasible, without changing any upstream file**, by running the existing, tested PDF parsers of `<old-app-repo>`
**outside** Part-DB as a small fork-only tool that turns a supplier PDF into data Part-DB already accepts:

1. **Stage 1 (CSV bridge, low risk):** PDF -> Part-DB import CSV -> "Tools -> Import parts". No server change, no API
   token, works the day it is written. Limitation: Part-DB's import always **creates** parts; buying a part again
   creates a duplicate instead of adding stock.
2. **Stage 2 (API importer):** the same parsed data is sent through Part-DB's REST API: look up an existing part by
   supplier part number or MPN, then either add a new part lot / increase stock, or create the part; attach the
   original PDF to the parts it supplied; show a dry-run preview before writing anything.

A native Part-DB "plugin" is **not** feasible within the fork's rules (see "Options rejected").

## What exists in `<old-app-repo>` (the part worth keeping)

| Component | Path in `<old-app-repo>` | Size | What it does | Django-free? |
|---|---|---|---|---|
| Parser registry | `parsers/__init__.py` | 42 lines | `PARSER_REGISTRY`, `get_parser_for_supplier()`, `detect_parser_from_text()` (auto-detects the supplier from the PDF text, refuses ambiguity) | yes |
| Conrad parser | `parsers/conrad.py` | 644 lines | Invoices ("Rechnung") in two layouts: A (text based) and B (word positions, column anchors). Conrad prints **gross** prices; the net unit price is derived per line from the tax-class legend. Five consistency checks (a to e: line sum vs. total, net + VAT vs. total, VAT per class, unit vs. total per line, missing tax class) produce warnings, not silent errors. Handles discounts, partial deliveries, "per 100 pieces" prices. | yes |
| Reichelt parser | `parsers/reichelt.py` | 342 lines | Order confirmations ("Eingangsbestätigung der Bestellung", number `I-...`), column-anchor table reader, gross/net handling via the "Warenwert" totals. Invoices from Reichelt are **not** supported yet. | yes |
| Formats | `parsers/formats.py` | 98 lines | German number and date parsing, Unicode normalisation, match keys (`µ` -> `u`). | yes |
| Describe | `parsers/describe.py` | 185 lines | Suggests part type (German keywords: Widerstand, Kondensator, ...), value (10k, 100nF, ...) and packaging (SOT-23, QFN-32, ...) from the free-text description. | yes |
| Stock CSV import | `parts/stock_csv.py` | 473 lines | Preview / apply of a stock CSV into the old flat `Part` model, with match keys and modes (update, skip, add quantities). | **no** (Django ORM) - only the matching idea is reusable |
| Upload / preview views | `parts/views.py` (`invoice_upload`, `invoice_preview`) | part of 1,831 lines | Web flow: upload PDF -> preview lines -> confirm -> write `PurchaseDocument` + `PurchaseLine`, store the PDF. | no - replaced by Part-DB |
| Tests | `parts/tests_conrad*.py`, `parts/tests_describe.py`, `parts/tests_german_formats.py`, parser tests in `parts/tests.py` | about 115 test functions | Conrad tests use **synthetic** PDFs generated with `reportlab` (`parts/conrad_fixtures.py`). | the parser tests are; they run under Django's runner today |

Dependency: `pdfplumber` (pure Python, uses `pdfminer.six`). `reportlab` only for tests.

Each parser returns the same plain `dict`: `supplier`, `document_type`, `invoice_no`, `invoice_date`, `lines[]`
(`position`, `supplier_part_no`, `mf_part_no` (empty for both suppliers today), `description`, `quantity`,
`unit_price` (net, 4 decimals), `gross_unit_price`, `vat_rate`, `currency`), totals and `warnings[]`.
That dict is the seam: everything after it is new.

**Privacy finding:** some parser tests in `parts/tests.py` contain what look like real Reichelt document numbers
(`I-` plus six digits, `P` plus seven digits). They must **not** be copied into this public fork; replace them with
synthetic values when porting (rule `CLAUDE.md` 1).

## What exists in Part-DB 2.21.3 (where the data can go in)

| Entry point | Where | Fit |
|---|---|---|
| Part import (CSV, JSON, YAML, XLSX) | "Tools -> Import parts", `src/Services/ImportExportSystem/EntityImporter.php`, `src/Serializer/PartNormalizer.php`, docs `docs/usage/import_export.md` | **Good for new parts.** Flat CSV columns create one part with one part lot and one supplier price: `name` (required), `description`, `category`, `footprint`, `manufacturer`, `mpn`, `tags`, `needs_review`, `storage_location`, `amount`, `supplier`, `spn`, `price` (base currency, per 1 unit), `notes`. Unknown categories/suppliers/locations can be created on the fly (`->` path delimiter). Writes immediately (no preview) and does not merge with existing parts. |
| REST API (API Platform) | `/api`, bearer tokens per user with scopes (`docs/api/`) | **Good for stage 2.** `Part`, `PartLot`, `Orderdetail`, `Pricedetail`, attachments are API resources; supports search/filter, create, patch. |
| Info providers incl. **Reichelt** and **Conrad** | `src/Services/InfoProviderSystem/Providers/` | **Complements the import.** After import, "bulk info provider import" can fill MPN, manufacturer, datasheet, image, parameters by supplier part number. Reichelt works without a key; Conrad needs an API key. Must be tested against real part numbers (I1). |
| AI document provider | `AIDocumentProvider.php`, `FileContentExtractor.php` (`smalot/pdfparser`) | Not a fit: one part per document (meant for datasheets), sends content to an external LLM, needs an API key, non-deterministic. Not used. |
| MCP server | `/mcp`, `docs/api/mcp.md` | Possible "assistant does the import" route, but non-deterministic and not testable like the parsers. Not used for the main path; could help for one-off cases. |
| Plugin system | none | Part-DB has no plugin API. |

## Options considered

| Option | Upstream files changed | Image | Effort | Risk | Verdict |
|---|---|---|---|---|---|
| A. Fork-only Python tool, PDF -> Part-DB CSV, manual import | none | official, unchanged | small | low | **Stage 1** |
| B. Same tool, writes through the REST API (dedupe, add stock, attach PDF, dry run) | none | official, unchanged | medium | low-medium (API contract may change between upstream versions: pin and test) | **Stage 2** |
| C. Small web front end for B as its own rootless container behind the gateway | none | own small image | medium-large | medium (another service, route request to `<gateway-repo>`, auth) | Optional, decide after B is in use |
| D. Native Part-DB info provider / Symfony bundle written in PHP inside `src/` | new files in `src/` (autowired) + translations + templates | **custom image** (breaks ADR 0005: official image pinned by digest) | large (port 1,300 lines of positional PDF parsing to PHP; `smalot/pdfparser` gives weaker word positions than `pdfplumber`) | high (merge conflicts on every sync, own image builds on a slow server) | **Rejected** |
| E. Use Part-DB's AI document provider / MCP | none | official | small | non-deterministic, data leaves the house, API cost | **Rejected** for the main path |

## Mapping parser output -> Part-DB CSV (stage 1, first proposal; confirmed in I1)

| Part-DB column | From | Rule |
|---|---|---|
| `name` | `mf_part_no`, else value + type + packaging from `describe.py`, else description shortened to 60 characters | Part-DB requires a name. |
| `description` | `description` | as printed |
| `category` | type from `describe.py` mapped through an editable table (e.g. `Widerstand` -> `Passive->Resistors`) | owner decides the category tree in I1 |
| `footprint` | packaging from `describe.py` | only if detected |
| `supplier` | parser `supplier` | e.g. `Conrad`, `Reichelt` |
| `spn` | `supplier_part_no` | key for dedupe and for the info providers |
| `price` | `unit_price` (net) | 4 decimals, `.` as decimal separator; base currency EUR (ADR 0005) |
| `amount` | `quantity` | |
| `storage_location` | command-line option, else empty | the PDF does not know where the part is stored |
| `needs_review` | `1` | every imported part is checked once in the UI |
| `notes` | supplier, document number, date, file name, parser warnings | keeps the trail back to the invoice until stage 2 attaches the PDF |
| `tags` | `import:<supplier>`, `doc:<document number>` | easy filtering after an import |

## Constraints that shape the plan

- `master` is never touched; all work on short branches off `deploy`, PRs only inside the fork (`CLAUDE.md` 3, 4).
- New, fork-only path for the tool. Proposed: `tools/invoice-import/` (not used by upstream, not in upstream's
  `.gitignore`). Adding a new top-level path needs an ADR and an update to `CLAUDE.md` sections 2 and 7 (phase I0).
- The archived `<old-app-repo>` is only read; code is copied (with its history noted in the ADR), never pushed back.
- Copying the owner's own code into the public AGPL-3.0 fork means it is published under AGPL-3.0 (owner decision, I0).
- No real invoices, document numbers, addresses or customer numbers in tracked files; tests use synthetic PDFs only.
  Real PDFs are used only from `local/` (never tracked) for manual checks.
- Runs on the owner's Mac (or any machine with Python 3.11+); nothing new runs on the server in stages 1 and 2.
- Upgrades: the CSV columns and API resources are upstream contracts. A contract test (I5) runs against the pinned
  Part-DB version before each upgrade (`docs/fork/upgrade.md`).

## Open questions for the owner (answered in I0 / I1)

1. Location of the tool in the fork (`tools/invoice-import/` proposed) and AGPL-3.0 for the copied code: OK?
2. Category tree in Part-DB for the German part types (or one "Imported" category and sort by hand)?
3. Which supplier comes next after Conrad and Reichelt (Mouser, DigiKey, ELV, Reichelt invoices)?
4. Stage 2: which Part-DB user and token scope does the tool use (a dedicated "importer" user with edit rights on parts
   is proposed)? Where is the token kept on the Mac (`local/`, macOS Keychain)?
5. Stage 2: attach the invoice PDF to every part on it (proposed), or keep invoices outside Part-DB?
6. Stage 3 (web front end): wanted at all?

## Not verified here

- That the CSV import really never merges with an existing part (read from the code: `PartNormalizer` always builds a
  new `Part`); I1 proves it on a local Part-DB.
- Exact API payloads for adding a part lot, an order detail with price and an attachment in 2.21.3 (I1 spike).
- That the Reichelt / Conrad info providers find parts by the supplier part numbers printed on invoices.
- The parsers against current (2026) invoice layouts; the samples in `<old-app-repo>` are older.
