"""Conrad invoice parser.

Conrad has changed its invoice layout over the years. Every layout has one
reader function that turns the PDF into a ``_RawDocument``; all checks, the
gross/net handling and the result format are shared in ``_finish``.

Adding a layout means: one reader function, one entry in ``_LAYOUTS`` (with the
markers that identify it) and one sample.

Conrad prints GROSS prices. The net unit price is derived per line from the
tax class legend of the document.

Layout C is not an invoice: the order-confirmation e-mail ("Ihre Bestelleingangsbestätigung") that Conrad sent
until July 2020 instead of a PDF invoice, saved from Apple Mail as PDF (ADR 0018). It has no title and no tax block,
so it is recognised before the title check and finished by ``_finish_confirmation``.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable

from .errors import ParserError
from .formats import normalise_unicode_text, parse_date, parse_decimal

AMOUNT = r"-?\d[\d.]*,\d{2}"
ARTICLE_NO = re.compile(r"\d{6,7}")
LEGEND_RE = re.compile(r"StK\.?\s*(\d+)\s*:\s*(\d+(?:,\d+)?)\s*%")
PARTIAL_DELIVERY_RE = re.compile(r"Teillieferungen\.?\s*\((\d+)\s*/\s*(\d+)\)")
PER_UNIT_RE = re.compile(r"Preis\s*/\s*(\d[\d.]*)\s*ST", re.IGNORECASE)
INFO_BLOCK_RE = re.compile(r"Folgende Artikel werden\s+(.+?)\s*:?$", re.IGNORECASE)
# Charges that are part of the final amount but are no article line (seen: "Versandkostenpauschale 4,95").
CHARGE_LABEL_RE = re.compile(r"Versand\w*", re.IGNORECASE)
POSITIVE_AMOUNT = r"\d[\d.]*,\d{2}"
ROW_TOLERANCE = 3.0

_CENT = Decimal("0.01")
_FOUR = Decimal("0.0001")

# Order numbers an invoice shows (only layout B prints one, in its internal remarks; ADR 0018, D6 a).
ORDER_NO_RE = re.compile(r"Interne Vermerke:\s*D_IN\s*(\d{10})\b")

# Layout C (order confirmations): the last order the owner received without a PDF invoice (ADR 0018, D1).
CONFIRMATION_CUTOFF = date(2020, 7, 20)
CONFIRMATION_VAT = Decimal("19")  # assumed for every line, the e-mail names no rate (ADR 0018, D2)
CONFIRMATION_SKIP_LIST = "Conrad order confirmations"  # name of their list in the mapping's skip_keywords
CONFIRMATION_PREFIX = "BE-"  # document number BE-<Bestellnummer>: never equal to an invoice number (ADR 0018)
TABLE_HEAD_C = r"^\s*Menge\s+Artikel\s+Bezeichnung\s+Einzelpreis\s+Summe\s*$"
# The two money formats of the e-mails, one per document: "0,33 €" (until 2017) and "EUR 0.51" (later).
MONEY_C = {
    "comma": r"-?\d{1,3}(?:\.\d{3})*,\d{2,5}\s*€",
    "point": r"EUR\s*-?\d{1,3}(?:,\d{3})*\.\d{2,5}",
}


@dataclass
class _RawLine:
    supplier_part_no: str
    description: str
    quantity: int
    tax_class: str
    printed_unit_price: Decimal
    total: Decimal


@dataclass
class _TaxRow:
    tax_class: str
    net: Decimal
    rate: Decimal
    vat: Decimal


@dataclass
class _RawDocument:
    invoice_no: str
    invoice_date: Any
    lines: list[_RawLine] = field(default_factory=list)
    discounts: list[tuple[str, Decimal]] = field(default_factory=list)
    charges: list[tuple[str, Decimal]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tax_rows: list[_TaxRow] = field(default_factory=list)
    legend: dict[str, Decimal] = field(default_factory=dict)
    endbetrag: Decimal | None = None
    order_numbers: list[str] = field(default_factory=list)


@dataclass
class _Context:
    pages: list[dict[str, Any]]
    text: str


# --------------------------------------------------------------------------- shared helpers


def _money(value: str) -> Decimal:
    return parse_decimal(value, locale="de")


def _header_value(text: str, labels: tuple[str, ...]) -> str:
    for label in labels:
        match = re.search(rf"{re.escape(label)}[ \t]*[:.]?[ \t]*(\S.*)$", text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(1).strip()
    return ""


def _per_unit_divisor(description: str) -> int:
    match = PER_UNIT_RE.search(description)
    return int(match.group(1).replace(".", "")) if match else 1


def _parse_legend(text: str) -> dict[str, Decimal]:
    return {tax_class: _money(rate) for tax_class, rate in LEGEND_RE.findall(text)}


def _partial_delivery_note(text: str) -> str | None:
    match = PARTIAL_DELIVERY_RE.search(text)
    return f"Teillieferung {match.group(1)}/{match.group(2)}" if match else None


def _separate_delivery_note(kind: str, quantity: int, article_no: str) -> str:
    return f"{kind}: {quantity} × {article_no}"


def _document_title(pages: list[dict[str, Any]]) -> str:
    """Title of the document: the largest bold text near the top of page 1."""
    words = pages[0].get("words") or []
    bold = [
        w
        for w in words
        if "bold" in str(w.get("fontname", "")).casefold() and float(w.get("size", 0)) >= 9.5 and float(w["top"]) < 250
    ]
    if bold:
        largest = max(float(w["size"]) for w in bold)
        title_words = [w for w in bold if float(w["size"]) == largest]
        first_top = min(float(w["top"]) for w in title_words)
        row = sorted((w for w in title_words if abs(float(w["top"]) - first_top) <= 2), key=lambda w: float(w["x0"]))
        return normalise_unicode_text(" ".join(w["text"] for w in row))
    for line in pages[0]["text"].splitlines():
        if line.strip():
            return normalise_unicode_text(line)
    return ""


# Titles of other documents Conrad puts into the same PDF as an invoice (a "bundle"): a delivery note on page 1, a
# customer-card page, then the invoice.
_BUNDLE_FIRST_TITLES = ("lieferschein",)
_BUNDLE_OTHER_TITLES = ("lieferschein", "kundenkarte", "conrad kundenkarte")
# Titles a refusal may quote. Anything else is not quoted: without a bold title the first text line is taken, and in
# an e-mail that is the greeting with the customer's name (ADR 0018, addendum 5).
_KNOWN_TITLES = _BUNDLE_OTHER_TITLES + ("rechnung", "gutschrift", "auftragsbestätigung", "bestellbestätigung",
                                        "angebot", "mahnung", "zahlungserinnerung", "storno", "stornorechnung")


def _invoice_pages_of_bundle(pages: list[dict[str, Any]], first_title: str) -> tuple[int, int] | None:
    """(first, last) index of the invoice pages in a bundle that starts with a delivery note, or None.

    The invoice starts at the first later page titled "Rechnung" and runs until the next page that starts another
    known document; pages in between without a title of their own are its continuation pages.
    """
    if first_title.casefold() not in _BUNDLE_FIRST_TITLES:
        return None
    titles = [_document_title([page]).casefold() for page in pages]
    starts = [index for index, title in enumerate(titles) if index > 0 and title == "rechnung"]
    if len(starts) != 1:
        return None  # no invoice, or more than one: refuse rather than guess
    first = last = starts[0]
    while last + 1 < len(pages) and titles[last + 1] not in _BUNDLE_OTHER_TITLES and titles[last + 1] != "rechnung":
        last += 1
    return first, last


# --------------------------------------------------------------------------- layout A (text based)


def _read_layout_a(ctx: _Context) -> _RawDocument:
    text = ctx.text
    invoice_no = _header_value(text, ("Rechnungs-Nr.", "Rechnung Nr"))
    date_text = _header_value(text, ("Rechnungs-/Leistungsdatum", "Rechnungsdatum"))
    if not invoice_no:
        raise ParserError("CONRAD_NO_DOCUMENT_NUMBER", "Conrad-Belegnummer konnte im Kopfbereich nicht gefunden werden.")
    if not date_text:
        raise ParserError("CONRAD_NO_DOCUMENT_DATE", "Conrad-Belegdatum konnte im Kopfbereich nicht gefunden werden.")
    raw = _RawDocument(invoice_no=invoice_no, invoice_date=parse_date(date_text, locale="de"))
    partial = _partial_delivery_note(text)
    if partial:
        raw.notes.append(partial)

    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(r"\s*Menge\s+StK\s+Einzelpreis\s+Gesamtpreis", line)), None)
    if start is None:
        start = next((i for i, line in enumerate(lines) if "art.-nr." in line.casefold()), None)
    if start is None:
        raise ParserError("CONRAD_NO_TABLE_HEADER", "Conrad-Tabellenkopf wurde nicht gefunden.")

    item_re = re.compile(
        r"^(?P<pos>\d+)\s+(?P<no>\S+)\s+(?P<desc>.+?)\s+(?P<qty>\d+)\s+(?P<tax>\d+)\s+"
        rf"(?P<unit>\d[\d.]*,\d+)\s+(?P<total>{AMOUNT})$"
    )
    info_re = re.compile(r"^(?P<no>\d{6,7})\s+(?P<desc>.+?)\s+(?P<qty>\d+)$")
    discount_re = re.compile(rf"^(?P<label>[^\d\s].*?)\s+(?P<amount>-\d[\d.]*,\d{{2}})$")
    charge_re = re.compile(rf"^(?P<label>{CHARGE_LABEL_RE.pattern}.*?)\s+(?P<amount>{POSITIVE_AMOUNT})$", re.IGNORECASE)

    info_kind = ""
    for line in lines[start + 1 :]:
        stripped = normalise_unicode_text(line)
        if not stripped:
            continue
        if stripped.casefold().startswith("summe nettowert"):
            break
        if re.match(r"Menge\s+StK\s+Einzelpreis\s+Gesamtpreis", stripped) or PARTIAL_DELIVERY_RE.search(stripped):
            continue
        item = item_re.match(stripped)
        if item:
            raw.lines.append(
                _RawLine(
                    supplier_part_no=item.group("no"),
                    description=item.group("desc").strip(),
                    quantity=int(item.group("qty")),
                    tax_class=item.group("tax"),
                    printed_unit_price=_money(item.group("unit")),
                    total=_money(item.group("total")),
                )
            )
            continue
        block = INFO_BLOCK_RE.match(stripped)
        if block:
            info_kind = block.group(1)
            continue
        info = info_re.match(stripped) if info_kind else None
        if info:
            raw.notes.append(_separate_delivery_note(info_kind, int(info.group("qty")), info.group("no")))
            continue
        discount = discount_re.match(stripped)
        if discount:
            raw.discounts.append((discount.group("label"), _money(discount.group("amount"))))
            continue
        charge = charge_re.match(stripped)
        if charge:
            raw.charges.append((charge.group("label"), _money(charge.group("amount"))))
        raw.notes.append(stripped)

    raw.legend = _parse_legend(text)
    for rate_text, net, vat in re.findall(rf"USt\.\s*(\d+(?:,\d+)?)\s*%\s*aus\s*({AMOUNT})\s+({AMOUNT})", text):
        rate = _money(rate_text)
        tax_class = next((key for key, value in raw.legend.items() if value == rate), "")
        raw.tax_rows.append(_TaxRow(tax_class=tax_class, net=_money(net), rate=rate, vat=_money(vat)))

    endbetrag = re.search(rf"Endbetrag\s*({AMOUNT})", text) or re.search(rf"Summe\s+Bruttowert\s*({AMOUNT})", text)
    raw.endbetrag = _money(endbetrag.group(1)) if endbetrag else None
    return raw


# --------------------------------------------------------------------------- layout B (word positions)


@dataclass(frozen=True)
class _Columns:
    header_bottom: float
    article_limit: float
    desc_limit: float
    stk_right: float
    menge_right: float
    einzel_right: float
    gesamt_right: float

    def column(self, word: dict[str, Any]) -> str:
        x1 = float(word["x1"])
        if x1 <= self.article_limit:
            return "article"
        if x1 <= self.desc_limit:
            return "desc"
        if x1 <= (self.stk_right + self.menge_right) / 2:
            return "stk"
        if x1 <= (self.menge_right + self.einzel_right) / 2:
            return "menge"
        if x1 <= (self.einzel_right + self.gesamt_right) / 2:
            return "einzel"
        return "gesamt"


def _word_text(word: dict[str, Any]) -> str:
    return normalise_unicode_text(word["text"])


def _find_word(words: list[dict[str, Any]], text: str) -> dict[str, Any] | None:
    return next((w for w in words if _word_text(w).casefold() == text.casefold()), None)


def _locate_columns(words: list[dict[str, Any]]) -> _Columns | None:
    anchor = _find_word(words, "Bestell-Nr.")
    if anchor is None:
        return None
    row = [w for w in words if abs(float(w["top"]) - float(anchor["top"])) <= 3]
    by_text = {_word_text(w).casefold(): w for w in row}
    needed = ("artikelbezeichnung", "stk.", "menge", "einzelpreis", "gesamtpreis")
    if any(key not in by_text for key in needed):
        return None
    gesamt_right = max(float(by_text[key]["x1"]) for key in ("gesamtpreis", "eur") if key in by_text)
    return _Columns(
        header_bottom=max(float(w["bottom"]) for w in row),
        article_limit=float(by_text["artikelbezeichnung"]["x0"]) - 3,
        desc_limit=float(by_text["stk."]["x0"]) - 2,
        stk_right=float(by_text["stk."]["x1"]),
        menge_right=float(by_text["menge"]["x1"]),
        einzel_right=float(by_text["einzelpreis"]["x1"]),
        gesamt_right=gesamt_right,
    )


def _values_under_labels(words: list[dict[str, Any]], labels: tuple[str, ...]) -> list[str]:
    found = []
    for label in labels:
        word = _find_word(words, label)
        if word is None:
            raise ParserError("CONRAD_HEADER_LABEL_MISSING", f"Conrad-Kopfzeile '{label}' wurde nicht gefunden.")
        found.append(word)
    order = sorted(found, key=lambda w: float(w["x0"]))
    values = {}
    for index, word in enumerate(order):
        limit = float(order[index + 1]["x0"]) - 3 if index + 1 < len(order) else float(word["x0"]) + 90
        below = [
            w
            for w in words
            if 0 < float(w["top"]) - float(word["top"]) < 25 and float(word["x0"]) - 6 <= float(w["x0"]) < limit
        ]
        if not below:
            values[id(word)] = ""
            continue
        first_top = min(float(w["top"]) for w in below)
        row = sorted((w for w in below if abs(float(w["top"]) - first_top) <= 2), key=lambda w: float(w["x0"]))
        values[id(word)] = " ".join(_word_text(w) for w in row)
    return [values[id(word)] for word in found]


def _cluster_rows(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (float(w["top"]), float(w["x0"]))):
        if rows and abs(float(word["top"]) - float(rows[-1][0]["top"])) <= 2.5:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: float(w["x0"])) for row in rows]


def _cells(words: list[dict[str, Any]], columns: _Columns) -> dict[str, str]:
    cells: dict[str, list[str]] = {name: [] for name in ("article", "desc", "stk", "menge", "einzel", "gesamt")}
    for word in sorted(words, key=lambda w: float(w["x0"])):
        cells[columns.column(word)].append(_word_text(word))
    return {name: " ".join(parts) for name, parts in cells.items()}


def _page_entries(page: dict[str, Any], columns: _Columns) -> list[dict[str, Any]]:
    words = page["words"]
    stops = [
        float(w["top"])
        for w in words
        if _word_text(w).casefold() in ("endbetrag", "bankeinzug") and float(w["top"]) > columns.header_bottom
    ]
    bottom = min(stops) if stops else float("inf")
    body = [
        w
        for w in words
        if float(w["top"]) >= columns.header_bottom - 0.5
        and float(w["top"]) < bottom
        and float(w["x1"]) <= columns.gesamt_right + 8
    ]
    anchors = sorted(
        (w for w in body if columns.column(w) == "article" and ARTICLE_NO.fullmatch(_word_text(w))),
        key=lambda w: float(w["top"]),
    )
    anchor_ids = {id(w) for w in anchors}
    groups: dict[int, list[dict[str, Any]]] = {id(a): [a] for a in anchors}
    free = []
    for word in body:
        if id(word) in anchor_ids:
            continue
        nearest = min(anchors, key=lambda a: abs(float(a["top"]) - float(word["top"])), default=None)
        if nearest is not None and abs(float(nearest["top"]) - float(word["top"])) <= ROW_TOLERANCE:
            groups[id(nearest)].append(word)
        else:
            free.append(word)

    entries = []
    for anchor in anchors:
        entries.append({"kind": "item", "top": float(anchor["top"]), "cells": _cells(groups[id(anchor)], columns)})
    for row in _cluster_rows(free):
        entries.append(
            {
                "kind": "free",
                "top": float(row[0]["top"]),
                "cells": _cells(row, columns),
                "text": " ".join(_word_text(w) for w in row),
            }
        )
    return sorted(entries, key=lambda e: e["top"])


def _read_layout_b(ctx: _Context) -> _RawDocument:
    pages = ctx.pages
    if not any(page.get("words") for page in pages):
        raise ParserError("CONRAD_NO_WORD_POSITIONS", "Conrad-Layout B benötigt die Wortpositionen aus der PDF-Datei.")

    first_words = pages[0].get("words") or []
    invoice_no, _customer_no, date_text = _values_under_labels(
        first_words, ("Rechnungs-Nr.", "Kundennummer", "Rechnungs-/Lief.datum")
    )
    if not invoice_no:
        raise ParserError("CONRAD_NO_DOCUMENT_NUMBER", "Conrad-Belegnummer konnte im Kopfbereich nicht gefunden werden.")
    if not date_text:
        raise ParserError("CONRAD_NO_DOCUMENT_DATE", "Conrad-Belegdatum konnte im Kopfbereich nicht gefunden werden.")
    raw = _RawDocument(invoice_no=invoice_no, invoice_date=parse_date(date_text, locale="de"))

    partial = _partial_delivery_note(ctx.text)
    if partial:
        raw.notes.append(partial)

    columns = None
    entries: list[dict[str, Any]] = []
    for page in pages:
        words = page.get("words") or []
        columns = _locate_columns(words) or columns
        if columns is None:
            continue
        entries.extend(_page_entries(page, columns))
    if columns is None:
        raise ParserError("CONRAD_NO_TABLE_HEADER", "Conrad-Tabellenkopf (Bestell-Nr.) wurde nicht gefunden.")

    info_kind = ""
    in_totals = False
    for entry in entries:
        cells = entry["cells"]
        if entry["kind"] == "item":
            if not cells["gesamt"]:
                quantity = cells["menge"]
                if not quantity.isdigit():
                    raise ParserError("CONRAD_LINE_UNREADABLE", f"Zeile {cells['article']} ohne Preis hat keine gültige Menge ({quantity!r}).")
                raw.notes.append(_separate_delivery_note(info_kind or "separat geliefert", int(quantity), cells["article"]))
                continue
            if not cells["menge"].isdigit() or not re.fullmatch(r"\d+", cells["stk"]):
                raise ParserError(
                    "CONRAD_LINE_UNREADABLE",
                    f"Zeile {cells['article']}: Menge ({cells['menge']!r}) oder Steuerklasse ({cells['stk']!r}) nicht lesbar."
                )
            raw.lines.append(
                _RawLine(
                    supplier_part_no=cells["article"],
                    description=cells["desc"],
                    quantity=int(cells["menge"]),
                    tax_class=cells["stk"],
                    printed_unit_price=_money(cells["einzel"]),
                    total=_money(cells["gesamt"]),
                )
            )
            continue

        text = entry["text"]
        netto = re.match(rf"NETTO\s+(?P<net>{AMOUNT})", text)
        if netto:
            in_totals = True
            rate = re.search(r"(\d+(?:,\d+)?)\s*%", text)
            if not rate or not cells["stk"] or not re.fullmatch(AMOUNT, cells["einzel"]):
                raise ParserError("CONRAD_NETTO_ROW_INCOMPLETE", f"NETTO-Zeile ist unvollständig: {text!r}.")
            raw.tax_rows.append(
                _TaxRow(tax_class=cells["stk"], net=_money(netto.group("net")), rate=_money(rate.group(1)), vat=_money(cells["einzel"]))
            )
        elif LEGEND_RE.match(text):
            in_totals = True
            raw.legend.update(_parse_legend(text))
        elif INFO_BLOCK_RE.match(text) and not in_totals:
            info_kind = INFO_BLOCK_RE.match(text).group(1)
        elif in_totals:
            continue
        elif re.fullmatch(r"-\d[\d.]*,\d{2}", cells["gesamt"]) and not cells["menge"]:
            raw.discounts.append((cells["desc"], _money(cells["gesamt"])))
        elif CHARGE_LABEL_RE.match(cells["desc"]) and re.fullmatch(POSITIVE_AMOUNT, cells["gesamt"]) and not cells["menge"]:
            raw.charges.append((cells["desc"], _money(cells["gesamt"])))
            raw.notes.append(text)
        else:
            raw.notes.append(text)

    endbetrag = None
    for page in pages:
        words = page.get("words") or []
        label = _find_word(words, "Endbetrag")
        if label is None:
            continue
        amounts = [
            _word_text(w)
            for w in words
            if abs(float(w["top"]) - float(label["top"])) <= 4
            and float(w["x0"]) > float(label["x1"])
            and re.fullmatch(AMOUNT, _word_text(w))
        ]
        if amounts:
            endbetrag = _money(amounts[-1])
    raw.endbetrag = endbetrag
    return raw


# --------------------------------------------------------------------------- layout C (order-confirmation e-mail)


def _money_format_c(text: str) -> str:
    """The one money format of the document, from its "Gesamtpreis" line: "comma" or "point"."""
    found = [name for name, amount in MONEY_C.items()
             if re.search(rf"^\s*Gesamtpreis\s+{amount}\s*$", text, flags=re.MULTILINE)]
    if len(found) != 1:
        raise ParserError("CONRAD_MONEY_FORMAT_UNKNOWN",
                          "Das Zahlenformat der Bestelleingangsbestätigung ist nicht erkennbar "
                          "(erwartet: 'Gesamtpreis 1,23 €' oder 'Gesamtpreis EUR 1.23').")
    return found[0]


def _money_c(value: str, money_format: str) -> Decimal:
    """An amount in the document's own format; "." is a decimal point in the point format, never a thousands mark."""
    text = re.sub(r"\s", "", value).replace("EUR", "").replace("€", "")
    text = text.replace(".", "").replace(",", ".") if money_format == "comma" else text.replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ParserError("FORMAT_INVALID_NUMBER", f"Invalid numeric value: {value!r}") from exc


