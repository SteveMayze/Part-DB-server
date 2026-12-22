# Conrad order confirmations before July 2020: findings and design (CO0, 2026-12-20)

Phase CO0 of `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md`. Decisions: ADR 0018. All figures are counts from the
owner's 36 saved e-mails in `local/samples/Conrad/pre-2020/` and the 53 Conrad invoices in `local/samples/Conrad/`,
read with pdfplumber in the tool's own venv. No order number, invoice number, name or address is recorded here.

## What the e-mails look like (pdfplumber)

| Item | Finding |
|---|---|
| Files | 36, Bestelleingang August 2016 to July 2020 (2016: 2, 2017: 4, 2018: 14, 2019: 10, 2020: 6). All 36 are on or before the cut-off 2020-07-20. |
| Pages | 2 pages: 32, 3 pages: 3, 6 pages: 1. In **all 36** the table and `Gesamtpreis` are on page 1; the other pages are terms and the cancellation policy. No line is split over a page break. |
| Header | `Bestellübersicht:`, `Bestellnummer: <10 digits>` (36/36), `Bestelleingang: DD.MM.YYYY HH:MM:SS` (36/36), `Versand: ...`. Above that the mail header and the owner's address block. |
| Title | No bold title. Today's `_document_title()` returns the first text line: in 10 files the greeting with the owner's name, in 26 the line `Gesamtsumme dieser Bestellung: ...`. |
| Table head | `Menge Artikel Bezeichnung Einzelpreis Summe`, exactly once per file. |
| Lines | 111 in all; per file 1 (9 files), 2 (8), 3 (6), 4 (6), 5 (2), 6 (3), 8 (2). Every line has the form `<qty> <unit> <article> <description> <unit price> <total>`; **no line was left over** between table head and `Gesamtpreis`. |
| Units | `Stück` 103, `Set(s)` 8. None of the 8 `Set(s)` descriptions contains "set". |
| Article numbers | 6 or 7 digits; leading zero in 3 lines (all `022191`, the customer card "Kundenkarte PLUS+"). |
| Descriptions | One text line, never wrapped; Conrad cuts them at 40 characters (longest seen: 40), so some end mid-word. |
| `Lieferung:` lines | After the item lines in 35 of 36 files (also in comma-format files): `Lieferung: <weekday> ., DD.MM.YYYY`, or a range `... bis ...`. Information only. |
| Money format | `0,33 €` (German comma, € after): 5 files (2016: 2, 2017: 3). `EUR 0.51` (decimal point, EUR before): 31 files (2017: 1, 2018-2020: all). One format per file, recognisable from the `Gesamtpreis` line. Unit prices with 3-5 decimals (`EUR 0.06822`): 10 lines in 5 files, all point format. |
| Totals block | `Versandkosten` 36/36 (all 0.00 in these orders); `Zwischensumme` 13 (a subtotal, equal to the line sum or the line sum minus the voucher); `Rabatt durch Gutschein EUR -x.xx` 4 (all point format); `Gesamtpreis` 36/36; `inkl. gesetzl. MwSt.` 13, **without an amount**; `Eingelöster Gutscheincode ...` block 4 (after `Gesamtpreis`). |
| Checks | `sum(line totals) + vouchers + shipping == Gesamtpreis`: **36/36** exactly. `qty x unit price == line total` (within 1 cent): **111/111**. |
| Zero lines | 1 line with total 0.00 (a free power bank). |
| VAT | Nothing on the document names a rate (`inkl. gesetzl. MwSt.` only). D2 (fixed 19 %) is not contradicted. |

## Detection

- Supplier detection: all 36 are recognised as Conrad only (no other parser claims them).
- Today: all 36 refused with `CONRAD_UNSUPPORTED_DOCUMENT_TYPE` (the title check), and `detect_layout` would say
  `CONRAD_LAYOUT_UNKNOWN`: none has the markers of layout A (`Art.-Nr.`, `Summe Nettowert`) or B (`Bestell-Nr.`,
  `NETTO` row).
