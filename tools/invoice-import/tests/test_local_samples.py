"""Real supplier documents, on this machine only: make -C tools/invoice-import test-samples.

Replaces the old app's tests that named real invoices (SamplesTests, the Reichelt and Conrad sample tests). The files
come from INVOICE_SAMPLES_DIR (default in the Makefile: local/samples, never tracked), one sub-folder per supplier:

    local/samples/Conrad/*.pdf   local/samples/Reichelt/*.pdf   local/samples/Mouser/*.pdf   ...

The folder name is the **expected supplier**: a file in `Conrad/` that is detected as another supplier fails. A folder
whose supplier has no parser yet is reported as "no parser" (skipped, not failed). PDFs directly in the top folder are
still checked, without an expected supplier.

Documents that are not meant for import (tracking pages, e-mails, order confirmations where the invoice exists) go into
`<Supplier>/not-for-import/` (ADR 0013). The test expects the parser to **refuse** them: a refusal passes, a document
that is read anyway fails.

The test reports only `<Supplier> file N`, the detected parser, the layout and counts, never a file name, document
number or line content, so its output is safe to quote.
"""

from __future__ import annotations

import io
import os
import re
from pathlib import Path

import pdfplumber
import pytest

from partdb_invoice_import.parsers import PARSER_REGISTRY, detect_parser_from_text

# File types a supplier folder may hold. Only PDFs have parsers so far; order-history exports (PI1, decision 5) are
# listed so they show up as "no reader yet" instead of being ignored.
NOT_FOR_IMPORT = "not-for-import"
PDF_SUFFIXES = {".pdf"}
EXPORT_SUFFIXES = {".csv", ".xlsx", ".xls"}


def _scrub(text: str) -> str:
    return re.sub(r"\d", "#", text)


def _registered_supplier_for(folder: str) -> str | None:
    """The parser supplier name a folder stands for: `Conrad` -> `Conrad Electronic SE`, `Reichelt` -> `Reichelt`."""
    wanted = folder.casefold()
    for registration in PARSER_REGISTRY:
        name = registration.supplier.casefold()
        if name == wanted or name.split()[0] == wanted:
            return registration.supplier
    return None


def collect_samples(root: Path | None) -> list[tuple[str, int, Path]]:
    """(label, number, path) for every sample, numbered per supplier folder in a stable order.

    Label is the folder name, or "" for files directly in the top folder. Hidden files and folders are ignored.
    """
    if not root or not root.is_dir():
        return []
    found: list[tuple[str, int, Path]] = []
    top = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() in PDF_SUFFIXES)
    found += [("", n, p) for n, p in enumerate(top, 1)]
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        files = sorted(
            p
            for p in folder.rglob("*")
            if p.is_file()
            and not any(part.startswith(".") for part in p.relative_to(folder).parts)
            and p.suffix.lower() in PDF_SUFFIXES | EXPORT_SUFFIXES
        )
        found += [(folder.name, n, p) for n, p in enumerate(files, 1)]
    return found


SAMPLES = Path(os.environ["INVOICE_SAMPLES_DIR"]) if os.environ.get("INVOICE_SAMPLES_DIR") else None
FILES = collect_samples(SAMPLES)


def _not_for_import(path: Path) -> bool:
    return NOT_FOR_IMPORT in path.parts


def _id(item: tuple[str, int, Path]) -> str:
    label, number, path = item
    return f"{label or 'top'} file {number}" + (" (not for import)" if _not_for_import(path) else "")


