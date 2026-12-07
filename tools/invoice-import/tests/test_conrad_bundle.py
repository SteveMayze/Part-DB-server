"""Conrad PDFs that hold a delivery note, a customer-card page and the invoice (found on real samples in PI2)."""

import pytest

import conrad_fixtures as cx
from partdb_invoice_import.parsers.conrad import ConradInvoiceParser
from test_conrad_layout_a import LAYOUT_A_TEXT

INVOICE_LINES = LAYOUT_A_TEXT.splitlines()[1:]  # without the title "Rechnung"
DELIVERY_NOTE = ("Lieferschein", ["Lieferschein-Nr. 0000000001", "Art.-Nr. Bezeichnung Menge", "100001 Testteil 2"])
CUSTOMER_CARD = ("Kundenkarte", ["Ihre Kundenkarte", "Punkte: 0"])


@pytest.fixture
def parser():
    return ConradInvoiceParser()


def _parse(parser, pages):
    return parser.parse_pdf(cx.make_bundle_pdf(pages), filename="bundle.pdf")


def test_bundle_reads_the_invoice_page_only(parser):
    single = parser.parse_pdf(cx.make_layout_a_pdf(INVOICE_LINES), filename="invoice.pdf")
    bundle = _parse(parser, [DELIVERY_NOTE, CUSTOMER_CARD, ("Rechnung", INVOICE_LINES)])

    assert bundle["warnings"] == []
    assert bundle["invoice_no"] == single["invoice_no"]
    assert [(l["supplier_part_no"], l["quantity"]) for l in bundle["lines"]] == \
        [(l["supplier_part_no"], l["quantity"]) for l in single["lines"]]
    assert bundle["gross_total"] == single["gross_total"]
    assert any("Sammel-PDF (Lieferschein" in n and "Seite 3 von 3" in n for n in bundle["notes"])


def test_delivery_note_alone_is_refused(parser):
    with pytest.raises(ValueError) as exc:
        _parse(parser, [DELIVERY_NOTE])
    assert exc.value.code == "CONRAD_UNSUPPORTED_DOCUMENT_TYPE"


def test_bundle_with_two_invoices_is_refused(parser):
    with pytest.raises(ValueError) as exc:
        _parse(parser, [DELIVERY_NOTE, ("Rechnung", INVOICE_LINES), ("Rechnung", INVOICE_LINES)])
    assert exc.value.code == "CONRAD_UNSUPPORTED_DOCUMENT_TYPE"


def test_bundle_must_start_with_a_delivery_note(parser):
    with pytest.raises(ValueError) as exc:
        _parse(parser, [("Angebot", ["Angebot-Nr. 1"]), ("Rechnung", INVOICE_LINES)])
    assert exc.value.code == "CONRAD_UNSUPPORTED_DOCUMENT_TYPE"
