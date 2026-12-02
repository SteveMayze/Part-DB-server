"""Synthetic Reichelt order confirmations for tests (needs reportlab, a dev-only dependency).

Reproduces what the Reichelt parser reads: the supplier line, the title
"Eingangsbestätigung der Bestellung (I-..., P...)", "Datum:", a table whose header row holds the column anchors
(Artikel-Nr., Bezeichnung, WHG, Menge, Einzelpreis, Gesamtpreis) and the "Warenwert" totals with the net amount on
the next line. Every value is made up; no real names, addresses or document numbers.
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
    title: str = "Eingangsbestätigung der Bestellung",
) -> bytes:
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))

    def text(x, top, value, font="Helvetica"):
        pdf.setFont(font, SIZE)
        pdf.drawString(x, PAGE_HEIGHT - top - SIZE * 0.8, value)

    text(X_ARTICLE, 40.0, supplier_line)
    text(X_ARTICLE, 60.0, f"{title} ({document_no}, {reference})", font="Helvetica-Bold")
    text(X_ARTICLE, 80.0, f"Datum: {date}")

    top = 110.0
    for x, label in ((X_ARTICLE, "Artikel-Nr."), (X_DESCRIPTION, "Bezeichnung"), (X_WHG, "WHG"),
                     (X_QUANTITY, "Menge"), (X_UNIT, "Einzelpreis"), (X_TOTAL, "Gesamtpreis")):
        text(x, top, label)
    for row in rows:
        top += ROW_PITCH
        text(X_ARTICLE, top, row["article"])
        text(X_DESCRIPTION, top, row["description"])
        text(X_WHG, top, row["whg"])
        text(X_QUANTITY, top, row["menge"])
        text(X_UNIT, top, f"{row['einzel']} €")
        text(X_TOTAL, top, f"{row['gesamt']} €")
        for line in row["more"]:
            top += ROW_PITCH
            text(X_DESCRIPTION, top, line)

    top += 2 * ROW_PITCH
    text(X_ARTICLE, top, f"Warenwert : {warenwert_gross} €")
    text(X_ARTICLE, top + ROW_PITCH, f"({warenwert_net} € netto)")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
