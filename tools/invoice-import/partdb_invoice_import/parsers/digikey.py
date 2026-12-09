"""DigiKey invoice parser (phase PI3, ADR 0014).

DigiKey's German invoices ("Rechnung", EUR) came in three layouts over the years (survey 2026-12-07):

- **D1** (2014-2018): table "Idx Box Bestellt Storniert Versendet Artikelnummer / Beschreibung Lieferrückstand
  Stückpreis Betrag"; the item row carries the DigiKey part number, the description is the row below. The shipped
  quantity is printed so close to the part number that the text joins them (``10`` + ``311-1.00MFRCT-ND`` reads
  ``10311-1.00MFRCT-ND``); the parser splits them with shipped = ordered - cancelled - backorder.
- **D2** (2018): ``<line> <ordered> <cancelled> <shipped> PART: <part no.> DESC: <description> <unit> <amount> T``.
- **D3** (2018 on, German/English headings): like D2, followed by ``MFG : <manufacturer> / <MPN>``.

Prices are **net**; ``T`` marks a taxable amount. Unit prices have five decimals, often without the leading zero
(``.01350``). Only invoices are read: order confirmations ("Auftragsbestätigung") and free re-deliveries of parts
missing from an earlier invoice ("THIS IS A CORRECTION ... NO PAYMENT IS DUE") are refused, because their parts are
counted on another invoice (ADR 0014).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from .errors import ParserError
from .formats import normalise_unicode_text

SUPPLIER = "DigiKey"

_AMOUNT = r"\d*\.\d{2}"
_UNIT = r"\d*\.\d{5}"
_CENT = Decimal("0.01")
_ROUNDING = Decimal("0.01")  # quantity x five-decimal unit price, rounded by DigiKey to the cent

# Normal German rates, and the temporary ones of July to December 2020 (as for Reichelt, ADR 0013).
_VAT_RATES = (Decimal("19"), Decimal("7"))
_REDUCED_VAT_RATES = (Decimal("16"), Decimal("5"))
_REDUCED_VAT_FROM = date(2020, 7, 1)
_REDUCED_VAT_UNTIL = date(2020, 12, 31)

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
_MONTHS.update({"mai": 5, "okt": 10, "dez": 12})
_DATE_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})")
_INVOICE_NO_RE = re.compile(r"^\d{6,10}$")
_GLUED_INVOICE_NO_RE = re.compile(r"Rechnungsnr\.?(\d{6,10})")

_D1_ITEM_RE = re.compile(rf"^(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.+?)\s+({_UNIT})\s+({_AMOUNT})\s*(T?)\s*$")
_D23_ITEM_RE = re.compile(
    rf"^(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+PART:\s*(\S+)\s+DESC:\s*(.*?)\s+({_UNIT})\s+({_AMOUNT})\s*(T?)\s*-?\s*$")
_D1_DETAIL_RE = re.compile(r"^(HTSUS|LEAD|COUNTRY|CAGE|ECCN|BOX\b)")
_MFG_RE = re.compile(r"^MFG\s*:\s*(.*?)\s*$")
_CHARGE_RE = re.compile(rf"^(Versandkosten|Versand\w*|Handling\w*|Bearbeitungsgebühr)\s+({_AMOUNT})\s*T?\s*-?\s*$")

_SALES_RE = re.compile(rf"^(?:Warenwert total|Verkaufsbetrag|Rechnungsendbetrag)\s+({_AMOUNT})", re.MULTILINE)
_SUBTOTAL_RE = re.compile(rf"\*\*\s*Zwischensumme(?:\s*Gebühren)?\s*\*\*\s+({_AMOUNT})")
_VAT_RE = re.compile(
    rf"(?:^T:|steuerpflichtigen Betrag:)\s*({_AMOUNT})\s+Steuersatz:\s*(\d+\.\d{{2}})\s+(?:USt\.Id\.:\s*)?({_AMOUNT})",
    re.MULTILINE)
_TOTAL_RE = re.compile(
    rf"^(?:TOTAL CHARGED TO .*?|Gesamtbetrag an .*?|Gesamtbelastungsbetrag .*?|Bei Empfang zu zahlen.*?)\s+({_AMOUNT})",
    re.MULTILINE)
_FOREIGN_CURRENCY_RE = re.compile(r"\b(USD|GBP|CHF|CAD)\b|\$")


@dataclass
class _Line:
    position: str
    supplier_part_no: str
    description: str
    quantity: int
    unit_price: Decimal
    amount: Decimal
    taxable: bool
    manufacturer: str = ""
    mf_part_no: str = ""


def _money(value: str) -> Decimal:
    return Decimal(value)


def _parse_date(word: str) -> date | None:
    m = _DATE_RE.match(word)
    if not m:
        return None
    month = _MONTHS.get(m.group(2).casefold())
    if month is None:
        raise ParserError("FORMAT_INVALID_DATE", f"Nicht unterstütztes Datumsformat: {word!r}")
    return datetime(int(m.group(3)), month, int(m.group(1))).date()


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


class DigiKeyInvoiceParser:
    supplier = SUPPLIER

    @staticmethod
    def detect_supplier(text: str) -> str | None:
        cleaned = normalise_unicode_text(text).casefold()
        if "digi-key" in cleaned or "digikey" in cleaned:
            return SUPPLIER
        return None

    def parse_pdf(self, raw_bytes: bytes, filename: str = "") -> dict[str, Any]:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ParserError("PDFPLUMBER_MISSING", "Für den PDF-Import wird pdfplumber benötigt.") from exc

        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            pages = []
            for page in pdf.pages:
                overprint = _overprinted_char_ids(page.chars)
                if overprint:
                    page = page.filter(lambda obj: id(obj) not in overprint)
                pages.append({
                    "text": normalise_unicode_text(page.extract_text() or ""),
                    "words": [
                        {"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]}
                        for w in page.extract_words(x_tolerance=1.5, y_tolerance=2.0) or []
                    ],
                })
        return self.parse_pages(pages, filename=filename)

    def parse_pages(self, pages: list[dict[str, Any]], filename: str = "") -> dict[str, Any]:
        if not pages:
            raise ParserError("PDF_NO_PAGES", "Die PDF-Datei konnte nicht gelesen werden (keine Seiten erkannt).")
        text = "\n".join(page["text"] for page in pages)
        if not text.strip():
            raise ParserError("PDF_NO_TEXT", "Der Belegtext ist leer.")
        if self.detect_supplier(text) != SUPPLIER:
            raise ParserError("DIGIKEY_NOT_DIGIKEY", "Der Beleg stammt nicht von DigiKey.")

        _check_document_type(text)
        if _FOREIGN_CURRENCY_RE.search(text) or not re.search(r"\bEURO?\b", text):
            raise ParserError("DIGIKEY_FOREIGN_CURRENCY", "DigiKey-Rechnung ist nicht in EUR.")

        invoice_no = _find_invoice_no(pages)
        label = f"{filename} ({invoice_no})" if filename else invoice_no
        invoice_date = _find_invoice_date(pages)
        if invoice_date is None:
            raise ParserError("DIGIKEY_NO_DOCUMENT_DATE", f"{label}: Rechnungsdatum nicht gefunden.")

        lines_text = text.splitlines()
        if re.search(r"Idx\s+Box\s+Bestellt", text):
            layout, lines = "D1", _read_d1(lines_text, label)
        elif "PART:" in text and "DESC:" in text:
            lines = _read_d23(lines_text)
            layout = "D3" if any(line.mf_part_no for line in lines) else "D2"
        else:
            raise ParserError("DIGIKEY_LAYOUT_UNKNOWN", f"{label}: Unbekanntes DigiKey-Rechnungslayout.")
        if not lines:
            raise ParserError("DIGIKEY_NO_LINES", f"{label}: Es konnten keine DigiKey-Zeilen gelesen werden.")

        charges = [(m.group(1), _money(m.group(2))) for m in (_CHARGE_RE.match(l.strip()) for l in lines_text) if m]
        return _finish(text, layout, invoice_no, invoice_date, lines, charges, label)


# --------------------------------------------------------------------------- document type and header


def _overprinted_char_ids(chars: list[dict[str, Any]]) -> set[int]:
    """Characters of a "PACKAGE TRACKING #: ..." line that D1 sometimes prints on top of an item row.

    Both strings use the same font at the same place, so their letters interleave in the extracted text. They are
    told apart by drawing order: a run of characters ends where the next one starts further left or on another row.
    """
    runs: list[list[dict[str, Any]]] = []
    for char in chars:
        if runs and abs(char["top"] - runs[-1][-1]["top"]) <= 1 and char["x0"] >= runs[-1][-1]["x0"] - 0.5:
            runs[-1].append(char)
        else:
            runs.append([char])
    drop: set[int] = set()
    for run in runs:
        if "".join(c["text"] for c in run).replace(" ", "").upper().startswith("PACKAGETRACKING"):
            drop.update(id(c) for c in run)
    return drop


def _check_document_type(text: str) -> None:
    head = text.lstrip()[:200].casefold()
    if head.startswith("auftragsbestätigung") or "auftragsbestätigung" in head.split("\n", 1)[0]:
        raise ParserError("DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE",
                          "DigiKey-Auftragsbestätigung: gelesen werden nur Rechnungen (die Rechnung derselben "
                          "Bestellung enthält dieselben Teile).")
    if "rechnung" not in text.casefold():
        raise ParserError("DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter DigiKey-Belegtyp (erwartet: Rechnung).")
    if re.search(r"gutschrift|credit\s*memo", text, flags=re.IGNORECASE):
        raise ParserError("DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE", "DigiKey-Gutschrift: nicht unterstützter Belegtyp.")
    squeezed = _squeezed(text)
    if "thisisacorrectionfrom" in squeezed or "nopaymentisdue" in squeezed:
        raise ParserError("DIGIKEY_CORRECTION_SHIPMENT",
                          "DigiKey-Nachlieferung ohne Zahlung (\"THIS IS A CORRECTION\"): die Teile stehen schon auf "
                          "der ursprünglichen Rechnung und würden doppelt gezählt.")


def _rows(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and abs(rows[-1][0]["top"] - word["top"]) <= 3.0:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def _value_near(words: list[dict[str, Any]], label: re.Pattern, value: re.Pattern) -> str | None:
    """The value word right of a label on its row, else the nearest one below it (overlapping the label)."""
    labels = [w for w in words if label.search(w["text"])]
    for lab in labels:
        same_row = [w for w in words if abs(w["top"] - lab["top"]) <= 3.0 and w["x0"] > lab["x1"]
                    and w["x0"] - lab["x1"] < 120 and value.search(w["text"])]
        if same_row:
            return min(same_row, key=lambda w: w["x0"])["text"]
        below = [w for w in words if 0 < w["top"] - lab["top"] <= 60
                 and w["x0"] < lab["x1"] + 25 and w["x1"] > lab["x0"] - 25 and value.search(w["text"])]
        if below:
            return min(below, key=lambda w: w["top"])["text"]
    return None


def _find_invoice_no(pages: list[dict[str, Any]]) -> str:
    for page in pages:
        for word in page["words"]:
            m = _GLUED_INVOICE_NO_RE.fullmatch(word["text"])
            if m:
                return m.group(1)
        found = _value_near(page["words"], re.compile(r"^Rechnungsnr\.?$"), _INVOICE_NO_RE)
        if found:
            return found
        m = re.search(r"Rechnungsnr\.?\s*(\d{6,10})\b", page["text"])
        if m:
            return m.group(1)
    raise ParserError("DIGIKEY_NO_DOCUMENT_NUMBER", "DigiKey-Rechnungsnummer nicht gefunden.")


def _find_invoice_date(pages: list[dict[str, Any]]) -> date | None:
    for page in pages:
        found = _value_near(page["words"], re.compile(r"^Rechnungsdatum:?$"), _DATE_RE)
        if found:
            return _parse_date(found)
        m = re.search(r"Rechnungsdatum:\s*(\d{1,2}-[A-Za-z]{3}-\d{4})", page["text"])
        if m:
            return _parse_date(m.group(1))
    return None


# --------------------------------------------------------------------------- item lines


def _split_shipped(middle: list[str], ordered: int, cancelled: int, label: str) -> tuple[int, str, int]:
    """D1: (shipped, part number, backorder) from the tokens between "cancelled" and the unit price."""
    if len(middle) >= 2 and middle[0].isdigit() and not middle[1].isdigit():
        shipped, part_no, rest = int(middle[0]), middle[1], middle[2:]
        backorder = int(rest[0]) if rest and rest[0].isdigit() else 0
        return shipped, part_no, backorder
    glued, rest = middle[0], middle[1:]
    backorder = int(rest[0]) if rest and rest[0].isdigit() else 0
    shipped = ordered - cancelled - backorder
    prefix = str(shipped)
    if shipped < 0 or not glued.startswith(prefix) or len(glued) <= len(prefix):
        raise ParserError("DIGIKEY_LINE_UNREADABLE",
                          f"{label}: Versandmenge und Artikelnummer der Zeile {glued!r} lassen sich nicht trennen.")
    return shipped, glued[len(prefix):], backorder


def _part_no(value: str) -> str:
    """DigiKey marks a part number with "*" when the quantity may be split over two lines (footnote in D1)."""
    return value.lstrip("*")


def _read_d1(lines_text: list[str], label: str) -> list[_Line]:
    lines: list[_Line] = []
    current: _Line | None = None
    description: list[str] = []

    def close() -> None:
        if current is not None:
            current.description = " ".join(description).strip()
            lines.append(current)

    for raw in lines_text:
        row = raw.strip()
        m = _D1_ITEM_RE.match(row)
        if m:
            close()
            description = []
            ordered, cancelled = int(m.group(3)), int(m.group(4))
            shipped, part_no, _backorder = _split_shipped(m.group(5).split(), ordered, cancelled, label)
            current = _Line(position=m.group(1), supplier_part_no=_part_no(part_no), description="", quantity=shipped,
                            unit_price=_money(m.group(6)), amount=_money(m.group(7)), taxable=bool(m.group(8)))
            continue
        if current is None:
            continue
        if not description and row and not _D1_DETAIL_RE.match(row):
            description.append(row)
            continue
        if description or _D1_DETAIL_RE.match(row):
            # Details (customs, RoHS, origin) follow the description; nothing else belongs to the line.
            close()
            current, description = None, []
    close()
    return lines


def _read_d23(lines_text: list[str]) -> list[_Line]:
    lines: list[_Line] = []
    for raw in lines_text:
        row = raw.strip()
        m = _D23_ITEM_RE.match(row)
        if m:
            lines.append(_Line(position=m.group(1), supplier_part_no=_part_no(m.group(5)), description=m.group(6).strip(),
                               quantity=int(m.group(4)), unit_price=_money(m.group(7)), amount=_money(m.group(8)),
                               taxable=bool(m.group(9))))
            continue
        mfg = _MFG_RE.match(row)
        if mfg and lines and not lines[-1].mf_part_no:
            maker, sep, mpn = mfg.group(1).rpartition(" / ")
            if sep:
                lines[-1].manufacturer = re.sub(r"\s*\(VA\)\s*$", "", maker).strip()
                lines[-1].mf_part_no = mpn.strip()
    return lines


# --------------------------------------------------------------------------- checks and result


def _resolve_vat_rate(rate: Decimal, document_date: date, label: str) -> tuple[Decimal, list[str]]:
    if rate in _VAT_RATES:
        return rate, []
    if rate in _REDUCED_VAT_RATES and _REDUCED_VAT_FROM <= document_date <= _REDUCED_VAT_UNTIL:
        return rate, [f"MwSt-Satz {rate:.0f}% (befristete Senkung Juli bis Dezember 2020)."]
    raise ParserError("DIGIKEY_UNSUPPORTED_VAT",
                      f"{label}: MwSt-Satz {rate}% wird nicht unterstützt (19% oder 7%; 16% oder 5% nur Juli bis "
                      f"Dezember 2020).")


def _finish(text: str, layout: str, invoice_no: str, invoice_date: date, raw_lines: list[_Line],
            charges: list[tuple[str, Decimal]], label: str) -> dict[str, Any]:
    subtotal_m = _SUBTOTAL_RE.search(text)
    vat_m = _VAT_RE.search(text)
    total_m = _TOTAL_RE.search(text)
    if not subtotal_m or not vat_m or not total_m:
        raise ParserError("DIGIKEY_NO_TOTALS", f"{label}: Zwischensumme, MwSt oder Gesamtbetrag nicht gefunden.")
    subtotal = _money(subtotal_m.group(1))
    taxable, rate, vat = _money(vat_m.group(1)), Decimal(vat_m.group(2)), _money(vat_m.group(3))
    total = _money(total_m.group(1))
    sales_m = _SALES_RE.search(text)
    sales = _money(sales_m.group(1)) if sales_m else None
    rate, notes = _resolve_vat_rate(rate, invoice_date, label)

    warnings: list[str] = []
    codes: list[str] = []

    def warn(code: str, message: str) -> None:
        codes.append(code)
        warnings.append(f"{label}: {message}")

    lines_total = sum((line.amount for line in raw_lines), Decimal("0.00"))
    charges_total = sum((amount for _name, amount in charges), Decimal("0.00"))
    if lines_total + charges_total != subtotal or (sales is not None and lines_total != sales):
        warn("DIGIKEY_CHECK_A", f"Prüfung a fehlgeschlagen (Summe Zeilen {lines_total:.2f} + Versandkosten "
                                f"{charges_total:.2f} != Zwischensumme {subtotal:.2f}"
                                f"{'' if sales is None else f', Warenwert {sales:.2f}'}).")
    if taxable != subtotal or abs(taxable * rate / 100 - vat) > _CENT or subtotal + vat != total:
        warn("DIGIKEY_CHECK_C", f"Prüfung c fehlgeschlagen (steuerpflichtig {taxable:.2f} × {rate}% = MwSt {vat:.2f}, "
                                f"Zwischensumme {subtotal:.2f} + MwSt = Gesamtbetrag {total:.2f}).")

    lines = []
    skipped = 0
    for line in raw_lines:
        if line.quantity == 0:
            skipped += 1
            continue
        if abs(line.unit_price * line.quantity - line.amount) > _ROUNDING:
            warn("DIGIKEY_CHECK_B", f"Prüfung b fehlgeschlagen für {line.supplier_part_no} (Menge {line.quantity} × "
                                    f"Stückpreis {line.unit_price} != Betrag {line.amount:.2f}).")
        lines.append({
            "supplier": SUPPLIER,
            "position": line.position,
            "supplier_part_no": line.supplier_part_no,
            "mf_part_no": line.mf_part_no,
            "manufacturer": line.manufacturer,
            "description": line.description,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
            "line_total_net": line.amount,
            "vat_rate": rate,
            "currency": "EUR",
        })
    if skipped:
        notes.append(f"{skipped} Zeile(n) ohne Versandmenge (storniert oder im Rückstand) übersprungen.")
    if not lines:
        raise ParserError("DIGIKEY_NO_LINES", f"{label}: Keine DigiKey-Zeile mit Versandmenge.")
    if charges:
        notes.append(", ".join(f"{name} {amount:.2f}" for name, amount in charges) + " (Kosten, kein Teil).")

    return {
        "supplier": SUPPLIER,
        "document_type": "invoice",
        "document_title": "Rechnung",
        "layout": layout,
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "price_basis": "net",
        "net_total": subtotal,
        "gross_total": total,
        "document_total": total,
        "charges_total": charges_total,
        "vat_rate": rate,
        "notes": notes,
        "lines": lines,
        "warning": "\n".join(warnings),
        "warnings": warnings,
        "warning_codes": codes,
    }
