"""Synthetic Mouser invoices for tests (needs reportlab, a dev-only dependency).

Draws what the parser reads from a Mouser "Originalrechnung / Original Invoice": the title, the header row with
invoice number, date (``15-JAN-30``) and page, the item blocks of four rows and the totals. Two layouts, as the PI5
survey found them: M1 (2022-2023, four totals, "Vorausbezahlt EUR" on the label row) and M2 (2026 on, five totals
with "Zolltarif", "Vorausbezahlt Prepaid EUR" on its own row). Every value is made up (Mouser part numbers ``999-...``,
invoice numbers ``8000000x``); no real names, addresses or documents. Items can be spread over two pages; the last
page carries the totals.
"""

from __future__ import annotations

import io
from decimal import Decimal

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
SIZE = 8.0
PITCH = 11.0


def line(part, mpn, description, category, shipped, unit, ordered=None, pending=0, reference=None, amount=None,
         customs="TARIC:8532240000 ECCN:EAR99 COO:JP"):
    """One item block. ``unit`` has three decimals; ``amount`` defaults to shipped x unit."""
    ordered = shipped + pending if ordered is None else ordered
    if amount is None:
        amount = (Decimal(unit) * shipped).quantize(Decimal("0.01"))
    return {"part": part, "mpn": mpn, "description": description, "category": category, "ordered": ordered,
            "shipped": shipped, "pending": pending, "unit": unit, "amount": f"{Decimal(amount):,.2f}",
            "reference": reference, "customs": customs}


def standard_lines():
    return [
        line("999-EXCAP0805", "EXCAP0805X7R104K", "Example Corp 50V 0.1uF X7R 0805",
             "Kondensator aus mehreren Keramikschichten MLCC - SMD/SMT", 100, "0.021"),
        line("999-EXRES0603", "EXRES0603-10KR", "Example Corp General Purpose Chip",
             "Dickfilmwiderstände - SMD", 50, "0.012", reference="R1"),
        line("999-EXLEDDRV", "EXLEDDRV-1TR", "Example Semi 2x2mm White LED Driv&nbs", "LED-Beleuchtungstreiber",
             2, "1.234", customs="US HTS:8542390090 ECCN:EAR99 COO:TH"),
    ]


def make_invoice_pdf(lines, layout="M2", invoice_no="80000001", date="15-JAN-30", vat_rate=19, handling="0.00",
                     freight="20.00", tariff="0.00", merchandise=None, prepaid=None, vat=None, title=None,
                     currency="EUR", per_page=None):
    """A Mouser invoice. Totals are computed from the lines unless given; ``per_page`` splits the items."""
    from reportlab.pdfgen import canvas

    merchandise = sum((Decimal(item["amount"].replace(",", "")) for item in lines), Decimal("0.00")) \
        if merchandise is None else Decimal(merchandise)
    net = merchandise + Decimal(handling) + Decimal(freight) + (Decimal(tariff) if layout == "M2" else 0)
    vat = (net * vat_rate / 100).quantize(Decimal("0.01")) if vat is None else Decimal(vat)
    prepaid = net + vat if prepaid is None else Decimal(prepaid)
    chunks = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] if per_page else [lines]

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    for page_no, chunk in enumerate(chunks, 1):
        y = PAGE_HEIGHT - 40

        def row(text, x=40.0):
            nonlocal y
            pdf.setFont("Helvetica", SIZE)
            pdf.drawString(x, y, text)
            y -= PITCH

        row(title or "Originalrechnung")
        row("Original Invoice")
        row("Rechnungsnr. Rechnungsdatum Seite")
        row("Invoice No. Invoice Date Page No.")
        row(f"1000 Example Street, Example City {invoice_no} {date} {page_no} of {len(chunks)}")
        row("INCOTERMS: DDP")
        row("Line No. Quantity Quantity Quantity Unit Price(EUR)" if currency == "EUR"
            else f"Line No. Quantity Quantity Quantity Unit Price({currency})")
        row("Beschreibung Description Price(EUR)" if currency == "EUR" else f"Beschreibung Description Price({currency})")
        row("Ordered Shipped Pending")
        start = sum(len(c) for c in chunks[:page_no - 1])
        for n, item in enumerate(chunk, start + 1):
            row(f"{n} {item['part']} {item['ordered']:,} {item['shipped']:,} {item['pending']:,} {item['unit']} "
                f"{item['amount']}")
            row(f"{item['reference']} / {item['mpn']}" if item["reference"] else f"Herstellerteilenr.: {item['mpn']}")
            row(f"{item['description']} / {item['category']}")
            row(item["customs"])
        last = page_no == len(chunks)
        if layout == "M1":
            row(f"Warenwert Bearbeitung Fracht {vat_rate}% MwSt")
            row(f"Merchandise Handling Freight {vat_rate}% VAT Vorausbezahlt EUR {prepaid:,.2f}" if last
                else f"Merchandise Handling Freight {vat_rate}% VAT")
            if last:
                row(f"{merchandise:,.2f} {Decimal(handling):,.2f} {Decimal(freight):,.2f} {vat:,.2f} Prepaid")
        else:
            row(f"Warenwert Bearbeitung Fracht {vat_rate}% MwSt Zolltarif")
            row(f"Merchandise Handling Freight {vat_rate}% VAT Tariff")
            if last:
                row(f"{merchandise:,.2f} {Decimal(handling):,.2f} {Decimal(freight):,.2f} {vat:,.2f} "
                    f"{Decimal(tariff):,.2f}")
                row(f"Vorausbezahlt Prepaid EUR {prepaid:,.2f}")
            else:
                row("Fortsetzung Continued")
        row("This order is subject to all terms and conditions displayed at:http://www.mouser.example/saleterms/")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()
