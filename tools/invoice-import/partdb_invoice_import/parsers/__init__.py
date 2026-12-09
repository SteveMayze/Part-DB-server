"""Invoice parser registry for supplier-specific imports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Type

from .conrad import ConradInvoiceParser
from .digikey import DigiKeyInvoiceParser
from .elv import ELVInvoiceParser
from .mouser import MouserInvoiceParser
from .errors import ParserError
from .reichelt import ReicheltInvoiceParser


@dataclass(frozen=True)
class ParserRegistration:
    supplier: str
    parser: Type


PARSER_REGISTRY = (
    ParserRegistration(supplier=ConradInvoiceParser.supplier, parser=ConradInvoiceParser),
    ParserRegistration(supplier=ReicheltInvoiceParser.supplier, parser=ReicheltInvoiceParser),
    ParserRegistration(supplier=DigiKeyInvoiceParser.supplier, parser=DigiKeyInvoiceParser),
    ParserRegistration(supplier=ELVInvoiceParser.supplier, parser=ELVInvoiceParser),
    ParserRegistration(supplier=MouserInvoiceParser.supplier, parser=MouserInvoiceParser),
)


def get_parser_for_supplier(supplier: str):
    wanted = (supplier or "").strip().casefold()
    for registration in PARSER_REGISTRY:
        if registration.supplier.casefold() == wanted:
            return registration.parser()
    raise ParserError("SUPPLIER_UNSUPPORTED", f"Nicht unterstützter Lieferant: {supplier!r}")


def detect_parser_from_text(text: str):
    matches = []
    for registration in PARSER_REGISTRY:
        parser = registration.parser()
        if parser.detect_supplier(text) == registration.supplier:
            matches.append(parser)
    if not matches:
        raise ParserError("SUPPLIER_NOT_DETECTED", "Lieferant konnte aus der Datei nicht erkannt werden.")
    if len(matches) > 1:
        raise ParserError("SUPPLIER_AMBIGUOUS", "Lieferantenerkennung ist mehrdeutig; bitte Lieferant explizit auswählen.")
    return matches[0]