def _read_layout_c(ctx: _Context) -> _RawDocument:
    """From the table head to "Gesamtpreis"; the mail header above and the terms pages below are never read."""
    text = ctx.text
    number = re.search(r"Bestellnummer:\s*(\d+)", text)
    if not number:
        raise ParserError("CONRAD_NO_DOCUMENT_NUMBER", "Conrad-Bestellnummer wurde in der Bestellübersicht nicht gefunden.")
    received = re.search(r"Bestelleingang:\s*(\d{1,2}\.\d{1,2}\.\d{4})", text)
    if not received:
        raise ParserError("CONRAD_NO_DOCUMENT_DATE", "Conrad-Bestelleingang (Datum) wurde nicht gefunden.")
    order_date = parse_date(received.group(1), locale="de")
    if order_date > CONFIRMATION_CUTOFF:
        raise ParserError(
            "CONRAD_CONFIRMATION_AFTER_CUTOFF",
            f"Bestelleingangsbestätigung vom {order_date:%d.%m.%Y}: nur Bestellungen bis {CONFIRMATION_CUTOFF:%d.%m.%Y} "
            "werden aus der Bestätigung gelesen; für spätere gibt es eine Rechnung von Conrad, bitte diese importieren.",
        )
    money_format = _money_format_c(text)
    amount = MONEY_C[money_format]
    raw = _RawDocument(invoice_no=CONFIRMATION_PREFIX + number.group(1), invoice_date=order_date,
                       order_numbers=[number.group(1)])

    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(TABLE_HEAD_C, line)), None)
    if start is None:
        raise ParserError("CONRAD_NO_TABLE_HEADER", "Conrad-Tabellenkopf (Menge Artikel Bezeichnung) wurde nicht gefunden.")
    item_re = re.compile(rf"^(?P<qty>\d+)\s+(?P<unit>Stück|Set\(s\))\s+(?P<no>\d{{6,7}})\s+(?P<desc>.+?)\s+"
                         rf"(?P<price>{amount})\s+(?P<total>{amount})$")
    total_re = re.compile(rf"^(?P<label>[^\d\s-].*?)\s+(?P<amount>{amount})$")
    for line in lines[start + 1:]:
        stripped = normalise_unicode_text(line)
        if not stripped or stripped.startswith("Lieferung:"):
            continue
        item = item_re.match(stripped)
        if item:
            description = item.group("desc").strip()
            if item.group("unit") == "Set(s)" and "set" not in description.casefold():
                description += " (Set)"  # the number ordered is a number of sets (ADR 0018, D5)
            raw.lines.append(_RawLine(supplier_part_no=item.group("no"), description=description,
                                      quantity=int(item.group("qty")), tax_class="",
                                      printed_unit_price=_money_c(item.group("price"), money_format),
                                      total=_money_c(item.group("total"), money_format)))
            continue
        total = total_re.match(stripped)
        if total:
            label, value = total.group("label").strip(), _money_c(total.group("amount"), money_format)
            if label.casefold() == "gesamtpreis":
                raw.endbetrag = value
                break
            if label.casefold() == "zwischensumme":
                continue  # a subtotal, not a charge
            if value < 0:
                raw.discounts.append((label, value))
                continue
            if CHARGE_LABEL_RE.match(label):
                raw.charges.append((label, value))
                continue
        raise ParserError("CONRAD_LINE_UNREADABLE", f"Zeile der Bestellübersicht nicht lesbar: {stripped[:70]!r}.")
    return raw


