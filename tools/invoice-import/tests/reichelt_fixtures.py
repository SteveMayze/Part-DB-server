"""Synthetic Reichelt order confirmations for tests (needs reportlab, a dev-only dependency).

Reproduces what the Reichelt parser reads: the supplier line, the title
"Eingangsbestätigung der Bestellung (I-..., P...)", "Datum:", a table whose header row holds the column anchors
(Artikel-Nr., Bezeichnung, WHG, Menge, Einzelpreis, Gesamtpreis) and the "Warenwert" totals with the net amount on
the next line. Every value is made up; no real names, addresses or document numbers.

Options reproduce what the real confirmations showed in the PI2 survey: heading labels that touch ("WHGMenge"), the
English version (prices written "€0,02" and printed about 2 pt higher than the rest of the line), the net total split
over two lines, and the company name since 2024 with letterhead text above the price column.
"""

from __future__ import annotations

import io

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
SIZE = 8.0
ROW_PITCH = 14.0

X_ARTICLE = 30.0
X_DESCRIPTION = 130.0
X_WHG = 330.0
X_QUANTITY = 370.0
X_UNIT = 420.0
X_TOTAL = 500.0


def item(article, description, whg, quantity, unit, total, more=()):
    """One table row; ``more`` are continuation lines of the description."""
    return {"article": article, "description": description, "whg": whg, "menge": quantity, "einzel": unit,
            "gesamt": total, "more": list(more)}


def make_order_confirmation_pdf(
    document_no: str,
    reference: str,
    date: str,
    rows: list[dict],
    warenwert_gross: str,
    warenwert_net: str,
    supplier_line: str = "reichelt elektronik GmbH & Co. KG",
    title: str | None = None,
    language: str = "de",
    joined_heading: bool = False,
    net_split: bool = False,
    letterhead_over_prices: bool = False,
) -> bytes:
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    english = language == "en"
    labels = (("Item no.", "Name", "WHG", "Quantity", "Item price", "Total price") if english
              else ("Artikel-Nr.", "Bezeichnung", "WHG", "Menge", "Einzelpreis", "Gesamtpreis"))
    title = title or ("Confirmation of receipt of the order" if english else "Eingangsbestätigung der Bestellung")
    xs = [X_ARTICLE, X_DESCRIPTION, X_WHG, X_QUANTITY, X_UNIT, X_TOTAL]
    if joined_heading:  # every label from WHG on starts exactly where the previous one ends
        for i in (3, 4, 5):
            xs[i] = xs[i - 1] + stringWidth(labels[i - 1], "Helvetica", SIZE)
    price_rise = 2.0 if english else 0.0

    def money(value):
        return f"€{value}" if english else f"{value} €"

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))

    def text(x, top, value, font="Helvetica"):
        pdf.setFont(font, SIZE)
        pdf.drawString(x, PAGE_HEIGHT - top - SIZE * 0.8, value)

    text(X_ARTICLE, 40.0, supplier_line)
    if letterhead_over_prices:
        text(X_TOTAL, 40.0, "reichelt elektronik")
    text(X_ARTICLE, 60.0, f"{title} ({document_no}, {reference})", font="Helvetica-Bold")
    text(X_ARTICLE, 80.0, f"{'Date' if english else 'Datum'}: {date}")

    top = 110.0
    for x, label in zip(xs, labels):
        text(x, top, label)
    for row in rows:
        top += ROW_PITCH
        text(xs[0], top, row["article"])
        text(xs[1], top, row["description"])
        text(xs[2], top, row["whg"])
        text(xs[3], top, row["menge"])
        text(xs[4], top - price_rise, money(row["einzel"]))
        text(xs[5], top - price_rise, money(row["gesamt"]))
        for line in row["more"]:
            top += ROW_PITCH
            text(xs[1], top, line)

    top += 2 * ROW_PITCH
    if english:
        text(X_ARTICLE, top, f"Value of goods : = {money(warenwert_gross)}")
        net_parts = (f"( {money(warenwert_net)}", "net)")
    else:
        text(X_ARTICLE, top, f"Warenwert : = {money(warenwert_gross)}")
        net_parts = (f"({money(warenwert_net)}", "netto)")
    if net_split:
        text(X_ARTICLE, top + ROW_PITCH, net_parts[0])
        text(X_ARTICLE, top + 2 * ROW_PITCH, net_parts[1])
    else:
        text(X_ARTICLE, top + ROW_PITCH, " ".join(net_parts))
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
