"""Conrad layout detection, layout B and the self checks a to e.

Ported from <old-app-repo> parts/tests_conrad_layouts.py (LayoutDetectionTests, LayoutBTests, SelfCheckTests).
The old fixtures reused article numbers, descriptions and dates of real invoices; here every document number,
article number, description and date is synthetic. Amounts are kept, because the checks depend on them.
"""

import re
from decimal import Decimal

import pytest

import conrad_fixtures as fx
from partdb_invoice_import.parsers.conrad import ConradInvoiceParser
from test_conrad_layout_a import LAYOUT_A_TEXT


def parse(pdf: bytes, name: str = "beleg.pdf") -> dict:
    return ConradInvoiceParser().parse_pdf(pdf, filename=name)


def checks_failed(parsed: dict) -> list[str]:
    return sorted(re.search(r"Prüfung (\w)", warning).group(1) for warning in parsed["warnings"])


def discount_doc(**override):
    """Three lines, a discount and a note row; one tax class with 19%."""
    values = {
        "invoice_no": "9700000001",
        "date": "04.01.2030",
        "endbetrag": "91,21",
        "line_totals": ("9,99", "9,99", "79,00"),
        "printed_units": ("9,99", "9,99", "79,00"),
        "discount": "-7,77",
        "netto": ("76,65", "19,0", "19", "14,56"),
        "legend": True,
    }
    values.update(override)
    rows = [
        fx.note("Ihr Vorteilscode wurde erfolgreich eingelöst."),
        fx.item("1000201", "TESTARTIKEL EINS LÖTSTATION", "19", "1", values["printed_units"][0], values["line_totals"][0]),
        fx.item("1000202", "TESTARTIKEL ZWEI TASCHE FÜR GERÄT", "19", "1", values["printed_units"][1], values["line_totals"][1]),
        fx.item("1000203", "Testartikel drei Labornetzteil", "19", "1", values["printed_units"][2], values["line_totals"][2]),
        fx.discount("Sonderrabatt", values["discount"]),
        fx.netto(*values["netto"][:1], values["netto"][1], values["netto"][2], values["netto"][3]),
    ]
    if values["legend"]:
        rows.append(fx.legend("19", "19"))
    return fx.make_layout_b_pdf(values["invoice_no"], values["date"], [rows], values["endbetrag"])


def split_doc_2of2(invoice_no="9700000002"):
    rows = [
        fx.item("1000301", "Testwerkzeug Abisolierzange Typ X", "16", "4", "10,71", "42,84"),
        fx.item("1000302", "4POL TESTSTECKVERBINDER (12345-", "16", "5", "2,35", "11,75"),
        fx.item("900001", "TESTKONTAKT 0,2 - 0,5", "16", "32", "0,07", "2,18"),
        fx.info_heading(),
        fx.info_item("900001", "TESTKONTAKT 0,2 - 0,5", "68"),
        fx.netto("48,94", "16,0", "16", "7,83"),
        fx.legend("16", "16"),
    ]
    return fx.make_layout_b_pdf(invoice_no, "05.01.2030", [rows], "56,77", partial="2/2")


def split_doc_1of2(invoice_no="9700000003"):
    rows = [
        fx.item("900001", "TESTKONTAKT 0,2 - 0,5", "16", "68", "0,07", "4,64"),
        fx.netto("4,00", "16,0", "16", "0,64"),
        fx.legend("16", "16"),
    ]
    return fx.make_layout_b_pdf(invoice_no, "05.01.2030", [rows], "4,64", partial="1/2")


# --------------------------------------------------------------------------- layout detection


def test_layout_a_and_b_are_detected():
    assert ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT)["layout"] == "A"
    assert parse(split_doc_1of2())["layout"] == "B"


def test_unknown_layout_lists_found_and_missing_markers():
    text = "Rechnung\nRechnungs-Nr. 1\nRechnungs-/Leistungsdatum 01.01.2030\nPos. Art.-Nr. Artikelbezeichnung\n"
    with pytest.raises(ValueError) as caught:
        ConradInvoiceParser().parse_invoice_text(text)
    message = str(caught.value)
    assert "Unbekanntes Conrad-Layout" in message
    assert "Layout A: gefunden: Art.-Nr.; fehlend: Summe Nettowert" in message
    assert "Layout B: gefunden: nichts; fehlend: Bestell-Nr., NETTO-Summenzeile" in message


def test_title_other_than_rechnung_is_unsupported():
    rows = [fx.item("1000201", "Testartikel", "19", "1", "1,19", "1,19"), fx.netto("1,00", "19,0", "19", "0,19"), fx.legend("19", "19")]
    pdf = fx.make_layout_b_pdf("9700000009", "06.01.2030", [rows], "1,19", title="Gutschrift")
    with pytest.raises(ValueError, match="Nicht unterstützter Belegtyp bei Conrad: Gutschrift"):
        parse(pdf)
    with pytest.raises(ValueError, match="Nicht unterstützter Belegtyp"):
        ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT.replace("Rechnung\n", "Lieferschein\n", 1))


# --------------------------------------------------------------------------- layout B