def _finish_confirmation(raw: _RawDocument, filename: str, supplier: str) -> dict[str, Any]:
    """Result of layout C: checks a and d (no tax block), 19 % assumed, free lines skipped (ADR 0018)."""
    label = f"{filename} ({raw.invoice_no})" if filename else raw.invoice_no
    if not raw.lines:
        raise ParserError("CONRAD_NO_LINES", f"{label}: Es konnten keine Conrad-Zeilen gelesen werden.")
    if raw.endbetrag is None:
        raise ParserError("CONRAD_NO_TOTAL", f"{label}: Der Gesamtpreis wurde nicht gefunden.")

    warnings: list[str] = []
    warning_codes: list[str] = []
    discount_total, charges_total = _check_a(raw, label, warnings, warning_codes)
    factor = Decimal(1) + CONFIRMATION_VAT / Decimal(100)
    lines, skipped = [], []
    for position, raw_line in enumerate(raw.lines, start=1):
        if raw_line.quantity <= 0:
            raise ParserError("CONRAD_QUANTITY_NOT_POSITIVE", f"{label}: Menge von {raw_line.supplier_part_no} ist nicht positiv.")
        gross_unit = _check_d(raw_line, 1, label, warnings, warning_codes)
        line = {
            "supplier": supplier,
            "position": str(position),
            "supplier_part_no": raw_line.supplier_part_no,
            "mf_part_no": "",
            "description": raw_line.description,
            "quantity": raw_line.quantity,
            "unit_price": (gross_unit / factor).quantize(_FOUR, rounding=ROUND_HALF_UP),
            "gross_unit_price": gross_unit,
            "printed_unit_price_gross": raw_line.printed_unit_price,
            "line_total_gross": raw_line.total,
            "vat_rate": CONFIRMATION_VAT,
            "tax_class": "",
            "currency": "EUR",
        }
        if raw_line.total == 0:
            skipped.append({**line, "reason": "free"})  # free goods (ADR 0018, D3)
        else:
            lines.append(line)

    notes = [f"MwSt.-Satz {CONFIRMATION_VAT} % angenommen (die Bestelleingangsbestätigung nennt keinen Satz); "
             "Nettopreis = Bruttopreis / 1,19."]
    for text, value in raw.discounts:
        shown = f"{value:.2f}".replace(".", ",")
        notes.append(f"Rabatt: {text} {shown} (nicht auf die Zeilen verteilt; Preise nur Richtwerte)")

    return {
        "supplier": supplier,
        "document_type": "order_confirmation",
        "document_title": "Bestelleingangsbestätigung",
        "layout": "C",
        "invoice_no": raw.invoice_no,
        "invoice_date": raw.invoice_date,
        "price_basis": "gross",
        "net_total": None,  # not printed
        "gross_total": raw.endbetrag,
        "document_total": raw.endbetrag,
        "discount_total": discount_total,
        "charges_total": charges_total,
        "notes": notes,
        "lines": lines,
        "skipped": skipped,
        "order_numbers": list(raw.order_numbers),
        "skip_existing": True,  # parts that exist already are not touched (ADR 0018, D6)
        "skip_list": CONFIRMATION_SKIP_LIST,  # the mapping's skip list for these e-mails, not the invoices' (ADR 0018)
        "warning": "\n".join(warnings),
        "warnings": warnings,
        "warning_codes": warning_codes,
    }


