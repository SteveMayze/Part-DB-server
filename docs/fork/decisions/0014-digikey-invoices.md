# ADR 0014: DigiKey invoices (PI3)

- Status: accepted
- Date: 2026-12-09
- Phase: PI3 of `docs/prompts/PART-IMPORT-PHASES.md` (supplier template; scope from ADR 0012)
- Findings: `docs/fork/invoice-import/survey-2026-12-07.md`, section "DigiKey", "Update in PI3"

## Context

ADR 0012 decided that DigiKey parts are imported from the invoice PDFs. The owner's DigiKey folder holds 39 files:
34 invoices in three layouts (D1 2014-2018, D2 2018, D3 2018-2025, only D3 with manufacturer part number), 4 order
confirmations and 1 invoice for a free re-delivery of parts missing from an earlier order. Open point 2 of the survey
(confirmations) was left for PI3. Writing the parser showed two more questions: whether to set the manufacturer that
D3 prints, and what to do when a DigiKey line matches a DigiKey supplier entry that enrichment (ADR 0008) added to a
part bought elsewhere.

## Decision

1. **Invoices only** (owner, 2026-12-09). DigiKey order confirmations ("Auftragsbestätigung") are refused
   (`DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE`); each one in the samples has its invoice, and the importer's duplicate check
   cannot see that a confirmation and an invoice of the same order are one purchase (different numbers). The 4
   confirmations moved to `DigiKey/not-for-import/`.
2. **Free re-deliveries are refused** (`DIGIKEY_CORRECTION_SHIPMENT`, Claude's call under decision 1, for the owner
   to confirm): an invoice marked "THIS IS A CORRECTION ... NO PAYMENT IS DUE" ships parts that an earlier invoice
   billed with the full quantity, so importing it would count them twice. The one sample moved to `not-for-import/`.
   Credit notes ("Gutschrift", "credit memo") and invoices not in EUR are refused as well.
3. **MPN, no manufacturer** (owner, 2026-12-09). D3 gives `MFG : <manufacturer> / <MPN>`: the MPN is stored and names
   the part, as for every supplier. The manufacturer's name is read (without DigiKey's "(VA)" suffix) but not
   written; enrichment fills it. The tool keeps creating no manufacturer records.
4. **Supplier entries from enrichment keep their prices** (owner, 2026-12-09). A DigiKey line is matched by DigiKey
   part number as always (ADR 0008), also against a DigiKey entry that enrichment added: the stock goes to that part
   (no duplicate) and the invoice is attached, but the entry's prices stay. The plan shows `(price kept)`. The tool
   treats an entry as its own only if it has no product link and exactly one price, for quantity 1 (all it ever
   writes); anything else came from enrichment or from a person. This keeps ADR 0008's rule that the tool never
   changes supplier entries it did not create.
5. **Reading the layouts.** Prices are net (`T` marks taxable amounts). D1 prints the shipped quantity against the
   part number; it is split off with shipped = ordered - cancelled - backorder. A `PACKAGE TRACKING` line printed over
   an item row (same font, same place) is removed by drawing order. A leading `*` (DigiKey's footnote mark) is
   dropped. Shipping is a charge (note), not a part; a line with nothing shipped is skipped (note). Checks: line sum +
   shipping = subtotal (a), quantity x unit price = amount within a cent (b), taxable x rate = VAT and subtotal + VAT
   = amount charged (c). VAT 19 % / 7 %; 16 % / 5 % only for invoices dated July to December 2020, as for Reichelt
   (ADR 0013).
6. **Categories from how the description starts.** DigiKey's English descriptions begin with a type word (`RES`,
   `CAP`, `CONN HEADER`). The mapping gets a section `description_prefixes` (whole words, longest first), used after
   the part-type table and before `description_keywords`. Its defaults point only at categories already in the
   default table; `IC ...` and other types stay `Unsorted` until the owner names a category (an override in
   `local/invoice-import-map.yaml` is enough). Conrad and Reichelt results are unchanged (checked on all samples).
7. Supplier name `DigiKey` (ADR 0012); `--supplier digikey`.

## Rejected

- Reading order confirmations too: a confirmation and its invoice would both add stock.
- Importing the re-delivery: its quantity is already on the original invoice.
- Creating manufacturers: a new kind of record the tool would write, with spellings that vary between invoices;
  enrichment does it from DigiKey's catalogue.
- Setting the paid price on an enrichment entry: changes data the tool did not write (ADR 0008).
- Treating such a part as no match: two parts for one component.
- Splitting D1's shipped quantity from the part number by character positions only: the arithmetic split is
  checked by quantity x unit price = amount, and works on the text alone.

## Consequences

- `make test-samples`: all 34 DigiKey invoices pass with no warning, line counts and totals add up; the 5 documents in
  `not-for-import/` are refused as expected.
- Parts from D1 and D2 invoices are named from the description (no MPN); "Supplier: DigiKey (SPN)" as the first
  search row of the bulk enrichment can find them by DigiKey part number (`routine.md`; not tested here, no API key).
- A part bought at Reichelt and later at DigiKey is matched only if enrichment gave it the DigiKey entry with the same
  DigiKey part number; matching by MPN across suppliers is not done (ADR 0008) and stays an open point.

## Addendum 2026-12-09 (owner, after PI3)

- Decision 2 is **confirmed** by the owner: free re-deliveries stay refused.
- Decision 6 is extended: `IC ...` descriptions go to **`Semiconductors->ICs`** (owner's name, default in
  `description_prefixes` since PI4). Checked on all samples: 38 DigiKey and 2 Conrad lines move there from
  `Unsorted` (both Conrad lines are ICs); nothing else changes.
- PI3 acceptance met: the owner applied one real DigiKey invoice on the server (5 new parts, shipping as a note) and
  DigiKey's provider found the parts by DigiKey part number during enrichment.
