"""Parser registry: supplier lookup and detection from the document text (new tests)."""

import pytest

from partdb_invoice_import.parsers import PARSER_REGISTRY, detect_parser_from_text, get_parser_for_supplier
from test_conrad_layout_a import LAYOUT_A_TEXT


def test_registry_has_every_supplier():
    assert [r.supplier for r in PARSER_REGISTRY] == ["Conrad Electronic SE", "Reichelt", "DigiKey", "ELV", "Mouser"]


def test_lookup_by_name_ignores_case_and_spaces():
    assert get_parser_for_supplier("  reichelt ").supplier == "Reichelt"
    with pytest.raises(ValueError, match="Nicht unterstützter Lieferant"):
        get_parser_for_supplier("Display Visions")


def test_detection_from_text():
    assert detect_parser_from_text("Conrad Electronic SE\n" + LAYOUT_A_TEXT).supplier == "Conrad Electronic SE"
    assert detect_parser_from_text("reichelt elektronik GmbH & Co. KG\nEingangsbestätigung").supplier == "Reichelt"


def test_detection_refuses_unknown_and_ambiguous_text():
    with pytest.raises(ValueError, match="nicht erkannt"):
        detect_parser_from_text("Rechnung eines anderen Händlers")
    with pytest.raises(ValueError, match="mehrdeutig"):
        detect_parser_from_text("reichelt elektronik GmbH & Co. KG, Artikel von Conrad")