# --------------------------------------------------------------------------- layout registry


@dataclass(frozen=True)
class _Layout:
    name: str
    markers: tuple[tuple[str, Callable[[str], bool]], ...]
    reader: Callable[[_Context], _RawDocument]


def _contains(needle: str) -> Callable[[str], bool]:
    return lambda text: needle.casefold() in text.casefold()


def _matches(pattern: str) -> Callable[[str], bool]:
    return lambda text: re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE) is not None


_LAYOUTS = (
    _Layout(
        name="A",
        markers=(("Art.-Nr.", _contains("Art.-Nr.")), ("Summe Nettowert", _matches(r"Summe\s+Nettowert"))),
        reader=_read_layout_a,
    ),
    _Layout(
        name="B",
        markers=(("Bestell-Nr.", _contains("Bestell-Nr.")), ("NETTO-Summenzeile", _matches(rf"^\s*NETTO\s+{AMOUNT}"))),
        reader=_read_layout_b,
    ),
    _Layout(
        name="C",
        markers=(("Bestellübersicht", _contains("Bestellübersicht")), ("Bestelleingang:", _contains("Bestelleingang:")),
                 ("Tabellenkopf Menge/Artikel/Bezeichnung", _matches(TABLE_HEAD_C))),
        reader=_read_layout_c,
    ),
)


