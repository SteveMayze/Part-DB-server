"""Real supplier PDFs, on this machine only: make -C tools/invoice-import test-samples.

Replaces the old app's tests that named real invoices (SamplesTests, the Reichelt and Conrad sample tests). The PDFs
come from INVOICE_SAMPLES_DIR (default in the Makefile: local/samples, never tracked). The test reports only a file
number, the supplier, the layout and counts, never a document number or line content, so its output is safe to quote.
"""

import io
import os
import re
from pathlib import Path

import pdfplumber
import pytest

from partdb_invoice_import.parsers import detect_parser_from_text

SAMPLES = Path(os.environ.get("INVOICE_SAMPLES_DIR", "")) if os.environ.get("INVOICE_SAMPLES_DIR") else None
PDFS = sorted(SAMPLES.glob("*.pdf")) if SAMPLES and SAMPLES.is_dir() else []


def _scrub(text: str) -> str:
    return re.sub(r"\d", "#", text)


@pytest.mark.samples
@pytest.mark.skipif(not PDFS, reason="no PDFs in INVOICE_SAMPLES_DIR")
@pytest.mark.parametrize("number", range(1, len(PDFS) + 1) if PDFS else [0])
def test_real_document_parses_without_warnings(number):
    raw = PDFS[number - 1].read_bytes()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    try:
        parser = detect_parser_from_text(text)
        parsed = parser.parse_pdf(raw, filename=f"file{number}.pdf")
    except ValueError as exc:  # message may contain a document number
        pytest.fail(f"file {number}: {getattr(exc, 'code', type(exc).__name__)}: {_scrub(str(exc))}", pytrace=False)
    summary = f"file {number}: {parser.supplier}, layout {parsed.get('layout') or '-'}, {len(parsed['lines'])} lines"
    # pytest.fail, not assert: a failing assert would print the real values it compared.
    if not parsed["lines"]:
        pytest.fail(f"{summary}: no lines", pytrace=False)
    if parsed["warnings"]:
        pytest.fail(f"{summary}, warnings: {[_scrub(w) for w in parsed['warnings']]}", pytrace=False)
