# Conrad order confirmations 2012 to 2015 (phases CO5 and CO6)

Start each session with: "Read CLAUDE.md, then do phase COn of docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md."

## Why

CO0-CO4 (ADR 0018) import the Conrad order e-mails of 2015-09 to 2020-07. The owner exported nine older ones, June
2012 to July 2015, into `local/samples/Conrad/2008-2015/` (the folder name is wider than its content). They use the
template that CO4 calls `C-2015`, but that reader was built from a single sample. Three of the nine are refused, and
the six that are read have weaknesses that no warning shows.

Goal: every Conrad document the owner has (invoices and order confirmations) is read correctly, or refused with a
clear reason.

"The nine files" below always means these nine order confirmations. Seven e-mails of 2008 to 2011, exported later into
the same folder, are **not** in scope for reading: see part E.

**Until CO6 is accepted, do not apply any of the nine files.** A later run could not repair such parts: the document
is then `ALREADY APPLIED` and its articles are `SKIPPED (exists)`.

## Ground rules (in addition to CLAUDE.md)

- The samples show the owner's name, postal address, e-mail address and customer number. Never copy a sample, an
  excerpt, an order or article number, an amount, an order time or an article line into a tracked file, test,
  fixture, golden file, commit message or report. Tests use made-up documents. Name a sample only by month and year.
- Fork-only paths only. No upstream file changes. PRs only inside the fork, base `deploy`.
- The 53 invoices and the 37 confirmations in `pre-2020/` must give exactly the same **parser result** as before.
  Existing golden files stay unchanged. Other suppliers are not touched.
- The tool refuses rather than guesses. Keep it that way: no line may be dropped or guessed without a trace.
- One phase per session, hard stop, end-of-phase report (CLAUDE.md section 6).

## What a first look found (2026-12-22, the tool's own pdfplumber extraction; verify it)

Result of the current code (after CO4) on the nine files. All are one table on page 1, 27 lines together:

| Sample | Lines | Today | Cause |
|---|---|---|---|
| June 2012 | 3 | `CONRAD_LINE_UNREADABLE` | delivery row reads `Auf Lager` |
| May 2014 | 1 | `CONRAD_LINE_UNREADABLE` | delivery row reads `sofort lieferbar` |
| March 2015 (4 files), April 2015, June 2015 | 14 | read, no warnings | see part B |
| July 2015 | 9 | `CONRAD_LINE_UNREADABLE` | voucher in the totals; behind it, the unit `Meter` |

### A. Why files are refused

1. **Delivery row.** The reader closes an item only at a row that starts with `Lieferung`. Older e-mails print
   `Auf Lager` or `sofort lieferbar`. The geometry is the same in all nine files and in the September 2015 one: rows
   inside an item are at most about 11 pt apart, the delivery row follows after about 20 pt, and so does the next item.
2. **Voucher.** It stands **above** `Versandkostenpauschale`, so the reader takes it for an unfinished item
   (`body_end` knows only three labels). Its label wraps over two rows (`Gewährter Rabatt durch` / `den Gutschein`),
   and the amount is split: `-` and `€` are separate words on the first row, the number is on the second.
   **Trap:** the number alone looks positive, so the minus sign must be attached to it. Label rows are aligned with
   `Versandkostenpauschale`, but their x position lies left of the reader's `einzel` limit, so `column()` calls
   them `desc`.
3. **Unit `Meter`** (ribbon cable by the metre) is not in the accepted units. The voucher error hides this one.
4. The 2012 table is narrower (other column positions) and prints quantity and unit on the item's only row. The
   columns come from the table head, so this already works. Keep it covered by a test.

### B. Read without a warning, but not right

5. **Dangling `Inhalt:`** (3 lines). Descriptions ending in `Inhalt: 1 St.` lose `1 St.` and keep `Inhalt:`.
6. **No MPN** (10 of 27 lines). CO4 takes the MPN only from the word before `N St.`. Lines without that ending, or
   with `Inhalt:` in between, get none, although the description names one. This matters: Conrad has no info
   provider, so the MPN is the only key for enrichment (`routine.md`, step 5). Another 11 lines get their MPN today; 6
   name none.
7. **Wrong or missing category.** An LED **driver IC** lands in `Optoelectronics->LEDs`, because `describe.py` finds
   "LED" in the description. Other lines starting with `Linear-IC` or `Spannungsregler` fall to `Unsorted`.
8. **Hyphen at a line break**: `...-Display-` / `Driver` is joined with a space (`Display- Driver`).
9. **Footprint `SOT-23` for a `SOT-23-5` part.** `describe.py` cuts the pin suffix. This is shared code: it also
   affects two lines in `pre-2020/`, and `SOT-223-3` becomes `SOT-223` (harmless).