def _is_order_confirmation(text: str) -> bool:
    cleaned = normalise_unicode_text(text)
    return all(check(cleaned) for _label, check in _LAYOUTS[2].markers)


def detect_layout(text: str) -> _Layout:
    cleaned = normalise_unicode_text(text)
    complete = []
    report = []
    for layout in _LAYOUTS:
        found = [label for label, check in layout.markers if check(cleaned)]
        missing = [label for label, _check in layout.markers if label not in found]
        report.append(
            f"Layout {layout.name}: gefunden: {', '.join(found) or 'nichts'}; fehlend: {', '.join(missing) or 'nichts'}"
        )
        if not missing:
            complete.append(layout)
    if len(complete) == 1:
        return complete[0]
    reason = "Das Conrad-Layout ist mehrdeutig" if complete else "Unbekanntes Conrad-Layout"
    error_code = "CONRAD_LAYOUT_AMBIGUOUS" if complete else "CONRAD_LAYOUT_UNKNOWN"
    raise ParserError(error_code, f"{reason}. " + " | ".join(report))


# --------------------------------------------------------------------------- shared checks and result


def _check_a(raw: _RawDocument, label: str, warnings: list[str], warning_codes: list[str]) -> tuple[Decimal, Decimal]:
    """Check a: line totals + discounts + charges = final amount. Returns (discount total, charges total)."""
    discount_total = sum((amount for _text, amount in raw.discounts), Decimal("0.00"))
    charges_total = sum((amount for _text, amount in raw.charges), Decimal("0.00"))
    lines_total = sum((line.total for line in raw.lines), Decimal("0.00"))
    if lines_total + discount_total + charges_total != raw.endbetrag:
        warning_codes.append("CONRAD_CHECK_A")
        warnings.append(
            f"{label}: Prüfung a fehlgeschlagen (Summe Gesamtpreise {lines_total:.2f} + Rabatte {discount_total:.2f} "
            f"+ Versandkosten {charges_total:.2f} "
            f"!= Endbetrag {raw.endbetrag:.2f})."
        )
    return discount_total, charges_total


