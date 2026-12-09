# ADR 0015: ELV invoices, kits and the skip list (PI4)

- Status: accepted
- Date: 2026-12-09
- Phase: PI4 of `docs/prompts/PART-IMPORT-PHASES.md` (supplier template; scope from ADR 0012)
- Findings: `docs/fork/invoice-import/survey-2026-12-07.md`, section "ELV", "Update in PI4"

## Context

The owner's ELV folder holds 18 invoices in two layouts (E1 2013-2017, E2 2021-2024) and one order-receipt e-mail.
Decision 6 of the plan skips kits ("Bausatz"). Open point 3 of the survey asked what happens to the many ELV lines
that are not electronic components (home-automation devices, power supplies, power strips, a USB hub, a book, a SIM
card, a magazine subscription). Reading the invoices showed that the survey was wrong about prices: E1 is mostly net.

## Decision

1. **Skip list in the mapping** (owner, 2026-12-09). A new mapping section `skip_keywords` maps a supplier to words;
   a line whose "<article number> <description>" contains one of them (ignoring case, also inside longer words) is not
   imported. `csv` and `plan` show it as `SKIPPED (not a part: <word>)`; it still counts in the totals check. The
   default list is for ELV only and was filled from the samples (21 of 55 lines). A list in
   `local/invoice-import-map.yaml` replaces the default list of that supplier.
2. **Kits** stay skipped by the parser (decision 6): "bausatz" anywhere in the joined description, also on a
   wrapped row ("ARR-Bausatz") or inside a word ("Komplettbausatz"); shown as `SKIPPED (kit)`. An invoice of kits only
   imports nothing, and the sample test accepts it.
3. **Reading the table by word positions**: the heading labels give the columns; a row that starts with an article
   number in the article column and has an amount in the total column starts a line; description-only rows up to
   11.5 pt below continue it (the next block starts 12 pt or more below; the payment text of the gross E1 starts
   13 pt below and is ignored).
4. **Prices**: E1 net invoices are net; E2 and the gross E1 variant are gross and become net with the invoice's VAT
   rate (a gross invoice with two rates is refused, because the rate of each line is unknown; none in the samples).
   Discount in % is applied in check b.
5. **Not parts, but counted**: bonus credits (negative lines, "Bonusgutschrift", "Jahresbonus") are discounts;
   "Fracht", "Versand...", "Porto", "Verpackung..." lines and "zzgl. Verpackungspauschale" are charges; a line with
   nothing delivered is skipped. All appear as notes.
6. **Checks**: a, line sum (+ charges) = net total (net invoices) or final amount (gross invoices); b, quantity x unit
   price x (1 - discount) = line total within a cent; c, net + VAT = final amount and VAT matching its rate. VAT
   19 % / 7 %; 16 % / 5 % only July to December 2020.
7. **Refused**: order confirmations, the order-receipt e-mail ("Ihre Bestellung ... vom ... Uhr"), credit notes,
   documents without "Rechnung Nr.", non-EUR. The e-mail sample moved to `ELV/not-for-import/`.
8. Supplier name `ELV`; `--supplier elv`. Part-DB has no ELV info provider, so ELV parts are enriched by hand.

## Rejected

- Recording every non-kit line (decision 6 as it was), or recording them under a `Tools` category: the owner wants
  Part-DB to hold components; the list makes the choice visible and editable.
- A skip list for all suppliers: Reichelt and Conrad also sell power supplies as components of projects; the list is
  per supplier.
- Recognising non-components by ELV's article number ranges: the article number does not show the kind of product.

## Consequences

- `make test-samples`: all 18 ELV invoices pass with no warning; 34 component lines, 19 kits, 21 skipped; the e-mail
  is refused as expected.
- A component that is wrongly on the list is visible in `plan` as `SKIPPED (not a part: <word>)` before anything is
  written.
