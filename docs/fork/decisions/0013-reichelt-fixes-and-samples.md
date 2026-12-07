# ADR 0013: Reichelt confirmation fixes, Conrad bundles, parser notes, documents not for import (PI2)

- Status: accepted
- Date: 2026-12-07
- Phase: PI2 of `docs/prompts/PART-IMPORT-PHASES.md` (scope from ADR 0012)
- Findings: `docs/fork/invoice-import/survey-2026-12-07.md`

## Context

On the owner's full sample set, 19 Reichelt order confirmations and 3 Conrad PDFs failed (survey, ADR 0012). PI2
fixes the causes. While fixing them, three more causes showed up that the first failures had hidden:
- in the confirmations produced since about 2020, the net total is split over two text lines ("(12,34 €" /
  "netto)");
- the parser read every row of the page, also the letterhead above the table; the 2024 letterhead has text where the
  price column is, which stopped the parser with a number error;
- in the English confirmation the prices are printed about 2 pt higher than the rest of the line, so the row grouping
  (exact positions) split each line in two.

The owner chose (2026-12-07) how documents that are not meant for import are kept in the samples.

## Decision

1. **Reichelt columns from the heading's characters.** When the heading labels run together (pdfplumber returns
   "WHGMenge"; in one file the letters even overlap, so no gap setting can split them), the labels are found in the
   heading row's characters with spaces removed, in heading order, and each column starts at its label's first
   character. The word method stays first; the character method is the fallback.
2. **English Reichelt confirmations** ("Confirmation of receipt of the order", "Date:", "Item no. … Total price",
   amounts written `€12,34`, totals "Value of goods" with "net") are read like the German ones.
3. **Company name**: detection accepts "reichelt elektronik GmbH" with or without "& Co. KG" (the name since 2024).
4. **VAT 16 % / 5 %** are accepted only for documents dated 2020-07-01 to 2020-12-31 (Germany's temporary rates);
   outside that period they are still refused (`REICHELT_UNSUPPORTED_VAT`).
5. **Rounding**: a difference of up to 1 cent per line between the line totals and the merchandise total is rounding
   (Reichelt rounds each line, not the total) and becomes a **note**; a larger difference stays warning "Prüfung a".
6. **Rows**: the table starts below the heading row (the letterhead is ignored); words within 3 pt of each other in
   height form one row (table rows are at least 10 pt apart); the net total may be split over up to three text lines.
7. **Conrad bundles**: a PDF whose page 1 is a delivery note ("Lieferschein") and which has exactly one later page
   titled "Rechnung" is read from that page until the next page that starts another known document (delivery note,
   customer card). Two invoices in one PDF, or a bundle that does not start with a delivery note, are refused.
   Correction to ADR 0012 and the first survey: page 2 of these bundles is a customer-card page, not terms.
8. **Parser notes**: parsers return `notes` (information, no action needed) besides `warnings`. `csv` prints them
   under `NOTES`, `plan` and `apply` as `NOTE:`. They are **not** written into the parts' comments, so the stage-1
   golden files and earlier imports are unchanged; warnings still are.
9. **Documents not for import** (owner): such files go into `local/samples/<Supplier>/not-for-import/`. The sample test
   expects them to be **refused**: a refusal passes, a document read anyway fails. The two DHL tracking pages in the
   Reichelt samples were moved there.

## Rejected options

- **Smaller word-gap tolerance** for the heading: splits most run-together headings, but not the one whose letters
  overlap.
- **Rounding tolerance as a fixed amount** (for example 2 cents per document): too tight for long confirmations, too
  loose for short ones; per line follows how the difference arises.
- **Accepting 16 % / 5 % at any date**: a wrong VAT factor would turn an unrelated error into wrong net prices.
- **Writing notes into the parts**: would change every Conrad part comment (Conrad already returned notes such as
  shipping flat rates) and the golden files, for information nobody has to act on.
- **Deleting the files not meant for import** (owner's other option): they are useful as tests that refusal works.

## Consequences

- `make test-samples` on the owner's samples: Conrad 53 and Reichelt 39 pass, the 2 DHL pages are refused as expected;
  DigiKey, ELV, Mouser and Display Visions are skipped (no parser yet).
- The live test (`make test-partdb`) now applies an English confirmation with the 2024 company name, run-together
  heading and split net total as its overlapping document (plan, apply, add stock, no duplicate).