def _check_d(raw_line: _RawLine, divisor: int, label: str, warnings: list[str], warning_codes: list[str]) -> Decimal:
    """Check d: line total / quantity = printed unit price (per piece). Returns the gross unit price (4 decimals)."""
    gross_unit = (raw_line.total / Decimal(raw_line.quantity)).quantize(_FOUR, rounding=ROUND_HALF_UP)
    printed_per_piece = raw_line.printed_unit_price / Decimal(divisor)
    deviation = abs(raw_line.total / Decimal(raw_line.quantity) - printed_per_piece)
    if deviation > Decimal("0.005"):
        warning_codes.append("CONRAD_CHECK_D")
        warnings.append(
            f"{label}: Prüfung d fehlgeschlagen für {raw_line.supplier_part_no} "
            f"(Gesamtpreis ÷ Menge = {gross_unit:.4f}, gedruckter Einzelpreis {printed_per_piece:.4f})."
        )
    return gross_unit


def _finish(raw: _RawDocument, layout: str, filename: str, supplier: str) -> dict[str, Any]:
    label = f"{filename} ({raw.invoice_no})" if filename else raw.invoice_no
    if not raw.lines:
        raise ParserError("CONRAD_NO_LINES", f"{label}: Es konnten keine Conrad-Zeilen gelesen werden.")
    if not raw.tax_rows:
        raise ParserError("CONRAD_NO_TAX_BLOCK", f"{label}: Der Steuerblock (Nettowert und Umsatzsteuer) wurde nicht gefunden.")
    if raw.endbetrag is None:
        raise ParserError("CONRAD_NO_TOTAL", f"{label}: Der Endbetrag wurde nicht gefunden.")

    warnings: list[str] = []
    warning_codes: list[str] = []
    discount_total, charges_total = _check_a(raw, label, warnings, warning_codes)
    net_sum = sum((row.net for row in raw.tax_rows), Decimal("0.00"))
    vat_sum = sum((row.vat for row in raw.tax_rows), Decimal("0.00"))
    if net_sum + vat_sum != raw.endbetrag:
        warning_codes.append("CONRAD_CHECK_B")
        warnings.append(
            f"{label}: Prüfung b fehlgeschlagen (Summe NETTO {net_sum:.2f} + Umsatzsteuer {vat_sum:.2f} "
            f"!= Endbetrag {raw.endbetrag:.2f})."
        )
    for row in raw.tax_rows:
        expected = row.net * row.rate / Decimal(100)
        if abs(expected - row.vat) > _CENT:
            warning_codes.append("CONRAD_CHECK_C")
            warnings.append(
                f"{label}: Prüfung c fehlgeschlagen für Steuerklasse {row.tax_class or '?'} "
                f"(NETTO × Satz = {expected:.2f}, gedruckte Umsatzsteuer {row.vat:.2f})."
            )

    lines = []
    missing_classes: dict[str, list[str]] = {}
    for position, raw_line in enumerate(raw.lines, start=1):
        if raw_line.quantity <= 0:
            raise ParserError("CONRAD_QUANTITY_NOT_POSITIVE", f"{label}: Menge von {raw_line.supplier_part_no} ist nicht positiv.")
        gross_unit = _check_d(raw_line, _per_unit_divisor(raw_line.description), label, warnings, warning_codes)
        rate = raw.legend.get(raw_line.tax_class)
        if rate is None:
            missing_classes.setdefault(raw_line.tax_class, []).append(raw_line.supplier_part_no)
            net_unit = gross_unit
        else:
            net_unit = (gross_unit / (Decimal(1) + rate / Decimal(100))).quantize(_FOUR, rounding=ROUND_HALF_UP)
        lines.append(
            {
                "supplier": supplier,
                "position": str(position),
                "supplier_part_no": raw_line.supplier_part_no,
                "mf_part_no": "",
                "description": raw_line.description,
                "quantity": raw_line.quantity,
                "unit_price": net_unit,
                "gross_unit_price": gross_unit,
                "printed_unit_price_gross": raw_line.printed_unit_price,
                "line_total_gross": raw_line.total,
                "vat_rate": rate,
                "tax_class": raw_line.tax_class,
                "currency": "EUR",
            }
        )

    for tax_class, article_numbers in missing_classes.items():
        warning_codes.append("CONRAD_CHECK_E")
        warnings.append(
            f"{label}: Prüfung e fehlgeschlagen (Steuerklasse {tax_class} fehlt in der Legende; betroffen: "
            f"{', '.join(article_numbers)}; Nettopreis nicht ableitbar, der Bruttopreis wird als Nettopreis angezeigt)."
        )

    notes = list(raw.notes)
    for text, amount in raw.discounts:
        shown = f"{amount:.2f}".replace(".", ",")
        notes.append(f"Rabatt: {text} {shown}" if text else f"Rabatt: {shown}")

    return {
        "supplier": supplier,
        "document_type": "invoice",
        "document_title": "Rechnung",
        "layout": layout,
        "invoice_no": raw.invoice_no,
        "invoice_date": raw.invoice_date,
        "price_basis": "gross",
        "net_total": net_sum,
        "gross_total": raw.endbetrag,
        "document_total": raw.endbetrag,
        "discount_total": discount_total,
        "charges_total": charges_total,
        "notes": notes,
        "lines": lines,
        "warning": "\n".join(warnings),
        "warnings": warnings,
        "warning_codes": warning_codes,
    }


