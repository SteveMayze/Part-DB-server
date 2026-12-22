# Invoice import tool (fork-only)

Turns supplier PDFs into data for Part-DB. Runs on the Mac, not on the server. Plan:
[`docs/prompts/INVOICE-IMPORT-PHASES.md`](../../docs/prompts/INVOICE-IMPORT-PHASES.md); decisions: ADR 0006 and 0007 in
[`docs/fork/decisions/`](../../docs/fork/decisions/).

State (phase I5): the PDF **parsers**; stage 1, `partdb-invoice-import csv`, which writes a CSV for Part-DB's
"Tools -> Import parts"; and stage 2, `plan` and `apply`, which write through Part-DB's API and add stock to parts
you already have. Using stage 2 on the server is phase I6.

| Supplier | Document | Parser |
|---|---|---|
| Conrad | invoice ("Rechnung"), layout A (text) and layout B (word positions); also a PDF that starts with a delivery note and holds the invoice on a later page (only the invoice is read); and the **order-confirmation e-mail**
"Ihre Bestelleingangsbestätigung" saved as PDF (layout C), for orders up to 2020-07-20 only (ADR 0018) | `partdb_invoice_import/parsers/conrad.py` |
| Reichelt | order confirmation, German ("Eingangsbestätigung der Bestellung") or English ("Confirmation of receipt of the order"), number `I-...`; Reichelt sends no PDF invoice | `partdb_invoice_import/parsers/reichelt.py` |
| ELV | invoice ("Rechnung", EUR) in the layouts of 2013-2017 (E1, net prices, one variant gross) and since 2021 (E2, gross prices); kits and lines on the skip list are not imported | `partdb_invoice_import/parsers/elv.py` |
| Mouser | original invoice ("Originalrechnung / Original Invoice", EUR, net prices) in the layouts of 2022-2023 (M1) and since 2026 (M2, with a tariff total); with manufacturer part number | `partdb_invoice_import/parsers/mouser.py` |
| DigiKey | invoice ("Rechnung", EUR) in the layouts of 2014-2018 (D1), 2018 (D2) and since 2018 (D3, with manufacturer part number); order confirmations and free re-deliveries ("THIS IS A CORRECTION") are refused | `partdb_invoice_import/parsers/digikey.py` |

Supported on Reichelt confirmations since PI2 (ADR 0013): column headings printed without gaps, the company name since
2024, the reduced VAT rates 16 % / 5 % for documents dated July to December 2020, and a difference of up to 1 cent per
line between the line totals and the merchandise total (rounding, reported as a note).

DigiKey (PI3, ADR 0014): prices are net. In D1 the shipped quantity is printed against the part number and is split
off by arithmetic (ordered - cancelled - backorder); a tracking line printed over an item row is removed; a `*`
before a part number is DigiKey's footnote mark and is dropped; shipping ("Versandkosten") is a charge, not a part
(note); a line with nothing shipped is skipped (note). Only D3 gives a manufacturer part number: parts from D1 and D2
are named from the description until enrichment adds the MPN. The manufacturer's name is not written (owner,
ADR 0014). VAT 19 % / 7 %, and 16 % / 5 % only for invoices dated July to December 2020.

Mouser (PI5, ADR 0016): each line is a block of four rows (item, MPN, description, customs data); the MPN comes from
the second row, because Mouser's own part number can be shorter. Handling, freight and the tariff are charges
(notes). Mouser prints its own German category after the last ` / ` of the description ("Dickfilmwiderstände - SMD");
the mapping's `supplier_categories` turns it into a category before anything else is tried (see below). A pending
quantity is a note; the shipped quantity is booked.

ELV (PI4, ADR 0015): the table is read from word positions, so descriptions wrapped over several rows are joined.
Gross prices (E2, gross E1) become net with the invoice's VAT rate. **Kits** ("Bausatz" anywhere in the description,
also on a wrapped row) are not imported (decision 6). Bonus credits are discounts and freight or packaging are
charges (notes). Lines that are no electronic components (power supplies, home-automation devices, a book, ...) are
left out by the **skip list** of the mapping (`skip_keywords`, see below). Skipped lines are shown as
`SKIPPED (kit)` or `SKIPPED (not a part: <word>)` in `csv` and `plan` and still count in the totals check. An ELV
invoice may therefore have no part to import at all. ELV has no info provider in Part-DB, so ELV parts are not
enriched by article number.

