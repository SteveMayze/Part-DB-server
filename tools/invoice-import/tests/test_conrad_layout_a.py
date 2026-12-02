"""Conrad layout A (text based). Ported from <old-app-repo> parts/tests_conrad.py (ConradGrossBasisTests).

All document numbers, article numbers and dates are synthetic.
"""

from decimal import Decimal

from partdb_invoice_import.parsers.conrad import ConradInvoiceParser

LAYOUT_A_TEXT = """Rechnung
Rechnungs-/Leistungsdatum 03.01.2030
Rechnungs-Nr. 9700000001
Pos. Art.-Nr. Artikelbezeichnung
Menge StK Einzelpreis Gesamtpreis
10 1000101 IC HEX SCHMITT-TRIGGER TESTTYP SOIC-14 50 19 0,11 5,50
20 1000102 Buchsenleiste 1x6 pol Testmuster Preis / 1.000 ST 40 19 147,50 5,90
Summe Nettowert 9,58
USt. 19,0 % aus 9,58 1,82
StK 19: 19% Umsatzsteuer
Summe Bruttowert 11,40
Endbetrag 11,40EUR
"""


def test_price_basis_is_gross_and_net_is_derived_per_line_vat():
    parsed = ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT)
    assert parsed["price_basis"] == "gross"
    assert parsed["gross_total"] == Decimal("11.40")
    assert parsed["net_total"] == Decimal("9.58")
    assert parsed["warning"] == ""
    first, second = parsed["lines"]
    assert first["gross_unit_price"] == Decimal("0.1100")
    assert first["unit_price"] == Decimal("0.0924")  # 0,11 / 1,19
    assert first["vat_rate"] == Decimal("19")
    # price per 1,000 pieces: the unit price comes from total / quantity, not from the printed price
    assert second["gross_unit_price"] == Decimal("0.1475")
    assert second["printed_unit_price_gross"] == Decimal("147.50")
    assert second["line_total_gross"] == Decimal("5.90")


def test_check_compares_line_totals_with_gross_total_not_net():
    # The line totals (11,40) match the gross total, not the net value (9,58).
    assert ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT)["warnings"] == []
    tampered = LAYOUT_A_TEXT.replace("Endbetrag 11,40EUR", "Endbetrag 11,41EUR")
    parsed = ConradInvoiceParser().parse_invoice_text(tampered)
    assert all("9700000001" in warning for warning in parsed["warnings"])
    assert "Prüfung a" in parsed["warnings"][0]


def test_unknown_tax_class_is_a_visible_warning():
    broken = LAYOUT_A_TEXT.replace("StK 19: 19% Umsatzsteuer\n", "")
    parsed = ConradInvoiceParser().parse_invoice_text(broken)
    assert any("Prüfung e" in warning and "9700000001" in warning for warning in parsed["warnings"])
