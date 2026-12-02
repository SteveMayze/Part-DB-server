# ADR 0006: Import parts from supplier PDFs with a fork-only Python tool

- Status: accepted; point 7 superseded by ADR 0007 (2026-12-02)
- Date: 2026-12-02
- Phase: I0 of `docs/prompts/INVOICE-IMPORT-PHASES.md`. Background and options:
  `docs/prompts/ANALYSIS-INVOICE-IMPORT-2026-12-01.md`.

## Context

`<old-app-repo>` (archived) has tested PDF parsers for Conrad invoices (layouts A and B) and Reichelt order
confirmations. They are plain Python (`pdfplumber`), independent of Django, and return one plain `dict` per document.
Part-DB 2.21.3 has no plugin system, but accepts parts through its CSV import ("Tools -> Import parts") and its REST
API. The fork may not edit upstream files (`CLAUDE.md` section 2) and runs the official image pinned by digest
(ADR 0005).

## Decision

1. **Approach: a fork-only Python tool that runs on the owner's Mac**, outside Part-DB, in two stages:
   - **Stage 1 (CSV):** PDF -> Part-DB import CSV, imported by hand in "Tools -> Import parts". No token, no server
     change. Known limitation: the import always creates new parts, so buying a part again creates a duplicate.
   - **Stage 2 (API):** the same parsed data written through Part-DB's REST API, with a dry run as the default, lookup
     of existing parts (supplier + supplier part number, then MPN), adding stock or a part lot instead of a duplicate.
2. **Path: `tools/invoice-import/`.** Checked on 2026-12-02: `git ls-tree -d upstream/master tools` is empty (upstream
   does not use `tools/`) and `git check-ignore -v tools/invoice-import/x` finds no rule (upstream's `.gitignore` does
   not ignore it). The path is added to the fork-only paths in `CLAUDE.md` sections 2 and 7.
3. **Licence: AGPL-3.0**, like the fork. The parsers and tests are copied from `<old-app-repo>`, whose author is the
   owner; publishing them in this public fork under AGPL-3.0 is the owner's choice. The source commit of
   `<old-app-repo>` is recorded in the tool's README when the code is copied (I2).
4. **`<old-app-repo>` stays archived.** It is only read (cloned into a scratch folder outside this repository), never
   pushed to and never added as a remote here.
5. **Privacy.** No real invoice, document number, customer number, address or name in any tracked file, test or commit
   message. Tests use synthetic PDFs and synthetic numbers. Real PDFs live only in `local/invoices/` (untracked).
6. **Stage 2 credentials:** a dedicated Part-DB user `importer` with edit rights on parts and attachments only, and an
   API token of that user with the smallest scope that works (found in I1). The token is kept in the **macOS
   Keychain**, never in a file in this repository or in `local/`, and is never printed.
7. **Stage 2 attachments:** the invoice PDF is uploaded once per document and linked to every part bought on it.
   *Superseded by ADR 0007: Part-DB attaches a file to one part only; each part gets its own private copy.*
8. **Next supplier** (phase I7): **Reichelt invoices** first (today only Reichelt order confirmations are parsed).
9. **Web front end** (phase I7): **planned.** A small rootless container (upload PDF, show the plan, apply) behind the
   gateway at its own path, using the `importer` token as a Podman secret. It comes after stage 2 works, and needs its
   own ADR, a route request document for `<gateway-repo>` and authentication in front of it.

## Options rejected

- **Native PHP plugin / info provider inside Part-DB** (`src/`): needs new files under `src/` and therefore a custom
  image (breaks ADR 0005), merge risk on every upstream sync, and a port of about 1,300 lines of positional PDF
  parsing to PHP, where `smalot/pdfparser` gives weaker word positions than `pdfplumber`.
- **Part-DB's AI document provider or MCP server** for the main path: one part per document (meant for datasheets),
  non-deterministic, needs an external API key and sends the document out of the house.

## Consequences

- Nothing new runs on the server in stages 1 and 2. The web front end (I7) will add a service, decided in its own ADR.
- The CSV columns and API resources are upstream contracts: a contract test against the pinned image is added to the
  upgrade procedure (I6).
- The category tree (analysis question 2) is decided in I1, after seeing Part-DB's category screen.