def test_rows_with_offset_numbers_discount_notes_and_header():
    parsed = parse(discount_doc())
    assert parsed["invoice_no"] == "9700000001"
    assert parsed["invoice_date"].isoformat() == "2030-01-04"
    assert parsed["warnings"] == []
    assert [(l["position"], l["supplier_part_no"], l["quantity"], l["line_total_gross"]) for l in parsed["lines"]] == [
        ("1", "1000201", 1, Decimal("9.99")),
        ("2", "1000202", 1, Decimal("9.99")),
        ("3", "1000203", 1, Decimal("79.00")),
    ]
    assert parsed["discount_total"] == Decimal("-7.77")
    assert parsed["gross_total"] == Decimal("91.21")
    assert parsed["net_total"] == Decimal("76.65")
    assert "Ihr Vorteilscode wurde erfolgreich eingelöst." in parsed["notes"]
    assert parsed["lines"][2]["unit_price"] == Decimal("66.3866")  # 79,00 / 1,19


def test_descriptions_stay_as_printed_and_customer_number_is_not_kept():
    parsed = parse(split_doc_2of2())
    assert parsed["lines"][1]["description"] == "4POL TESTSTECKVERBINDER (12345-"
    assert "10000001" not in repr(parsed)


def test_split_delivery_info_block_is_a_note_and_never_a_line():
    parsed = parse(split_doc_2of2())
    assert [l["supplier_part_no"] for l in parsed["lines"]] == ["1000301", "1000302", "900001"]
    assert sum(l["quantity"] for l in parsed["lines"]) == 41
    assert "separat geliefert: 68 × 900001" in parsed["notes"]
    assert "Teillieferung 2/2" in parsed["notes"]
    assert parsed["warnings"] == []
    assert parsed["gross_total"] == Decimal("56.77")


def test_rate_comes_from_legend_16_percent_and_unit_price_is_derived_from_total():
    parsed = parse(split_doc_2of2())
    assert all(l["vat_rate"] == Decimal("16") for l in parsed["lines"])
    pins = parsed["lines"][2]
    assert pins["printed_unit_price_gross"] == Decimal("0.07")
    assert pins["gross_unit_price"] == Decimal("0.0681")  # 2,18 / 32
    assert pins["unit_price"] == Decimal("0.0587")
    assert parsed["lines"][0]["unit_price"] == Decimal("9.2328")  # 10,71 / 1,16


def test_two_tax_classes():
    rows = [
        fx.item("1000001", "Artikel mit 16 Prozent", "16", "2", "5,80", "11,60"),
        fx.item("1000002", "Artikel mit 5 Prozent", "17", "1", "10,50", "10,50"),
        fx.netto("10,00", "16,0", "16", "1,60"),
        fx.netto("10,00", "5,0", "17", "0,50"),
        fx.legend("16", "16"),
        fx.legend("17", "5"),
    ]
    parsed = parse(fx.make_layout_b_pdf("9700000010", "07.01.2030", [rows], "22,10"))
    assert parsed["warnings"] == []
    assert [l["vat_rate"] for l in parsed["lines"]] == [Decimal("16"), Decimal("5")]
    assert parsed["lines"][0]["unit_price"] == Decimal("5.0000")
    assert parsed["lines"][1]["unit_price"] == Decimal("10.0000")
    assert parsed["net_total"] == Decimal("20.00")


def test_multi_page_document_totals_on_last_page():
    page_one = [
        fx.item("1000001", "Erster Artikel", "16", "1", "1,16", "1,16"),
        fx.item("1000002", "Zweiter Artikel", "16", "2", "1,16", "2,32"),
    ]
    page_two = [
        fx.item("1000003", "Dritter Artikel", "16", "3", "1,16", "3,48"),
        fx.netto("6,00", "16,0", "16", "0,96"),
        fx.legend("16", "16"),
    ]
    parsed = parse(fx.make_layout_b_pdf("9700000011", "07.01.2030", [page_one, page_two], "6,96"))
    assert parsed["warnings"] == []
    assert [(l["position"], l["supplier_part_no"]) for l in parsed["lines"]] == [("1", "1000001"), ("2", "1000002"), ("3", "1000003")]
    assert parsed["gross_total"] == Decimal("6.96")


def test_bank_block_is_ignored():
    assert "IBAN" not in repr(parse(discount_doc())["notes"])


# --------------------------------------------------------------------------- self checks a to e


def assert_only(parsed, letter):
    assert checks_failed(parsed) == [letter], parsed["warnings"]
    assert "9700000001" in parsed["warnings"][0]
    assert "beleg.pdf" in parsed["warnings"][0]


def test_untampered_document_has_no_warnings():
    assert parse(discount_doc())["warnings"] == []


def test_check_a_line_total_sum():
    assert_only(parse(discount_doc(line_totals=("10,00", "9,99", "79,00"), printed_units=("10,00", "9,99", "79,00"))), "a")


def test_check_b_net_plus_vat():
    assert_only(parse(discount_doc(netto=("76,66", "19,0", "19", "14,56"))), "b")


def test_check_c_net_times_rate():
    assert_only(parse(discount_doc(netto=("76,63", "19,0", "19", "14,58"))), "c")


def test_check_d_printed_unit_price():
    assert_only(parse(discount_doc(printed_units=("9,89", "9,99", "79,00"))), "d")


def test_check_e_tax_class_missing_in_legend():
    assert_only(parse(discount_doc(legend=False)), "e")


def test_wrong_endbetrag_fails_a_and_b():
    assert checks_failed(parse(discount_doc(endbetrag="91,22"))) == ["a", "b"]
