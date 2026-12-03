# ADR 0008: Enrichment after a CSV import, and categories from description words

- Status: accepted
- Date: 2026-12-03
- Phase: I4 (first real use of the CSV route)

## Context

In I4 the owner imported real documents into the deployed Part-DB and enriched the parts with info providers. The
owner observed: a part is tied to the supplier it was **bought** from, but what the part **is** (footprint, picture,
parameters) does not have to come from that supplier's site. The Reichelt provider found only 1 of 4 parts by
article number. DigiKey works through its API (Production app, OAuth). Part-DB's bulk import can try several search
rows by priority and re-search once parts have an MPN. A provider result applied to a part adds that provider's
supplier entry (with its price) unless supplier and article number are the same.

The tool's category table maps only part types that `parsers/describe.py` recognises; the owner's jumper wires
("Drahtbrücken") have no such type.

## Decision

1. **Bought vs. is.** Supplier, article number, price paid, amount, location and the invoice come from the document
   and are not changed by enrichment. Manufacturer, MPN, datasheet, picture and parameters may come from any
   provider.
2. **Enrichment order:** priority 1 the buying supplier's provider by article number (Reichelt), priority 2 DigiKey
   by MPN; after applying the first hits, "Research All Pending Parts". Steps in
   `docs/fork/invoice-import/routine.md`.
3. **Extra supplier entries are kept for now** (owner): a DigiKey result leaves DigiKey as a second supplier with its
   price, as a reorder reference. To be reviewed when stage 2 (I5) is designed.
4. **Categories from description words:** the mapping gets a section `description_keywords` (word in the description
   -> category), used after the part-type table and before the fallback. Default entry:
   `Drahtbrücke -> Development Boards->Dev Board Miscellaneous->Breadboard` (owner's category). The copied parsers
   stay unchanged.

## Consequences

- Parts can carry two suppliers; the one from the invoice is recognisable by the tags and notes of the import.
- I5 must not overwrite or remove supplier entries it did not create, and should look up parts by the invoice
  supplier's article number only.
- Barcode scanning (DigiKey labels) is outside the invoice import; the owner follows it up separately.
