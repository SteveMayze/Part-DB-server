# Conrad order confirmation, 2015 template (phases CO3 and CO4)

Start each session with: "Read CLAUDE.md, then do phase COn of docs/prompts/CONRAD-CONFIRMATION-2015.md."

Background: `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md` (CO0-CO2, ADR 0018) added layout C for Conrad order
confirmation e-mails. All 36 samples from August 2016 to July 2020 import. One older sample in
`local/samples/Conrad/pre-2020/`, **the only one dated 2015**, is refused:

    CONRAD_MONEY_FORMAT_UNKNOWN: The money format of a Conrad order confirmation ("0,33 €" or "EUR 0.33") is not
    recognisable. (erwartet: 'Gesamtpreis 1,23 €' oder 'Gesamtpreis EUR 1.23')

Layout detection works (the error comes from `_money_format_c` inside the layout C reader). The file is an older
Conrad e-mail template. Its Mail subject has no order number, which is why its default file name differed (the owner
renamed it).

All CLAUDE.md rules apply, with the CO0 ground rules: the sample shows the owner's name, postal address, e-mail
address and customer number. Never copy it, an excerpt, its order number or its article lines into a tracked file,
test, fixture, golden file, commit message or report. Tests use made-up documents. Layouts A and B, the 36 layout C
samples and all other suppliers must give exactly the same results as before (goldens unchanged).

## What a first look found (2026-12-20, `pdftotext -layout` and a plain text read; verify with pdfplumber)

Differences from the 2016-2020 template that layout C expects:

1. **A third money format: the euro sign comes first, with a German comma:** `€ 0,40`, `€ 7,99`. (2016-17: `0,33 €`;
   2017-20: `EUR 0.51`.)
2. **No `Gesamtpreis` line.** The totals block is `Versandkostenpauschale € 5,95`, `Mehrwertsteuer € 8,58`,
   `Endbetrag € 53,72`. In the text flow the `€` and the number of `Endbetrag` can land on different lines.
   The header line is `Gesamtsumme dieser Bestellung: € 53,72`.
3. **`Mehrwertsteuer` is printed, but it is already included** in the prices (line totals + shipping = Endbetrag).
   It must not be counted as a charge. It can serve as an extra check of the fixed 19 % (D2): VAT ≈ Endbetrag × 19/119.
4. **Rows span several text lines.** The quantity (`50`) and the unit (`Stück`) are on separate lines, above and
   below the article number. The description wraps over two or three lines, with the article number on the middle
   one. In the plain text flow a line total can also split (`€` on one line, `20,00` on the next). A
   line-by-line regex will not work here: word positions (as in layout B) or grouping rows between
   `Lieferung ...` lines are likely needed.
5. **New unit `Pack`** besides `Stück` and `Set(s)`.
6. **Descriptions end in a pack size** such as `1 St.` (the manufacturer part number sits just before it, for example
   a Würth or Samsung MPN). The current `PER_UNIT_RE` only knows `Preis / N ST`.
7. **Delivery lines read `Lieferung in 1 bis 3 Tagen`** (2018-20: `Lieferung: <weekday> ., DD.MM.YYYY`).
8. Mail header, `Bestellnummer:` and `Bestelleingang: DD.MM.YYYY HH:MM:SS` look the same as later. 2015 is within
   the cut-off (ADR 0018 D1).
9. Side issue: the "typical causes" hint printed with this error (credit note, scanned PDF, wrong supplier) is
   misleading for a confirmation that was recognised but has an unknown template.

## CO3: Investigation and proposal (no code changes)

1. Read the layout C code in `conrad.py` (`_money_format_c`, `_read_layout_c`, the totals and charges handling,
   the D5 unit handling), its tests and ADR 0018 with its addenda.
2. Look at the 2015 sample with the tool's own extraction (pdfplumber text **and** words with positions, inside the
   tool's venv). Confirm or correct each point above. Report the structure only, scrubbed: column x positions,
   how many text lines a row uses, where quantity, unit, article number, prices and totals sit. Report no part data
   except what the points above already say.
3. Check that the totals add up with the proposed reading (lines + Versandkostenpauschale = Endbetrag, VAT check)
   and say whether any line would fail check D (unit price × quantity ≈ line total).
4. Propose a design and say why. Either (a) extend layout C with a template detector (2015 vs 2016-2020) and a
   word-position row reader for the 2015 template, or (b) a separate layout "C1" with its own markers in `_LAYOUTS`
   (for example `Endbetrag` together with `Bestellübersicht` and no `Gesamtpreis`). It must not change detection or
   results for any existing sample.
5. List the owner's decisions, each with a recommendation:
   - Q1 `Pack`: treat it like `Set(s)` (quantity as ordered, ` (Pack)` added to the description), or otherwise.
   - Q2 The trailing `1 St.` pack size: remove it from the description, keep it, or use it as a per-unit divisor
     when it is greater than 1.
   - Q3 Manufacturer part number: the 2015 descriptions often contain one. Fill `mf_part_no` from it (ADR 0014 writes
     the MPN, not the manufacturer, for DigiKey and Mouser), or leave it empty as for the other layout C documents.
   - Q4 Ask the owner whether more 2015 or early-2016 order e-mails exist that are not exported yet. More samples of
     this template make the reader safer, and the owner can export them before CO4.
   - Q5 A clearer error and hint for "Conrad order confirmation, template not recognised".
6. Stop with the end-of-phase report (CLAUDE.md section 6).

## CO4: Implementation (after the owner's "go" and answers to Q1-Q5)

1. ADR addendum to 0018 (or a new ADR if the owner prefers) and a line in the CLAUDE.md decisions log.
2. Implement the chosen design. The money parser knows three formats, chosen per document, never per number.
   `Mehrwertsteuer` is not a charge. `Endbetrag` is the total for this template.
3. Tests on **made-up** documents for the 2015 template: multi-line rows, a split line total, the `Pack` unit,
   the `1 St.` suffix, `Versandkostenpauschale`, `Mehrwertsteuer` not counted, a wrong total (warning), plus a test
   that the 2016-17 and 2017-20 templates are still detected as before. A golden CSV for a made-up 2015 document.
   Existing goldens unchanged.
4. `make test` green. The local-sample test lists all 37 files in `pre-2020/` as parsed (counts and warning codes
   only, scrubbed).
5. A `plan` run (no apply) of the 2015 sample against the live Part-DB, scrubbed: new or skipped (with reason) per
   line, net and gross totals.
6. Update the routine docs if anything changes for the owner. `git diff --stat upstream/master...HEAD` shows
   fork-only paths only. Branch off `deploy`, PR inside the fork only. Then the owner applies the document
   (CLI, or the web app after an image update by pull request as in ADR 0017) and confirms.
