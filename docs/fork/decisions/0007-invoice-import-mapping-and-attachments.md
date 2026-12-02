# ADR 0007: Invoice import: category mapping, footprints and invoice attachments

- Status: accepted
- Date: 2026-12-02
- Phase: I1 of `docs/prompts/INVOICE-IMPORT-PHASES.md`. Evidence: `docs/fork/invoice-import/spike-2026-12-02.md`.
- Supersedes: point 7 of ADR 0006 ("uploaded once per document and linked to every part").

## Context

The I1 spike on a throw-away Part-DB `v2.21.3` showed:

- `category` is required for every imported part;
- an attachment belongs to exactly one part, so one uploaded file cannot be linked to several parts;
- a file uploaded as public (`private: false`) can be downloaded by anyone who can reach Part-DB, without logging in.

## Decision

1. **Categories** (owner, 2026-12-02): an English tree, created by the import when missing.
   Widerstand -> `Passive->Resistors`, Kondensator -> `Passive->Capacitors`, Spule and Drossel ->
   `Passive->Inductors`, Diode -> `Semiconductors->Diodes`, LED -> `Optoelectronics->LEDs`, Transistor ->
   `Semiconductors->Transistors`, Relais -> `Electromechanical->Relays`, Sicherung -> `Electromechanical->Fuses`,
   Taster -> `Electromechanical->Push buttons`, Schalter -> `Electromechanical->Switches`, Klemme ->
   `Connectors->Terminal blocks`, Stiftleiste -> `Connectors->Pin headers`, Buchsenleiste ->
   `Connectors->Socket headers`, Steckverbinder -> `Connectors->Other`, Quarz -> `Frequency control->Crystals`;
   no or ambiguous type -> `Unsorted`. Kept in an editable mapping file of the tool (I3).
2. **Footprints** (owner): flat, normalised names (`SOT-23`, `SOIC-8`, `DIP-8`, `TO-92`); `SO-n` -> `SOIC-n`,
   `DIL-n` -> `DIP-n`; nothing detected -> no footprint.
3. **Invoice PDF in stage 2** (owner): every part on the document gets **its own private copy** of the PDF, attachment
   type `Invoice`. Invoices are never uploaded as public files.
4. **Supplier names** in Part-DB are `Conrad` and `Reichelt` (the bulk info-provider import builds its field names
   from them, for example `reichelt_spn`).

## Options rejected

- One private upload plus external links on the other parts: the links break when the first part is deleted or
  Part-DB's address changes.
- PDF on the first part only: the other parts would lose the direct way to their invoice.
- German category names, or one "Imported" category: not chosen by the owner.

## Consequences

- A document with n lines stores the PDF n times (a few hundred KB each). The attachment backup grows accordingly.
- Deleting one part never breaks another part's invoice.
- The rest of ADR 0006 stands.
