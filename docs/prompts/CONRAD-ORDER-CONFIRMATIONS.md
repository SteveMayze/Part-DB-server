# Conrad order confirmations from before July 2020 (phases CO0 to CO2)

Start each session with: "Read CLAUDE.md, then do phase COn of docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md."

## Why

Until July 2020 Conrad sent no PDF invoice with the order, only an e-mail "Ihre Bestelleingangsbestätigung Nr. ...".
The owner has saved these e-mails as PDFs from Apple Mail into `local/samples/Conrad/pre-2020/` (36 files, August
2016 to 20 July 2020; the folder name is historical, it also holds the 2020 ones). The
Conrad parser (`tools/invoice-import/partdb_invoice_import/parsers/conrad.py`) reads invoices only (layouts A and B,
title "Rechnung", tax block required), so these parts are missing from Part-DB. Conrad has no free product API, so
these documents are the only source of the article numbers, descriptions, quantities and prices.

## Ground rules (in addition to CLAUDE.md)

- CLAUDE.md section 1 applies in full. The sample e-mails carry the owner's name, postal address, e-mail address and
  customer number in the header block. **Never copy a sample, an excerpt or an order number into a tracked file,
  test, fixture, golden file, commit message or report.** Tests use made-up documents (invented addresses from the
  `example.*` domains, invented order numbers); real samples are only read by the existing local-sample test from
  `local/`. Scrub any output you show the owner.
- Fork-only paths only (`tools/invoice-import/`, `docs/fork/`, `docs/prompts/`). No upstream file changes.
- Existing behaviour for layouts A and B, Reichelt, DigiKey, ELV and Mouser must not change: their tests and golden
  files stay green and unchanged.
- One phase per session, hard stop, end-of-phase report as in CLAUDE.md section 6.

## What the first look found (2026-12-20, from `pdftotext -layout`; verify with pdfplumber, which the tool uses)

- Producer "Mail" / Quartz PDFContext. Page 1 starts with the mail header (From, Subject, Date, To), then
  "Vielen Dank für Ihre Bestellung", "Gesamtsumme dieser Bestellung: ...", "Bestellinformation", addresses,
  "Bestellübersicht" with `Bestellnummer: <10 digits>`, `Bestelleingang: DD.MM.YYYY HH:MM:SS`, `Versand: ...`.
- No bold document title, so `_document_title()` will not return "Rechnung": the new format must be recognised
  **before** the title check in `parse_pages`, or it is refused as `CONRAD_UNSUPPORTED_DOCUMENT_TYPE`.
- Table head `Menge  Artikel  Bezeichnung  Einzelpreis  Summe`. Lines like
  `10 Stück  1327242  Leiterplattenklemme mit Liftsystem  0,33 €  3,30 €`. Units seen: `Stück`, `Set(s)`.
  Article numbers have 6 or 7 digits, some with a leading zero (`022191`): keep them as text.
- From about 2018 each line is followed by `Lieferung: <weekday> ., DD.MM.YYYY` (skip it, at most keep it as a note).
- **Two money formats**: until about mid-2017 `0,33 €` (German comma); later `EUR 0.51`, `EUR 209.95` with a
  **decimal point** and sometimes 5 decimals (`EUR 0.02998`). `parse_decimal(..., locale="de")` would read
  `EUR 0.51` as 51: parse each document by its detected format, never guess per number.
- Totals block variants after the lines: `Versandkosten`, `Rabatt durch Gutschein  -5,55` (negative),
  `Zwischensumme` (a subtotal, not a charge), `Gesamtpreis`, sometimes `inkl. gesetzl. MwSt.`, then an optional
  "Eingelöster Gutscheincode" block. Some files have extra pages (terms, cancellation policy) after the e-mail:
  stop reading at `Gesamtpreis`.
- Prices are gross. There is no tax class per line and no tax block. All samples are before 2020-07-01, so 19 %
  (7 % only for the rare reduced-rate goods) is the expected rate; nothing on the document says which applies.
