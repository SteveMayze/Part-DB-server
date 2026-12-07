"""Reichelt order confirmations.

Ported from <old-app-repo> parts/tests.py (ReicheltParserTests). The old test used the document and order numbers
and the date of a real order confirmation; here they are synthetic (I-000001, P0000001, 2030), as is the article
number. The end-to-end PDF test is new.
"""

import json
from decimal import Decimal

import pytest

import reichelt_fixtures as rx
from partdb_invoice_import.parsers.reichelt import ReicheltInvoiceParser


def _word(text, x0, top):
    return {"text": text, "x0": float(x0), "top": float(top)}


def _synthetic_pages():
    words = [
        _word("Artikel-Nr.", 10, 100), _word("Bezeichnung", 120, 100), _word("WHG", 320, 100),
        _word("Menge", 360, 100), _word("Einzelpreis", 420, 100), _word("Gesamtpreis", 500, 100),
        _word("TST", 10, 120), _word("0805", 40, 120), _word("1", 70, 120), _word("2,4K", 90, 120),
        _word("SMD", 120, 120), _word("Widerstand", 150, 120), _word("1", 320, 120), _word("50", 360, 120),
        _word("0,01", 420, 120), _word("€", 455, 120), _word("0,55", 500, 120), _word("€", 535, 120),
        _word("Fortsetzung", 120, 136), _word("Text", 180, 136),
        _word("ABC-123", 10, 154), _word("Drahtbrücken", 120, 154), _word("0", 320, 154), _word("1", 360, 154),
        _word("12,94", 420, 154), _word("€", 460, 154), _word("12,94", 500, 154), _word("€", 540, 154),
        _word("Warenwert", 10, 190),
    ]
    text = (
        "reichelt elektronik GmbH & Co. KG\n"
        "Eingangsbestätigung der Bestellung (I-000001, P0000001)\n"
        "Datum: 07.01.2030\n"
        "Warenwert : 13,49 €\n"
        "(11,34 € netto)\n"
    )
    return [{"text": text, "words": words}]


@pytest.fixture
def parser():
    return ReicheltInvoiceParser()


def test_parses_article_number_with_spaces_and_decimal_comma(parser):
    parsed = parser.parse_pages(_synthetic_pages(), filename="synth.pdf")
    assert parsed["invoice_no"] == "I-000001"
    assert parsed["reference_note"] == "P0000001"
    assert parsed["lines"][0]["supplier_part_no"] == "TST 0805 1 2,4K"
    assert parsed["lines"][0]["description"] == "SMD Widerstand Fortsetzung Text"
    assert parsed["lines"][0]["quantity"] == 50
    assert parsed["lines"][0]["unit_price"] == Decimal("0.0092")
    assert parsed["gross_total"] == Decimal("13.49")
    assert parsed["net_total"] == Decimal("11.34")
    assert "WHG-Werte unterscheiden sich" in parsed["whg_note"]


def test_unsupported_document_type_raises(parser):
    pages = [{"text": "reichelt elektronik GmbH & Co. KG\nRechnung (I-123)\nDatum: 01.01.2030", "words": []}]
    with pytest.raises(ValueError, match="Nicht unterstützter Reichelt-Belegtyp"):
        parser.parse_pages(pages)


def test_missing_i_number_raises(parser):
    pages = [{"text": "reichelt elektronik GmbH & Co. KG\nEingangsbestätigung der Bestellung (P0000001)\nDatum: 01.01.2030", "words": []}]
    with pytest.raises(ValueError, match="Präfix 'I-'"):
        parser.parse_pages(pages)


def test_invalid_vat_factor_raises(parser):
    pages = _synthetic_pages()
    pages[0]["text"] = pages[0]["text"].replace("(11,34 € netto)", "(10,00 € netto)")
    with pytest.raises(ValueError, match="MwSt-Faktor"):
        parser.parse_pages(pages)


def test_non_eur_currency_raises(parser):
    pages = _synthetic_pages()
    pages[0]["words"] = [w.copy() for w in pages[0]["words"]]
    next(w for w in pages[0]["words"] if w["text"] == "€")["text"] = "CHF"
    with pytest.raises(ValueError, match="Nicht-EUR-Währung"):
        parser.parse_pages(pages)


def test_round_trip_umlauts_in_parsed_text(parser):
    pages = _synthetic_pages()
    pages[0]["words"].insert(-1, _word("lötbar", 180, 154))
    rendered = json.dumps(parser.parse_pages(pages), default=str, ensure_ascii=False)
    assert "lötbar" in rendered
    assert "Drahtbrücken" in rendered
    assert "Eingangsbestätigung" in rendered


# --------------------------------------------------------------------------- new: whole PDF


def _order_pdf(date="08.01.2030", options=None, **override):
    values = {
        "rows": [
            rx.item("TST 0805 1 10K", "SMD-Widerstand, 0805, 10 kOhm", "1", "100", "0,02", "2,00"),
            rx.item("TST LED 3MM RT", "LED, 3 mm, bedrahtet, rot", "1", "20", "0,06", "1,20",
                    more=["Fortsetzung der Bezeichnung"]),
            rx.item("TST KERKO 100N", "Keramik-Kondensator 100 nF", "1", "50", "0,05", "2,50"),
        ],
        "gross": "5,70", "net": "4,79",
    }
    values.update(override)
    return rx.make_order_confirmation_pdf("I-000002", "P0000002", date, values["rows"], values["gross"], values["net"],
                                          **(options or {}))


