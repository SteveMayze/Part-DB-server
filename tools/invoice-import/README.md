# Invoice import tool (fork-only)

Turns supplier PDFs into data for Part-DB. Runs on the Mac, not on the server. Plan:
[`docs/prompts/INVOICE-IMPORT-PHASES.md`](../../docs/prompts/INVOICE-IMPORT-PHASES.md); decisions: ADR 0006 and 0007 in
[`docs/fork/decisions/`](../../docs/fork/decisions/).

State (phase I2): the PDF **parsers** and their tests. The command that writes a Part-DB import CSV follows in I3.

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

## Errors and warnings

A document that cannot be read raises `ParserError` (a `ValueError`) with a German message and a stable `code`, for
example `CONRAD_NO_TAX_BLOCK`. Problems that still allow reading the document are returned as warnings:
`parsed["warnings"]` (German text) and `parsed["warning_codes"]` (codes in the same order, for example
`CONRAD_CHECK_A`). All codes with an English description: `partdb_invoice_import/parsers/errors.py`. A test makes
sure every code used in the parsers is listed there.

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
