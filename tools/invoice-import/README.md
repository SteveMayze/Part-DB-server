# Invoice import tool (fork-only)

Turns supplier PDFs into data for Part-DB. Runs on the Mac, not on the server. Plan:
[`docs/prompts/INVOICE-IMPORT-PHASES.md`](../../docs/prompts/INVOICE-IMPORT-PHASES.md); decisions: ADR 0006 and 0007 in
[`docs/fork/decisions/`](../../docs/fork/decisions/).

State (phase I3): the PDF **parsers** and the command `partdb-invoice-import csv`, which writes a CSV for Part-DB's
"Tools -> Import parts". Writing through Part-DB's API (stage 2) follows in I5.

| Supplier | Document | Parser |
|---|---|---|
| Conrad | invoice ("Rechnung"), layout A (text) and layout B (word positions) | `partdb_invoice_import/parsers/conrad.py` |
| Reichelt | order confirmation ("Eingangsbestätigung der Bestellung", number `I-...`) | `partdb_invoice_import/parsers/reichelt.py` |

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

The tests use **synthetic documents only**: PDFs drawn by `tests/conrad_fixtures.py` and `tests/reichelt_fixtures.py`
with made-up numbers. Real documents are checked separately, on this Mac only:

```sh
make -C tools/invoice-import test-samples    # every PDF in local/samples (or INVOICE_SAMPLES_DIR)
```

Its output names files only by number ("file 2") and replaces every digit of a message with `#`, so it can be quoted
in a report.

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
| `--supplier auto\|conrad\|reichelt` | `auto` (default) detects the supplier; naming one refuses a PDF from another supplier |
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

### What the CSV contains

One row = one new part with one stock lot and one price (rules: ADR 0007 and the I1 findings,
[`docs/fork/invoice-import/spike-2026-12-02.md`](../../docs/fork/invoice-import/spike-2026-12-02.md)).

| Column | Value |
|---|---|
| `name` | manufacturer part number; else value + type + footprint (`10k Widerstand 0805`); else the description (max. 60 characters) |
| `description` | the invoice text |
| `category` | from the part type in the text (`Widerstand` -> `Passive->Resistors`), else from a word in the description (`Drahtbrücke`); `Unsorted` if neither matches |
| `footprint` | package from the text, normalised (`SOT23` -> `SOT-23`, `SO-8` -> `SOIC-8`); empty if none |
| `mpn` | manufacturer part number, if the invoice has one |
| `tags` | `import:conrad` or `import:reichelt`, and `doc:<document number>` |
| `needs_review` | always `1` |
| `storage_location`, `amount` | `--location` and the quantity bought |
| `supplier`, `spn`, `price` | `Conrad`/`Reichelt`, the supplier's article number, the **net unit price** in EUR (`.` as decimal point) |
| `notes` | supplier, document number and date, file name, and every parser warning |

The default mapping is [`partdb_invoice_import/mappings/default.yaml`](partdb_invoice_import/mappings/default.yaml).
Do not edit it for your own wishes: copy the section you want to change (for example `categories:`) into
`local/invoice-import-map.yaml` and pass `--category-map local/invoice-import-map.yaml`. For a part whose type the
tool does not recognise, add a word of its description under `description_keywords:` (for example
`Gehäuse: Mechanics->Enclosures`). Entries you list replace the
defaults; everything else stays.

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
parts is what stage 2 (the API route, phase I5) is for.

## Errors and warnings

A document that cannot be read raises `ParserError` (a `ValueError`) with a German message and a stable `code`, for
example `CONRAD_NO_TAX_BLOCK`. The `csv` command adds a few codes of its own (`FILE_UNREADABLE`, `PDF_UNREADABLE`,
`SUPPLIER_MISMATCH`, `MAPPING_INVALID`). Problems that still allow reading the document are returned as warnings:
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