def test_synthetic_pdf_end_to_end(parser):
    parsed = parser.parse_pdf(_order_pdf(), filename="order.pdf")
    assert parsed["document_type"] == "order_confirmation"
    assert (parsed["invoice_no"], parsed["reference_note"]) == ("I-000002", "P0000002")
    assert parsed["invoice_date"].isoformat() == "2030-01-08"
    assert parsed["warnings"] == []
    assert [(l["supplier_part_no"], l["quantity"], l["unit_price"]) for l in parsed["lines"]] == [
        ("TST 0805 1 10K", 100, Decimal("0.0168")),  # 0,02 / 1,19
        ("TST LED 3MM RT", 20, Decimal("0.0504")),
        ("TST KERKO 100N", 50, Decimal("0.0420")),
    ]
    assert parsed["lines"][1]["description"] == "LED, 3 mm, bedrahtet, rot Fortsetzung der Bezeichnung"
    assert parsed["vat_factor"] == Decimal("1.19")


def test_synthetic_pdf_wrong_warenwert_is_check_a(parser):
    parsed = parser.parse_pdf(_order_pdf(gross="5,90", net="4,96"), filename="order.pdf")
    assert any("Prüfung a" in w for w in parsed["warnings"])


# --------------------------------------------------------------------------- PI2: cases found on the real samples

EXPECTED_LINES = [("TST 0805 1 10K", 100), ("TST LED 3MM RT", 20), ("TST KERKO 100N", 50)]


def _lines(parsed):
    return [(l["supplier_part_no"], l["quantity"]) for l in parsed["lines"]]


def test_heading_labels_that_touch_are_still_found(parser):
    # "WHGMenge", "WHGMengeEinzelpreisGesamtpreis": pdfplumber returns one word, no gap to split on.
    parsed = parser.parse_pdf(_order_pdf(options={"joined_heading": True}), filename="order.pdf")
    assert _lines(parsed) == EXPECTED_LINES
    assert parsed["warnings"] == []
    assert parsed["lines"][1]["description"] == "LED, 3 mm, bedrahtet, rot Fortsetzung der Bezeichnung"


def test_company_name_since_2024_and_letterhead_above_the_price_column(parser):
    pdf = _order_pdf(options={"supplier_line": "reichelt elektronik GmbH", "letterhead_over_prices": True})
    parsed = parser.parse_pdf(pdf, filename="order.pdf")
    assert _lines(parsed) == EXPECTED_LINES
    assert parsed["warnings"] == []


def test_net_total_split_over_two_lines(parser):
    parsed = parser.parse_pdf(_order_pdf(options={"net_split": True}), filename="order.pdf")
    assert parsed["net_total"] == Decimal("4.79")
    assert parsed["warnings"] == []


def test_english_confirmation(parser):
    parsed = parser.parse_pdf(_order_pdf(options={"language": "en", "joined_heading": True}), filename="order.pdf")
    assert parsed["language"] == "en"
    assert parsed["document_title"] == "Confirmation of receipt of the order"
    assert parsed["invoice_date"].isoformat() == "2030-01-08"
    assert _lines(parsed) == EXPECTED_LINES
    assert [l["unit_price"] for l in parsed["lines"]] == [Decimal("0.0168"), Decimal("0.0504"), Decimal("0.0420")]
    assert (parsed["gross_total"], parsed["net_total"]) == (Decimal("5.70"), Decimal("4.79"))
    assert parsed["warnings"] == []
    assert any("Sprache 'en'" in n for n in parsed["notes"])


# 5,70 gross / 1,16 = 4,91 net
def test_reduced_vat_of_2020_is_accepted_in_its_period(parser):
    parsed = parser.parse_pdf(_order_pdf(date="15.08.2020", gross="5,70", net="4,91"), filename="order.pdf")
    assert parsed["vat_factor"] == Decimal("1.16")
    assert parsed["lines"][0]["unit_price"] == Decimal("0.0172")  # 0,02 / 1,16
    assert parsed["warnings"] == []
    assert any("16%" in n for n in parsed["notes"])


@pytest.mark.parametrize("date", ["30.06.2020", "01.01.2021", "15.08.2030"])
def test_reduced_vat_outside_its_period_is_refused(parser, date):
    with pytest.raises(ValueError, match="MwSt-Faktor") as exc:
        parser.parse_pdf(_order_pdf(date=date, gross="5,70", net="4,91"), filename="order.pdf")
    assert exc.value.code == "REICHELT_UNSUPPORTED_VAT"


def test_one_cent_per_line_is_rounding_not_a_warning(parser):
    # 3 lines: up to 0,03 difference between the line totals and the merchandise total is rounding.
    parsed = parser.parse_pdf(_order_pdf(gross="5,68", net="4,77"), filename="order.pdf")
    assert parsed["warnings"] == []
    assert any("Rundung" in n for n in parsed["notes"])


def test_more_than_one_cent_per_line_is_still_check_a(parser):
    parsed = parser.parse_pdf(_order_pdf(gross="5,66", net="4,76"), filename="order.pdf")
    assert any("Prüfung a" in w for w in parsed["warnings"])
    assert not any("Rundung" in n for n in parsed["notes"])