@pytest.mark.samples
@pytest.mark.skipif(not FILES, reason="no documents in INVOICE_SAMPLES_DIR")
@pytest.mark.parametrize("sample", FILES or [("", 0, Path())], ids=_id if FILES else None)
def test_real_document(sample):
    label, number, path = sample
    name = _id(sample)
    expected = _registered_supplier_for(label) if label else None
    if label and expected is None:
        pytest.skip(f"{name}: no parser for {label} yet")
    if path.suffix.lower() in EXPORT_SUFFIXES:
        pytest.skip(f"{name}: order export ({path.suffix.lower()}), no reader yet")

    raw = path.read_bytes()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    if _not_for_import(path):
        try:
            parser = detect_parser_from_text(text)
            parser.parse_pdf(raw, filename=f"file{number}.pdf")
        except ValueError as exc:
            print(f"{name}: refused as expected ({getattr(exc, 'code', type(exc).__name__)})")
            return
        pytest.fail(f"{name}: read as a {parser.supplier} document, but it is marked not for import", pytrace=False)
    if not text.strip():
        pytest.fail(f"{name}: no text layer (scanned image?)", pytrace=False)
    try:
        parser = detect_parser_from_text(text)
    except ValueError as exc:  # message may contain a document number
        pytest.fail(f"{name}: {getattr(exc, 'code', type(exc).__name__)}: {_scrub(str(exc))}", pytrace=False)
    if expected and parser.supplier != expected:
        pytest.fail(f"{name}: detected as {parser.supplier}, expected {expected}", pytrace=False)
    try:
        parsed = parser.parse_pdf(raw, filename=f"file{number}.pdf")
    except ValueError as exc:
        pytest.fail(f"{name}: {parser.supplier}: {getattr(exc, 'code', type(exc).__name__)}: {_scrub(str(exc))}",
                    pytrace=False)
    skipped = parsed.get("skipped") or []
    summary = (f"{name}: {parser.supplier}, layout {parsed.get('layout') or '-'}, {len(parsed['lines'])} lines"
               + (f", {len(skipped)} skipped" if skipped else ""))
    # pytest.fail, not assert: a failing assert would print the real values it compared.
    if not parsed["lines"] and not skipped:  # an invoice of kits only has no part lines (ELV, ADR 0015)
        pytest.fail(f"{summary}: no lines", pytrace=False)
    if parsed["warnings"]:
        pytest.fail(f"{summary}, warnings: {[_scrub(w) for w in parsed['warnings']]}", pytrace=False)
    print(f"{summary}, no warnings")


@pytest.mark.samples
@pytest.mark.skipif(not FILES, reason="no documents in INVOICE_SAMPLES_DIR")
def test_conrad_confirmations_with_an_invoice_of_the_same_order():
    """ADR 0018, D6: each Conrad order confirmation together with all Conrad invoices, as one batch.

    A confirmation is refused when an invoice names its order; the invoice of such a pair must be dated after the
    order and within 60 days (a sanity check of the order-number match). Prints the count only."""
    from partdb_invoice_import.parsers.conrad import ConradInvoiceParser
    from partdb_invoice_import.parsers.errors import ParserError
    from partdb_invoice_import.reading import check_batch

    invoices, confirmations = [], []
    for label, number, path in FILES:
        if label != "Conrad" or _not_for_import(path) or path.suffix.lower() not in PDF_SUFFIXES:
            continue
        try:
            doc = ConradInvoiceParser().parse_pdf(path.read_bytes(), filename=f"file{number}.pdf")
        except ValueError:
            continue  # reported by test_real_document
        doc.update(supplier="Conrad Electronic SE", file_name=f"Conrad file {number}")
        (confirmations if doc["document_type"] == "order_confirmation" else invoices).append(doc)
    if not confirmations:
        pytest.skip("no Conrad order confirmations in the samples")
    refused = 0
    for confirmation in confirmations:
        try:
            check_batch(invoices + [confirmation])
        except ParserError as exc:
            refused += 1
            invoice = next(i for i in invoices if set(i["order_numbers"]) & set(confirmation["order_numbers"]))
            days = (invoice["invoice_date"] - confirmation["invoice_date"]).days
            if exc.code != "CONRAD_CONFIRMATION_HAS_INVOICE" or not 0 <= days <= 60:
                pytest.fail(f"{confirmation['file_name']}: {exc.code}, invoice {days} days after the order", pytrace=False)
    print(f"Conrad: {len(confirmations)} order confirmations, {len(invoices)} invoices, "
          f"{refused} confirmation(s) refused for an invoice of the same order")
