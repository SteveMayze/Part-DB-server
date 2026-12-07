from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .errors import ParserError
from .formats import normalise_unicode_text, parse_date, parse_decimal


@dataclass(frozen=True)
class _ColumnAnchors:
    article: float
    description: float
    whg: float
    quantity: float
    unit_price: float
    total_price: float
    top: float | None = None


# Column labels of the table heading, per language, in the order they appear. Matched on the heading row's characters
# with spaces removed, because some confirmations print the labels without gaps ("WHGMengeEinzelpreisGesamtpreis").
_HEADING_LABELS = {
    "de": ("Artikel-Nr.", "Bezeichnung", "WHG", "Menge", "Einzelpreis", "Gesamtpreis"),
    "en": ("Item no.", "Name", "WHG", "Quantity", "Item price", "Total price"),
}

# Title of an order confirmation, per language.
_TITLES = {
    "de": "Eingangsbestätigung der Bestellung",
    "en": "Confirmation of receipt of the order",
}

# Label of the merchandise total and the word after its net amount, per language.
_TOTAL_LABELS = {"de": ("Warenwert", "netto"), "en": ("Value of goods", "net")}

# Germany's temporary VAT rates (16 % / 5 %) applied from 2020-07-01 to 2020-12-31.
_REDUCED_VAT_FROM = date(2020, 7, 1)
_REDUCED_VAT_UNTIL = date(2020, 12, 31)

# Each printed line total is rounded on its own, the merchandise total is not: allow this much per line.
_ROUNDING_PER_LINE = Decimal("0.01")


