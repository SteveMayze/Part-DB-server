# ADR 0012: Supplier inputs and phase order after the survey (PI1)

- Status: accepted
- Date: 2026-12-07
- Phase: PI1 of `docs/prompts/PART-IMPORT-PHASES.md`
- Changes: decision 5 of that plan ("Mouser and DigiKey: order history first") and the scope of PI2
- Findings: `docs/fork/invoice-import/survey-2026-12-07.md`

## Context

The owner put every supplier document they have into `local/samples/<Supplier>/` (151 PDFs) and exported the Mouser
and DigiKey histories twice (order lists and invoice lists). The survey found:
- Both sites export only **lists** (one row per order or per invoice), without part numbers, quantities or prices.
  The histories reach back to 2020 (DigiKey) and 2022 (Mouser); the DigiKey PDFs go back to 2014. Every list row
  links to the invoice PDF.
- **No Reichelt invoice** exists as a PDF: Reichelt's order confirmations say the invoice comes on paper in the parcel.
  19 of the 38 confirmations fail the existing parser: 18 German ones for four fixable causes (heading words run
  together, the company name since 2024, the 2020 VAT rates 16 % / 5 %, 1-cent rounding) and the one in English.
- 3 Conrad files are bundles of delivery note, terms and invoice (invoice on page 3), refused today.
- DigiKey invoices come in three layouts (two without manufacturer part number), ELV invoices in two; Display Visions
  has one invoice.

The owner's first answers to these questions on 2026-12-07 were typing errors and were withdrawn; the answers below
are the ones given afterwards.

## Decision

1. **Mouser and DigiKey from invoice PDFs.** The exports are not used. The owner downloads the missing invoice PDFs
   (4 Mouser, 2 DigiKey) from the invoice lists. Replaces decision 5 of the plan.
2. **PI2 = Reichelt order confirmations and Conrad bundles.** Fix the four causes, add the English confirmation, and
   let the Conrad parser read the invoice page of a delivery-note bundle. **No Reichelt invoice parser.**
3. **Phase order:** PI2 Reichelt (fixes), PI3 DigiKey, PI4 ELV, PI5 Mouser (the plan's supplier phases renumbered).
4. **Display Visions: no parser for now.** Its one invoice is entered by hand; the sample folder stays and is reported
   as "no parser yet".
5. **Supplier names** in `mappings/default.yaml` follow Part-DB's info providers so enrichment finds the same supplier
   entry: `DigiKey` (no hyphen), `ELV`, `Mouser` (added in their phases); `Conrad` and `Reichelt` unchanged.

## Rejected options

- **Order-history exports as input** (the plan's decision 5): they carry no part lines.
- **Searching further for a line export** before PI3/PI5: the invoice PDFs cover every order, including those older
  than the histories, and their totals reconcile.
- **A Reichelt invoice parser kept on the list:** there is no PDF to build it from.
- **Other phase orders** (the plan's order; new suppliers first): the chosen order unlocks the most documents first.
- **A Display Visions phase now:** one document does not justify a parser, its tests and its upkeep.

## Consequences

- Parts from DigiKey layouts D1 and D2 carry only DigiKey's part number; the MPN comes from enrichment (ADR 0008).
- The plan's PI2-PI5 table and supplier template are updated; `test-samples` keeps reporting the folders without a
  parser as skipped.
- Open points for later phases are listed in the survey (DigiKey order confirmations, ELV non-components, a folder for
  documents not meant for import).
