"""Every parser error and warning carries a stable code (new in this fork)."""

import re
from pathlib import Path

import pytest

import conrad_fixtures as fx
from partdb_invoice_import.parsers import detect_parser_from_text, get_parser_for_supplier
from partdb_invoice_import.parsers.conrad import ConradInvoiceParser
from partdb_invoice_import.parsers.errors import CODES, ParserError
from partdb_invoice_import.parsers.formats import parse_date, parse_decimal
from partdb_invoice_import.parsers.reichelt import ReicheltInvoiceParser
from partdb_invoice_import.reading import check_batch
from test_conrad_layout_a import LAYOUT_A_TEXT
from test_conrad_layouts import discount_doc, parse
from test_reichelt import _synthetic_pages

PACKAGE = Path(__file__).resolve().parents[1] / "partdb_invoice_import"


def _source():
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(PACKAGE.rglob("*.py")) if p.name != "errors.py")


def test_no_bare_value_error_is_raised_any_more():
    assert "raise ValueError(" not in _source()


def test_every_code_used_in_the_source_is_documented_and_every_documented_code_is_used():
    used = set(re.findall(r'"((?:SUPPLIER|PDF|PDFPLUMBER|FORMAT|CONRAD|REICHELT|DIGIKEY|ELV|MOUSER|FILE|MAPPING|CONFIG)_[A-Z_]+)"', _source()))
    assert used - set(CODES) == set()
    assert set(CODES) - used == set()


def test_parser_error_is_a_value_error_and_refuses_unknown_codes():
    assert issubclass(ParserError, ValueError)
    with pytest.raises(KeyError):
        ParserError("NO_SUCH_CODE", "x")


@pytest.mark.parametrize(
    "call, code",
    [
        (lambda: get_parser_for_supplier("Display Visions"), "SUPPLIER_UNSUPPORTED"),
        (lambda: detect_parser_from_text("irgendein Text"), "SUPPLIER_NOT_DETECTED"),
        (lambda: detect_parser_from_text("reichelt elektronik GmbH & Co. KG und Conrad"), "SUPPLIER_AMBIGUOUS"),
        (lambda: parse_decimal("zwölf"), "FORMAT_INVALID_NUMBER"),
        (lambda: parse_date("9. Dezember 2030"), "FORMAT_INVALID_DATE"),
        (lambda: ConradInvoiceParser().parse_pages([]), "PDF_NO_PAGES"),
        (lambda: ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT.replace("Rechnung\n", "Lieferschein\n", 1)),
         "CONRAD_UNSUPPORTED_DOCUMENT_TYPE"),
        (lambda: ConradInvoiceParser().parse_invoice_text("Rechnung\nRechnungs-Nr. 1\nPos. Art.-Nr. x\n"),
         "CONRAD_LAYOUT_UNKNOWN"),
        (lambda: ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT.replace("Rechnungs-Nr. 9700000001\n", "")),
         "CONRAD_NO_DOCUMENT_NUMBER"),
        (lambda: ConradInvoiceParser().parse_invoice_text(re.sub(r"USt\..*\n", "", LAYOUT_A_TEXT)), "CONRAD_NO_TAX_BLOCK"),
        (lambda: ConradInvoiceParser().parse_invoice_text(re.sub(r"(Endbetrag|Summe Bruttowert).*\n", "", LAYOUT_A_TEXT)),
         "CONRAD_NO_TOTAL"),
        (lambda: ConradInvoiceParser().parse_invoice_text("\n".join(fx.confirmation_lines(received="21.07.2020 10:00:00"))),
         "CONRAD_CONFIRMATION_AFTER_CUTOFF"),
        (lambda: ConradInvoiceParser().parse_invoice_text(
            "\n".join(l.replace("Gesamtpreis EUR", "Gesamtpreis CHF") for l in fx.confirmation_lines())),
         "CONRAD_MONEY_FORMAT_UNKNOWN"),
        (lambda: ConradInvoiceParser().parse_invoice_text(
            "\n".join(fx.confirmation_lines(totals=["Versandkosten EUR 0.00", "Summe EUR 16.04"]))),
         "CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN"),
        (lambda: check_batch([
            {"supplier": ConradInvoiceParser.supplier, "document_type": "invoice", "order_numbers": ["1000000001"]},
            {"supplier": ConradInvoiceParser.supplier, "document_type": "order_confirmation", "order_numbers": ["1000000001"]}]),
         "CONRAD_CONFIRMATION_HAS_INVOICE"),
        (lambda: ReicheltInvoiceParser().parse_pages([{"text": "Irgendwer GmbH\nDatum: 01.01.2030", "words": []}]),
         "REICHELT_NOT_REICHELT"),
        (lambda: ReicheltInvoiceParser().parse_pages(
            [{"text": "reichelt elektronik GmbH & Co. KG\nRechnung (I-1)", "words": []}]), "REICHELT_UNSUPPORTED_DOCUMENT_TYPE"),
    ],
)
def test_error_codes(call, code):
    with pytest.raises(ParserError) as caught:
        call()
    assert caught.value.code == code


def test_reichelt_vat_and_currency_codes():
    pages = _synthetic_pages()
    pages[0]["text"] = pages[0]["text"].replace("(11,34 € netto)", "(10,00 € netto)")
    with pytest.raises(ParserError) as caught:
        ReicheltInvoiceParser().parse_pages(pages)
    assert caught.value.code == "REICHELT_UNSUPPORTED_VAT"

    pages = _synthetic_pages()
    next(w for w in pages[0]["words"] if w["text"] == "€")["text"] = "CHF"
    with pytest.raises(ParserError) as caught:
        ReicheltInvoiceParser().parse_pages(pages)
    assert caught.value.code == "REICHELT_FOREIGN_CURRENCY"


def test_warning_codes_follow_the_warnings():
    clean = parse(discount_doc())
    assert clean["warning_codes"] == []
    both = parse(discount_doc(endbetrag="91,22"))
    assert both["warning_codes"] == ["CONRAD_CHECK_A", "CONRAD_CHECK_B"]
    assert len(both["warning_codes"]) == len(both["warnings"])
    assert parse(discount_doc(legend=False))["warning_codes"] == ["CONRAD_CHECK_E"]
    assert ReicheltInvoiceParser().parse_pages(_synthetic_pages())["warning_codes"] == []
