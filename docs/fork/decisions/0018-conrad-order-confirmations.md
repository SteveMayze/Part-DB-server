# ADR 0018: Conrad order confirmations before July 2020 (CO0)

- Status: accepted (owner's decisions of 2026-12-20; implementation accepted in CO2, 2026-12-20)
- Date: 2026-12-20
- Phase: CO0 of `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md`
- Findings: `docs/fork/invoice-import/conrad-order-confirmations.md`

## Context

Until July 2020 Conrad sent no PDF invoice with an order, only the e-mail "Ihre Bestelleingangsbestätigung Nr. ...".
The owner saved 36 of them as PDFs (August 2016 to July 2020). The Conrad parser reads invoices only (layouts A and
B), so these parts are missing from Part-DB, and Conrad has no free product API. The e-mails list ordered (not billed)
quantities with gross prices, in two money formats, without a tax block. Two of them belong to orders for which Conrad
invoices exist and were imported already.

## Decision

1. **Accepted confirmations** (owner, D1): Conrad order confirmations with Bestelleingang **up to and including
   2020-07-20**, the last order without a PDF invoice (one named constant). Later ones are refused with their own code,
   as DigiKey confirmations are (ADR 0014). Where an invoice and a confirmation exist for the same order, the invoice
   wins.
2. **Layout C** in the Conrad parser's layout mechanism, recognised by `Bestellübersicht`, `Bestelleingang:` and the
   table head `Menge Artikel Bezeichnung Einzelpreis Summe` **before** the title check; read from the table head to
   `Gesamtpreis` only. The money format (`0,33 €` or `EUR 0.51`) is detected once per document and every amount read in
   it. Checks a and d apply; b, c and e (tax block, tax classes) do not.
3. **Net price** (owner, D2): fixed 19 % VAT for every line, net = gross / 1.19 with 4 decimals; one note per document
   says the rate is assumed. No 7 % guessing.
4. **Lines that are no parts** (owner, D3): a Conrad list in `skip_keywords` of `mappings/default.yaml`, built from the
   samples (the owner trims it, see the findings); lines with total 0.00 are skipped too. Both show as `SKIPPED` with the
   reason.
5. **Vouchers** (owner, D4): a note only, not spread over the lines. Prices from this load are indicative.
6. **`Set(s)`** (owner, D5): the ordered number of sets is imported as is; ` (Set)` is appended to the description when
   the unit is `Set(s)` and the description does not contain "set".
7. **No duplicates, for this document type only** (owner, D6): a confirmation line whose Conrad article number already
   belongs to a part (through its `Conrad` supplier entry), or was created earlier in the same run (documents oldest
   first), is skipped: no stock, lot, price, tag or attachment change, shown as `SKIPPED (exists: part #<id>)`. Stock is
   corrected by hand. Re-applying a confirmation is refused through its document tag, which must not be able to collide
   with an invoice number. The Conrad invoice parser additionally returns the order number(s) it shows (a new result
   field, nothing else changes for layouts A and B); a confirmation is refused when a Conrad invoice for the same order
   is in the same run. `routine.md`: import Conrad invoices first, then the confirmations. Invoice behaviour (ADD STOCK,
   ADD LOT) stays as it is for all invoices and suppliers.
8. **Attachment** (owner, D7): the e-mail PDF is attached as a private copy to each part it creates, as for invoices
   (ADR 0007).

## What CO0 found against these decisions (settled by the owner, see the addendum)

- **D6, Part-DB side:** Part-DB holds no order number for imported invoices (only `doc:<invoice number>`), so a
  confirmation cannot reliably be refused because of an invoice found in Part-DB. Only the same-run refusal is
  implemented. The two overlapping confirmations would still plan as all skipped, because all their articles exist.
- **D6, order numbers on invoices:** only layout B shows the order number (`Interne Vermerke: D_IN ...`); layout A shows
  none. All invoices up to July 2020 in the samples are layout B, so every overlap is visible.
- **D6, tag:** the order number and invoice numbers have the same shape (10 digits). Proposal: document number
  `BE-<Bestellnummer>`.
- **D6, CSV route:** cannot check Part-DB. Proposal: `csv` refuses Conrad order confirmations.
- **D2/D4, notes:** parser notes are shown in `plan`, not written into parts (ADR 0013, decision 8).

## Rejected

- A date cut-off alone against double imports: two confirmations share their order with imported invoices.
- Deriving 7 % for some lines: nothing on the document says which goods are reduced-rate.
- Spreading vouchers over the lines: it would change every price of the order for a one-off discount.
- Adding stock for articles that already exist: the confirmation shows what was ordered, not what arrived, and the
  existing stock was counted or imported from an invoice; summing would overstate it.
- A separate parser module for the e-mails: the checks, result format and supplier detection are Conrad's; a layout
  keeps them in one place.

## Consequences

- 36 e-mails become importable. Of their 111 lines, per the CO0 counts (the groups overlap): 21 have an article that
  is in Part-DB already, 15 repeat an article of an older confirmation, 31 match the proposed skip list (groups A
  and B; 51 with group C, which the owner added in the addendum).
- Stock of articles bought more than once is too low after the load until corrected by hand.
- `make test-samples` is red until CO1 (the new sample folder is collected as Conrad documents).

## Addendum 2026-12-20 (owner's answers to the CO0 findings)

1. **Document number** `BE-<Bestellnummer>` (approved): tag, lot text and attachment name read `doc:BE-...`, so they
   cannot collide with an invoice number; the plain order number is kept in the result field `order_numbers`.
2. **Notes** (approved): the 19 % assumption and the voucher stay parser notes, shown in `plan` only (ADR 0013,
   decision 8); the part comment names the document as an order confirmation.
3. **CSV route: out of scope.** The back-fill runs through `plan`/`apply` only. `csv` gets no special handling for
   confirmations (no refusal code); `routine.md` says not to use it for them.
4. **Skip list:** all three proposed groups (A, B and C of the findings) are the default Conrad list: 51 of the 111
   sample lines skipped, 60 imported before the D6 skips.
5. **Refusal text** (approved): `CONRAD_UNSUPPORTED_DOCUMENT_TYPE` no longer quotes the first line of page 1 unless
   it is a known document title (it can hold the owner's name); the code is unchanged.
6. **Part-DB side of D6:** accepted as found. Only a same-run refusal is implemented; no order number is looked up
   in Part-DB.

## Implementation notes (CO1, 2026-12-20; for the owner to confirm in CO2)

- **Skip list scoped to the e-mails.** The mapping's skip lists are per supplier; a list under `Conrad` would also
  filter Conrad invoices (12 of the 149 invoice lines in the samples, for example chargers, a bag, button cells), which
  would change invoice behaviour. The list is therefore named `Conrad order confirmations`, and only layout-C results
  use it. Moving it to `Conrad` later is a one-line change in the mapping, if the owner wants invoices filtered too.
- Free lines (0.00) are skipped by the parser (`SKIPPED (free)`); the plan shows `SKIP_EXISTS` lines in the
  document's lines only.

## Addendum 2026-12-20 (CO2, owner's acceptance)

- **CO2 accepted** by the owner. Evidence: a real `apply` of one order-confirmation e-mail (2016, comma format) on the
  Mac against the live Part-DB, after a backup: 4 parts created; a read-only check showed for each the planned stock
  in the chosen location, the `Conrad` entry with the article number, the net price (gross / 1.19), one **private**
  copy of the e-mail, the tags `import:conrad` and `doc:BE-...`, "order confirmation" in the comment and "Needs
  review". An already imported Conrad invoice planned as `ALREADY APPLIED`. A real apply with `SKIPPED (exists)`
  lines and the same-run refusal with real files were offered as optional checks and not reported; both are covered by
  tests and by the CO1 read-only plan.
- **Skip list for invoices too** (owner, replaces the first implementation note): the list is now the mapping's
  `Conrad` list and filters Conrad invoices as well, for consistency (12 of the 149 invoice lines in the samples). The
  special list name and the result field `skip_list` were removed. Parts that already came in through invoices with
  such lines stay as they are; the owner corrects them by hand if wanted (out of scope).
- The synthetic layout-B golden file lost one row (a bag, "TASCHE", now skipped); the change is intended.

## Addendum 2026-12-20 (CO3/CO4: the 2015 template)

Plan: `docs/prompts/CONRAD-CONFIRMATION-2015.md`. One sample from 2015 uses an older e-mail template: euro sign first
(`€ 0,40`), no `Gesamtpreis` but `Versandkostenpauschale`, `Mehrwertsteuer` (included in the prices) and `Endbetrag`,
rows spread over several text lines (quantity above and unit below the article number, wrapped descriptions, a line
total split over two lines), the unit `Pack`, descriptions ending in `<MPN> 1 St.`, delivery rows
`Lieferung in 1 bis 3 Tagen`. The owner has no further samples of it.

1. **Design (Claude's recommendation, accepted with the owner's "go"):** layout C keeps its markers and detection.
   Inside it, a `Gesamtpreis` line selects the 2016-2020 reader unchanged; `Endbetrag` without `Gesamtpreis`
   selects a 2015 reader that works from word positions (columns from the table head, one block per item ending at
   its `Lieferung` row, exactly one article number per block). The result says `layout: "C-2015"`. The shared
   finish (cut-off, `BE-` number, 19 %, skip list, D6, D7) is the same.
   The template is decided by the first `Gesamtpreis` or `Endbetrag` line after the table head, on the table's own
   page (all 37 samples have their totals there), so text in the terms pages cannot decide it. Checked: all other
   real samples of every supplier (193) give results identical to before; only the 2015 file changed (refused ->
   read).
2. **Money:** a third format, `€ 0,40`, chosen per document from the header line `Gesamtsumme dieser Bestellung:`.
3. **Totals:** `Versandkostenpauschale` is a charge; `Mehrwertsteuer` is not a charge, it checks the assumed 19 %
   (warning `CONRAD_CHECK_F` if it differs from Endbetrag x 19/119 by more than a cent); `Endbetrag` is the total.
4. **Q1 `Pack`** (owner): like `Set(s)`: the quantity as ordered, ` (Pack)` added unless the description says "pack".
5. **Q2 `1 St.`** (owner: "St." is "Stück", one item): removed from the description. A larger `N St.` (not seen)
   stays in the description and does not divide the quantity.
6. **Q3 MPN** (owner): for the 2015 template only, the word in front of `N St.` is written as manufacturer part number
   (the part is then named after it); no manufacturer. 2016-2020 descriptions stay without MPN.
7. **Q4:** no further samples (owner).
8. **Q5** (owner): new error `CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN` for a Conrad order e-mail whose totals block is
   neither `Gesamtpreis` nor `Endbetrag`; the web app's refusal page gives a hint that fits it.

## Addendum 2026-12-20 (CO4 accepted, the 2015 template)

- **Accepted** by the owner after a real `apply` of the 2015 e-mail on the Mac against the live Part-DB (PR #28
  merged): 5 parts created, 1 line `SKIPPED (exists)`. A read-only check showed for the new parts the document tag,
  the planned stock and net price and one private copy of the e-mail each; the two parts with an MPN carry it and are
  named after it; `kΩ` is written correctly; both packs end in "(Pack)". The existing part kept its own price and got
  no tag and no attachment.
- The plan `docs/prompts/CONRAD-CONFIRMATION-2015.md` is complete.

## Addendum 2026-12-22 (CO5/CO6: the e-mails of 2012 to 2015)

Plan: `docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md`. Findings: `docs/fork/invoice-import/conrad-order-confirmations.md`
(section "The e-mails of 2012 to 2015"). Nine more e-mails (June 2012 to July 2015) use the `C-2015` template. Three
were refused (other delivery texts, a wrapped voucher above the shipping row, the unit `Meter`), and the six that were
read had silent weaknesses.

1. **Design (Claude's CO5 proposal, accepted with the owner's answers):** inside the 2015 reader only, items are told
   apart by the vertical gap (more than 15 pt). Each item is followed by a one-row delivery group: `Lieferung ...`,
   `Auf Lager` and `sofort lieferbar` are known, and another text is read and shown as a parser note. An item
   without one is still refused. The totals start at the first row whose leftmost word is a text at the x position of
   the totals labels. Rows of a wrapped label (12 pt or less apart) are joined, and a separate `-` makes its nearest
   amount negative. Unknown units, unknown totals rows and amounts without a label are still refused. The layout name
   stays `C-2015`.
2. **Q1 `Meter`** (owner): like `Pack` and `Set(s)`: the ordered number is the stock (2 = 2 metres), and ` (Meter)` is
   added unless the description says "meter" (`Meterware`).
3. **Q2 MPN without `N St.`** (owner): the word beside a known manufacturer name (a short list in `conrad.py`; before
   the name for BKL Electronic, after it for the others). It is taken if it looks like an MPN and is neither a
   package nor a value with a unit. If none or more than one fits, it stays empty. 7 of the 10 sample lines.
4. **Q3** (owner): `Inhalt: 1 St.` is removed as a whole. `Inhalt: N St.` with N above 1 stays, as in CO4.
5. **Q4 categories** (owner): this template's first word is the line's own category text. `supplier_categories:
   Conrad:` maps `Linear-IC` and `Spannungsregler` to `Semiconductors->ICs`, and `Pfostenverbinder` to
   `Connectors->Pin headers` (owner: not `Connectors->Other`). It is checked before the "LED" keyword. **Deviation
   from the CO5 wording:** the first word is taken when the rows are built (`csv_export.category_text`), not
   written into the parser result. Otherwise the parser result of the September 2015 e-mail would have changed,
   against the acceptance rule. The rows are the same either way.
6. **Q5 skip list** (owner): `Software` and `Presszange` added to the `Conrad` list.
7. **Q6 footprints** (owner): `SOT-23-5` -> `SOT-23` and the packages that are not recognised are left for a
   separate small change; `describe.py` is not touched by CO6.
8. **Q8 table on page 2** (owner): refused with `CONRAD_LINE_UNREADABLE` and a message that the table continues on
   the next page. This applies to both templates, when a later page holds a totals line (`Endbetrag`,
   `Versandkostenpauschale`, or a whole `Gesamtpreis <amount>` line). Before CO6 such an e-mail got
   `CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN`.
9. **Hyphen at a row end:** joined without a space (`LED-Display-Driver`).
10. **Part E** (owner): no reader for the e-mails of 2008 to 2011. They are in `local/samples/Conrad/not-for-import/`
    and are refused. The owner adds the few wanted parts by hand.
11. **Regression (CO6):** against the CO5 baseline, the parser results, rows and skips of the 97 other Conrad files
    (53 invoices, 37 confirmations and the 7 refusals) are identical. In the six files that were read before CO6,
    4 rows changed, all from the decisions above. Existing golden files are unchanged. New: `conrad-layout-c2012.csv`.

## Addendum 2026-12-22 (CO6 accepted, the e-mails of 2012 to 2015)

- **Accepted** by the owner (PR #31 merged). Evidence, as reported by the owner, after a backup:
  - On the Mac (CLI), the July 2015 e-mail was applied first (voucher, `Meter`, pin headers, ICs, crimping tool
    skipped), and so was the May 2014 e-mail (only the licence, skipped, so no part was created).
  - The owner then built and deployed the `part-import` web app from the merged code (ADR 0017) and applied the
    remaining order confirmations through it on the server, successfully.
- The web app on the server now has CO1 to CO6. This closes the follow-up noted since CO1.
- The plan `docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md` is complete.
- Still open, outside this plan:
  - Q6: footprints with a pin suffix (`SOT-23-5`) and packages that are not recognised, a separate small change to
    `describe.py`.
  - The privacy finding of CO5 (real values in a test fixture and two prompt files): the owner decides whether they
    are replaced and whether history is rewritten.