- The word "Rechnung" occurs in all 36 (terms pages): detection must not rely on its absence.
- The proposed markers `Bestellübersicht`, `Bestelleingang:` and the table head
  `Menge Artikel Bezeichnung Einzelpreis Summe` are in all 36 confirmations and in **none** of the 53 invoices.
- `make test-samples` is red today: the test collects `Conrad/` recursively, so the 36 files in `pre-2020/` count as
  Conrad documents that should parse (36 failed, 156 passed). CO1 makes them pass.

## Overlap with Conrad invoices (D1, D6)

- The 53 invoices: 16 layout B (3 dated up to July 2020, 13 later), 37 layout A (**all dated 2021 or later**).
- Where an invoice shows the order number: only the 16 layout-B invoices, in the line
  `Interne Vermerke: D_IN <10 digits>`. The column under `Ihre Bestellung vom/Nr./Zeichen` holds the invoice number,
  customer number and date, not the order number. Layout A shows no order number at all.
- Pairs: the 2 latest confirmations (May and July 2020) match 3 layout-B invoices by that number (the July order was
  delivered in two parts, two invoices). No other confirmation shares an order number with any invoice. Because every
  invoice up to July 2020 is layout B with the `D_IN` line, the same-run check can see every overlap in the samples.
- Read-only check against the live Part-DB (tag `doc:<invoice number>`): pair 1 imported **yes** (3 parts), pair 2
  imported **yes** (3 parts and 1 part, both invoices).
- **Finding the order in Part-DB (D6 b): no reliable way.** Part-DB stores no order number for the imported invoices
  (tags `import:conrad`, `doc:<invoice number>`; the part comment names invoice number and file name; the attachment
  is named after the invoice number). CO1 implements the same-run refusal only. In practice the two overlapping
  confirmations would still plan as all `SKIPPED (exists: ...)`, because all their articles are in Part-DB already
  (each of their article numbers is on one of the imported invoices).
- Read-only against the live Part-DB, effect of D6: of 96 distinct article numbers on the confirmations, **13 already
  belong to a part** with a `Conrad` entry (none to more than one part); that is **21 of 111 lines** that would be
  skipped as existing. Inside the confirmations, 9 articles appear on more than one confirmation (15 later lines would be
  skipped as already created in the run). Of the 34 confirmations without an invoice, 12 lines (in 8 files) are
  articles that the owner bought again later on an invoice (2021-2022), so the earlier purchase adds no stock. All of
  this is what D6 decides; stock is corrected by hand.

## Proposed skip list (D3), from the 111 lines

Matched as today (ADR 0015): ignoring case, anywhere in "<article> <description>". Owner's answer: all three groups become the
default `skip_keywords: Conrad:` list (see the answers at the end).