- Some lines are not components: printer ink, smoke detectors, a mini PC, battery packs, customer card `022191`,
  free goods at `0.00`, storage bags, solder tools. ELV already has a per-supplier `skip_keywords` list in the
  mapping (ADR 0015).
- **Overlap found (2026-12-20):** the two latest confirmations (May and July 2020) have Conrad PDF invoices in
  `local/samples/Conrad/` that name the same order number (one of them split over two invoices, partial
  deliveries). The other 34 have no invoice. So a date cut-off alone does not prevent a double import; see D1 and D6.
  Find the pairs at run time by reading the samples; never write the order or invoice numbers into tracked files.

## CO0: Assessment and decisions (docs only, no code)

1. Read `conrad.py`, `parsers/__init__.py`, `reading.py`, `importer.py`, `mapping.py`, `mappings/default.yaml`,
   `errors.py`, the Conrad tests, ADRs 0006, 0007, 0012-0016 and `docs/fork/invoice-import/routine.md`.
2. Run pdfplumber (the tool's own extraction, inside the tool's venv) over all 36 samples and report, scrubbed and as
   counts only: pages, money format, units, lines per document, totals-block variants, any wrapped descriptions or
   lines split over a page break, whether every document satisfies
   `sum(line totals) + discounts + shipping == Gesamtpreis` and `qty × unit price ≈ line total`.
   Also, read-only against the live Part-DB: are the Conrad invoices that overlap with a confirmation already
   imported (parts carrying their `doc:<invoice number>` tag)? Report yes/no per pair, without the numbers.
3. Write `docs/fork/invoice-import/conrad-order-confirmations.md` with the findings and a design proposal:
   a new layout ("C", order confirmation) in the existing `_LAYOUTS` mechanism with its own reader, how detection
   avoids clashing with A/B and with the other suppliers, which checks of `_finish` apply (A and D yes, B and C
   need a tax block and do not), result fields (`document_type: "order_confirmation"`,
   `document_title: "Bestelleingangsbestätigung"`, document number = Bestellnummer, date = Bestelleingang),
   new error and warning codes, CSV/plan/report impact, web-app impact.
4. Write the ADR `docs/fork/decisions/00NN-conrad-order-confirmations.md` from the owner's decisions below (status
   accepted) and add a line to the CLAUDE.md decisions log. Then **stop** with the end-of-phase report, including
   anything in the samples or the code that contradicts a decision.

## Owner decisions (2026-12-20)

- **D1 Which confirmations are accepted:** Conrad order confirmations with Bestelleingang **up to and including
  2020-07-20** (the last order the owner received without a PDF; correction of 2026-12-20, an earlier draft said
  before 2020-01-01). Later confirmations are refused with their own error code, like DigiKey confirmations
  (ADR 0014). Keep the cut-off as one named constant. Conrad did issue PDF invoices for some orders before that date,
  so where an invoice and a confirmation exist for the **same order, the invoice wins** (real billed quantities and
  prices); see D6.
  Background: a confirmation shows what was ordered, not what was delivered and billed; for this initial load the
  owner accepts that difference.
- **D2 Net price:** fixed 19 % VAT for every line (net = gross / 1.19, 4 decimals as for invoices), with one note per
  document saying the rate is assumed. No 7 % guessing.
- **D3 Non-component lines:** a Conrad `skip_keywords` list in `mappings/default.yaml` (built from the samples:
  printer ink, smoke detectors and their mounts, the mini PC, power banks, customer card `022191`, vacuum bags,
  cable reels, and similar; show the proposed list in the report so the owner can trim it). Lines with a total of
  0.00 (free goods) are skipped too. Both show as `SKIPPED` with the reason.