10. **Lines that are no parts**: a software licence and a crimping tool. Neither is on the Conrad skip list.

### C. Checked, nothing to do

- **Duplicates: none.** Nine different order numbers; none is in `pre-2020/` or on an invoice that shows its order
  number (layout B). The oldest invoice is from 2020. One article also appears on a 2016 confirmation, so it will plan
  as `SKIPPED (exists)` if that one was applied (ADR 0018, D6).
- **Totals:** lines + shipping + voucher = `Endbetrag`, and the printed VAT is 19 %, in all nine.
- **Invoices:** all 53 are read without warnings (16 layout B, 37 layout A).
- `make test-samples` is red until CO6, because it collects the new folder too: 3 failures expected once the seven files
  of part E are moved (10 before).

### D. Proof of concept (throw-away copy, not in the repository)

With items split by the vertical gap, `Meter` accepted and the voucher read with its sign, all nine files are read, with
no warnings and the voucher as a discount. The results of the other 90 Conrad PDFs were identical to before.

### E. The e-mails of 2008 to 2011: not read (seven files)

| Kind | Files | Content |
|---|---|---|
| Order receipt "Zugangsbestätigung", September 2008 | 2 | a plain-text table with prices, shipping and VAT; the totals add up. Would need a reader of its own |
| Dispatch notice "Ausgangsbestätigung", 2008 to 2010 | 4 | quantity, article and name, but **no unit prices**. Two of them repeat the two 2008 orders |
| Private e-mail with a product link, December 2011 | 1 | not a Conrad document |

Most lines are household goods. About five lines are parts the owner may want: an enclosure, a rotary switch and a knob
(2008), a data cable and rocker switches (2010). A new reader for one order, and an import without prices for another,
cost more than typing in five parts. So **no parser**: the owner adds the wanted parts by hand. The current code
already refuses all seven; CO6 must keep it that way.

## CO5: Analysis and proposal (no code changes)

1. **Branch base.** `git fetch origin`. The commit "CO4 accepted" was still only on `docs/conrad-co4-accepted` when
   this was written. If it is not in `origin/deploy`, stop and ask the owner to merge that PR first. Then work on a new
   branch off `deploy`. This prompt file is untracked; commit it there and add it to `docs/prompts/README.md`.
2. **Read** `conrad.py` (layout C and `_read_layout_c2015`), `describe.py`, `mapping.py`, `csv_export.py`,
   `importer.py`, `mappings/default.yaml`, `errors.py`, `tests/conrad_fixtures.py`, `tests/test_conrad_confirmations.py`,
   `tests/test_local_samples.py`, ADR 0018 with all addenda, `routine.md`.
   Then move the seven files of part E from `local/samples/Conrad/2008-2015/` to `local/samples/Conrad/not-for-import/`
   (ADR 0013; `local/` is not tracked). Show the owner the list first. Check that all seven are refused and that no
   refusal message quotes personal data.
3. **Verify A to C** with the tool's own extraction inside its venv. Confirm or correct every point.
4. **Look for more.** For **all 99** Conrad samples (53 + 37 + 9), save the current parser results and the resulting rows (name,
   category, footprint, MPN) under `local/` as the baseline for CO6. Review them for errors that no check reports: cut or
   dangling descriptions, a wrong category or footprint, a package or value taken as MPN. Report counts and kinds
   only. An invoice problem is reported, not fixed, unless the owner puts it in scope.
5. **Live check, read-only** (`plan` of the nine files): how many lines would be new, skipped or refused, and whether any
   of the six readable files was already applied. If so, say how many parts carry weaknesses from part B and propose
   how the owner corrects them by hand.
6. **Propose the design** for part A, with these starting points:
   - Items are split by position (the vertical gap), not by wording. A group without article number, quantity and price
     is a delivery row. Known texts: `Lieferung ...`, `Auf Lager`, `sofort lieferbar`. An unknown text is accepted
     but shown as a parser note, so nothing disappears unseen.
   - The totals area starts at the first row aligned with the totals labels, whichever label comes first. Rows of one
     wrapped label are joined, and a `-` belongs to the nearest amount.
   - Unknown units and unknown totals rows are still refused.
   - The layout name stays `C-2015`, so existing results do not change.
   - A table that continues on page 2 does not occur in any sample. It must be refused, never read in part. Say which
     code it gives today.
7. **Owner's decisions** below: Q5 and Q7 are answered. Confirm or correct the recommendations for Q1 to Q4 and Q6, and
   ask the owner to confirm part E.
