"""Synthetic DigiKey invoices for tests (needs reportlab, a dev-only dependency).

Draws the three layouts the PI3 survey found (D1 2014-2018, D2 2018, D3 2018 on) with what the parser reads: the
invoice number and date labels, the item rows, the description or ``MFG :`` row, charges and the totals. Every value
is made up (part numbers ``TST-...-ND``, invoice numbers ``1000000x``); no real names, addresses or documents.

The awkward cases of the real documents can be switched on:

- D1 prints the shipped quantity 1.6 pt before the part number in Courier, so the text joins them (``10TST-...``);
- D1 sometimes prints a ``PACKAGE TRACKING #: ...`` line on top of an item row (``overprint_line``);
- a part number with DigiKey's ``*`` footnote mark (``star=True``);
- unit prices without a leading zero (``.01350``), a shipping charge, a cancelled line (shipped 0);
- the temporary 2020 VAT rate, a non-EUR currency, an order confirmation, a free re-delivery ("THIS IS A CORRECTION").
"""

from __future__ import annotations

import io
from decimal import Decimal

PAGE_WIDTH = 612.0
PAGE_HEIGHT = 792.0
SIZE = 8.0
PITCH = 11.0


def line(part, description, shipped, unit, ordered=None, cancelled=0, backorder=0, mfg=None, star=False,
         amount=None):
    """One item. ``unit`` is the printed unit price (five decimals); ``amount`` defaults to shipped x unit."""
    ordered = shipped + cancelled + backorder if ordered is None else ordered
    if amount is None:
        amount = (Decimal(unit) * shipped).quantize(Decimal("0.01"))
    return {"part": part, "description": description, "ordered": ordered, "cancelled": cancelled,
            "shipped": shipped, "backorder": backorder, "unit": unit, "amount": str(amount), "mfg": mfg,
            "star": star}


def _price(value: str) -> str:
    """DigiKey prints prices below 1 without the leading zero: ``0.01350`` -> ``.01350``."""
    return value[1:] if value.startswith("0.") else value


