"""Suggestions of part type, value and packaging from the description.

Ported from <old-app-repo> parts/tests_describe.py (DescriptionSuggestionRuleTests).
"""

import unicodedata

from partdb_invoice_import.parsers.describe import suggest_part_fields


def test_resistor_suggestion():
    result = suggest_part_fields("SMD Widerstand 0805, 2,4 kOhm, 100 mW, 1%", existing_part_types=[])
    assert (result["part_type"], result["value"], result["packaging"]) == ("Widerstand", "2,4k", "0805")


def test_fuse_suggestion():
    result = suggest_part_fields("Kleinstsicherung kurz flink 0,5A", existing_part_types=[])
    assert (result["part_type"], result["value"], result["packaging"]) == ("Sicherung", "0,5A", "")


def test_terminal_block_suggestion():
    result = suggest_part_fields("Federkraftklemme, lötbar, 2-pol, RM 5,00", existing_part_types=[])
    assert (result["part_type"], result["value"], result["packaging"]) == ("Klemme", "", "")


def test_female_header_suggestion():
    result = suggest_part_fields("Buchsenleisten 2,54 mm, 1X06, gerade", existing_part_types=[])
    assert (result["part_type"], result["value"], result["packaging"]) == ("Buchsenleiste", "", "")


def test_no_suggestion_for_unrecognized_descriptions():
    for text in ("IC-Adapterleiste, 20-polig, einreihig, RM 2,54", "Flexible Drahtbrücken,15cm,Buchse-Buchse,bl"):
        result = suggest_part_fields(text, existing_part_types=[])
        assert (result["part_type"], result["value"], result["packaging"]) == ("", "", ""), text


def test_relay_ambiguous_value_stays_blank():
    result = suggest_part_fields("Steck-/Printrelais, 1x UM, 250V/10A, 12V, RM3,2", existing_part_types=[])
    assert result["part_type"] == "Relais"
    assert result["value"] == ""


def test_capacitor_and_inductor_u_variants():
    cap = suggest_part_fields("Kondensator 0,1 uF 50V", existing_part_types=[])
    assert (cap["part_type"], cap["value"]) == ("Kondensator", "0,1µF")
    ind = suggest_part_fields("SMD Spule 0805 10 uH", existing_part_types=[])
    assert (ind["part_type"], ind["value"]) == ("Spule", "10µH")


def test_bare_0805_not_used_for_non_passive_without_smd():
    result = suggest_part_fields("Diode 0805 schnell", existing_part_types=[])
    assert result["part_type"] == "Diode"
    assert result["packaging"] == ""


def test_existing_type_name_reused_case_insensitive():
    result = suggest_part_fields("SMD Widerstand 0805 10 kOhm", existing_part_types=["widerstand"])
    assert result["part_type"] == "widerstand"
    assert result["is_new_type"] is False


def test_nfc_input_supported():
    text = unicodedata.normalize("NFD", "Federkraftklemme, lötbar, 2-pol")
    assert suggest_part_fields(text, existing_part_types=[])["part_type"] == "Klemme"
