"""DigiKey invoice parser (phase PI3, ADR 0014). Synthetic invoices only (digikey_fixtures.py)."""

from datetime import date
from decimal import Decimal

import pytest

import digikey_fixtures as dx
from partdb_invoice_import.parsers import detect_parser_from_text
from partdb_invoice_import.parsers.digikey import DigiKeyInvoiceParser
from partdb_invoice_import.parsers.errors import ParserError


def parse(pdf: bytes) -> dict:
    return DigiKeyInvoiceParser().parse_pdf(pdf, "test.pdf")


def without_mfg(lines):
    for item in lines:
        item["mfg"] = None
    return lines


def codes(error):
    return error.value.code


# --------------------------------------------------------------------------- the three layouts


def test_d3_reads_header_lines_mpn_and_manufacturer():
    result = parse(dx.make_invoice_pdf(dx.standard_lines(), layout="D3"))
    assert result["supplier"] == "DigiKey"
    assert result["layout"] == "D3"
    assert result["document_type"] == "invoice"
    assert result["invoice_no"] == "10000001"
    assert result["invoice_date"] == date(2030, 1, 15)
    assert result["price_basis"] == "net"
    assert result["warnings"] == [] and result["notes"] == []
    first = result["lines"][0]
    assert first["supplier_part_no"] == "TST-0001-1-ND"
    assert first["description"] == "RES SMD 10K OHM 1% 1/8W 0805"
    assert first["quantity"] == 100
    assert first["unit_price"] == Decimal("0.01350")  # printed ".01350"
    assert first["mf_part_no"] == "RX0805-10K"
    assert first["manufacturer"] == "Example Resistors"  # "(VA)" removed
    assert [line["quantity"] for line in result["lines"]] == [100, 50, 2, 5]
    assert result["net_total"] == Decimal("8.20")
    assert result["gross_total"] == Decimal("9.76")


def test_d2_has_no_mpn_and_ignores_the_customer_reference_row():
    result = parse(dx.make_invoice_pdf(without_mfg(dx.standard_lines()), layout="D2"))
    assert result["layout"] == "D2"
    assert [line["mf_part_no"] for line in result["lines"]] == ["", "", "", ""]
    assert result["lines"][1]["description"] == "CAP CER 100NF 50V X7R 0603"
    assert result["warnings"] == []


def test_d1_splits_the_shipped_quantity_from_the_part_number():
    result = parse(dx.make_invoice_pdf(without_mfg(dx.standard_lines()), layout="D1"))
    assert result["layout"] == "D1"
    assert [(line["supplier_part_no"], line["quantity"]) for line in result["lines"]] == [
        ("TST-0001-1-ND", 100), ("TST-0002-1-ND", 50), ("TST-0003-ND", 2), ("TST-0004-ND", 5)]
    assert result["lines"][2]["description"] == "IC MCU 8BIT 8KB FLASH 20SOIC"
    assert result["invoice_date"] == date(2030, 1, 15)
    assert result["warnings"] == []


def test_d1_backorder_is_taken_out_of_the_shipped_quantity():
    lines = [dx.line("TST-0005-ND", "TEST PART WITH BACKORDER", 6, "0.50000", backorder=4)]
    result = parse(dx.make_invoice_pdf(lines, layout="D1"))
    assert result["lines"][0]["supplier_part_no"] == "TST-0005-ND"
    assert result["lines"][0]["quantity"] == 6


def test_d1_tracking_line_printed_over_an_item_row_is_removed():
    lines = without_mfg(dx.standard_lines())
    result = parse(dx.make_invoice_pdf(lines, layout="D1", overprint_line=2))
    assert result["lines"][1]["supplier_part_no"] == "TST-0002-1-ND"
    assert len(result["lines"]) == 4 and result["warnings"] == []


def test_star_footnote_mark_is_not_part_of_the_part_number():
    lines = without_mfg(dx.standard_lines())
    lines[2]["star"] = True
    for layout in ("D1", "D2"):
        assert parse(dx.make_invoice_pdf(lines, layout=layout))["lines"][2]["supplier_part_no"] == "TST-0003-ND"


# --------------------------------------------------------------------------- charges, cancelled lines and checks


def test_shipping_is_a_charge_not_a_part():
    lines = without_mfg(dx.standard_lines())
    result = parse(dx.make_invoice_pdf(lines, layout="D1", charges=[("Versandkosten", "18.00")]))
    assert len(result["lines"]) == 4
    assert result["charges_total"] == Decimal("18.00")
    assert result["net_total"] == Decimal("26.20")
    assert result["warnings"] == []
    assert result["notes"] == ["Versandkosten 18.00 (Kosten, kein Teil)."]


def test_cancelled_line_is_skipped_with_a_note():
    lines = dx.standard_lines() + [dx.line("TST-0009-ND", "CANCELLED TEST PART", 0, "1.00000", cancelled=3,
                                           mfg="Example / X-9")]
    result = parse(dx.make_invoice_pdf(lines, layout="D3"))
    assert [line["supplier_part_no"] for line in result["lines"]] == [
        "TST-0001-1-ND", "TST-0002-1-ND", "TST-0003-ND", "TST-0004-ND"]
    assert result["notes"] == ["1 Zeile(n) ohne Versandmenge (storniert oder im Rückstand) übersprungen."]
    assert result["warnings"] == []