def make_invoice_pdf(
    lines: list[dict],
    layout: str = "D3",
    invoice_no: str = "10000001",
    date: str = "15-JAN-2030",
    charges: list[tuple[str, str]] = (),
    vat_rate: str = "19.00",
    currency: str = "EUR",
    title: str = "Rechnung",
    overprint_line: int | None = None,
    note: str = "",
    subtotal: str | None = None,
    total: str | None = None,
) -> bytes:
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    y = PAGE_HEIGHT - 40

    def text(x, value, font="Courier"):
        pdf.setFont(font, SIZE)
        pdf.drawString(x, y, value)

    def right(x, value, font="Courier"):
        pdf.setFont(font, SIZE)
        pdf.drawRightString(x, y, value)

    def newline(n=1):
        nonlocal y
        y -= PITCH * n

    sales = sum((Decimal(item["amount"]) for item in lines), Decimal("0.00"))
    charge_sum = sum((Decimal(amount) for _name, amount in charges), Decimal("0.00"))
    sub = Decimal(subtotal) if subtotal is not None else sales + charge_sum
    vat = (sub * Decimal(vat_rate) / 100).quantize(Decimal("0.01"))
    grand = Decimal(total) if total is not None else sub + vat
    money = "EURO" if layout == "D1" and currency == "EUR" else currency

    # ----------------------------------------------------------------- header
    if title == "Auftragsbestätigung":
        text(30, f"Auftragsbestätigung {invoice_no}", "Helvetica")
    else:
        text(30, "Digi-Key Electronics, 701 Example Ave South, www.digikey.de", "Helvetica")
        text(400, "Rechnungsnr.", "Helvetica")
        text(460, invoice_no, "Helvetica")
    newline()
    text(30, "Digi-Key Electronics", "Helvetica")
    text(400, f"Abgeschlossener Auftrag {money}", "Helvetica")
    newline(2)
    if layout == "D1":
        text(30, "Zahlungsbedingungen", "Helvetica")
        text(150, "Rechnungsdatum", "Helvetica")
        text(250, "Seite", "Helvetica")
        newline()
        text(30, "Mastercard", "Helvetica")
        text(150, date, "Helvetica")
        text(250, "1", "Helvetica")
        newline()
        text(30, f"Internet wie geliefert 1 {date} {money} 1", "Helvetica")
    elif layout == "D2":
        text(30, "Bestelldatum: " + date, "Helvetica")
        newline()
        text(30, "Rechnungsdatum: " + date, "Helvetica")
    else:
        for x, label in ((30, "Erhaltenper:"), (110, "Bestelldatum:"), (190, "Rechnungsdatum:"), (270, "Versanddatum:")):
            text(x, label, "Helvetica")
        newline()
        text(30, "INTERNET", "Helvetica")
        for x in (110, 190, 270):
            text(x, date, "Helvetica")
    newline(2)

    # ----------------------------------------------------------------- table
    if layout == "D1":
        text(30, "Idx Box Bestellt Storniert Versendet Artikelnummer / Beschreibung Lieferrückstand Stückpreis Betrag",
             "Helvetica")
    else:
        text(30, "Artikel Bestellt Storniert Versendet Artikelnummer / Beschreibung Stückpreis Betrag", "Helvetica")
    newline()
    text(30, f"{money} {money}", "Helvetica")
    newline()
    for index, item in enumerate(lines, start=1):
        part = ("*" if item["star"] else "") + item["part"]
        if layout == "D1":
            # Courier 8 pt: 4.8 pt per character; the shipped quantity ends 1.6 pt before the part number.
            text(34, str(index))
            text(59.8, "1")
            right(113.4, str(item["ordered"]))
            text(153.9, str(item["cancelled"]))
            right(208.6, str(item["shipped"]))
            text(210.2, part)
            if item["backorder"]:
                right(400, str(item["backorder"]))
            right(510, _price(item["unit"]))
            right(577, _price(item["amount"]) + "T")
            if overprint_line == index:
                text(210.2, "PACKAGE TRACKING #: 1ZTEST0000000000")
            newline()
            text(210.2, item["description"])
            newline()
            text(210.2, "HTSUS: 0000.00.0000 ECCN: EAR99")
            newline()
            text(210.2, "COUNTRY/ORIGIN: TESTLAND")
        else:
            text(30, f"{index} {item['ordered']} {item['cancelled']} {item['shipped']} PART: {part} "
                     f"DESC: {item['description']}", "Helvetica")
            right(510, _price(item["unit"]), "Helvetica")
            right(570, _price(item["amount"]) + " T", "Helvetica")
            if layout == "D2":
                newline()
                text(30, "CUST: TEST REFERENCE LEAD FREE ROHS COMP", "Helvetica")
            if item["mfg"]:
                newline()
                text(30, f"MFG : {item['mfg']}", "Helvetica")
            newline()
            text(30, "COO : TESTLAND ECCN: EAR99 HTSUS: 0000.00.0000", "Helvetica")
        newline()
    for name, amount in charges:
        text(210.2 if layout == "D1" else 30, name)
        right(577, f"{amount}T")
        newline()

    # ----------------------------------------------------------------- totals
    newline()
    if layout == "D1":
        rows = [("Warenwert total", f"{sales:.2f}"), ("** Zwischensumme **", f"{sub:.2f}"),
                (f"T: {sub:.2f} Steuersatz: {vat_rate} USt.Id.:", f"{vat:.2f}"),
                ("TOTAL CHARGED TO CREDIT CARD", f"{grand:.2f}")]
    else:
        rows = [("Verkaufsbetrag" if layout == "D3" else "Rechnungsendbetrag", f"{sales:.2f}"),
                ("** Zwischensumme Gebühren **", f"{sub:.2f}"),
                (f"VAT auf den steuerpflichtigen Betrag: {sub:.2f} Steuersatz: {vat_rate}", f"{vat:.2f}"),
                ("Gesamtbetrag an PayPal", f"{grand:.2f}")]
    for label, value in rows:
        text(300, label, "Helvetica")
        right(577, value, "Helvetica")
        newline()
    if note:
        newline()
        text(30, note, "Helvetica")
    newline(2)
    text(30, "DIGI-KEY USt-IdNr.: DE000000000", "Helvetica")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def standard_lines() -> list[dict]:
    """Four made-up D3 lines: a resistor, a capacitor, an IC with a leading-dot price, a connector."""
    return [
        line("TST-0001-1-ND", "RES SMD 10K OHM 1% 1/8W 0805", 100, "0.01350",
             mfg="Example Resistors (VA) / RX0805-10K"),
        line("TST-0002-1-ND", "CAP CER 100NF 50V X7R 0603", 50, "0.02200", mfg="Example Capacitors / CX0603-104"),
        line("TST-0003-ND", "IC MCU 8BIT 8KB FLASH 20SOIC", 2, "1.85000", mfg="Example Semiconductors / EXMCU-20S"),
        line("TST-0004-ND", "CONN HEADER VERT 10POS 2.54MM", 5, "0.41000", mfg="Example Connectors / HDR-10V"),
    ]
