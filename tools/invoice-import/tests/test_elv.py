"""ELV invoice parser and the skip list (phase PI4, ADR 0015). Synthetic invoices only (elv_fixtures.py)."""

from datetime import date
from decimal import Decimal

import pytest

import elv_fixtures as ex
from partdb_invoice_import.cli import main
from partdb_invoice_import.csv_export import apply_skip_list
from partdb_invoice_import.mapping import load_mapping
from partdb_invoice_import.parsers import detect_parser_from_text
from partdb_invoice_import.parsers.elv import ELVInvoiceParser
from partdb_invoice_import.parsers.errors import ParserError


def parse(pdf: bytes) -> dict:
    return ELVInvoiceParser().parse_pdf(pdf, "test.pdf")


def e1_lines():
    return [ex.line("900201", "Diode 1N4148", 10, "0,03"),
            ex.line("900202", "Kondensator 10nF", 5, "0,10", more=["RM 5 mm, radial"]),
            ex.line("900209", "Bonusgutschrift", 1, "-1,00")]


# --------------------------------------------------------------------------- E2


def test_e2_gross_lines_wrapped_descriptions_and_kit():
    result = parse(ex.make_invoice_pdf(ex.standard_lines()))
    assert (result["supplier"], result["layout"], result["price_basis"]) == ("ELV", "E2", "gross")
    assert result["invoice_no"] == "VKTEST0000001"
    assert result["invoice_date"] == date(2030, 1, 15)
    assert [line["supplier_part_no"] for line in result["lines"]] == ["900101", "900102", "900104"]
    first = result["lines"][0]
    assert (first["quantity"], first["unit_price"]) == (20, Decimal("0.1008"))  # 2,40 / 20 / 1.19
    (kit,) = result["skipped"]
    assert (kit["supplier_part_no"], kit["reason"]) == ("900103", "kit")
    assert kit["description"] == "ELV Prototypenadapter für Testbauteile PAD9, Bausatz"  # "Bausatz" on a wrapped row
    assert result["warnings"] == [] and result["notes"] == []
    assert (result["net_total"], result["gross_total"]) == (Decimal("19.16"), Decimal("22.80"))


def test_e2_freight_line_is_a_charge():
    lines = ex.standard_lines()[:2] + [ex.line("900199", "Fracht", 1, "4,95")]
    result = parse(ex.make_invoice_pdf(lines))
    assert [line["supplier_part_no"] for line in result["lines"]] == ["900101", "900102"]
    assert result["notes"] == ["Fracht 4,95 (Kosten, kein Teil)."]
    assert result["charges_total"] == Decimal("4.95") and result["warnings"] == []


# --------------------------------------------------------------------------- E1


def test_e1_net_with_bonus_credit_and_packaging():
    result = parse(ex.make_invoice_pdf(e1_lines(), layout="E1", packaging="3,95"))
    assert (result["layout"], result["price_basis"], result["invoice_no"]) == ("E1", "net", "900001")
    assert [(line["supplier_part_no"], line["unit_price"]) for line in result["lines"]] == [
        ("900201", Decimal("0.0300")), ("900202", Decimal("0.1000"))]
    assert result["lines"][1]["description"] == "Kondensator 10nF RM 5 mm, radial"
    assert result["notes"] == ["Gutschrift: Bonusgutschrift -1,00", "Verpackungspauschale 3,95 (Kosten, kein Teil)."]
    assert result["warnings"] == []
    assert result["net_total"] == Decimal("3.75")  # 0,30 + 0,50 - 1,00 + 3,95


def test_e1_gross_variant_and_payment_text_is_not_a_description():
    lines = e1_lines()
    lines = [lines[2], lines[0], lines[1]]  # bonus first, as on the real invoices: a component is the last row
    result = parse(ex.make_invoice_pdf(lines, layout="E1", gross=True))
    assert (result["layout"], result["price_basis"]) == ("E1 brutto", "gross")
    assert result["lines"][0]["unit_price"] == Decimal("0.0252")  # 0,03 / 1.19
    assert result["lines"][1]["description"] == "Kondensator 10nF RM 5 mm, radial"
    assert result["warnings"] == []


def test_e1_not_delivered_line_is_skipped_with_a_note():
    lines = e1_lines() + [ex.line("900203", "Spannungsregler 7805", 0, "0,40", ordered=2)]
    result = parse(ex.make_invoice_pdf(lines, layout="E1"))
    assert "900203" not in [line["supplier_part_no"] for line in result["lines"]]
    assert "Zeile 4 (900203) nicht geliefert, übersprungen." in result["notes"]


def test_discount_column_is_used_in_check_b():
    lines = [ex.line("900301", "Widerstand 10k", 100, "0,10", discount="10,00")]
    result = parse(ex.make_invoice_pdf(lines, layout="E1"))
    assert result["warnings"] == [] and result["lines"][0]["unit_price"] == Decimal("0.0900")