8. **Privacy finding to report.** Two tracked files on the public fork contain details of a real order, against
   CLAUDE.md section 1: `tests/conrad_fixtures.py` (the default `received` time of the 2015 fixture) and
   `docs/prompts/CONRAD-CONFIRMATION-2015.md` (order amounts). `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md` quotes a real
   article line. No name, address or order number was found. Check for more, report the places without repeating the
   values, and follow rule 1.6: the owner decides whether to replace them and whether history is rewritten.
9. Write the findings into `docs/fork/invoice-import/conrad-order-confirmations.md` (new section, scrubbed). **Stop**
   with the end-of-phase report.

### Decisions for the owner

- **Q1 `Meter`.** Recommended: like `Pack` and `Set(s)`: the ordered number is the stock (2 = 2 metres), and ` (Meter)`
  is added unless the description already says `Meterware`. Alternative: a Part-DB measurement unit "metre", which the
  tool cannot write today.
- **Q2 MPN without `N St.`** Recommended: take the word directly beside a known manufacturer name (short list) if it
  looks like an MPN. A first count gives 7 of the 10 lines. **Trap:** in one line the neighbour is a package
  (`SOT-...`), so packages must be excluded. If nothing or more than one word fits, leave the MPN empty. Alternative:
  leave all 10 empty and type them in during the review.
- **Q3 `Inhalt: 1 St.`** Recommended: remove the whole phrase. `Inhalt: N St.` with N above 1 stays, as in CO4.
- **Q4 Categories.** Recommended: this template's first word (`Linear-IC`, `Spannungsregler`) goes through the existing
  `supplier_categories` mapping as `Semiconductors->ICs`. That is checked before the "LED" keyword and changes no other
  document. A `description_prefixes` entry would not fix the LED driver, because the part type is checked first.
- **Q5 Skip list: decided (owner, 2026-12-22).** Yes: the software licence and the crimping tool are no parts. Add
  `Software` and `Presszange` to the `Conrad` list. Neither word matches an imported line of the other 90 samples.
- **Q6 Footprint `SOT-23-5`.** Recommended: a separate small change, not in CO6, because `describe.py` serves all
  suppliers and existing golden files.
- **Q7 More samples: answered (owner, 2026-12-22).** The earlier e-mails are exported; they have other formats and
  hold mostly tools and household goods. Proposed: no parser (part E).

## CO6: Implementation (after the owner's "go" and answers)

1. ADR 0018 addendum and a line in the CLAUDE.md decisions log.
2. Implement the agreed design inside the 2015 reader and the mapping. The 2016-2020 reader and layouts A and B stay
   untouched. Correct texts that say "2015" where the template now covers 2012 to 2015 (`errors.py`, README,
   `routine.md`); error codes keep their names.
3. **Tests on made-up documents** (extend `make_layout_c2015_pdf`: delivery text, unit and column positions as
   parameters):
   - each known delivery text, and an unknown one (read, with a note);
   - the narrow 2012 table with quantity and unit on one row;
   - a wrapped voucher above the shipping row with a separate minus sign: discount negative, check A passes; the same
     document with the wrong total gives `CONRAD_CHECK_A`;
   - `Meter`, and an unknown unit (refused);
   - `Inhalt: 1 St.`, a line break after a hyphen, the MPN rule including the package trap and "no match";
   - the LED driver as `Semiconductors->ICs`, a real LED still in `Optoelectronics->LEDs`;
   - the new skip words;
   - a table that runs on to a second page (refused).
   Add one new golden CSV. Existing golden files unchanged.
4. **Regression proof:** compare with the CO5 baseline. Parser results of the other 90 Conrad samples are identical.
   Any changed row (category, MPN, skip) is listed as a count with its reason and must follow from a decision.
5. `make test` green, `make test-samples` green (99 Conrad files read, the seven of part E refused), `make check` clean,
   `git diff --stat upstream/master...HEAD` shows fork-only paths.
6. A `plan` run (no apply) of the nine files against the live Part-DB, scrubbed: new, skipped (with reason), totals.
7. **Owner's acceptance:** back up, apply **one** file first (the July 2015 one covers most cases), check its parts in
   Part-DB, then apply the rest. `routine.md` describes the steps. Afterwards record the acceptance in ADR 0018 and
   CLAUDE.md section 9.
8. Report, but do not do: the `part-import` web app still runs the code from before CO1 (CLAUDE.md section 9). An
   image update by pull request (ADR 0017) would bring all of CO1 to CO6 to it.

Done when all 99 Conrad samples are read without warnings, the seven files of part E are refused, no earlier parser result has changed, and the owner has
confirmed the real apply.
