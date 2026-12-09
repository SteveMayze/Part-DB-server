"""Mouser invoice parser (PI5, ADR 0016), on synthetic invoices from mouser_fixtures."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

import mouser_fixtures as mx
from partdb_invoice_import.csv_export import rows_for_document
from partdb_invoice_import.mapping import load_mapping
from partdb_invoice_import.parsers import detect_parser_from_text
from partdb_invoice_import.parsers.errors import ParserError
from partdb_invoice_import.parsers.mouser import MouserInvoiceParser


def parse(raw):
    return MouserInvoiceParser().parse_pdf(raw, filename="m.pdf")


def test_m2_lines_mpn_description_and_totals():
    result = parse(mx.make_invoice_pdf(mx.standard_lines()))
    assert result["supplier"] == "Mouser" and result["layout"] == "M2" and result["price_basis"] == "net"
    assert result["invoice_no"] == "80000001" and result["invoice_date"] == date(2030, 1, 15)
    assert result["warnings"] == []
    cap, res, drv = result["lines"]
    assert (cap["position"], cap["supplier_part_no"], cap["mf_part_no"]) == ("1", "999-EXCAP0805", "EXCAP0805X7R104K")
    assert (cap["quantity"], cap["unit_price"], cap["line_total_net"]) == (100, Decimal("0.021"), Decimal("2.10"))
    assert res["mf_part_no"] == "EXRES0603-10KR"  # "<customer reference> / <MPN>"
    assert drv["description"] == "Example Semi 2x2mm White LED Driv / LED-Beleuchtungstreiber"  # "&nbs" cut away
    assert drv["supplier_category"] == "LED-Beleuchtungstreiber"
    assert result["net_total"] == Decimal("2.10") + Decimal("0.60") + Decimal("2.47") + Decimal("20.00")
    assert result["notes"] == ["Fracht 20.00 (Kosten, kein Teil)."]


def test_m1_layout_with_prepaid_on_the_label_row():
    result = parse(mx.make_invoice_pdf(mx.standard_lines(), layout="M1", freight="0.00"))
    assert result["layout"] == "M1" and result["warnings"] == [] and len(result["lines"]) == 3
    assert result["notes"] == []


def test_items_over_two_pages_and_thousands():
    lines = mx.standard_lines() + [mx.line("999-EXBIG", "EXBIG-1", "Example Corp Big", "Kondensator", 1000, "1.500")]
    result = parse(mx.make_invoice_pdf(lines, per_page=2))
    assert [l["position"] for l in result["lines"]] == ["1", "2", "3", "4"]
    assert result["lines"][3]["quantity"] == 1000 and result["lines"][3]["line_total_net"] == Decimal("1500.00")
    assert result["warnings"] == []


def test_handling_and_tariff_are_charges():
    result = parse(mx.make_invoice_pdf(mx.standard_lines(), handling="5.00", tariff="1.25"))
    assert result["warnings"] == []
    assert result["notes"] == ["Bearbeitung 5.00, Fracht 20.00, Zolltarif 1.25 (Kosten, kein Teil)."]
    assert result["charges_total"] == Decimal("26.25")


def test_pending_is_a_note_and_nothing_shipped_is_skipped():
    lines = mx.standard_lines()
    lines[0] = mx.line("999-EXCAP0805", "EXCAP0805X7R104K", "Example Corp cap", "Kondensator", 80, "0.021", pending=20)
    lines.append(mx.line("999-EXNONE", "EXNONE-1", "Example Corp none", "Kondensator", 0, "0.500", pending=5))
    result = parse(mx.make_invoice_pdf(lines))
    assert result["warnings"] == []
    assert [l["supplier_part_no"] for l in result["lines"]] == ["999-EXCAP0805", "999-EXRES0603", "999-EXLEDDRV"]
    assert result["lines"][0]["quantity"] == 80
    assert any("20 Stück ausstehend" in n for n in result["notes"])
    assert any("Zeile 4 (999-EXNONE) nicht geliefert" in n for n in result["notes"])


def test_checks_a_b_c():
    result = parse(mx.make_invoice_pdf(mx.standard_lines(), merchandise="9.99"))
    assert "MOUSER_CHECK_A" in result["warning_codes"]
    lines = mx.standard_lines()
    lines[0]["amount"] = "2.20"
    assert "MOUSER_CHECK_B" in parse(mx.make_invoice_pdf(lines))["warning_codes"]
    assert parse(mx.make_invoice_pdf(mx.standard_lines(), prepaid="1.00"))["warning_codes"] == ["MOUSER_CHECK_C"]


def test_vat_2020_window():
    assert parse(mx.make_invoice_pdf(mx.standard_lines(), vat_rate=16, date="15-AUG-20"))["warnings"] == []
    with pytest.raises(ParserError) as exc:
        parse(mx.make_invoice_pdf(mx.standard_lines(), vat_rate=16, date="15-JAN-30"))
    assert exc.value.code == "MOUSER_UNSUPPORTED_VAT"


@pytest.mark.parametrize("kwargs, code", [
    ({"title": "Auftragsbestätigung"}, "MOUSER_UNSUPPORTED_DOCUMENT_TYPE"),
    ({"currency": "USD"}, "MOUSER_FOREIGN_CURRENCY"),
    ({"date": "15-XYZ-30"}, "FORMAT_INVALID_DATE"),
    ({"invoice_no": "12"}, "MOUSER_NO_DOCUMENT_NUMBER"),
])
def test_refusals(kwargs, code):
    with pytest.raises(ParserError) as exc:
        parse(mx.make_invoice_pdf(mx.standard_lines(), **kwargs))
    assert exc.value.code == code


def test_no_lines_and_missing_mpn_row():
    with pytest.raises(ParserError) as exc:
        parse(mx.make_invoice_pdf([]))
    assert exc.value.code == "MOUSER_NO_LINES"
    lines = mx.standard_lines()
    lines[0]["mpn"] = ""  # "Herstellerteilenr.: " with nothing after it
    with pytest.raises(ParserError) as exc:
        parse(mx.make_invoice_pdf(lines))
    assert exc.value.code == "MOUSER_LINE_UNREADABLE"


def test_detection():
    import pdfplumber, io
    with pdfplumber.open(io.BytesIO(mx.make_invoice_pdf(mx.standard_lines()))) as pdf:
        text = pdf.pages[0].extract_text()
    assert detect_parser_from_text(text).supplier == "Mouser"


def test_supplier_categories_come_first_and_per_supplier():
    mapping = load_mapping()
    rows = rows_for_document(parse(mx.make_invoice_pdf(mx.standard_lines())), mapping)
    assert [r.category for r in rows] == ["Passive->Capacitors", "Passive->Resistors", "Semiconductors->ICs"]
    assert [r.position for r in rows] == ["1", "2", "3"]
    assert mapping.supplier_category("Mouser", "LED-Beleuchtungstreiber") == "Semiconductors->ICs"  # not LEDs
    assert mapping.supplier_category("Mouser", "Zigbee-Module") == ""
    assert mapping.supplier_category("DigiKey", "Kondensator") == ""  # only the supplier's own list


def test_supplier_categories_override_replaces_and_invalid(tmp_path):
    local = tmp_path / "map.yaml"
    local.write_text("supplier_categories:\n  Mouser:\n    Module: Modules\n", encoding="utf-8")
    mapping = load_mapping(local)
    assert mapping.supplier_category("Mouser", "Zigbee-Module") == "Modules"
    assert mapping.supplier_category("Mouser", "Kondensator") == ""  # the default list is replaced
    local.write_text("supplier_categories:\n  Mouser: [Kondensator]\n", encoding="utf-8")
    with pytest.raises(ParserError) as exc:
        load_mapping(local)
    assert exc.value.code == "MAPPING_INVALID"


def test_credit_memo_with_an_invoice_title_is_refused():
    import io
    import pdfplumber
    with pdfplumber.open(io.BytesIO(mx.make_invoice_pdf(mx.standard_lines()))) as pdf:
        text = pdf.pages[0].extract_text()
    title, rest = text.split("\n", 1)
    with pytest.raises(ParserError) as exc:
        MouserInvoiceParser().parse_pages([{"text": f"{title}\nCredit Memo / Gutschrift\n{rest}"}])
    assert exc.value.code == "MOUSER_UNSUPPORTED_DOCUMENT_TYPE"
    assert MouserInvoiceParser().parse_pages([{"text": text}])["warnings"] == []