# --------------------------------------------------------------------------- checks and refusals


def test_check_a_and_b():
    lines = ex.standard_lines()
    lines[0]["total"] = Decimal("2.60")  # 20 x 0,12 = 2,40
    result = parse(ex.make_invoice_pdf(lines, final_amount="99,99"))
    assert "ELV_CHECK_B" in result["warning_codes"] and "ELV_CHECK_A" in result["warning_codes"]


def test_check_c_net_invoice():
    result = parse(ex.make_invoice_pdf(e1_lines(), layout="E1", final_amount="99,99"))
    assert result["warning_codes"] == ["ELV_CHECK_C"]


def test_vat_2020_only_from_july_to_december():
    result = parse(ex.make_invoice_pdf(ex.standard_lines(), date="15.08.2020", vat_rate=16))
    assert result["notes"] == ["MwSt-Satz 16% (befristete Senkung Juli bis Dezember 2020)."]
    with pytest.raises(ParserError) as error:
        parse(ex.make_invoice_pdf(ex.standard_lines(), date="15.01.2021", vat_rate=16))
    assert error.value.code == "ELV_UNSUPPORTED_VAT"


def test_order_confirmation_and_credit_note_are_refused():
    for title in ("Auftragsbestätigung Nr.", "Gutschrift zu Rechnung Nr."):  # the second names an invoice
        with pytest.raises(ParserError) as error:
            parse(ex.make_invoice_pdf(ex.standard_lines(), title=title))
        assert error.value.code == "ELV_UNSUPPORTED_DOCUMENT_TYPE"


def test_detection_through_the_registry():
    assert detect_parser_from_text("ELV Elektronik AG, 00000 Leer\nRechnung Nr.").supplier == "ELV"


# --------------------------------------------------------------------------- skip list (mapping)


def test_skip_list_moves_non_parts_out_and_keeps_kits():
    doc = apply_skip_list(parse(ex.make_invoice_pdf(ex.standard_lines())), load_mapping())
    assert [line["supplier_part_no"] for line in doc["lines"]] == ["900101", "900102"]
    assert [(s["supplier_part_no"], s["reason"], s.get("skip_word")) for s in doc["skipped"]] == [
        ("900103", "kit", None), ("900104", "not a part", "Netzteil")]


def test_skip_list_is_per_supplier_and_can_be_replaced(tmp_path):
    mapping = load_mapping()
    assert mapping.skip_word("ELV", "900104", "Steckernetzteil 5V") == "Netzteil"
    assert mapping.skip_word("Reichelt", "TST NT 5V", "Steckernetzteil 5V") == ""  # only ELV has a list
    assert mapping.skip_word("ELV", "ABO_DE", "ABO DE") == "ABO_"  # also the article number
    override = tmp_path / "map.yaml"
    override.write_text("skip_keywords:\n  ELV: [Kondensator]\n", encoding="utf-8")
    mine = load_mapping(override)
    assert mine.skip_word("ELV", "900104", "Steckernetzteil 5V") == ""  # the list was replaced
    assert mine.skip_word("ELV", "900101", "Keramikkondensator 100nF") == "Kondensator"


def test_skip_list_must_be_lists_of_words(tmp_path):
    override = tmp_path / "map.yaml"
    override.write_text("skip_keywords:\n  ELV: Netzteil\n", encoding="utf-8")
    with pytest.raises(ParserError) as error:
        load_mapping(override)
    assert error.value.code == "MAPPING_INVALID"


def test_csv_reports_skipped_lines_and_leaves_them_out(tmp_path, capsys):
    pdf = tmp_path / "elv.pdf"
    pdf.write_bytes(ex.make_invoice_pdf(ex.standard_lines()))
    out = tmp_path / "out.csv"
    assert main(["csv", str(pdf), "--out", str(out)]) == 0
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "SKIPPED (2)" in text
    assert "SKIPPED (kit) ELV Prototypenadapter" in text and "SKIPPED (not a part: Netzteil) Steckernetzteil" in text
    body = out.read_text(encoding="utf-8")
    assert "900101" in body and "900103" not in body and "900104" not in body


def test_summary_counts_skipped_lines():
    """PI5: the summary shows how many lines were skipped, so "lines net" far below "doc net" is explained."""
    from partdb_invoice_import.cli import _summary
    from partdb_invoice_import.csv_export import apply_skip_list
    from partdb_invoice_import.mapping import load_mapping
    mapping = load_mapping()
    doc = apply_skip_list(parse(ex.make_invoice_pdf(ex.standard_lines())), mapping)
    doc["file_name"] = "e.pdf"
    header, _, row = _summary([doc], mapping)
    assert header.split()[4:6] == ["lines", "skipped"]
    assert row.split()[4:6] == ["2", "2"]  # 2 part lines; the kit and the power supply skipped