# --------------------------------------------------------------------------- parser


class ConradInvoiceParser:
    supplier = "Conrad Electronic SE"

    @staticmethod
    def detect_supplier(text: str) -> str | None:
        cleaned = normalise_unicode_text(text).casefold()
        if "conrad" in cleaned:
            return "Conrad Electronic SE"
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
                    "words": page.extract_words(x_tolerance=1.5, y_tolerance=2.0, extra_attrs=["fontname", "size"]) or [],
                }
                for page in pdf.pages
            ]
        return self.parse_pages(pages, filename=filename)

    @classmethod
    def parse_invoice_text(cls, text: str) -> dict[str, Any]:
        """Text only entry point; works for layouts that need no word positions."""
        return cls().parse_pages([{"text": normalise_unicode_text(text), "words": []}])

    def parse_pages(self, pages: list[dict[str, Any]], filename: str = "") -> dict[str, Any]:
        if not pages:
            raise ParserError("PDF_NO_PAGES", "Die PDF-Datei konnte nicht gelesen werden (keine Seiten erkannt).")
        text = normalise_unicode_text("\n".join(page["text"] for page in pages))
        if not text:
            raise ParserError("PDF_NO_TEXT", "Der Belegtext ist leer.")

        if _is_order_confirmation(text):
            layout = detect_layout(text)  # refuses a document that also carries the markers of layout A or B
            raw = layout.reader(_Context(pages=pages, text=text))
            return _finish_confirmation(raw, filename=filename, supplier=self.supplier)

        title = _document_title(pages)
        notes: list[str] = []
        if title.casefold() != "rechnung":
            invoice_pages = _invoice_pages_of_bundle(pages, title)
            if not invoice_pages:
                shown = title if title.casefold() in _KNOWN_TITLES else "Titel nicht erkannt"
                raise ParserError("CONRAD_UNSUPPORTED_DOCUMENT_TYPE", f"Nicht unterstützter Belegtyp bei Conrad: {shown} (erwartet: Rechnung).")
            first, last = invoice_pages
            notes.append(f"Sammel-PDF ({title}, ...): gelesen wurde nur die Rechnung auf Seite {first + 1}"
                         f"{'' if first == last else f' bis {last + 1}'} von {len(pages)}.")
            pages = pages[first:last + 1]
            text = normalise_unicode_text("\n".join(page["text"] for page in pages))

        layout = detect_layout(text)
        raw = layout.reader(_Context(pages=pages, text=text))
        result = _finish(raw, layout=layout.name, filename=filename, supplier=self.supplier)
        result["notes"] = notes + result["notes"]
        result["order_numbers"] = list(dict.fromkeys(ORDER_NO_RE.findall(text)))
        return result
