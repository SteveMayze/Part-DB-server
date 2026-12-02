"""German number and date parsing, normalisation and match keys (parsers/formats.py).

The first test is ported from <old-app-repo> parts/tests.py (the parser assertions of
PartModelTests.test_casefold_and_nfc_normalisation_for_search_and_values); the others are new, because
parts/tests_german_formats.py tested the old app's display filters, not this module.
"""

import unicodedata
from datetime import date
from decimal import Decimal

import pytest

from partdb_invoice_import.parsers.formats import (
    canonicalise_match_value,
    normalise_unicode_text,
    parse_date,
    parse_decimal,
)


def test_casefold_and_nfc_normalisation_and_german_formats():
    assert canonicalise_match_value("GEHÄUSE") == canonicalise_match_value("Gehäuse")
    assert parse_decimal("1.234,56", locale="de") == Decimal("1234.56")
    assert parse_date("09.12.2030", locale="de").isoformat() == "2030-12-09"


@pytest.mark.parametrize(
    "text, expected",
    [("0,11", "0.11"), ("147,50", "147.50"), ("-7,77", "-7.77"), ("1.234", "1234"), ("12,94 €", "12.94"),
     ("5 EUR", "5"), ("", "0"), ("-", "0"), (None, "0")],
)
def test_parse_decimal_german(text, expected):
    assert parse_decimal(text, locale="de") == Decimal(expected)


def test_parse_decimal_rejects_garbage():
    with pytest.raises(ValueError):
        parse_decimal("zwölf", locale="de")


@pytest.mark.parametrize("text", ["09.12.2030", "09.12.30", "09/12/2030", "2030-12-09"])
def test_parse_date_variants(text):
    assert parse_date(text, locale="de") == date(2030, 12, 9)


def test_parse_date_rejects_unknown_format_and_returns_none_for_empty():
    assert parse_date("", locale="de") is None
    with pytest.raises(ValueError):
        parse_date("9. Dezember 2030", locale="de")


def test_micro_sign_and_greek_mu_give_the_same_match_key():
    assert canonicalise_match_value("100 µF") == canonicalise_match_value("100 μF") == "100 uf"


def test_nfd_text_is_normalised_to_nfc():
    nfd = unicodedata.normalize("NFD", " lötbar ")
    assert normalise_unicode_text(nfd) == "lötbar"
