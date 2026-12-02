"""Shipping charges on Conrad invoices (fix found in phase I1 on a real invoice).

A flat shipping charge ("Versandkostenpauschale 4,95") is part of the final amount and of the tax block, but it is
not an article line. Check a must count it; before the fix the invoice got a false "Prüfung a" warning.
All values are synthetic.
"""

from decimal import Decimal

import conrad_fixtures as fx
from partdb_invoice_import.parsers.conrad import ConradInvoiceParser
from test_conrad_layout_a import LAYOUT_A_TEXT
from test_conrad_layouts import parse

# 11,40 articles + 4,95 shipping = 16,35; net 9,58 + 4,16 = 13,74; VAT 19 % = 2,61
LAYOUT_A_WITH_SHIPPING = (
    LAYOUT_A_TEXT.replace("Summe Nettowert 9,58", "Versandkostenpauschale 4,95\nSumme Nettowert 13,74")
    .replace("USt. 19,0 % aus 9,58 1,82", "USt. 19,0 % aus 13,74 2,61")
    .replace("Summe Bruttowert 11,40", "Summe Bruttowert 16,35")
    .replace("Endbetrag 11,40EUR", "Endbetrag 16,35EUR")
)


def test_layout_a_shipping_charge_is_counted_in_check_a():
    parsed = ConradInvoiceParser().parse_invoice_text(LAYOUT_A_WITH_SHIPPING)
    assert parsed["warnings"] == []
    assert parsed["charges_total"] == Decimal("4.95")
    assert parsed["gross_total"] == Decimal("16.35")
    assert len(parsed["lines"]) == 2  # the charge is not a part
    assert "Versandkostenpauschale 4,95" in parsed["notes"]  # still visible as before


def test_layout_a_wrong_total_with_shipping_still_fails_check_a():
    tampered = LAYOUT_A_WITH_SHIPPING.replace("Endbetrag 16,35EUR", "Endbetrag 16,36EUR")
    parsed = ConradInvoiceParser().parse_invoice_text(tampered)
    assert "CONRAD_CHECK_A" in parsed["warning_codes"]


def test_layout_a_without_shipping_has_zero_charges():
    assert ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT)["charges_total"] == Decimal("0.00")


def _layout_b_with_shipping(endbetrag="96,16"):
    # 91,21 (discount document) + 4,95 = 96,16; net 76,65 + 4,16 = 80,81; VAT 14,56 + 0,79 = 15,35
    rows = [
        fx.item("1000201", "TESTARTIKEL EINS LÖTSTATION", "19", "1", "9,99", "9,99"),
        fx.item("1000202", "TESTARTIKEL ZWEI TASCHE FÜR GERÄT", "19", "1", "9,99", "9,99"),
        fx.item("1000203", "Testartikel drei Labornetzteil", "19", "1", "79,00", "79,00"),
        fx.discount("Sonderrabatt", "-7,77"),
        fx.discount("Versandkostenpauschale", "4,95"),
        fx.netto("80,81", "19,0", "19", "15,35"),
        fx.legend("19", "19"),
    ]
    return fx.make_layout_b_pdf("9700000012", "09.01.2030", [rows], endbetrag)


def test_layout_b_shipping_charge_is_counted_in_check_a():
    parsed = parse(_layout_b_with_shipping())
    assert parsed["warnings"] == []
    assert parsed["charges_total"] == Decimal("4.95")
    assert parsed["discount_total"] == Decimal("-7.77")
    assert [l["supplier_part_no"] for l in parsed["lines"]] == ["1000201", "1000202", "1000203"]


def test_layout_b_wrong_total_with_shipping_fails_a_and_b():
    assert parse(_layout_b_with_shipping("96,17"))["warning_codes"] == ["CONRAD_CHECK_A", "CONRAD_CHECK_B"]
