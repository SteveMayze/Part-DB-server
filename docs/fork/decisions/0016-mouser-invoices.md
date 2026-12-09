# ADR 0016: Mouser invoices and the supplier's own category (PI5)

- Status: accepted
- Date: 2026-12-09
- Phase: PI5 of `docs/prompts/PART-IMPORT-PHASES.md` (supplier template; scope from ADR 0012)
- Findings: `docs/fork/invoice-import/survey-2026-12-07.md`, section "Mouser", "Update in PI5"

## Context

The owner downloaded the 4 Mouser invoices (2022-2026). They are text PDFs, German and English on one page, EUR, net
prices, with the manufacturer part number on every line and Mouser's own German category at the end of the
description. PI4's real ELV apply showed two display problems: part lines were numbered 1..n while skipped lines
showed their document position, and the summary did not explain why "lines net" was far below "doc net".

## Decision

1. **Parser** `parsers/mouser.py`, supplier `Mouser` (as Part-DB's Mouser provider names it), `--supplier mouser`.
   Text lines in order; a line is a block of item row, MPN row (`Herstellerteilenr.: <MPN>` or
   `<customer reference> / <MPN>`), description row and customs row. Layouts M1 (four totals) and M2 (five, with
   "Zolltarif").
2. **MPN written, manufacturer not** (as for DigiKey, ADR 0014): the manufacturer's name is only the first words of
   the description, with no reliable end.
3. **Prices**: net unit price as printed (3 decimals). Handling, freight and tariff are charges (one note). The
   shipped quantity is booked; a pending quantity is a note; a line with nothing shipped is left out with a note.
4. **Checks**: a, line sum = merchandise; b, shipped x unit price = extended price within a cent; c, merchandise +
   handling + freight + tariff + VAT = prepaid. VAT 19 % / 7 %; 16 % / 5 % only July to December 2020.
5. **Refused**: a first row other than "Originalrechnung" / "Original Invoice" (order confirmations), credit memos,
   prices in a currency other than EUR.
6. **The supplier's own category decides first**: new mapping section `supplier_categories` (supplier -> word ->
   category), checked before the part-type table. The parser passes the text after the last ` / ` of the
   description. Default list for Mouser only (drivers, microcontrollers, regulators -> `Semiconductors->ICs`;
   resistors, capacitors, inductors, diodes, transistors, LEDs, connectors; development boards ->
   `Development Boards`). A supplier's list in `local/invoice-import-map.yaml` replaces its default list.
7. **Display** (from the PI4 apply): `plan` and `apply` number each line by its position on the document (where the
   document has positions; Reichelt has none and keeps 1..n) and list part and skipped lines in the document's order;
   the summary has a `skipped` column.

## Rejected

- Mapping Mouser's categories through `description_keywords`: those are checked after the part-type table, which
  puts an "LED driver" into LEDs.
- Writing the manufacturer from the first words of the description: "Texas Instruments", "Murata Electronics",
  "Microchip Technology / Atmel" have no common end marker.
- Setting up Part-DB's Mouser info provider: it needs a Mouser API key (the owner's decision, not part of PI5); the
  MPN lets the DigiKey provider find most Mouser parts.

## Consequences

- `make test-samples`: all 4 Mouser invoices pass with no warning (21 lines). With the default list, 20 lines get a
  category (8 capacitors, 5 ICs, 3 connectors, 2 resistors, 1 inductor, 1 development board); 1 (an XBee radio
  module) stays in `Unsorted`.
- A new supplier that prints its own categories needs only a list in `supplier_categories`.

## Addendum 2026-12-09 (owner, after PI5)

- PI5 acceptance met: the owner applied one real Mouser invoice on the server (6 new parts with categories, freight
  as a note, no warning).
- The owner **enabled Part-DB's Mouser info provider** (with a Mouser API key, set in Part-DB by the owner). A part
  from the invoice was enriched by it, with a working datasheet link. The rejected option "Setting up Part-DB's
  Mouser info provider" above is therefore done by the owner; the tool is unchanged (the MPN is still written, so
  DigiKey can find Mouser parts too).
