"""Synthetic ELV invoices for tests (needs reportlab, a dev-only dependency).

Draws the two layouts of the PI4 survey with the column positions of the real invoices: E1 (2013-2017, net prices
with "Warenwert netto", "Nettoentgelt", "zzgl. 19% MwSt", "Rechnungsbetrag", or gross prices with "Im
Rechnungsbetrag enthalten") and E2 (2021 on, gross prices, "Total EUR ohne/inkl. MwSt."). Descriptions can wrap
over several rows, as on the real invoices. Every value is made up (article numbers 9xxxxx, invoice numbers
``VKTEST...`` / ``900001``); no real names, addresses or documents.
"""

from __future__ import annotations

import io
from decimal import ROUND_HALF_UP, Decimal

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
SIZE = 8.0
CENT = Decimal("0.01")


def line(article, description, quantity, unit, discount="0,00", more=(), ordered=None, total=None):
    """One line. ``unit`` and ``discount`` as printed ("1,20", "10,00"); ``more`` are wrapped description rows."""
    value = Decimal(unit.replace(".", "").replace(",", "."))
    rate = Decimal(discount.replace(",", "."))
    if total is None:
        total = (value * quantity * (100 - rate) / 100).quantize(CENT, ROUND_HALF_UP)
    return {"article": article, "description": description, "more": list(more), "quantity": quantity,
            "ordered": quantity if ordered is None else ordered, "unit": unit, "discount": discount,
            "total": Decimal(total)}


def _de(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def make_invoice_pdf(
    lines: list[dict],
    layout: str = "E2",
    invoice_no: str | None = None,
    date: str = "15.01.2030",
    vat_rate: int = 19,
    gross: bool | None = None,
    packaging: str | None = None,
    title: str = "Rechnung Nr.",
    final_amount: str | None = None,
) -> bytes:
    """E2 is always gross; E1 is net unless ``gross=True``. ``packaging`` adds "zzgl. Verpackungspauschale" (E1 net)."""
    from reportlab.pdfgen import canvas

    gross = layout == "E2" if gross is None else gross
    invoice_no = invoice_no or ("VKTEST0000001" if layout == "E2" else "900001")
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    y = PAGE_HEIGHT - 60

    def put(x, text, align="left"):
        pdf.setFont("Helvetica", SIZE)
        (pdf.drawRightString if align == "right" else pdf.drawString)(x, y, text)

    lines_sum = sum((item["total"] for item in lines), Decimal("0.00"))
    if layout == "E2":
        cols = {"art": 44, "desc": 102, "qty": 344, "unit_label": 348, "unit": 449, "disc": 501, "total": 563}
        put(44, "ELV Elektronik AG, Maiburger Str. 1, 00000 Leer")
        y -= 14
        put(400, title)
        y -= 12
        put(400, invoice_no)
        y -= 14
        put(400, "Kunden-Nr. Datum")
        y -= 11
        put(400, f"10000000 {date}")
        y -= 30
        put(44, "Artikel-Nr.")
        put(102, "Bezeichnung")
        put(316, "Menge")
        put(348, "Einheit")
        put(449, "Einzelpreis", "right")
        put(501, "Rabatt", "right")
        put(563, "Gesamtpreis", "right")
    else:
        cols = {"art": 60, "desc": 111, "ordered": 373, "qty": 412, "unit": 470, "disc": 518, "total": 572}
        put(60, "ELV Elektronik AG · 00000 Leer")
        y -= 14
        put(330, f"{title} {invoice_no}")
        y -= 12
        put(330, "Kunden-Nr. Rechnungs-/Lieferdatum")
        y -= 11
        put(330, f"10000000 {date}")
        y -= 30
        put(60, "Art.-Nr.")
        put(111, "Bezeichnung")
        put(373, "Bestellte", "right")
        put(412, "Gelieferte", "right")
        put(470, "Einzelpreis", "right")
        put(518, "Rabatt", "right")
        put(572, "Gesamtpreis", "right")
    y -= 10
    put(cols["unit"], "in EUR", "right")
    put(cols["disc"], "in %", "right")
    put(cols["total"], "in EUR", "right")
    y -= 21

    for item in lines:
        put(cols["art"], item["article"])
        put(cols["desc"], item["description"])
        if layout == "E1":
            put(cols["ordered"], str(item["ordered"]), "right")
        put(cols["qty"], str(item["quantity"]), "right")
        if layout == "E2":
            put(cols["unit_label"], "Stück")
        put(cols["unit"], item["unit"], "right")
        if layout == "E1" or item["discount"] != "0,00":
            put(cols["disc"], item["discount"], "right")
        put(cols["total"], _de(item["total"]), "right")
        for more in item["more"]:
            y -= 10
            put(cols["desc"], more)
        y -= 12

    y -= 14
    right = cols["total"]
    if layout == "E2":
        net = (lines_sum / (1 + Decimal(vat_rate) / 100)).quantize(CENT, ROUND_HALF_UP)
        vat = lines_sum - net
        put(405, f"{vat_rate}% MwSt.")
        put(right, _de(vat), "right")
        y -= 14
        put(405, "Total EUR ohne MwSt.")
        put(right, _de(net), "right")
        y -= 14
        put(405, "Total EUR inkl. MwSt.")
        put(right, final_amount or _de(lines_sum), "right")
    elif gross:
        y += 13  # the payment text follows 13 pt below the last row, as on the real gross E1 invoice
        put(111, "Zahlung innerhalb von 14 Tagen erbeten auf das Konto bei")
        y -= 9
        put(111, "der Testbank, IBAN DE00 0000 0000 0000 0000 00")
        y -= 24
        total = lines_sum + (Decimal(packaging.replace(",", ".")) if packaging else 0)
        put(111, "Rechnungsbetrag")
        put(right, final_amount or _de(total), "right")
        y -= 12
        vat = (total * vat_rate / (100 + vat_rate)).quantize(CENT, ROUND_HALF_UP)
        put(111, f"Im Rechnungsbetrag enthalten: {vat_rate}% MwSt ({_de(vat)} EUR)")
    else:
        put(111, f"Warenwert netto (exkl.{vat_rate}% MwSt)")
        put(right, _de(lines_sum), "right")
        y -= 12
        net = lines_sum
        if packaging:
            put(111, "zzgl. Verpackungspauschale")
            put(right, packaging, "right")
            net += Decimal(packaging.replace(",", "."))
            y -= 12
        put(111, "Nettoentgelt")
        put(right, _de(net), "right")
        y -= 12
        vat = (net * vat_rate / 100).quantize(CENT, ROUND_HALF_UP)
        put(111, f"zzgl. {vat_rate}% MwSt")
        put(right, _de(vat), "right")
        y -= 12
        put(111, "Rechnungsbetrag")
        put(right, final_amount or _de(net + vat), "right")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def standard_lines() -> list[dict]:
    """Made-up E2 lines: two components, a kit whose "Bausatz" is on a wrapped row, a power supply (skip list)."""
    return [
        line("900101", "Keramikkondensator 100nF 50V", 20, "0,12"),
        line("900102", "Transistor BC547C TO-92", 10, "0,25"),
        line("900103", "ELV Prototypenadapter für Testbauteile", 1, "9,95", more=["PAD9,", "Bausatz"]),
        line("900104", "Steckernetzteil 5V, 2 A", 1, "7,95"),
    ]