class ReicheltInvoiceParser:
    supplier = "Reichelt"
    # "reichelt elektronik GmbH & Co. KG" until 2023, "reichelt elektronik GmbH" since 2024.
    _SUPPLIER_MARKER = "reichelt elektronik gmbh"

    @classmethod
    def detect_supplier(cls, text: str) -> str | None:
        if cls._SUPPLIER_MARKER in normalise_unicode_text(text).casefold():
            return cls.supplier
        return None

    def parse_pdf(self, raw_bytes: bytes, filename: str = "") -> dict[str, Any]:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ParserError("PDFPLUMBER_MISSING", "Für den PDF-Import wird pdfplumber benötigt.") from exc

        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            pages = []
            for page in pdf.pages:
                pages.append({
                    "text": normalise_unicode_text(page.extract_text() or ""),
                    "words": page.extract_words(x_tolerance=1.5, y_tolerance=2.0) or [],
                    "chars": [{"text": c["text"], "x0": c["x0"], "top": c["top"]} for c in page.chars],
                })
        return self.parse_pages(pages, filename=filename)

    def parse_pages(self, pages: list[dict[str, Any]], filename: str = "") -> dict[str, Any]:
        if not pages:
            raise ParserError("PDF_NO_PAGES", "Die PDF-Datei konnte nicht gelesen werden (keine Seiten erkannt).")

        full_text = normalise_unicode_text("\n".join(page["text"] for page in pages))
        if not full_text:
            raise ParserError("PDF_NO_TEXT", "Die PDF-Datei konnte nicht gelesen werden (kein Text extrahiert).")
        if self.detect_supplier(full_text) != self.supplier:
            raise ParserError("REICHELT_NOT_REICHELT", "Nicht unterstützter Lieferantenbeleg.")

        doc_type, references, language = self._extract_title_references(full_text)
        if doc_type != "order_confirmation":
            raise ParserError("REICHELT_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter Reichelt-Belegtyp.")
        total_label, net_word = _TOTAL_LABELS[language]

        document_no = ""
        for reference in references:
            if re.fullmatch(r"I-\d+", reference):
                document_no = reference
                break
        if not document_no:
            raise ParserError("REICHELT_NO_DOCUMENT_NUMBER", "Reichelt-Belegnummer mit Präfix 'I-' wurde nicht gefunden.")
        reference_note = ", ".join(ref for ref in references if ref != document_no)

        date_match = re.search(r"\b(?:Datum|Date):\s*(\d{2}\.\d{2}\.\d{4})\b", full_text)
        if not date_match:
            raise ParserError("REICHELT_NO_DOCUMENT_DATE", "Reichelt-Belegdatum wurde im Kopfbereich nicht gefunden.")
        document_date = parse_date(date_match.group(1), locale="de")

        lines = self._extract_table_lines(pages, filename=filename, document_no=document_no)
        if not lines:
            raise ParserError("REICHELT_NO_LINES", "Es konnten keine Reichelt-Positionen aus der Datei gelesen werden.")

        warenwert_gross = self._extract_total(full_text, total_label)
        warenwert_net = self._extract_total(full_text, total_label, net_word=net_word)
        if warenwert_gross is None or warenwert_net is None:
            raise ParserError("REICHELT_NO_TOTALS", "Warenwert-Summen konnten aus dem Reichelt-Beleg nicht gelesen werden.")

        vat_factor_raw = warenwert_gross / warenwert_net if warenwert_net else Decimal("0")
        vat_nominal = self._resolve_nominal_vat_factor(vat_factor_raw, document_date)

        warnings = []
        warning_codes: list[str] = []
        notes: list[str] = []
        if language != "de":
            notes.append(f"Reichelt-Beleg in Sprache {language!r} gelesen.")
        if vat_nominal in (Decimal("1.16"), Decimal("1.05")):
            notes.append(f"MwSt-Satz {vat_nominal - 1:.0%} (befristete Senkung Juli bis Dezember 2020).")
        gross_sum = sum((line["total_price_gross"] for line in lines), Decimal("0.00"))
        rounding_allowed = _ROUNDING_PER_LINE * len(lines)
        if gross_sum != warenwert_gross and abs(gross_sum - warenwert_gross) <= rounding_allowed:
            notes.append(
                f"Summe Gesamtpreis {gross_sum:.2f} weicht um {abs(gross_sum - warenwert_gross):.2f} vom Warenwert brutto "
                f"{warenwert_gross:.2f} ab (Rundung, höchstens {_ROUNDING_PER_LINE:.2f} je Position)."
            )
        elif gross_sum != warenwert_gross:
            warning_codes.append("REICHELT_CHECK_A")
            warnings.append(
                f"{filename or document_no}: Prüfung a fehlgeschlagen (Summe Gesamtpreis {gross_sum:.2f} != Warenwert brutto {warenwert_gross:.2f})."
            )

        net_total_sum = Decimal("0.00")
        parsed_lines = []
        for line in lines:
            quantity = line["quantity"]
            derived_gross_unit = (line["total_price_gross"] / Decimal(quantity)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            delta = abs(derived_gross_unit - line["unit_price_gross_printed"])
            if delta > Decimal("0.005"):
                warning_codes.append("REICHELT_CHECK_B")
                warnings.append(
                    f"{filename or document_no}: Prüfung b fehlgeschlagen für {line['supplier_part_no']} (Abweichung {delta:.4f} > 0,005)."
                )

            net_unit_price = (derived_gross_unit / vat_nominal).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            net_total_sum += (net_unit_price * Decimal(quantity)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            parsed_lines.append({
                "supplier": self.supplier,
                "supplier_part_no": line["supplier_part_no"],
                "mf_part_no": "",
                "description": line["description"],
                "quantity": quantity,
                "unit_price": net_unit_price,
                "currency": "EUR",
                "whg": line["whg"],
                "printed_unit_price_gross": line["unit_price_gross_printed"],
                "line_total_gross": line["total_price_gross"],
            })

        if abs(net_total_sum.quantize(Decimal("0.01")) - warenwert_net) > Decimal("0.02"):
            warning_codes.append("REICHELT_CHECK_C")
            warnings.append(
                f"{filename or document_no}: Prüfung c fehlgeschlagen (abgeleitete Nettosumme {net_total_sum.quantize(Decimal('0.01')):.2f} weicht von Warenwert netto {warenwert_net:.2f} ab)."
            )

        distinct_whg = {line["whg"] for line in parsed_lines if line["whg"]}
        whg_note = ""
        if len(distinct_whg) > 1:
            whg_note = f"WHG-Werte unterscheiden sich in diesem Beleg: {', '.join(sorted(distinct_whg))}"

        return {
            "supplier": self.supplier,
            "document_type": "order_confirmation",
            "document_title": _TITLES[language],
            "language": language,
            "invoice_no": document_no,
            "invoice_date": document_date,
            "reference_note": reference_note,
            "warning": "\n".join(warnings),
            "warnings": warnings,
            "warning_codes": warning_codes,
            "notes": notes,
            "whg_note": whg_note,
            "lines": parsed_lines,
            "gross_total": warenwert_gross,
            "net_total": warenwert_net,
            "vat_factor": vat_nominal,
        }

    def _extract_title_references(self, text: str) -> tuple[str, list[str], str]:
        for language, title in _TITLES.items():
            title_match = re.search(rf"{re.escape(title)}\s*\(([^)]*)\)", text, flags=re.IGNORECASE)
            if title_match:
                refs = [normalise_unicode_text(part) for part in title_match.group(1).split(",") if normalise_unicode_text(part)]
                return "order_confirmation", refs, language

        generic_match = re.search(r"^\s*([^\n(]+)\(([^)]*)\)", text, flags=re.MULTILINE)
        if generic_match and "reichelt" not in generic_match.group(1).casefold():
            raise ParserError("REICHELT_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter Reichelt-Belegtyp.")
        raise ParserError("REICHELT_UNSUPPORTED_DOCUMENT_TYPE", "Nicht unterstützter Reichelt-Belegtyp.")

    # An amount with the euro sign after it ("12,34 €", German) or before it ("€12,34", English).
    _AMOUNT = r"(?:([0-9][0-9\.,]*)\s*€|€\s*([0-9][0-9\.,]*))"

    def _extract_total(self, text: str, label: str, net_word: str | None = None) -> Decimal | None:
        """The gross amount on the label's line, or (with ``net_word``) the net amount just below it."""
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if label.casefold() not in line.casefold():
                continue
            if ":" in line and net_word is None:
                value_match = re.search(self._AMOUNT, line)
                if value_match:
                    return parse_decimal(value_match.group(1) or value_match.group(2), locale="de")
            if net_word:
                # "(12,34 € netto)" may be split over two text lines ("(12,34 €" / "netto)"): read three lines as one.
                window = " ".join(lines[index:index + 3])
                net_match = re.search(rf"{self._AMOUNT}\s*{net_word}\b", window, flags=re.IGNORECASE)
                if net_match:
                    return parse_decimal(net_match.group(1) or net_match.group(2), locale="de")
        return None

    def _resolve_nominal_vat_factor(self, factor: Decimal, document_date: date | None = None) -> Decimal:
        candidates = [Decimal("1.19"), Decimal("1.07")]
        if document_date and _REDUCED_VAT_FROM <= document_date <= _REDUCED_VAT_UNTIL:
            candidates += [Decimal("1.16"), Decimal("1.05")]
        for nominal in candidates:
            if abs(factor - nominal) <= Decimal("0.005"):
                return nominal
        raise ParserError(
            "REICHELT_UNSUPPORTED_VAT",
            f"Abgeleiteter MwSt-Faktor {factor:.4f} wird nicht unterstützt (erwartet nahe 1,19 oder 1,07; "
            f"1,16 oder 1,05 nur für Belege vom 01.07.2020 bis 31.12.2020).",
        )

    def _extract_table_lines(self, pages: list[dict[str, Any]], filename: str, document_no: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        current_line: dict[str, Any] | None = None
        done = False

        for page in pages:
            words = page["words"]
            if not words:
                continue

            anchors = self._locate_column_anchors(words) or self._locate_column_anchors_by_chars(page.get("chars") or [])
            if anchors is None:
                continue

            grouped_rows = self._group_words_by_line(words)
            for row in grouped_rows:
                row_text = normalise_unicode_text(" ".join(word["text"] for word in row["words"]))
                if not row_text:
                    continue
                if anchors.top is not None and row["top"] <= anchors.top + 2:
                    continue  # the heading row itself and the letterhead above it
                if "Artikel-Nr." in row_text and "Bezeichnung" in row_text and "Gesamtpreis" in row_text:
                    continue
                if row_text.casefold().startswith(tuple(label.casefold() for label, _ in _TOTAL_LABELS.values())):
                    done = True
                    break

                parsed = self._parse_table_row(row["words"], anchors, filename=filename, document_no=document_no)
                if parsed is None:
                    continue

                if parsed["quantity"] is None and parsed["total_price_gross"] is None:
                    if current_line is not None and parsed["description"]:
                        current_line["description"] = normalise_unicode_text(
                            f"{current_line['description']} {parsed['description']}"
                        )
                    continue

                if parsed["quantity"] is None or parsed["total_price_gross"] is None or parsed["unit_price_gross_printed"] is None:
                    continue

                current_line = {
                    "supplier_part_no": parsed["supplier_part_no"],
                    "description": parsed["description"],
                    "whg": parsed["whg"],
                    "quantity": parsed["quantity"],
                    "unit_price_gross_printed": parsed["unit_price_gross_printed"],
                    "total_price_gross": parsed["total_price_gross"],
                }
                rows.append(current_line)

            if done:
                break

        return rows

    def _locate_column_anchors(self, words: list[dict[str, Any]]) -> _ColumnAnchors | None:
        grouped_rows = self._group_words_by_line(words)
        for row in grouped_rows:
            row_words = row["words"]
            lowered = [normalise_unicode_text(word["text"]).casefold() for word in row_words]
            if not {"artikel-nr.", "bezeichnung", "whg", "menge", "einzelpreis", "gesamtpreis"}.issubset(set(lowered)):
                continue
            positions = {normalise_unicode_text(word["text"]).casefold(): float(word["x0"]) for word in row_words}
            return _ColumnAnchors(
                article=positions["artikel-nr."],
                description=positions["bezeichnung"],
                whg=positions["whg"],
                quantity=positions["menge"],
                unit_price=positions["einzelpreis"],
                total_price=positions["gesamtpreis"],
                top=float(row["top"]),
            )
        return None

    def _locate_column_anchors_by_chars(self, chars: list[dict[str, Any]]) -> _ColumnAnchors | None:
        """Column anchors from the heading row's characters, for headings whose labels run together.

        pdfplumber joins labels into one word when the gap between them is tiny or even negative ("WHGMenge"), so the
        labels are searched in the row's text with spaces removed, in heading order; each anchor is the x position of
        the label's first character.
        """
        rows: dict[int, list[dict[str, Any]]] = {}
        for char in chars:
            if not str(char.get("text", "")).strip():
                continue
            rows.setdefault(int(round(float(char["top"]))), []).append(char)
        for top in sorted(rows):
            row = sorted(rows[top], key=lambda c: float(c["x0"]))
            # characters a little higher or lower on the same row (another font size) belong to it too
            row += [c for t in (top - 1, top + 1) for c in rows.get(t, [])]
            row.sort(key=lambda c: float(c["x0"]))
            text = "".join(normalise_unicode_text(c["text"]) for c in row)
            for labels in _HEADING_LABELS.values():
                positions = []
                start = 0
                for label in labels:
                    found = text.find(label.replace(" ", ""), start)
                    if found < 0:
                        break
                    positions.append(float(row[found]["x0"]))
                    start = found + len(label.replace(" ", ""))
                if len(positions) == len(labels):
                    return _ColumnAnchors(*positions, top=float(top))
        return None

    # Words whose tops differ by at most this much are one row: the English confirmation prints the prices about 2 pt
    # higher than the rest of the line. Table rows are at least 10 pt apart.
    _ROW_TOLERANCE = 3.0

    def _group_words_by_line(self, words: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for word in sorted(words, key=lambda item: float(item["top"])):
            top = float(word["top"])
            if rows and top - rows[-1]["first_top"] <= self._ROW_TOLERANCE:
                rows[-1]["words"].append(word)
            else:
                rows.append({"first_top": top, "words": [word]})
        return [
            {"top": int(round(row["first_top"])), "words": sorted(row["words"], key=lambda item: float(item["x0"]))}
            for row in rows
        ]

    def _parse_table_row(
        self,
        row_words: list[dict[str, Any]],
        anchors: _ColumnAnchors,
        filename: str,
        document_no: str,
    ) -> dict[str, Any] | None:
        cells = {
            "article": [],
            "description": [],
            "whg": [],
            "quantity": [],
            "unit_price": [],
            "total_price": [],
        }
        for word in row_words:
            text = normalise_unicode_text(word["text"])
            if not text:
                continue
            x0 = float(word["x0"])
            if x0 < anchors.description:
                cells["article"].append(text)
            elif x0 < anchors.whg:
                cells["description"].append(text)
            elif x0 < anchors.quantity:
                cells["whg"].append(text)
            elif x0 < anchors.unit_price:
                cells["quantity"].append(text)
            elif x0 < anchors.total_price:
                cells["unit_price"].append(text)
            else:
                cells["total_price"].append(text)

        supplier_part_no = normalise_unicode_text(" ".join(cells["article"]))
        description = normalise_unicode_text(" ".join(cells["description"]))
        whg = normalise_unicode_text(" ".join(cells["whg"]))
        quantity_text = normalise_unicode_text(" ".join(cells["quantity"]))
        unit_text = normalise_unicode_text(" ".join(cells["unit_price"]))
        total_text = normalise_unicode_text(" ".join(cells["total_price"]))

        if not supplier_part_no and not description:
            return None

        quantity = None
        if quantity_text:
            if not quantity_text.isdigit():
                return None
            quantity = int(quantity_text)

        unit_price = self._parse_euro_price(unit_text, filename=filename, document_no=document_no, field_name="Einzelpreis")
        total_price = self._parse_euro_price(total_text, filename=filename, document_no=document_no, field_name="Gesamtpreis")

        return {
            "supplier_part_no": supplier_part_no,
            "description": description,
            "whg": whg,
            "quantity": quantity,
            "unit_price_gross_printed": unit_price,
            "total_price_gross": total_price,
        }

    def _parse_euro_price(self, value: str, filename: str, document_no: str, field_name: str) -> Decimal | None:
        text = normalise_unicode_text(value)
        if not text:
            return None
        foreign_currency_patterns = (
            r"\bCHF\b",
            r"\bUSD\b",
            r"\bGBP\b",
            r"\$",
            r"£",
            r"¥",
        )
        for pattern in foreign_currency_patterns:
            if re.search(pattern, text, flags=re.IGNORECASE):
                raise ParserError(
                    "REICHELT_FOREIGN_CURRENCY",
                    f"{filename or document_no}: {field_name} enthält eine Nicht-EUR-Währung ({text!r})."
                )
        return parse_decimal(text, locale="de").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
