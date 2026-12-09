"""Mouser invoice parser (phase PI5, ADR 0016).

Mouser's "Originalrechnung / Original Invoice" (German and English on one page, EUR, **net** prices) is read as text
lines in order. Each line is a block of four rows:

    <line no> <Mouser part no> <ordered> <shipped> <pending> <unit price, 3 decimals> <extended price>
    Herstellerteilenr.: <MPN>            or    <customer reference> / <MPN>
    <manufacturer and description> / <German category>
    TARIC:... or US HTS:... ECCN:... COO:...

The Mouser part number can be shorter than the MPN, so the MPN comes from row 2. Totals (last page): merchandise,
handling, freight, VAT, from 2026 also tariff ("Zolltarif"), and the amount prepaid. Two variants were seen: 2022-2023
with four totals and "Vorausbezahlt EUR" on the label row, 2026 with five totals and "Vorausbezahlt Prepaid EUR" on
its own row.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from .errors import ParserError
from .formats import normalise_unicode_text

SUPPLIER = "Mouser"

_CENT = Decimal("0.01")
_ITEM_RE = re.compile(r"^(\d+)\s+(\S+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]*\.\d{3})\s+([\d,]*\.\d{2})\s*$")
_MPN_RE = re.compile(r"^Herstellerteilenr\.:\s*(\S.*?)\s*$")
_REF_MPN_RE = re.compile(r"^(.+?)\s+/\s+(\S+)\s*$")
_CUSTOMS_RE = re.compile(r"^(TARIC|US HTS|ECCN|COO)\s*:")
_HEADER_RE = re.compile(r"(\d{6,10})\s+(\d{1,2})-([A-Z]{3})-(\d{2})\s+\d+\s+of\s+\d+")
_TOTALS_LABEL_RE = re.compile(r"Warenwert\s+Bearbeitung\s+Fracht\s+(\d+(?:\.\d+)?)%\s+MwSt(\s+Zolltarif)?")
_TOTALS_ROW_RE = re.compile(r"^((?:[\d,]*\.\d{2}\s+){3,4}[\d,]*\.\d{2})(?:\s+Prepaid)?\s*$", re.MULTILINE)
_PREPAID_RE = re.compile(r"Vorausbezahlt\s+(?:Prepaid\s+)?EUR\s+([\d,]*\.\d{2})")
_MONTHS = {m: i for i, m in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)}

_VAT_RATES = (Decimal("19"), Decimal("7"))
_REDUCED_VAT_RATES = (Decimal("16"), Decimal("5"))
_REDUCED_VAT_FROM = date(2020, 7, 1)
_REDUCED_VAT_UNTIL = date(2020, 12, 31)


def _number(value: str) -> Decimal:
    return Decimal(value.replace(",", ""))


def _shown(amount: Decimal) -> str:
    return f"{amount:.2f}"


class MouserInvoiceParser:
    supplier = SUPPLIER

    @staticmethod
    def detect_supplier(text: str) -> str | None:
        if "mouser" in normalise_unicode_text(text).casefold():
            return SUPPLIER
        return None

    def parse_pdf(self, raw_bytes: bytes, filename: str = "") -> dict[str, Any]:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ParserError("PDFPLUMBER_MISSING", "Für den PDF-Import wird pdfplumber benötigt.") from exc
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            pages = [{"text": normalise_unicode_text(page.extract_text() or "")} for page in pdf.pages]
        return self.parse_pages(pages, filename=filename)

    def parse_pages(self, pages: list[dict[str, Any]], filename: str = "") -> dict[str, Any]:
        if not pages:
            raise ParserError("PDF_NO_PAGES", "Die PDF-Datei konnte nicht gelesen werden (keine Seiten erkannt).")
        text = "\n".join(page["text"] for page in pages)
        if not text.strip():
            raise ParserError("PDF_NO_TEXT", "Der Belegtext ist leer.")
        if self.detect_supplier(text) != SUPPLIER:
            raise ParserError("MOUSER_NOT_MOUSER", "Der Beleg stammt nicht von Mouser.")
        first = text.strip().splitlines()[0].strip().casefold()
        if first not in ("originalrechnung", "original invoice"):
            raise ParserError("MOUSER_UNSUPPORTED_DOCUMENT_TYPE",
                              "Nicht unterstützter Mouser-Belegtyp (erwartet: Originalrechnung / Original Invoice).")
        if re.search(r"gutschrift|credit\s*memo|credit\s*note", text, flags=re.IGNORECASE):
            raise ParserError("MOUSER_UNSUPPORTED_DOCUMENT_TYPE", "Mouser-Gutschrift: nicht unterstützter Belegtyp.")
        if re.search(r"\((USD|GBP|CHF)\)|Price\s*\((?!EUR)[A-Z]{3}\)", text):
            raise ParserError("MOUSER_FOREIGN_CURRENCY", "Mouser-Rechnung ist nicht in EUR.")

        header = _HEADER_RE.search(text)
        if not header:
            raise ParserError("MOUSER_NO_DOCUMENT_NUMBER", "Mouser-Rechnungsnummer und -datum nicht gefunden.")
        invoice_no = header.group(1)
        label = f"{filename} ({invoice_no})" if filename else invoice_no
        month = _MONTHS.get(header.group(3))
        if month is None:
            raise ParserError("FORMAT_INVALID_DATE", f"{label}: Nicht unterstütztes Datumsformat.")
        invoice_date = datetime(2000 + int(header.group(4)), month, int(header.group(2))).date()

        lines = _read_lines(text.splitlines(), label)
        if not lines:
            raise ParserError("MOUSER_NO_LINES", f"{label}: Es konnten keine Mouser-Zeilen gelesen werden.")
        return _finish(text, invoice_no, invoice_date, lines, label)


def _read_lines(rows: list[str], label: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in rows:
        row = raw.strip()
        item = _ITEM_RE.match(row)
        if item:
            current = {
                "position": item.group(1), "supplier_part_no": item.group(2),
                "ordered": int(item.group(3).replace(",", "")), "quantity": int(item.group(4).replace(",", "")),
                "pending": int(item.group(5).replace(",", "")), "unit": _number(item.group(6)),
                "amount": _number(item.group(7)), "mf_part_no": "", "description": "",
            }
            lines.append(current)
            continue
        if current is None or not row:
            continue
        if not current["mf_part_no"]:
            mpn = _MPN_RE.match(row) or _REF_MPN_RE.match(row)
            if mpn:
                current["mf_part_no"] = mpn.group(mpn.lastindex).strip()
                continue
            raise ParserError("MOUSER_LINE_UNREADABLE",
                              f"{label}: Zeile {current['position']}: Herstellerteilenummer nicht gefunden.")
        if not current["description"]:
            if _CUSTOMS_RE.match(row):
                current = None
                continue
            current["description"] = re.sub(r"&[a-z]{1,5}(?=\s|$)", "", row).strip()  # cut-off "&nbsp;"
            continue
        current = None  # customs row: the block is complete
    return lines


def _finish(text: str, invoice_no: str, invoice_date: date, raw: list[dict[str, Any]], label: str) -> dict[str, Any]:
    labels = _TOTALS_LABEL_RE.search(text)
    rows = _TOTALS_ROW_RE.findall(text)
    prepaid = _PREPAID_RE.search(text)
    if not labels or not rows or not prepaid:
        raise ParserError("MOUSER_NO_TOTALS", f"{label}: Summenblock (Warenwert ... Vorausbezahlt) nicht gefunden.")
    values = [_number(v) for v in rows[-1].split()]
    expected = 5 if labels.group(2) else 4
    if len(values) != expected:
        raise ParserError("MOUSER_NO_TOTALS", f"{label}: Summenblock hat {len(values)} statt {expected} Beträge.")
    merchandise, handling, freight, vat = values[:4]
    tariff = values[4] if expected == 5 else Decimal("0.00")
    total = _number(prepaid.group(1))
    rate = Decimal(labels.group(1))

    notes: list[str] = []
    warnings: list[str] = []
    codes: list[str] = []

    def warn(code: str, message: str) -> None:
        codes.append(code)
        warnings.append(f"{label}: {message}")

    if rate not in _VAT_RATES:
        if rate in _REDUCED_VAT_RATES and _REDUCED_VAT_FROM <= invoice_date <= _REDUCED_VAT_UNTIL:
            notes.append(f"MwSt-Satz {rate:.0f}% (befristete Senkung Juli bis Dezember 2020).")
        else:
            raise ParserError("MOUSER_UNSUPPORTED_VAT", f"{label}: MwSt-Satz {rate}% wird nicht unterstützt (19% oder "
                                                        f"7%; 16% oder 5% nur Juli bis Dezember 2020).")

    lines_total = sum((line["amount"] for line in raw), Decimal("0.00"))
    if lines_total != merchandise:
        warn("MOUSER_CHECK_A", f"Prüfung a fehlgeschlagen (Summe Zeilen {lines_total:.2f} != Warenwert "
                               f"{merchandise:.2f}).")
    net = merchandise + handling + freight + tariff
    if net + vat != total:
        warn("MOUSER_CHECK_C", f"Prüfung c fehlgeschlagen (Warenwert + Bearbeitung + Fracht + Zolltarif {net:.2f} + "
                               f"MwSt {vat:.2f} != Vorausbezahlt {total:.2f}).")

    lines = []
    for line in raw:
        if abs(line["unit"] * line["quantity"] - line["amount"]) > _CENT:
            warn("MOUSER_CHECK_B", f"Prüfung b fehlgeschlagen für {line['supplier_part_no']} (Menge {line['quantity']} "
                                   f"× Stückpreis {line['unit']} != Gesamtpreis {line['amount']:.2f}).")
        if line["pending"]:
            notes.append(f"Zeile {line['position']} ({line['supplier_part_no']}): {line['pending']} Stück ausstehend; "
                         f"gebucht wird die gelieferte Menge.")
        if line["quantity"] == 0:
            notes.append(f"Zeile {line['position']} ({line['supplier_part_no']}) nicht geliefert, übersprungen.")
            continue
        lines.append({
            "supplier": SUPPLIER,
            "position": line["position"],
            "supplier_part_no": line["supplier_part_no"],
            "mf_part_no": line["mf_part_no"],
            "description": line["description"],
            # Mouser's own category, after the last " / " ("Dickfilmwiderstände - SMD"); mapping supplier_categories
            "supplier_category": line["description"].rsplit(" / ", 1)[1] if " / " in line["description"] else "",
            "quantity": line["quantity"],
            "unit_price": line["unit"],
            "line_total_net": line["amount"],
            "vat_rate": rate,
            "currency": "EUR",
        })
    charges = [(name, amount) for name, amount in (("Bearbeitung", handling), ("Fracht", freight),
                                                   ("Zolltarif", tariff)) if amount]
    if charges:
        notes.append(", ".join(f"{name} {_shown(amount)}" for name, amount in charges) + " (Kosten, kein Teil).")

    return {
        "supplier": SUPPLIER,
        "document_type": "invoice",
        "document_title": "Originalrechnung",
        "layout": "M2" if expected == 5 else "M1",
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "price_basis": "net",
        "net_total": net,
        "gross_total": total,
        "document_total": total,
        "charges_total": handling + freight + tariff,
        "vat_rate": rate,
        "notes": notes,
        "lines": lines,
        "warning": "\n".join(warnings),
        "warnings": warnings,
        "warning_codes": codes,
    }