Conrad order-confirmation e-mails (layout C, ADR 0018): until July 2020 Conrad sent no PDF invoice, only the e-mail
"Ihre Bestelleingangsbestätigung Nr. ...". Saved from Apple Mail as PDF, it is read from the table head
(`Menge Artikel Bezeichnung Einzelpreis Summe`) to `Gesamtpreis`; the mail header and the terms pages are ignored.
Both money formats are read (`0,33 €` until 2017, `EUR 0.51` later; one per document). The document number is
`BE-<Bestellnummer>` (tag `doc:BE-...`), so it never equals an invoice number; the date is the Bestelleingang.
Prices are gross and become net with an **assumed 19 %** (a note says so); vouchers are a note, not spread over the
lines. A `Set(s)` line keeps the number of sets and gets ` (Set)` in its description. Lines with total 0.00
(`SKIPPED (free)`) and lines on the `Conrad` skip list of the mapping (`SKIPPED (not a part: ...)`;
ink, smoke detectors, tools, test leads, batteries, ...) are not imported. Refused: e-mails of orders after
2020-07-20 (`CONRAD_CONFIRMATION_AFTER_CUTOFF`: import the invoice), and a batch that holds a confirmation together
with the Conrad invoice of the same order (`CONRAD_CONFIRMATION_HAS_INVOICE`: the invoice wins, leave the e-mail out).
For the e-mails use `plan`/`apply` only, not `csv` (the CSV cannot skip existing parts, see below).

The oldest e-mails (June 2012 to September 2015) use another template (layout `C-2015`, ADR 0018 2015 and CO6
addenda): amounts as `€ 0,40`, totals `Versandkostenpauschale`, `Mehrwertsteuer`, `Endbetrag`, and rows spread over
several text lines. It is read from word positions: items are told apart by the vertical gap, and each is followed by
a delivery row (`Lieferung ...`, `Auf Lager`, `sofort lieferbar`; another text is read and shown as a note). The
totals start at the first row aligned with their labels, so a voucher above the shipping row (`Gewährter Rabatt durch
den Gutschein`, wrapped, with the minus sign apart) is read as a discount. A table that runs on to a second page is
refused (`CONRAD_LINE_UNREADABLE`), never read in part. `Mehrwertsteuer` is already in the prices; it only checks
the assumed 19 % (warning `CONRAD_CHECK_F`). The units `Pack` and `Meter` are handled like `Set(s)` (` (Pack)`, ` (Meter)` added unless the description says
so; 2 metres = stock 2). A trailing
`1 St.` (one item) is dropped from the description, and the word before `N St.` is written as manufacturer part
number (so the part is named after it); `Inhalt: 1 St.` is dropped as a whole. Without such an ending, the word
beside a known manufacturer name is the MPN, if it looks like one and is no package or value (`MANUFACTURERS_2015` in
`conrad.py`). A row ending in a hyphen joins the next without a space. The description's first word is this
template's own category text: `Linear-IC` and `Spannungsregler` go to `Semiconductors->ICs`, `Pfostenverbinder` to
`Connectors->Pin headers` (`supplier_categories: Conrad:` in the mapping). An order e-mail whose totals block is neither `Gesamtpreis` nor `Endbetrag`
is refused with `CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN`.

## Set up and test

Everything runs from the repository root.

```sh
make -C tools/invoice-import venv     # once: creates tools/invoice-import/.venv and installs the tool
make -C tools/invoice-import test     # runs the tests
```

- A **virtual environment** (`.venv`) is a private folder with its own copy of Python's packages for this tool only.
  Nothing is installed system-wide, and deleting the folder (`make -C tools/invoice-import clean`) removes it all.
