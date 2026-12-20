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

Matched as today (ADR 0015): ignoring case, anywhere in "<article> <description>". Group A and B would become the
default `skip_keywords: Conrad:` list; group C is listed for the owner to choose (default: not on the list).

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

**D3 and zero lines.** The Conrad list goes into `mappings/default.yaml` (`skip_keywords: Conrad:`), handled by the
existing `apply_skip_list`. Lines with total 0.00 are moved to `skipped` by the parser with reason `free` (shown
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
made-up document. The CSV route cannot see Part-DB, so D6 cannot work there: see open question 3. `plan` shows the
new skips among the lines (`SKIPPED (exists: part #<id>)`, `SKIPPED (free)`, `SKIPPED (not a part: <word>)`); the
summary's `skipped` column counts parser and skip-list skips as today, and the plan adds one line per document with the
count of `SKIP_EXISTS` lines. `document_notes` already prints "order confirmation" in the part's comment.

**Web app.** No code of its own: it uses `read_document`, the same report functions and the same batch refusal, so it
shows layout C, the skips and the refusals like the CLI. Only the help text listing accepted documents changes. It
reaches the server through a part-import image update by pull request (ADR 0017), in CO2.

**Sample test.** The 36 files stay in `Conrad/pre-2020/` and are expected to parse (counts and codes only). The two
overlapping confirmations parse on their own (the refusal is per batch), so they cannot go to `not-for-import/`;
instead the sample test also runs the batch check over all Conrad samples and expects exactly 2 confirmations
refused for a same-run invoice.

## Open questions for the owner (CO0 report)

1. **Document number and tag.** D6 wants a tag that cannot collide with an invoice number; the result spec says
   document number = Bestellnummer. Both are 10 digits. Proposal: `invoice_no` = `BE-<Bestellnummer>` (BE for
   Bestelleingang), so tag, lot text and attachment name read `doc:BE-...` and the duplicate check works unchanged;
   the plain number stays in `order_numbers`.
2. **Notes do not reach the part.** Parser notes (the 19 % assumption, the voucher) are shown in `plan` only, not
   written into part comments (ADR 0013, decision 8). The part comment does say "order confirmation". Enough?
3. **CSV route.** It cannot check Part-DB, so D6 would not hold (it always creates new parts). Proposal: `csv` refuses
   order confirmations from Conrad with its own code; they go through `plan`/`apply` only.
4. **Skip list.** Accept groups A and B as the default? Anything from group C?
5. **Refusal text today.** `CONRAD_UNSUPPORTED_DOCUMENT_TYPE` quotes the first line of page 1; for these e-mails that is
   the greeting with the owner's name (10 of 36). After CO1 they no longer get there, but other Conrad e-mails would.
   Proposal: stop quoting the title when it is not a known document title (a change to an existing message text,
   not to its code).