- **D4 Voucher discounts:** a note only, not spread over the lines. Prices from this load are indicative.
- **D5 `Set(s)`:** import the ordered quantity as is (number of sets). The unit is printed in the quantity column, not
  in the description, so when the unit is `Set(s)` and the description does not already contain "set", append
  ` (Set)` to the description; the owner reads "Set" in a description as "a bag of several identical items".
- **D6 No duplicates, for this document type only:** a line whose Conrad article number already belongs to a part
  in Part-DB (matched as today, through the part's `Conrad` supplier entry; the owner confirms all manually added
  parts have one) is **skipped**: no stock added, no new lot, no price or attachment change, shown as
  `SKIPPED (exists: part #<id>)`. The same applies inside one run: the first document (process documents oldest
  first) creates the part, later lines with the same article number are skipped, not added up. The owner corrects
  stock by hand afterwards. Re-applying the same confirmation is refused through the document tag as today, and the
  tag must not be able to collide with an invoice number.
  **Same order as an invoice:** (a) the Conrad invoice parser additionally returns the order number(s) it shows, as a
  new result field only (no other change to layouts A and B); (b) a confirmation is refused when a Conrad invoice
  naming the same order is in the same run, or is found in Part-DB, if CO0 shows a reliable way to find it there
  (otherwise say so in the report and do not invent one); (c) `routine.md` says: import Conrad invoices first, then
  the confirmations, so that the skip rule above also catches parts already created by an invoice.
  **Invoice behaviour (ADD_STOCK / ADD_LOT) stays exactly as
  it is** for layouts A and B and all other suppliers.
- **D7 Attachment:** the e-mail PDF is attached to each part it creates as a private copy, as for invoices (ADR 0007).

## CO1: Implementation (after the owner's "go")

1. Re-read the ADR from CO0; if CO0 found a contradiction, it must have been settled by the owner first.
2. Layout C reader in `conrad.py`, recognised before the title check; format-aware money parsing; a variant of
   `_finish` (or parameters) that skips the tax-block checks for this type and applies D2-D6. Keep the reader
   independent of the e-mail header lines and the trailing terms pages.
3. Error/warning codes in `errors.py` (and their tests in `test_error_codes.py`), mapping entries for D3.
4. Tests on **made-up** text and word data: both money formats, `Lieferung:` lines, `Set(s)`, leading-zero article
   number, voucher + Zwischensumme + shipping, extra trailing pages, a refused confirmation dated after 2020-07-20, an accepted one dated 2020-07-20, a
   confirmation refused because an invoice for the same order is in the run,
   a zero-price line, a skip-list line, an article that already exists in (fake) Part-DB, the same article in two
   documents of one run (second one skipped), an unchanged ADD_STOCK result for an invoice, a mismatched total (warning). A golden CSV `tests/golden/conrad-layout-c.csv` from a made-up
   document. Existing goldens unchanged.
5. `make test` (or the Makefile's equivalent) green; the local-sample test over `local/samples/Conrad/pre-2020/`
   reports each of the 36 files parsed (counts and warning codes only, scrubbed).
6. A `plan` run (no apply) against the live Part-DB on three real samples of different years, output scrubbed:
   new, skipped (and why), net/gross. It must show the manually added parts as skipped.
7. Docs: `routine.md` (how to save a Mail message as PDF and import it; which ones are refused), the folder table in
   `docs/prompts/README.md`, `tools/invoice-import/README.md`.
8. `git diff --stat upstream/master...HEAD` shows fork-only paths only. Commit on a branch off `deploy`
   (`feat/conrad-order-confirmations`), PR inside the fork only (CLAUDE.md section 3). Stop and report.

## CO2: Owner acceptance

The owner applies a few real confirmations (CLI or the web app at `/part-import/`, after a part-import image update
by pull request as in ADR 0017), checks the parts in Part-DB and confirms. Then mark the ADR accepted and add the
log line. If the web app has to be redeployed for this, follow `docs/fork/part-import.md`; no other server change.