- **`pytest`** is Python's test runner. It runs every `test_*` function in `tests/`. Normal output is a row of dots
  and `NN passed`; a failure shows the test name and what differed.
- Needs Python 3.11 or newer, as a **native** build. On this Mac `/usr/local/bin/python3.11` is an Intel build
  running under Rosetta and cannot install `pdfplumber` (the `venv` target refuses it). If `python3` is not suitable,
  name another: `make -C tools/invoice-import venv PYTHON=/usr/local/bin/python3.14`.

The tests use **synthetic documents only**: PDFs drawn by `tests/conrad_fixtures.py`, `tests/reichelt_fixtures.py` and
`tests/digikey_fixtures.py`, `tests/elv_fixtures.py` and `tests/mouser_fixtures.py`
with made-up numbers. Real documents are checked separately, on this Mac only:

```sh
make -C tools/invoice-import test-samples    # every document in local/samples/<Supplier>/ (or INVOICE_SAMPLES_DIR)
```

Put each supplier's documents in a folder named after the supplier (`Conrad`, `Reichelt`, `Mouser`, `DigiKey`, `ELV`).
The folder name is the expected supplier: a file detected as another supplier fails. A folder whose supplier has no
parser yet, and order exports (`.csv`, `.xlsx`) without a reader, are reported as skipped. Its output names files only
by folder and number ("Mouser file 2") and replaces every digit of a message with `#`, so it can be quoted in a report.

Documents in a supplier folder that are not meant for import (tracking pages, e-mails, order confirmations of orders
whose invoice is there too) go into `<Supplier>/not-for-import/`. The test expects them to be **refused**: a refusal
passes, a document that is read anyway fails (ADR 0013).

`make -C tools/invoice-import test-partdb` runs the stage-2 integration test against the throw-away Part-DB on this
Mac (`local/spike/up.sh`, then `python3 -I local/spike/setup.py` for an API token). It refuses any other address.
Normal output: `4 passed`.

Before an upgrade of Part-DB, `make -C deploy/podman invoice-import-contract IMAGE=...` runs all of this against
a throw-away Part-DB from the new image, including a CSV import through the web form and an `importer` user with
only the routine's rights (`docs/fork/upgrade.md`). `make test-partdb` also needs
`local/spike/admin-password` for its CSV test.

`make -C tools/invoice-import check` runs `gitleaks` over this folder and the fork's token check.

## Make an import CSV (stage 1)

```sh
T=tools/invoice-import/.venv/bin/partdb-invoice-import
$T csv local/invoices/*.pdf --location "Shelf->Box 3" --out local/import.csv
```

What this does: reads every PDF, prints a summary table, and writes one CSV row per invoice line. Keep the CSV under
`local/`: it contains your real document numbers and prices.

| Option | Meaning |
|---|---|
| `--supplier auto\|conrad\|reichelt\|digikey\|elv\|mouser` | `auto` (default) detects the supplier; naming one refuses a PDF from another supplier |
| `--location "Shelf->Box 3"` | storage location for every part, levels separated by `->` (default: none) |
| `--category-map FILE` | your own mapping (see below), for example `local/invoice-import-map.yaml` |
| `--out FILE` | output file (default `import.csv`); `-` prints the CSV instead. An existing file is not overwritten without `--force` |
| `--delimiter ";"` | CSV delimiter; choose the same one as "CSV separator" in Part-DB |
| `--merge-same-spn` | one row per supplier part number across all PDFs: amounts added, price of the newest document |