def test_check_a_lines_do_not_add_up_to_the_subtotal():
    result = parse(dx.make_invoice_pdf(dx.standard_lines(), layout="D3", subtotal="8.30"))
    assert "DIGIKEY_CHECK_A" in result["warning_codes"]


def test_check_b_quantity_times_unit_price():
    lines = dx.standard_lines()
    lines[0]["amount"] = "1.45"  # 100 x .01350 = 1.35
    result = parse(dx.make_invoice_pdf(lines, layout="D3"))
    assert result["warning_codes"] == ["DIGIKEY_CHECK_B"]


def test_check_c_subtotal_plus_vat_is_the_total():
    result = parse(dx.make_invoice_pdf(dx.standard_lines(), layout="D3", total="99.99"))
    assert result["warning_codes"] == ["DIGIKEY_CHECK_C"]


def test_vat_2020_is_accepted_only_from_july_to_december():
    result = parse(dx.make_invoice_pdf(dx.standard_lines(), layout="D3", date="15-AUG-2020", vat_rate="16.00"))
    assert result["notes"] == ["MwSt-Satz 16% (befristete Senkung Juli bis Dezember 2020)."]
    assert result["warnings"] == []
    for outside in ("30-JUN-2020", "01-JAN-2021"):
        with pytest.raises(ParserError) as error:
            parse(dx.make_invoice_pdf(dx.standard_lines(), layout="D3", date=outside, vat_rate="16.00"))
        assert codes(error) == "DIGIKEY_UNSUPPORTED_VAT"


# --------------------------------------------------------------------------- documents that are refused


def test_order_confirmation_is_refused():
    with pytest.raises(ParserError) as error:
        parse(dx.make_invoice_pdf(dx.standard_lines(), title="Auftragsbestätigung"))
    assert codes(error) == "DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE"


def test_free_redelivery_of_missing_parts_is_refused():
    note = ("THIS IS A CORRECTION FROM SAL00000000, INV00000000. WE HAVE SHIPPED PARTS MISSING FROM YOUR ORDER. "
            "NO PAYMENT IS DUE.")
    with pytest.raises(ParserError) as error:
        parse(dx.make_invoice_pdf(dx.standard_lines(), note=note))
    assert codes(error) == "DIGIKEY_CORRECTION_SHIPMENT"


def test_credit_note_is_refused():
    with pytest.raises(ParserError) as error:
        parse(dx.make_invoice_pdf(dx.standard_lines(), note="Gutschrift zu Rechnung 10000000"))
    assert codes(error) == "DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE"


def test_foreign_currency_is_refused():
    with pytest.raises(ParserError) as error:
        parse(dx.make_invoice_pdf(dx.standard_lines(), currency="USD"))
    assert codes(error) == "DIGIKEY_FOREIGN_CURRENCY"


def test_detection_through_the_registry():
    assert detect_parser_from_text("Digi-Key Electronics\nRechnungsnr. 10000001").supplier == "DigiKey"
    assert DigiKeyInvoiceParser.detect_supplier("Conrad Electronic SE") is None


# --------------------------------------------------------------------------- categories from the description's start


def test_description_prefixes_whole_words_longest_first():
    from partdb_invoice_import.mapping import load_mapping

    mapping = load_mapping()
    assert mapping.category("", "RES SMD 10K OHM 1% 1/8W 0805") == "Passive->Resistors"
    assert mapping.category("", "CONN HEADER VERT 10POS 2.54MM") == "Connectors->Pin headers"
    assert mapping.category("", "CONN USB MICRO B RCPT") == "Connectors->Other"
    assert mapping.category("", "SWITCH TACTILE SPST-NO 0.05A 12V") == "Electromechanical->Push buttons"
    assert mapping.category("", "TRANSLATOR 2BIT OPEN DRAIN") == "Unsorted"  # "TRANS" only as a whole word
    assert mapping.category("", "ICY BOX 4-PORT HUB") == "Unsorted"  # "IC" only as a whole word
    assert mapping.category("", "IC MCU 8BIT 8KB FLASH 20SOIC") == "Semiconductors->ICs"  # owner, PI4
    assert mapping.category("Widerstand", "CAP CER 100NF") == "Passive->Resistors"  # a known part type still wins


def test_description_prefixes_can_be_overridden(tmp_path):
    from partdb_invoice_import.mapping import load_mapping

    override = tmp_path / "map.yaml"
    override.write_text("description_prefixes:\n  IC: Semiconductors->Integrated circuits\n", encoding="utf-8")
    mapping = load_mapping(override)
    assert mapping.category("", "IC MCU 8BIT 8KB FLASH 20SOIC") == "Semiconductors->Integrated circuits"
    assert mapping.category("", "RES SMD 10K OHM") == "Passive->Resistors"
