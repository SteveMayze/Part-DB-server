"""Read one supplier PDF: detect the supplier, optionally check it against --supplier, parse."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from .parsers import detect_parser_from_text
from .parsers.conrad import ConradInvoiceParser
from .parsers.digikey import DigiKeyInvoiceParser
from .parsers.elv import ELVInvoiceParser
from .parsers.mouser import MouserInvoiceParser
from .parsers.errors import ParserError
from .parsers.reichelt import ReicheltInvoiceParser

SUPPLIER_CHOICES = {"conrad": ConradInvoiceParser, "reichelt": ReicheltInvoiceParser, "digikey": DigiKeyInvoiceParser,
                    "elv": ELVInvoiceParser, "mouser": MouserInvoiceParser}


def _pdf_text(raw: bytes, name: str) -> str:
    import pdfplumber
    from pdfminer.pdfparser import PDFSyntaxError
    from pdfplumber.utils.exceptions import PdfminerException

    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    except (PdfminerException, PDFSyntaxError, ValueError, KeyError, TypeError) as exc:
        raise ParserError("PDF_UNREADABLE", f"{name}: Die Datei ist keine lesbare PDF-Datei.") from exc


def read_document(path: Path, supplier: str = "auto") -> dict[str, Any]:
    """Parsed document (the parser's dict) plus "file_name". Raises ParserError."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ParserError("FILE_UNREADABLE", f"{path.name}: Datei kann nicht gelesen werden ({exc.strerror}).") from exc
    text = _pdf_text(raw, path.name)
    if not text.strip():
        raise ParserError("PDF_NO_TEXT", f"{path.name}: Die PDF-Datei enthält keinen Text (eingescannt?).")
    parser = detect_parser_from_text(text)
    if supplier != "auto":
        wanted = SUPPLIER_CHOICES[supplier]
        if not isinstance(parser, wanted):
            raise ParserError(
                "SUPPLIER_MISMATCH",
                f"Lieferant passt nicht zu {path.name}: erkannt {parser.supplier}, erwartet {wanted.supplier}.",
            )
    parsed = parser.parse_pdf(raw, filename=path.name)
    parsed["supplier"] = parser.supplier
    parsed["file_name"] = path.name
    return parsed


def check_batch(docs: list[dict[str, Any]]) -> None:
    """Refuses a batch in which a Conrad order confirmation and a Conrad invoice name the same order (ADR 0018, D6).

    The invoice wins (real billed quantities and prices): leave the confirmation out. Raises ParserError.
    """
    conrad = ConradInvoiceParser.supplier
    invoices = {}
    for doc in docs:
        if doc.get("supplier") == conrad and doc.get("document_type") == "invoice":
            for number in doc.get("order_numbers") or []:
                invoices.setdefault(number, doc)
    for doc in docs:
        if doc.get("supplier") != conrad or doc.get("document_type") != "order_confirmation":
            continue
        for number in doc.get("order_numbers") or []:
            if number in invoices:
                raise ParserError(
                    "CONRAD_CONFIRMATION_HAS_INVOICE",
                    f"{doc.get('file_name')}: Die Rechnung {invoices[number].get('file_name')} gehört zur selben Bestellung; "
                    "die Rechnung gilt, bitte die Bestelleingangsbestätigung weglassen.",
                )