**Normal output** is a table with one line per PDF (document number, date, number of lines, total quantity, net sum of
the lines, the document's net and gross totals, number of warnings) and `N row(s) written to ...`. The exit code is 0.

**If it refuses** (exit code 2, the message starts with `REFUSED`), **no CSV is written at all**, not even for the
good PDFs. Each failed file is listed with its error code and an English explanation. Typical causes: a credit note
instead of an invoice, a scanned PDF without text, the wrong `--supplier`.

**Warnings** (for example `Prüfung a fehlgeschlagen`: the line totals do not add up to the document total) do not
stop the CSV. They are printed under `WARNINGS` and written into the notes of every part from that document, so
check those parts after the import.

**Notes** are for information only and need no action (for example a rounding difference of a cent, the 2020 VAT
rate, an English document, or that only the invoice page of a bundle was read). They are printed under `NOTES` (and as
`NOTE:` in `plan`), but not written into the parts.

**Skipped lines** (ELV kits, and lines whose article number or description contains a word of the supplier's
`skip_keywords` list in the mapping) are printed under `SKIPPED` (and as `SKIPPED (...)` lines in `plan`) and left
out of the CSV and the import. The default lists (ELV, and Conrad for invoices and order-confirmation e-mails, ADR 0018)
are in `mappings/default.yaml`; to change one, copy it into `local/invoice-import-map.yaml`, where it replaces the
default list of that supplier. The
summary table has a `skipped` column, so a `lines net` far below `doc net` is explained. In `plan` and `apply`, each
line shows its position on the document (where the document has positions) and the lines are listed in the
document's order, part lines and skipped lines together.

### What the CSV contains

One row = one new part with one stock lot and one price (rules: ADR 0007 and the I1 findings,
[`docs/fork/invoice-import/spike-2026-12-02.md`](../../docs/fork/invoice-import/spike-2026-12-02.md)).

| Column | Value |
|---|---|
| `name` | manufacturer part number; else value + type + footprint (`10k Widerstand 0805`); else the description (max. 60 characters) |
| `description` | the invoice text |
| `category` | from the part type in the text (`Widerstand` -> `Passive->Resistors`), else from how the description starts (DigiKey: `RES ...`, `CAP ...`, `CONN HEADER ...`), else from a word in the description (`Drahtbrücke`); `Unsorted` if none matches |
| `footprint` | package from the text, normalised (`SOT23` -> `SOT-23`, `SO-8` -> `SOIC-8`); empty if none |
| `mpn` | manufacturer part number, if the invoice has one |
| `tags` | `import:<supplier>` (`conrad`, `reichelt`, `digikey`, `elv`, `mouser`), and `doc:<document number>` |
| `needs_review` | always `1` |
| `storage_location`, `amount` | `--location` and the quantity bought |
| `supplier`, `spn`, `price` | `Conrad`/`Reichelt`/`DigiKey`/`ELV`/`Mouser`, the supplier's article number, the **net unit price** in EUR (`.` as decimal point) |
| `notes` | supplier, document number and date, file name, and every parser warning |

The default mapping is [`partdb_invoice_import/mappings/default.yaml`](partdb_invoice_import/mappings/default.yaml).
Do not edit it for your own wishes: copy the section you want to change (for example `categories:`) into
`local/invoice-import-map.yaml` and pass `--category-map local/invoice-import-map.yaml`. For a part whose type the
tool does not recognise, add how its description starts under `description_prefixes:` (whole words, for example
`IC: Semiconductors->ICs`, a default since PI4) or a word of it under `description_keywords:` (for example
`Gehäuse: Mechanics->Enclosures`). For a supplier that prints its own category (Mouser), `supplier_categories:` maps a
word of that text to a category, per supplier, and is checked first (for example `Mouser: {Module: Modules}`; a
supplier's list in your file replaces its default list). Entries you list replace the defaults; everything else stays.

### Import it in Part-DB

**Tools -> Import parts**, choose the file, then: format `auto`, **CSV separator** `;`, **Path delimiter** `->`, and tick
**Create unknown data structures**, **Mark all imported parts as "Needs review"** and **Abort on invalid data**.
Afterwards, find the new parts by their tag (`doc:...`) and clear "needs review" once you have checked them.

### Limitation: importing again creates duplicates

Part-DB's CSV import **always creates new parts**. It does not look for an existing part with the same supplier part
number. So:

- importing the same CSV twice gives every part twice;
- a part you bought before becomes a **second part** instead of more stock on the first one;
- the same article on two PDFs of one run becomes two rows (two parts) unless you use `--merge-same-spn`.

Import each document once, and remember which ones you imported (the `doc:` tag shows it). Adding stock to existing
parts is what stage 2 (below) is for.

## Write into Part-DB through its API (stage 2)

```sh
T=tools/invoice-import/.venv/bin/partdb-invoice-import
$T plan  local/invoices/*.pdf --location "Shelf->Box 3"     # dry run: shows what would happen, writes nothing
$T apply local/invoices/*.pdf --location "Shelf->Box 3"     # shows the same plan, asks, then writes it
```

**What it does.** For every line of every document it looks for a part you already have with the **same supplier
and supplier part number** (only the invoice's supplier; entries of other suppliers are never changed, ADR 0008),
and plans one of:

| Plan | Meaning |
|---|---|
| `NEW part` | creates the part, a stock lot, the order details (supplier and number) and the net price, like the CSV |
| `ADD STOCK to lot #n of part #m` | the part has one lot in `--location`: its amount goes up |
| `ADD LOT to part #m` | the part exists but not (or more than once) in `--location`: a new lot |
| `ADD STOCK to the new part of ...` | the same article twice in this run: one part, the amounts added |
| `CONFLICT` | several parts have this number: merge them in Part-DB first; `apply` refuses until then |
| `DONE before` / `REPAIR` | only after `--force`, see below |
| `SKIPPED (exists: part #m)` | Conrad order-confirmation e-mails only (ADR 0018): the article belongs to a part already (or was created earlier in this run): nothing is changed, the part gets no copy of the e-mail; correct its stock by hand if needed |

The price column shows the old and the new net unit price (`0.0168 -> 0.0252`). Part-DB keeps **one** price per
quantity, so the new price replaces the old one; the invoice is the history. Documents are applied oldest first,
so the newest price wins. One exception (ADR 0014): a supplier entry the tool did not write, such as the DigiKey
entry that enrichment adds with a product link and price breaks, keeps its prices; a DigiKey invoice still adds its
stock to that part, and the plan shows `(price kept)`. Every part on a document gets its own **private** copy of the PDF (attachment type
`Invoice`, ADR 0007), its tags get `doc:<number>`, and its notes the document block. New parts are marked "Needs
review". Storage locations, categories, footprints, suppliers and the attachment type are created when missing; the
plan lists them under "Will be created".

**Safety.**

- `plan` only reads. `apply` shows the plan and asks for `yes` (`--yes` skips the question, for tests).
- If one PDF cannot be read, nothing is planned or written (like the CSV). The same document twice in one run is
  refused.
- A document is **applied only once**: if parts already carry its `doc:<number>` tag, `apply` refuses.
- If `apply` stops half-way (`STOPPED: Part-DB answered ...`), run the same `apply` again with `--force`. Lines
  already written are `DONE before` and skipped (no stock is added twice); a part that was created but has no order
  details yet is completed (`REPAIR`); the rest is applied.
- Back up first (`make -C deploy/podman backup-now`); the routine's "Undo" works for stage 2 too (tag `doc:...`).

### Settings and token

The commands read `local/invoice-import.toml` (untracked; another file with `--config`):

```toml
base_url = "https://server.example.internal/part-db/"   # Part-DB's address, as in the browser
ca_file = "local/caddy-root.pem"   # the gateway's own Caddy root certificate (routine.md, "Once"); before [token]
[token]
keychain_service = "partdb-invoice-import"
keychain_account = "importer"
# env = "PARTDB_TOKEN"       # or: the name of an environment variable that holds the token
```

The **API token** is made in Part-DB under **User settings -> API tokens**, level **Edit** (enough to create parts,
lots, order details, prices and attachments). The user needs the permissions "API -> Access API" and "API -> Manage
API tokens" (I1); on the server this is the dedicated user `importer` in group `users`, set up as described in
[`docs/fork/invoice-import/routine.md`](../../docs/fork/invoice-import/routine.md), "Once". Put it into the macOS
**Keychain** (the Mac's password store) without it appearing on screen or in
the shell history:

```sh
security add-generic-password -s partdb-invoice-import -a importer -w
```

What this does: stores a password item named `partdb-invoice-import` for the account `importer`. With `-w` last and
no value, it **asks** for the token twice; paste it there. Normal output: nothing. If the item exists already, add
`-U` to replace it. The tool reads it with `security find-generic-password` (macOS may ask once to allow that).
The token is never printed; a refused token shows as `HTTP 401 (token wrong or expired)`.

## The web app part-import (PI6, ADR 0011)

The same plan and apply as above, in the browser, so a document can be imported from any device, also the iPad and
iPhone. It reuses the parsers, the importer and the API client; the plan table comes from the same code as the
command line's (`partdb_invoice_import/report.py`). Code: `partdb_invoice_import/web/`, installed with the `[web]`
extra (Flask, gunicorn; `make venv` installs it). On the Mac it runs against the throw-away Part-DB (below); on the
server it runs as the container `part-import-web` (`deploy/part-import/`, guide `docs/fork/part-import.md`, ADR 0017),
whose health check is `python -m partdb_invoice_import.web.health`.

**Try it on the Mac.**

    make -C tools/invoice-import web-password    # once: choose a password (12+ characters); only its hash is kept
    make -C tools/invoice-import web             # then open http://127.0.0.1:8090/part-import/ ; Ctrl+C stops it

`web-password` writes the hash to `local/part-import/password-hash` (owner-only); `web` makes a random signing key in
`local/part-import/secret-key` the first time, and uses the throw-away Part-DB (`http://127.0.0.1:8089/`, token
`local/spike/api-token`). The app listens on 127.0.0.1 only, so no other device can reach it.

**Pages.** Log in (one admin user) -> **Upload** one or more PDFs (supplier "detect automatically" or a fixed one,
storage location from Part-DB's list or typed) -> **Plan** (the summary and the line table of `plan`, with warnings,
notes, skipped lines and what would be created; or a refusal page with the error code and its explanation) ->
**Apply this plan** -> links to every part written and to the parts by tag `doc:<number>`, for the enrichment step.
**Cancel** and **Log out** delete the uploaded files.

**Safety.**

- Apply works only on the plan shown: the plan is made again just before writing, and if Part-DB changed in between
  (for example another part with the same supplier part number appeared), nothing is written and the new plan is
  shown. Documents already applied and CONFLICT lines are refused, as on the command line. There is no "force": a
  half-way apply is repaired with the command line (`apply --force`).
- Login: the password is checked against its hash; after each wrong password the next attempt waits longer (1, 2,
  4, ... 30 seconds). The session cookie `part_import_session` is `HttpOnly`, `SameSite=Lax`, limited to
  `/part-import/`, and `Secure` (sent over HTTPS only) except in the local test (`PART_IMPORT_COOKIE_SECURE=0`, because
  the Mac test runs on plain http).
- Every form carries a CSRF token: another web page cannot send a form here in your name.
- Uploads: PDF only, checked by content; at most 10 files of 20 MB. They wait in the upload folder (in the container
  a memory folder) only between plan and apply, and are deleted after apply, on cancel, on logout and after 30
  minutes.
- Logs carry no file names, document numbers, prices or the token: only counts and outcomes ("plan: 1 document(s),
  6 line(s)"). The PDF library's debug output (which holds document text) is switched off.
- The pages allow no scripts or content from elsewhere (Content-Security-Policy) and cannot be framed.
- `/healthz` answers as long as the app runs, also when Part-DB is down (so an upgrade of Part-DB does not get the
  app restarted); Part-DB's state is shown as a banner on the pages instead.

**Settings** (environment variables; secrets only as files):

| Variable | Meaning |
|---|---|
| `PART_IMPORT_PARTDB_URL` | Part-DB's address for the API; in the container `http://part-db-web:80/` (internal network) |
| `PART_IMPORT_PARTDB_PUBLIC_URL` | Part-DB's address in the browser, for the links (`https://<server-host>/part-db/`); default: the one above |
| `PART_IMPORT_TOKEN_FILE` | file with the API token (the web app's own token of the user `importer`) |
| `PART_IMPORT_PASSWORD_HASH_FILE` | file with the password hash (`python -m partdb_invoice_import.web.passwd` prints one) |
| `PART_IMPORT_SECRET_KEY_FILE` | file with 32+ random characters that sign the session cookie |
| `PART_IMPORT_MAPPING_FILE` | optional mapping file, as `--category-map` |
| `PART_IMPORT_PREFIX` | address prefix, default `/part-import` (works whether or not the proxy strips it) |
| `PART_IMPORT_UPLOAD_DIR` | upload folder; default a new temporary folder |
| `PART_IMPORT_TRUSTED_PROXIES` | networks whose `X-Forwarded-Proto/-Host/-Prefix` are believed; default the private ranges |
| `PART_IMPORT_COOKIE_SECURE` | `1` (default); `0` only for the local test |
| `PART_IMPORT_CA_FILE` | optional root certificate, only for an `https://` Part-DB address |

Tests: `tests/test_web.py` (fake Part-DB: login on every page, CSRF, file checks, plan changed, uploads deleted,
logs, prefix and proxy headers) and `tests/test_web_live.py` (`make test-partdb`: the pages against the throw-away
Part-DB, with public links).

## Errors and warnings

A document that cannot be read raises `ParserError` (a `ValueError`) with a German message and a stable `code`, for
example `CONRAD_NO_TAX_BLOCK`. The commands add a few codes of their own (`FILE_UNREADABLE`, `PDF_UNREADABLE`, `SUPPLIER_MISMATCH`,
`MAPPING_INVALID`, `CONFIG_INVALID`, `CONFIG_TOKEN_MISSING`). Problems that still allow reading the document are returned as warnings:
`parsed["warnings"]` (German text) and `parsed["warning_codes"]` (codes in the same order, for example
`CONRAD_CHECK_A`). All codes with an English description: `partdb_invoice_import/parsers/errors.py`. A test makes
sure every code used in the tool is listed there.

## Where the parsers come from

Copied from the owner's archived parts app `<old-app-repo>`, commit `664e38b6dfebb9507342e068e5268a7f667ba4ff`
(`parsers/__init__.py`, `conrad.py`, `reichelt.py`, `formats.py`, `describe.py`), unchanged at first (they use only
relative imports and no Django). Changes since, each in its own commit:

1. Stable codes for errors and warnings (`errors.py`, see above).
2. Conrad: a flat shipping charge ("Versandkosten...", positive amount, no quantity) counts in check a. Before,
   an invoice with shipping got a false "Prüfung a" warning (found in I1 on a real invoice). The line still
   appears in `notes`; the result has a new `charges_total`.

### Tests ported from the old app

| Old file | Tests there | Ported | Not ported, and why |
|---|---|---|---|
| `parts/tests_conrad.py` | 6 | 3 | 3 test the old app's web pages and database (Django) |
| `parts/tests_conrad_layouts.py` | 26 | 17 | 5 read real invoices by number (replaced by `test-samples`); 4 test the old app's database and pages |
| `parts/tests_describe.py` | 14 | 10 | 4 test the old app's pages and database |
| `parts/tests_german_formats.py` | 8 | 0 | all test the old app's display filters and pages, not `parsers/formats.py` (new tests in `test_formats.py` instead) |
| `parts/tests.py` | 51 | 7 | 6 Reichelt parser tests and the `formats.py` part of one model test; 2 read real documents by number (replaced by `test-samples`); the other 42 test the old app's models, pages and stock CSV |
| **total** | **105** | **37** | |

The old app's other test files (about 10 more tests) do not touch the parsers. New here: `test_formats.py`,
`test_registry.py`, a Reichelt test through a whole synthetic PDF, and `test_local_samples.py`.

**Privacy.** The old tests contained real document numbers, and their "synthetic" Conrad PDFs reused the article
numbers, descriptions and dates of real invoices. In this fork every document number, order number, article number,
description and date in the tests is made up (`9700000001`, `I-000001`, `P0000001`, `1000201`, 2030 dates). Only
amounts were kept, because the arithmetic checks depend on them.

## Licence

AGPL-3.0, like the fork: see [`LICENSE.md`](LICENSE.md).
