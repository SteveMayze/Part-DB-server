"""ELV invoice parser (phase PI4, ADR 0015).

ELV's German invoices ("Rechnung", EUR) come in two layouts (survey 2026-12-07, corrected in PI4):

- **E1** (2013-2017): columns Art.-Nr., Bezeichnung, Bestellte Menge, Gelieferte Menge, Einzelpreis, Rabatt in %,
  Gesamtpreis. Mostly **net** prices ("Warenwert netto", "Nettoentgelt", "zzgl. 19% MwSt", "Rechnungsbetrag");
  one variant prints **gross** prices ("Im Rechnungsbetrag enthalten: 19% MwSt (... EUR)"). Bonus credits
  ("Bonusgutschrift", "Jahresbonus ELV-CARD") are lines with a negative amount.
- **E2** (2021 on): columns Artikel-Nr., Bezeichnung, Menge, Einheit, Einzelpreis, Rabatt in %, Gesamtpreis;
  **gross** prices ("19% MwSt.", "Total EUR ohne MwSt.", "Total EUR inkl. MwSt.").

Descriptions wrap over several rows without numbers, so the table is read from word positions: the heading labels
give the columns, a row that starts with an article number starts a line, the rows just below it continue its
description. Kits ("Bausatz" anywhere in the joined description, decision 6 of the plan) are not parts: they are
returned under ``skipped`` and still count in the totals check. Bonus credits are discounts (note).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .errors import ParserError
from .formats import normalise_unicode_text, parse_date

SUPPLIER = "ELV"

_AMOUNT_RE = re.compile(r"^-?\d[\d.]*,\d{2}$")
_INTEGER_RE = re.compile(r"^\d+$")
_ARTICLE_RE = re.compile(r"^[0-9A-Z][0-9A-Z_-]{3,}$")
_CENT = Decimal("0.01")
_FOUR = Decimal("0.0001")
_ROW_TOLERANCE = 2.5
_CONTINUATION_GAP = 11.5  # description rows follow 9-11 pt below; the next block starts 12 pt or more below
_KIT_WORD = "bausatz"
_BONUS_RE = re.compile(r"bonus|gutschein|gutschrift", re.IGNORECASE)
_CHARGE_LINE_RE = re.compile(r"^(Fracht\w*|Versand\w*|Porto|Verpackung\w*)$", re.IGNORECASE)
_STOP_RE = re.compile(r"^(Zahlung|Warenwert|Nettoentgelt|zzgl\.|Rechnungsbetrag|Total EUR|\d+% MwSt|Im Rechnungsbetrag|"
                      r"Kundeninformation|Sonstiges|Bereits bezahlt|Angabe der|der Sparkasse|der Commerzbank|DE\d\d)")

_VAT_RATES = (Decimal("19"), Decimal("7"))
_REDUCED_VAT_RATES = (Decimal("16"), Decimal("5"))
_REDUCED_VAT_FROM = date(2020, 7, 1)
_REDUCED_VAT_UNTIL = date(2020, 12, 31)

_AMOUNT = r"(-?\d[\d.]*,\d{2})"
_INVOICE_NO_RE = re.compile(r"Rechnung Nr\.\s*([A-Z]{2,}[A-Z0-9]*\d[A-Z0-9]*|\d{5,})")
_DATE_RE = re.compile(r"Kunden-Nr\.\s+(?:Rechnungs-/Liefer)?[Dd]atum\s*\n\s*\S+\s+(\d{2}\.\d{2}\.\d{4})")
_E1_NET_RE = re.compile(rf"^Warenwert netto(?:\s*\(exkl\.\s*(\d+)% MwSt\))?\s+{_AMOUNT}\s*$", re.MULTILINE)
_E1_NETTOENTGELT_RE = re.compile(rf"^Nettoentgelt\s+{_AMOUNT}\s*$", re.MULTILINE)
_E1_VAT_RE = re.compile(rf"^zzgl\.\s*(\d+)% MwSt\s+{_AMOUNT}\s*$", re.MULTILINE)
_E1_CHARGE_RE = re.compile(rf"^zzgl\.\s*((?!\d+% MwSt)[A-Za-zÄÖÜäöüß][\w\- ]*?)\s+{_AMOUNT}\s*$", re.MULTILINE)
_E1_TOTAL_RE = re.compile(rf"^Rechnungsbetrag\s+{_AMOUNT}\s*$", re.MULTILINE)
_E1_INCLUDED_RE = re.compile(rf"enthalten:\s*(\d+)% MwSt\s*\({_AMOUNT}\s*EUR\)")
_E2_VAT_RE = re.compile(rf"^(\d+)% MwSt\.\s+{_AMOUNT}\s*$", re.MULTILINE)
_E2_NET_RE = re.compile(rf"^Total EUR ohne MwSt\.\s+{_AMOUNT}\s*$", re.MULTILINE)
_E2_GROSS_RE = re.compile(rf"^Total EUR inkl\. MwSt\.\s+{_AMOUNT}\s*$", re.MULTILINE)


def _shown(amount: Decimal) -> str:
    return f"{amount:.2f}".replace(".", ",")


def _money(value: str) -> Decimal:
    return Decimal(value.replace(".", "").replace(",", "."))


@dataclass
class _Columns:
    article_x0: float
    description_x0: float
    description_limit: float  # descriptions end left of the first quantity column
    quantity_x1: float  # delivered quantity (E1) or quantity (E2): right edge
    ordered_x1: float | None
    unit_x1: float
    discount_x1: float
    total_x1: float
    top: float


@dataclass
class _Line:
    position: int
    article: str
    words: list[str] = field(default_factory=list)
    ordered: int | None = None
    quantity: int | None = None
    unit: Decimal | None = None
    discount: Decimal = Decimal("0")
    total: Decimal | None = None
    last_top: float = 0.0

    @property
    def description(self) -> str:
        return " ".join(self.words).strip()


class ELVInvoiceParser:
    supplier = SUPPLIER

    @staticmethod
    def detect_supplier(text: str) -> str | None:
        if "elv elektronik ag" in normalise_unicode_text(text).casefold():
            return SUPPLIER
        return None

    def parse_pdf(self, raw_bytes: bytes, filename: str = "") -> dict[str, Any]:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ParserError("PDFPLUMBER_MISSING", "Für den PDF-Import wird pdfplumber benötigt.") from exc

        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            pages = [
                {
                    "text": normalise_unicode_text(page.extract_text() or ""),
                    "words": [
                        {"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]}
                        for w in page.extract_words(x_tolerance=1.5, y_tolerance=2.0) or []
                    ],
                }
                for page in pdf.pages
            ]
        return self.parse_pages(pages, filename=filename)

    def parse_pages(self, pages: list[dict[str, Any]], filename: str = "") -> dict[str, Any]:
        if not pages:
            raise ParserError("PDF_NO_PAGES", "Die PDF-Datei konnte nicht gelesen werden (keine Seiten erkannt).")
        text = "\n".join(page["text"] for page in pages)
        if not text.strip():
            raise ParserError("PDF_NO_TEXT", "Der Belegtext ist leer.")
        if self.detect_supplier(text) != SUPPLIER:
            raise ParserError("ELV_NOT_ELV", "Der Beleg stammt nicht von ELV.")
        if re.search(r"Auftragsbestätigung|^Gutschrift\b|Ihre Bestellung \S+ vom .* Uhr", text, flags=re.MULTILINE):
            raise ParserError("ELV_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter ELV-Belegtyp (erwartet: Rechnung).")
        if "Rechnung Nr." not in text:
            raise ParserError("ELV_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter ELV-Belegtyp (erwartet: Rechnung).")
        if re.search(r"\b(USD|GBP|CHF)\b|\$", text):
            raise ParserError("ELV_FOREIGN_CURRENCY", "ELV-Rechnung ist nicht in EUR.")

        number = _INVOICE_NO_RE.search(re.sub(r"Rechnung Nr\.\s*\n(?:[^\n]*\n){0,2}?\s*(?=[A-Z]{2,}[A-Z0-9]*\d)",
                                              "Rechnung Nr. ", text))
        if not number:
            raise ParserError("ELV_NO_DOCUMENT_NUMBER", "ELV-Rechnungsnummer nicht gefunden.")
        invoice_no = number.group(1)
        label = f"{filename} ({invoice_no})" if filename else invoice_no
        found_date = _DATE_RE.search(text)
        if not found_date:
            raise ParserError("ELV_NO_DOCUMENT_DATE", f"{label}: Rechnungsdatum nicht gefunden.")
        invoice_date = parse_date(found_date.group(1))

        layout = "E2" if _E2_GROSS_RE.search(text) else "E1"
        raw_lines = []
        for page in pages:
            raw_lines += _read_table(page["words"], len(raw_lines))
        if not raw_lines:
            raise ParserError("ELV_NO_LINES", f"{label}: Es konnten keine ELV-Zeilen gelesen werden.")
        for line in raw_lines:
            if line.quantity is None or line.total is None or line.unit is None:
                raise ParserError("ELV_LINE_UNREADABLE",
                                  f"{label}: Zeile {line.position} ({line.article}): Menge oder Preis nicht lesbar.")
        return _finish(text, layout, invoice_no, invoice_date, raw_lines, label)


# --------------------------------------------------------------------------- table


def _rows(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and abs(rows[-1][0]["top"] - word["top"]) <= _ROW_TOLERANCE:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def _columns(row: list[dict[str, Any]]) -> _Columns | None:
    by_text = {w["text"]: w for w in row}
    article = by_text.get("Art.-Nr.") or by_text.get("Artikel-Nr.")
    needed = ("Bezeichnung", "Einzelpreis", "Rabatt", "Gesamtpreis")
    if article is None or not all(k in by_text for k in needed):
        return None
    if "Gelieferte" in by_text and "Bestellte" in by_text:  # E1
        first = by_text["Bestellte"]
        quantity_x1, ordered_x1 = by_text["Gelieferte"]["x1"], first["x1"]
    elif "Menge" in by_text:  # E2
        first = by_text["Menge"]
        quantity_x1, ordered_x1 = first["x1"], None
    else:
        return None
    return _Columns(article_x0=article["x0"], description_x0=by_text["Bezeichnung"]["x0"],
                    description_limit=first["x0"] - 4, quantity_x1=quantity_x1, ordered_x1=ordered_x1,
                    unit_x1=by_text["Einzelpreis"]["x1"], discount_x1=by_text["Rabatt"]["x1"],
                    total_x1=by_text["Gesamtpreis"]["x1"], top=row[0]["top"])


def _column_of(word: dict[str, Any], columns: _Columns) -> str | None:
    """The number column a right-aligned value belongs to (nearest right edge, within 8 pt)."""
    edges = {"quantity": columns.quantity_x1, "unit": columns.unit_x1, "discount": columns.discount_x1,
             "total": columns.total_x1}
    if columns.ordered_x1 is not None:
        edges["ordered"] = columns.ordered_x1
    name, edge = min(edges.items(), key=lambda item: abs(item[1] - word["x1"]))
    return name if abs(edge - word["x1"]) <= 8 else None


def _read_table(words: list[dict[str, Any]], numbered: int) -> list[_Line]:
    lines: list[_Line] = []
    columns: _Columns | None = None
    current: _Line | None = None
    for row in _rows(words):
        if columns is None:
            columns = _columns(row)
            continue
        first = row[0]
        text = " ".join(w["text"] for w in row)
        starts_line = (abs(first["x0"] - columns.article_x0) <= 6 and _ARTICLE_RE.match(first["text"])
                       and any(_column_of(w, columns) == "total" and _AMOUNT_RE.match(w["text"]) for w in row))
        if starts_line:
            current = _Line(position=numbered + len(lines) + 1, article=first["text"], last_top=first["top"])
            for word in row[1:]:
                if word["x1"] <= columns.description_limit and word["x0"] >= columns.description_x0 - 3:
                    current.words.append(word["text"])
                    continue
                kind = _column_of(word, columns)
                if kind in ("quantity", "ordered") and _INTEGER_RE.match(word["text"]):
                    setattr(current, kind, int(word["text"]))
                elif kind in ("unit", "total") and _AMOUNT_RE.match(word["text"]):
                    setattr(current, kind, _money(word["text"]))
                elif kind == "discount" and _AMOUNT_RE.match(word["text"]):
                    current.discount = _money(word["text"])
            lines.append(current)
            continue
        if current is None:
            continue
        description_only = (first["x0"] >= columns.description_x0 - 3
                            and all(w["x1"] <= columns.description_limit for w in row))
        if description_only and row[0]["top"] - current.last_top <= _CONTINUATION_GAP and not _STOP_RE.match(text):
            current.words += [w["text"] for w in row]
            current.last_top = row[0]["top"]
        else:
            current = None
    return lines


# --------------------------------------------------------------------------- checks and result


def _check_rate(rate: Decimal, document_date: date, label: str, notes: list[str]) -> None:
    if rate in _VAT_RATES:
        return
    if rate in _REDUCED_VAT_RATES and _REDUCED_VAT_FROM <= document_date <= _REDUCED_VAT_UNTIL:
        note = f"MwSt-Satz {rate:.0f}% (befristete Senkung Juli bis Dezember 2020)."
        if note not in notes:
            notes.append(note)
        return
    raise ParserError("ELV_UNSUPPORTED_VAT", f"{label}: MwSt-Satz {rate}% wird nicht unterstützt (19% oder 7%; 16% "
                                             f"oder 5% nur Juli bis Dezember 2020).")


def _finish(text: str, layout: str, invoice_no: str, invoice_date: date, raw_lines: list[_Line],
            label: str) -> dict[str, Any]:
    warnings: list[str] = []
    codes: list[str] = []
    notes: list[str] = []

    def warn(code: str, message: str) -> None:
        codes.append(code)
        warnings.append(f"{label}: {message}")

    lines_total = sum((line.total for line in raw_lines), Decimal("0.00"))
    charges = [(m.group(1).strip(), _money(m.group(2))) for m in _E1_CHARGE_RE.finditer(text)]
    charges_total = sum((amount for _name, amount in charges), Decimal("0.00"))  # "zzgl. ..." below the lines

    if layout == "E2":
        vat_rows = [(Decimal(m.group(1)), _money(m.group(2))) for m in _E2_VAT_RE.finditer(text)]
        net_m, gross_m = _E2_NET_RE.search(text), _E2_GROSS_RE.search(text)
        if not net_m or not gross_m or not vat_rows:
            raise ParserError("ELV_NO_TOTALS", f"{label}: Summenblock (MwSt, Total) nicht gefunden.")
        net_total, gross_total = _money(net_m.group(1)), _money(gross_m.group(1))
        basis = "gross"
        if lines_total + charges_total != gross_total:
            warn("ELV_CHECK_A", f"Prüfung a fehlgeschlagen (Summe Zeilen {lines_total:.2f} != Total inkl. MwSt "
                                f"{gross_total:.2f}).")
        vat_sum = sum((v for _r, v in vat_rows), Decimal("0.00"))
        if net_total + vat_sum != gross_total or (
                len(vat_rows) == 1 and abs(net_total * vat_rows[0][0] / 100 - vat_sum) > _CENT):
            warn("ELV_CHECK_C", f"Prüfung c fehlgeschlagen (ohne MwSt {net_total:.2f} + MwSt {vat_sum:.2f} != inkl. "
                                f"MwSt {gross_total:.2f}).")
    else:
        total_m = _E1_TOTAL_RE.search(text)
        if not total_m:
            raise ParserError("ELV_NO_TOTALS", f"{label}: Rechnungsbetrag nicht gefunden.")
        gross_total = _money(total_m.group(1))
        included = [(Decimal(m.group(1)), _money(m.group(2))) for m in _E1_INCLUDED_RE.finditer(text)]
        if included:
            layout, basis = "E1 brutto", "gross"
            vat_rows = included
            vat_sum = sum((v for _r, v in vat_rows), Decimal("0.00"))
            net_total = gross_total - vat_sum
            if lines_total + charges_total != gross_total:
                warn("ELV_CHECK_A", f"Prüfung a fehlgeschlagen (Summe Zeilen {lines_total:.2f} + Kosten "
                                    f"{charges_total:.2f} != Rechnungsbetrag {gross_total:.2f}).")
            if len(vat_rows) == 1 and abs(gross_total * vat_rows[0][0] / (100 + vat_rows[0][0]) - vat_sum) > _CENT:
                warn("ELV_CHECK_C", f"Prüfung c fehlgeschlagen (enthaltene MwSt {vat_sum:.2f} passt nicht zum "
                                    f"Rechnungsbetrag {gross_total:.2f}).")
        else:
            basis = "net"
            nettoentgelt = _E1_NETTOENTGELT_RE.search(text)
            vat_rows = [(Decimal(m.group(1)), _money(m.group(2))) for m in _E1_VAT_RE.finditer(text)]
            if not nettoentgelt or not vat_rows:
                raise ParserError("ELV_NO_TOTALS", f"{label}: Nettoentgelt oder MwSt nicht gefunden.")
            net_total = _money(nettoentgelt.group(1))
            vat_sum = sum((v for _r, v in vat_rows), Decimal("0.00"))
            if lines_total + charges_total != net_total:
                warn("ELV_CHECK_A", f"Prüfung a fehlgeschlagen (Summe Zeilen {lines_total:.2f} + Kosten "
                                    f"{charges_total:.2f} != Nettoentgelt {net_total:.2f}).")
            if net_total + vat_sum != gross_total:
                warn("ELV_CHECK_C", f"Prüfung c fehlgeschlagen (Nettoentgelt {net_total:.2f} + MwSt {vat_sum:.2f} != "
                                    f"Rechnungsbetrag {gross_total:.2f}).")

    rates = sorted({rate for rate, _vat in vat_rows})
    for rate in rates:
        _check_rate(rate, invoice_date, label, notes)
    if basis == "gross" and len(rates) > 1:
        raise ParserError("ELV_UNSUPPORTED_VAT", f"{label}: Bruttopreise mit mehreren MwSt-Sätzen: der Nettopreis je "
                                                 f"Zeile ist nicht ableitbar.")
    gross_factor = Decimal(1) + rates[0] / 100 if basis == "gross" else None

    lines: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for line in raw_lines:
        expected = (line.unit * line.quantity * (Decimal(100) - line.discount) / 100).quantize(_CENT, ROUND_HALF_UP)
        if abs(expected - line.total) > _CENT:
            warn("ELV_CHECK_B", f"Prüfung b fehlgeschlagen für {line.article} (Menge {line.quantity} × Einzelpreis "
                                f"{line.unit} - Rabatt {line.discount}% = {expected:.2f}, Gesamtpreis {line.total:.2f}).")
        description = line.description
        if line.total < 0 or _BONUS_RE.search(description) and line.total <= 0:
            notes.append(f"Gutschrift: {description} {_shown(line.total)}")
            continue
        entry = {"position": str(line.position), "supplier_part_no": line.article, "description": description,
                 "quantity": line.quantity, "line_total": line.total}
        if _CHARGE_LINE_RE.match(description):
            charges.append((description, line.total))
            continue
        if _KIT_WORD in description.casefold():
            skipped.append({**entry, "reason": "kit"})
            continue
        if line.quantity == 0:
            notes.append(f"Zeile {line.position} ({line.article}) nicht geliefert, übersprungen.")
            continue
        per_piece = line.total / line.quantity
        net_unit = (per_piece / gross_factor if gross_factor else per_piece).quantize(_FOUR, ROUND_HALF_UP)
        lines.append({
            "supplier": SUPPLIER,
            "position": str(line.position),
            "supplier_part_no": line.article,
            "mf_part_no": "",
            "description": description,
            "quantity": line.quantity,
            "unit_price": net_unit,
            "line_total": line.total,
            "price_basis": basis,
            "vat_rate": rates[0] if len(rates) == 1 else None,
            "currency": "EUR",
        })
    if charges:
        notes.append(", ".join(f"{name} {_shown(amount)}" for name, amount in charges)
                     + " (Kosten, kein Teil).")

    return {
        "supplier": SUPPLIER,
        "document_type": "invoice",
        "document_title": "Rechnung",
        "layout": layout,
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "price_basis": basis,
        "net_total": net_total,
        "gross_total": gross_total,
        "document_total": gross_total,
        "charges_total": sum((amount for _name, amount in charges), Decimal("0.00")),
        "notes": notes,
        "lines": lines,
        "skipped": skipped,
        "warning": "\n".join(warnings),
        "warnings": warnings,
        "warning_codes": codes,
    }