| Group | Words | Lines |
|---|---|---|
| A, named by the owner | `Tinte` (printer ink, 4), `Rauchwarnmelder` (2), `Rauchm.` (smoke-detector mount, 1), `Mini PC` (1), `Powerbank` (1, also 0.00), `Kundenkarte` (customer card `022191`, 3), `Staubfilterbeutel` (vacuum bags, 1), `Aktiv Kohle Filter` (vacuum filter, 1), `Kabelabroller` (cable reel, 1), `Leerekabelspule` (empty cable spool, 1) | 16 |
| B, similar (Claude's proposal) | `Akku-Schraubendreher`, `Universalwerkzeug`, `DAB Radio`, `TAN-Generat`, `HDMI Funk`, `HDMI Kabel`, `Ladegerät` (2), `Tasche` (LiPo bag), `LED G4` (household lamps, 3), `Multi-Mirror` (lamp socket), `Solarmodul`, `Dosenlibelle` (spirit level) | 15 |
| C, borderline (owner decides) | solder supplies `Lötdraht`, `Entlöt` (2), `Ablötlitze`, `Ersatzspitze`; bags `Druckverschluss-Beutel`, `Abschirmbeutel`; test leads `Messkabel` (3), `Messleitung`, `BNC-Messl`; batteries `Lithium-Knopfzelle` (2), `Knopfzellen LR` (2), `Blei-Akku`, `NiMH`; screws `Kufu Schr`; `Befestigungssatz` (Raspberry Pi mounting kit) | 20 |

With A and B: 31 lines skipped, 80 imported (before the D6 skips). Words **not** to use, because they hit real
components: `Knopfzelle` (also matches the 5 `KNOPFZELLENHALTER` lines), `Akku` (also matches the bag and the
screwdriver), `HDMI` alone, `022191` (could appear inside a 7-digit article number; `Kundenkarte` is safer).

## Design proposal for CO1

**Layout C in the existing mechanism.** A third `_Layout("C", markers=(Bestellübersicht, Bestelleingang:, table
head), reader=_read_layout_c)` in `_LAYOUTS`. `parse_pages` checks the C markers **before** the title check: if all
three are present the title and bundle logic is skipped and layout C is read; A and B documents never carry these
markers, so their path is unchanged. `detect_layout` keeps refusing a document that matches two layouts.

**Reader (text only, no word positions).** Starts at the table head, stops at the first `Gesamtpreis`: the mail header
above and the terms pages below are never read. Number from `Bestellnummer:`, date from `Bestelleingang:` (date part
only). Money format detected once per document from the `Gesamtpreis` line: `EUR <d>.<dd...>` is point format,
`<d>,<dd> €` comma format; neither or both is refused (new code). Every amount of that document is then read in its
format (point format: `.` is the decimal separator, never a thousands separator), never guessed per number. Item
lines: `<qty> (Stück|Set(s)) <article 6-7 digits, kept as text> <description> <unit price> <total>`. `Lieferung:`
lines are dropped. `Versandkosten` is a charge, `Rabatt durch Gutschein` a discount, `Zwischensumme` is read and
ignored. Any other line between table head and `Gesamtpreis` is refused (`CONRAD_LINE_UNREADABLE`): none occurs in
the samples, so a new kind of line is seen at once instead of being lost.

**`_finish` for layout C.** A parameter (or a small variant) of `_finish`, so layouts A and B keep exactly their path:

| Check | A, B | C |
|---|---|---|
| a: lines + discounts + charges = final amount (`Gesamtpreis`) | yes | yes |
| b, c: tax block | yes | no (there is none; `CONRAD_NO_TAX_BLOCK` not raised) |
| d: total / quantity = printed unit price | yes | yes (no "Preis / 100 ST" divisor) |
| e: tax class in legend | yes | no (D2: 19 % for every line) |

Net unit price = gross unit price / 1.19, 4 decimals as for invoices; `vat_rate` 19, `tax_class` empty. Notes per
document: "VAT rate 19 % assumed" (D2), the voucher amount (D4).

**Result fields.** As for invoices, plus: `document_type: "order_confirmation"`, `document_title:
"Bestelleingangsbestätigung"`, `layout: "C"`, `invoice_date` = Bestelleingang, `net_total` = sum of the derived net
line values, `order_numbers: [<Bestellnummer>]`. **`invoice_no`: see open question 1** (the tag must not collide with
an invoice number; both are 10 digits). Layout A and B results gain `order_numbers` only (B: the `D_IN` number; A:
empty list), nothing else (D6 a).

**D5.** Unit `Set(s)` and no "set" in the description: ` (Set)` is appended to the description in the parser, so name,
CSV and part show it.

**D3 and zero lines.** The list goes into `mappings/default.yaml` as `skip_keywords: Conrad order confirmations:`
(CO1: not under `Conrad`, because that list would also filter Conrad invoices, 12 of their 149 sample lines); the
layout-C result names it in `skip_list`, and the existing `apply_skip_list` uses it. **Changed in CO2 (owner):** the
list is `skip_keywords: Conrad:` and filters Conrad invoices too; `skip_list` was removed. Lines with total 0.00 are moved to `skipped` by the parser with reason `free` (shown
`SKIPPED (free)`); they still count in check a. This applies to layout C only.

**D1.** `CONFIRMATION_CUTOFF = date(2020, 7, 20)` in `conrad.py`; a later Bestelleingang is refused with
`CONRAD_CONFIRMATION_AFTER_CUTOFF`.

**D6, in the importer (only for `document_type == "order_confirmation"` from Conrad; Reichelt confirmations keep
today's behaviour).**
- New action kind `SKIP_EXISTS`: a line whose article matches an existing Conrad entry (one or more parts) becomes
  `SKIPPED (exists: part #<id>)`. Order of tests per line: part carries this document's tag: `DONE` (forced re-apply,
  as today); orphan of this document: `REPAIR` (as today); otherwise matched: `SKIP_EXISTS`; created earlier in the
  run (by an invoice or an older confirmation): `SKIP_EXISTS` with "created in this run by <doc> line <n>" instead of
  `SAME_AS_NEW`; else `NEW`.
- `apply` does nothing for `SKIP_EXISTS`: no stock, no lot, no price, no tag, and the part is **not** in the list of
  parts that get the PDF (D6, D7).
- Same order as an invoice in the run: after reading a batch and before planning, a shared check (used by `plan`,
  `apply`, `csv` and the web app) refuses the batch with `CONRAD_CONFIRMATION_HAS_INVOICE` when a confirmation's
  `order_numbers` meet a Conrad invoice's `order_numbers`. As with every refusal today, nothing of the batch is
  planned; the message names the two files.
- Documents are planned oldest first (already so in `make_plan`), so the oldest confirmation creates the part.

**New codes** (`errors.py`, with tests in `test_error_codes.py`): `CONRAD_CONFIRMATION_AFTER_CUTOFF`,
`CONRAD_CONFIRMATION_HAS_INVOICE`, `CONRAD_MONEY_FORMAT_UNKNOWN`. Reused: `CONRAD_NO_DOCUMENT_NUMBER`,
`CONRAD_NO_DOCUMENT_DATE`, `CONRAD_NO_TABLE_HEADER`, `CONRAD_LINE_UNREADABLE`, `CONRAD_NO_LINES`, `CONRAD_NO_TOTAL`,
`CONRAD_QUANTITY_NOT_POSITIVE`; warnings `CONRAD_CHECK_A`, `CONRAD_CHECK_D`. No new warning code. New messages never
quote header text (it holds the owner's name and address).

**CSV, plan, report.** CSV columns unchanged; existing goldens unchanged; a new golden `conrad-layout-c.csv` from a
made-up document. The CSV route cannot see Part-DB, so D6 cannot work there; it is out of scope for this back-fill (answer 3). `plan` shows the
new skips among the lines (`SKIPPED (exists: part #<id>)`, `SKIPPED (free)`, `SKIPPED (not a part: <word>)`); the
summary's `skipped` column counts parser and skip-list skips as today; the `SKIP_EXISTS` lines show only in the
document's lines (CO1: no extra count line). `document_notes` already prints "order confirmation" in the part's comment.

**Web app.** No code of its own: it uses `read_document`, the same report functions and the same batch refusal, so it
shows layout C, the skips and the refusals like the CLI. Only the help text listing accepted documents changes. It
reaches the server through a part-import image update by pull request (ADR 0017), in CO2.

**Sample test.** The 36 files stay in `Conrad/pre-2020/` and are expected to parse (counts and codes only). The two
overlapping confirmations parse on their own (the refusal is per batch), so they cannot go to `not-for-import/`;
instead the sample test also runs the batch check over all Conrad samples and expects exactly 2 confirmations
refused for a same-run invoice.

## Open questions, answered by the owner (2026-12-20, ADR 0018 addendum)

1. **Document number and tag:** approved. `invoice_no` = `BE-<Bestellnummer>`, so tag, lot text and attachment name
   read `doc:BE-...`; the plain number stays in `order_numbers`.
2. **Notes do not reach the part:** approved as proposed. The 19 % assumption and the voucher are parser notes shown
   in `plan` only; the part comment says "order confirmation".
3. **CSV route:** out of scope. The back-fill of the old confirmations goes through `plan`/`apply` only; `csv` gets no
   special handling for them (no refusal code), and the routine says not to use it for them.
4. **Skip list:** groups **A, B and C** all become the default Conrad list (51 of 111 lines skipped, 60 left; no
   button-cell holder is hit).
5. **Refusal text:** approved. `CONRAD_UNSUPPORTED_DOCUMENT_TYPE` no longer quotes the first line of page 1 when it is
   not a known document title; the code stays.

## The e-mails of 2012 to 2015: findings and design (CO5, 2026-12-22)

Phase CO5 of `docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md`. No code was changed. All figures were read with
pdfplumber in the tool's own venv, using the tool's own extraction settings. Samples are named by month and year
only. No order or article number, amount, order time or article line is recorded here.

### Samples

- `local/samples/Conrad/2008-2015/` now holds the **nine** order confirmations: June 2012, May 2014, March 2015 (4),
  April 2015, June 2015 and July 2015. Together they have 27 lines. The September 2015 e-mail of CO3/CO4 stays in
  `pre-2020/`.
- The seven e-mails of part E (two order receipts of September 2008, four dispatch notices of 2008 to 2010 and one
  private e-mail of December 2011) were moved to `local/samples/Conrad/not-for-import/` (ADR 0013). All seven are
  refused today with `CONRAD_UNSUPPORTED_DOCUMENT_TYPE`. The message reads "Titel nicht erkannt" and quotes nothing
  from the document.
- `make test-samples` after the move: **3 failed** (the June 2012, May 2014 and July 2015 files) and 207 passed.
  The seven files of part E pass as refused.

### A. Why files are refused: confirmed

| Point | Finding |
|---|---|
| A1 delivery row | Confirmed. June 2012 prints `Auf Lager` (3 items) and May 2014 prints `sofort lieferbar` (1). The refusal text is `ohne 'Lieferung'-Zeile`. Geometry is identical in all ten e-mails of the template (the nine and September 2015): rows inside an item are **5.5 pt** apart, and the delivery row and the next item follow **20.3 pt** later. The totals block starts **40.7 pt** below the last delivery row. Inside the totals, label rows are 20.3 or 40.7 pt apart. The only exception is the two rows of the wrapped voucher label, **11.0 pt** apart. |
| A2 voucher | Confirmed (July 2015). The label `Gewährter Rabatt durch` / `den Gutschein` stands above `Versandkostenpauschale`, and its rows are 11 pt apart. `-` and `€` are separate words on the first row, and the number is alone on the second. The label rows start at the x position of `Versandkostenpauschale`, left of the `einzel` limit, so `column()` calls them `desc`. The refusal is the same `ohne 'Lieferung'-Zeile`: the voucher rows are left over as an item without a delivery row. |
| A3 `Meter` | Confirmed: one line (ribbon cable). Its description already says `Meterware`. |
| A4 narrow 2012 table | Confirmed. The column limits are about 48 pt further left (`Einzelpreis` and `Summe`), and so are the totals labels. Quantity, unit, article number, description and both prices are on the item's one row. The columns from the table head place every word correctly. |

### B. Read without a warning, but not right: confirmed

Counted over the 27 lines once all nine are read (proof of concept, below):

| Point | Finding |
|---|---|
| B5 dangling `Inhalt:` | 3 lines (March 2015: 1, July 2015: 2). In one of them `Inhalt: 1` and `St.` sit on different rows. The current rule still reaches it, because the rows are joined first. |
| B6 MPN | 11 lines get an MPN today. **10** name one that is not taken: the word before `N St.` is `Inhalt:` (3), or the description has no `N St.` ending (7). 6 name none (3 in 2012, a carbon-film resistor, the licence, the crimping tool). **New:** 1 line prints two MPNs separated by ` / `, and the word before `1 St.`, the second one, is taken. Both name the same part, so this is harmless. |
| B7 category | The LED driver IC lands in `Optoelectronics->LEDs` (1). `Linear-IC` (2) and `Spannungsregler` (1) fall to `Unsorted`. Also `Unsorted` and not covered by Q4: a ribbon-cable connector (`Pfostenverbinder`), the ribbon cable, and the three 2012 lines, which use Conrad's short catalogue names (relay, relay socket, retaining clip). A photodiode goes to `Semiconductors->Diodes`, which is acceptable. |
| B8 hyphen | Confirmed (1 line, `...-Display-` / `Driver`). |
| B9 footprint | Confirmed: `SOT-23-5` becomes `SOT-23` (1 line here). In `pre-2020/` there are 2 more `SOT-23-5` lines and 1 `SOT-223-3`, and also 1 `TO-252-3` that becomes `TO-252`. The invoices have 1 `SOT-223-3`. Not recognised at all (no footprint, no error): `SO-24L`, `SOT-23A-3` and `Micro3` in the nine, plus 2 lines in `pre-2020/` and 4 in invoices (`TQFP32`, `SOD-123`, `TO 220`, `0207`). |
| B10 no parts | Confirmed: the software licence (May 2014) and the crimping tool (July 2015). `Software` and `Presszange` occur in no line of the other 90 samples (checked on lines and skipped lines). |

### C. Checked, nothing to do: confirmed

- Nine different order numbers. None of them is in `pre-2020/` or among the order numbers that the 16 layout-B
  invoices show. No `BE-` document number collides. The 27 lines have 27 different articles. One article is also on
  a confirmation of 2016 (`SKIPPED (exists)` if that one was applied).
- Totals: in all nine, lines + shipping + voucher = `Endbetrag` (check a), and the printed `Mehrwertsteuer` is 19 %
  of it within one cent (check f).
- Invoices: all 53 are read without warnings (37 layout A, 16 layout B). The 37 confirmations in `pre-2020/` are read
  without warnings (36 `C`, 1 `C-2015`).

### D. Proof of concept: confirmed

A throw-away reader, patched in at run time and not in the repository: items split by the vertical gap (more than
15 pt), the three delivery texts, `Meter` accepted, the totals area starting at the first row aligned with the
totals labels, wrapped label rows joined (11 pt or less), and `-` attached to the nearest amount. With it, **all nine
are read with no warnings**, and the voucher comes out as a discount of the right sign. The results of **all 97 other
Conrad files** (53 invoices, 37 confirmations and the 7 refusals of part E) were identical to the baseline: parser
result, rows and skips.

### Baseline for CO6

`local/co5/baseline/baseline.json` (not tracked) holds, for each of the 106 Conrad files, the SHA-256 of the file,
the parser result or the refusal code, and the rows (name, category, footprint, MPN, amount, price) and skips after
the default mapping. It was taken with the code of `deploy` after CO4 and the files in their new folders.
`local/co5/poc/` holds the same for the proof of concept.

### More findings over all 99 (not reported by any check)

Counts only. Invoice findings are reported, not fixed (out of scope unless the owner says otherwise).

| Kind | Invoices (137 rows) | `pre-2020/` (66 rows) | The nine (27 lines) |
|---|---|---|---|
| Footprint loses its pin suffix (`SOT-23-5`, `SOT-223-3`, `TO-252-3`) | 1 | 4 | 1 |
| Package in the description but no footprint (pattern missing) | 4 | 2 | 3 |
| Known part type written in a short form, so it lands in `Unsorted` (`MET.-WID.`, `SMD-WIDERST.`, `Keramikkond.`, `INDUKTIVITAET`, `TRANS.`, `ELKO`, `Buchsenl.`, ...) | 11 | 5 | 3 (`Linear-IC`, `Spannungsregler`) |
| `Preis / 1.000 ST` stays in the description, and so in the part name | 4 | - | - |
| Description of 39-40 characters: Conrad's own cut, not the tool's | 22 | 20 | - |
| Two MPNs printed, the second one taken | - | - | 1 |
| Non-parts not on the skip list (computer accessories, storage, household, hardware) | about 25 | - | 2 (Q5) |

No package or value was taken as MPN in any of the 99 (the rule needs `N St.` and a digit). No description of the
nine is cut or dangling after the proof of concept, apart from B5.

### Live check (read-only `plan` of the nine)

**Not done.** Part-DB could not be reached from the Mac during this session: the first `plan` got as far as reading
parts and then timed out, and later attempts got no connection at all. So it is still open how many lines would be
new or skipped, and whether one of the six readable files was already applied. To be repeated at the start of CO6,
or by the owner (see the end-of-phase report). The six readable files have not been applied, as far as this session
knows: CO4 applied only the September 2015 e-mail.

### Design proposal for part A (CO6)

Everything below is inside `_read_layout_c2015`. The 2016-2020 reader and layouts A and B stay untouched.

1. **Body and totals.** The totals labels are the known words `Versandkostenpauschale`, `Mehrwertsteuer` and
   `Endbetrag` on the table page. Their common x position is the totals column. The totals area starts at the first
   row below the table head whose leftmost word is a text (not an amount, `€` or `-`) at that x position (±3 pt),
   whichever label it is. This catches the voucher above `Versandkostenpauschale`. Item rows always start in the
   quantity or description column, far to the left of it.
2. **Items by position.** The body rows are grouped by vertical gap: a gap of more than 15 pt starts a new group
   (inside an item 5.5 pt, between groups 20.3 pt). A group without article number, quantity and price is a delivery
   row. `Lieferung ...`, `Auf Lager` and `sofort lieferbar` are dropped silently. Any other text is accepted, but
   shown as a parser note (`Lieferzeile nicht erkannt: ...`, cut to 40 characters), so nothing disappears unseen.
   Every other group must be one complete item, as today: exactly one article number, one quantity, a known unit and
   one `€ amount` each in `Einzelpreis` and `Summe`. Otherwise `CONRAD_LINE_UNREADABLE`.
3. **Totals.** Label rows at most 12 pt apart are joined into one label (`Gewährter Rabatt durch den Gutschein`). Each
   label takes the nearest unused amount (within 12 pt of any of its rows). A `-` word belongs to its nearest amount
   and makes it negative. Negative = discount, `Versand...` = charge, `Mehrwertsteuer` = check f, `Endbetrag` =
   total. Any other label, or an amount left without a label, is still refused (`CONRAD_LINE_UNREADABLE`).
4. **Units.** `Stück`, `Pack`, `Set(s)` and `Meter` (Q1). Any other unit is still refused.
5. **Descriptions** (Q2, Q3, B8). A row that ends in `-` is joined to the next one without a space. `Inhalt: 1 St.`
   is removed as a whole. The MPN rule of Q2 applies only when `N St.` gives none.
6. **Layout name** stays `C-2015`. Result fields and the shared finish are unchanged, so the September 2015 result
   and every existing golden file stay identical (shown by the proof of concept).
7. **A table that continues on page 2** (no sample has one) must be refused, never read in part. **Today** such an
   e-mail is refused, but with a misleading code: `_confirmation_template` finds neither `Gesamtpreis` nor
   `Endbetrag` after the table head on the head page, so the result is `CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN`. This
   was checked with a made-up e-mail, once with only the totals on page 2 and once with the last item and the totals
   there. Proposal (Q8): keep refusing, but when a later page holds the totals, give
   `CONRAD_LINE_UNREADABLE` with the text "Bestellübersicht läuft auf der nächsten Seite weiter: nicht unterstützt".
   Then the owner knows why. An unknown template keeps its own code.

### Questions for the owner (CO5)

Q5 (skip list) and Q7 (more samples) were answered on 2026-12-22. Claude's recommendations for the rest:

- **Q1 `Meter`:** confirmed as recommended. The ordered number is the stock (2 = 2 metres). ` (Meter)` is added
  unless the description says `Meter` (`Meterware`). In the one sample it does, so nothing is added.
- **Q2 MPN without `N St.`:** confirmed, with one more trap. The neighbour word of a known manufacturer name is taken
  if it looks like an MPN (`MPN_RE`) and is **not** a package (`SOT-...`, `SO-...`, the `describe.py` patterns) and
  **not** a value with a unit (`0.25A`, `5V`, `100mm`). The left neighbour is tried for BKL, whose number comes
  before the name, and the right one for the others. If none or both fit, the MPN stays empty. Result: 7 of the 10
  lines. The other 3 stay empty: the photodiode (its MPN is three words), the regulator whose MPN is two words away
  from the manufacturer (with a package in between), and the ribbon cable (its number carries a length suffix with a comma). The short list of
  manufacturers is taken from the nine and September 2015: BKL Electronic, International Rectifier,
  STMicroelectronics, Maxim Integrated, Microchip Technology, Osram, Samsung Electro-Mechanics, Royalohm, Kemet,
  Panasonic, Weltron, Würth Elektronik, Bourns. The September 2015 result does not change: none of its lines without
  an MPN names one of these.
- **Q3 `Inhalt: 1 St.`:** confirmed. 3 lines.
- **Q4 categories:** confirmed. The 2015 reader writes the description's first word as the line's
  `supplier_category`, as the Mouser parser does with its own category. A new `supplier_categories: Conrad:` list
  maps `Linear-IC` and `Spannungsregler` to `Semiconductors->ICs`. No other Conrad layout writes that field, so no
  other result changes. Optional, for the owner: `Pfostenverbinder: Connectors->Other` in the same list (1 line).
- **Q6 footprint `SOT-23-5`:** confirmed: a separate small change after CO6. It touches 1 line here, 4 in
  `pre-2020/` and 1 invoice, and `describe.py` is shared by all suppliers. The packages that are not recognised
  (`TQFP`, `SOD`, `SO-24L`, `SOT-23A`) belong in the same change.
- **Q8 (new) page 2:** see design point 7.
- **Part E:** please confirm: no parser for the seven e-mails of 2008 to 2011, and the wanted parts are added by hand.

### Privacy finding (CLAUDE.md section 1, rule 6: the owner decides)

A scan compared the tracked fork-only files with what the real Conrad samples contain: order numbers, order times,
customer numbers, e-mail addresses, 10-digit numbers, article numbers, amounts and MPN-like words. Places are listed
here without their values. **No** order number, customer number, invoice number, e-mail address, name or postal
address was found.

| File | What | Known before CO5 |
|---|---|---|
| `tools/invoice-import/tests/conrad_fixtures.py`, `make_layout_c2015_pdf` | the default `received` is the real order time of the September 2015 e-mail | yes |
| same file, `c2015_standard_items` | the four unit and line prices are those of the real September 2015 e-mail, and the descriptions follow its article lines with the manufacturer and MPN replaced | **new** |
| same file, `confirmation_lines` | one 5-decimal unit price and two descriptions follow real 2018-2020 lines (prefix `TEST`) | **new** |
| `docs/prompts/CONRAD-CONFIRMATION-2015.md`, "What a first look found" | the real line prices, VAT and final amount of the September 2015 e-mail | yes |
| `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md`, "What a first look found" | one real article line (quantity, article number, description, prices) | yes |
| same section | three more amounts from real e-mails (a large line price, a 5-decimal unit price, a voucher) | **new** |
| this file, "What the e-mails look like" | the same 5-decimal unit price, as a format example | **new** |
| `mappings/default.yaml` (comment), `tests/test_conrad_confirmations.py`, this file, `CONRAD-ORDER-CONFIRMATIONS.md` | the article number of Conrad's customer card, the same for every customer | yes (CO0, intended) |
| ADR 0018 and this file | small amounts used as format examples (`0,33 €`, `EUR 0.51`, `€ 0,40`) that also occur in real e-mails | low risk |

Claude's recommendation: replace the values in the fixture (time and prices) and in the two prompt files with
made-up ones in CO6 or in a small separate PR. The tests must still pass, and the golden files are unaffected. The
values stay in the history unless the owner rewrites it. They identify an order only together with Conrad's records,
not by themselves. Rewriting the history of a published branch is the owner's decision (rule 1.6). This document
does not repeat any of the values.

### Owner's answers (2026-12-22, after CO5)

- **Q1 `Meter`:** approved as recommended.
- **Q2 MPN without `N St.`:** approved, including the exclusion of values with a unit (7 of the 10 lines).
- **Q3 `Inhalt: 1 St.`:** approved: the whole phrase is removed.
- **Q4 categories:** approved: `Linear-IC` and `Spannungsregler` go to `Semiconductors->ICs`. **Changed by the owner:**
  `Pfostenverbinder` goes to `Connectors->Pin headers` (the existing category of that name), not to
  `Connectors->Other`.
- **Q6 footprints:** approved: a separate small change after CO6, together with the package names that are not
  recognised.
- **Q8 table on page 2:** approved: still refused, with a message that the table continues on the next page.
- **Part E:** confirmed: no reader for the seven e-mails of 2008 to 2011; the owner adds the wanted parts by hand.

These answers go into ADR 0018 and the CLAUDE.md decisions log in CO6, step 1.
