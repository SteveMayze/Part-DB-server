"""Synthetic Conrad invoices for tests (needs reportlab, a dev-only dependency).

The PDFs reproduce the geometry of the older Conrad layout ("layout B"):
right aligned numeric columns, article numbers and numbers set slightly lower
than the description, totals block with one NETTO row per tax class. They
contain no real names, addresses, account data or customer numbers.
"""

from __future__ import annotations

import io

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
ROW_PITCH = 7.1
ARTICLE_OFFSET = 1.0
NUMBER_OFFSET = 1.5

X_ARTICLE_RIGHT = 72.0
X_DESCRIPTION = 75.1
X_STK = 249.4
X_MENGE_RIGHT = 289.1
X_EINZEL_RIGHT = 340.2
X_GESAMT_RIGHT = 399.7


def item(article, description, tax_class, quantity, unit, total):
    return {"kind": "item", "article": article, "description": description, "stk": tax_class, "menge": quantity, "einzel": unit, "gesamt": total}


def note(text):
    return {"kind": "note", "text": text}


def discount(label, amount):
    return {"kind": "discount", "label": label, "amount": amount}


def info_heading(text="Folgende Artikel werden separat geliefert:"):
    return {"kind": "info_heading", "text": text}


def info_item(article, description, quantity):
    return {"kind": "info_item", "article": article, "description": description, "menge": quantity}


def netto(net, rate, tax_class, vat):
    return {"kind": "netto", "net": net, "rate": rate, "stk": tax_class, "vat": vat}


def legend(tax_class, rate):
    return {"kind": "legend", "stk": tax_class, "rate": rate}


def make_layout_b_pdf(
    invoice_no: str,
    date: str,
    pages: list[list[dict]],
    endbetrag: str,
    partial: str | None = None,
    title: str = "Rechnung",
) -> bytes:
    """``pages`` is a list of row lists; the Endbetrag is printed on the last page."""
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))

    def baseline(top: float, size: float) -> float:
        return PAGE_HEIGHT - top - size * 0.8

    def left(x, top, text, font="Helvetica", size=7.0):
        pdf.setFont(font, size)
        pdf.drawString(x, baseline(top, size), text)

    def right(x, top, text, font="Courier", size=7.0):
        pdf.setFont(font, size)
        pdf.drawRightString(x, baseline(top, size), text)

    for page_number, rows in enumerate(pages, start=1):
        is_last = page_number == len(pages)
        left(420.0, 70.0, "Conrad Electronic SE", size=6.0)
        left(235.0, 92.6, title, font="Helvetica-Bold", size=10.0)
        left(352.9, 101.0, f"Seite {page_number} / {len(pages)}", size=5.0)
        left(241.8, 109.1, "Rechnungs-Nr.", size=5.0)
        left(299.9, 109.1, "Kundennummer", size=5.0)
        left(352.9, 109.1, "Rechnungs-/Lief.datum", size=4.5)
        left(241.2, 117.6, invoice_no, font="Helvetica-Bold", size=8.0)
        left(299.3, 117.6, "10000001", font="Helvetica-Bold", size=8.0)
        left(354.5, 117.6, date, font="Helvetica-Bold", size=8.0)
        if partial and page_number == 1:
            left(42.5, 133.2, f"Auftrag besteht aus mehreren Teillieferungen. ({partial})", font="Helvetica-Bold", size=6.0)

        left(41.4, 146.7, "Bestell-Nr.")
        left(77.7, 146.7, "Artikelbezeichnung")
        left(250.1, 147.7, "StK.", size=5.0)
        right(289.2, 146.7, "Menge", font="Helvetica")
        right(340.2, 146.7, "Einzelpreis", font="Helvetica")
        left(346.2, 146.7, "Gesamtpreis")
        left(389.5, 146.6, "EUR")

        top = 158.7
        for row in rows:
            kind = row["kind"]
            if kind in ("info_heading", "netto"):
                top += 3.0
            if kind == "item":
                right(X_ARTICLE_RIGHT, top + ARTICLE_OFFSET, row["article"], font="Courier-Bold")
                left(X_DESCRIPTION, top, row["description"])
                left(X_STK, top + NUMBER_OFFSET, row["stk"], font="Courier")
                right(X_MENGE_RIGHT, top + NUMBER_OFFSET, row["menge"])
                right(X_EINZEL_RIGHT, top + NUMBER_OFFSET, row["einzel"])
                right(X_GESAMT_RIGHT, top + NUMBER_OFFSET, row["gesamt"])
            elif kind == "note":
                left(X_DESCRIPTION, top, row["text"])
            elif kind == "discount":
                left(X_DESCRIPTION, top, row["label"])
                right(X_GESAMT_RIGHT, top + NUMBER_OFFSET, row["amount"])
            elif kind == "info_heading":
                left(X_DESCRIPTION, top, row["text"], font="Helvetica-Bold", size=8.0)
                top += 3.0
            elif kind == "info_item":
                right(X_ARTICLE_RIGHT, top + ARTICLE_OFFSET, row["article"], font="Courier-Bold")
                left(X_DESCRIPTION, top, row["description"])
                right(X_MENGE_RIGHT, top + NUMBER_OFFSET, row["menge"])
            elif kind == "netto":
                left(X_DESCRIPTION, top, "NETTO")
                left(112.5, top, row["net"])
                right(232.4, top + NUMBER_OFFSET, f"{row['rate']}%")
                left(X_STK, top + NUMBER_OFFSET, row["stk"], font="Courier")
                right(X_EINZEL_RIGHT, top + NUMBER_OFFSET, row["vat"])
            elif kind == "legend":
                left(X_DESCRIPTION, top, f"StK. {row['stk']}: {row['rate']}% Umsatzsteuer")
            top += ROW_PITCH

        if is_last:
            top += 14.0
            left(X_DESCRIPTION, top, "Vielen Dank für Ihren Einkauf.")
            left(297.6, 459.2, "Endbetrag")
            right(399.7, 459.8, endbetrag, font="Courier-Bold", size=8.0)
            left(42.0, 480.0, "Bankeinzug nach 16 Tagen: 01.01.2030", font="Helvetica-Bold", size=8.0)
            left(42.0, 500.0, "IBAN DE00 0000 0000 0000 0000 00", size=6.0)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_layout_a_pdf(text_lines: list[str], title: str = "Rechnung") -> bytes:
    """Newer Conrad layout ("layout A"), read as text: a bold title, then one drawn line per text line.

    New in this fork (the old app tested layout A with plain text only). ``text_lines`` are the lines after the
    title, e.g. the lines of ``test_conrad_layout_a.LAYOUT_A_TEXT`` without its first line.
    """
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    pdf.setFont("Helvetica", 7.0)
    pdf.drawString(420.0, PAGE_HEIGHT - 60.0, "Conrad Electronic SE")
    pdf.setFont("Helvetica-Bold", 12.0)
    pdf.drawString(42.0, PAGE_HEIGHT - 100.0, title)
    pdf.setFont("Helvetica", 8.0)
    top = 130.0
    for line in text_lines:
        pdf.drawString(42.0, PAGE_HEIGHT - top, line)
        top += 12.0
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_bundle_pdf(pages: list[tuple[str, list[str]]]) -> bytes:
    """Several Conrad documents in one PDF, one page each: ``[(title, text_lines), ...]``.

    Reproduces the bundles found in PI2 (delivery note, customer-card page, invoice). Each page is drawn like
    ``make_layout_a_pdf``: supplier line, bold title, text lines.
    """
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    for title, text_lines in pages:
        pdf.setFont("Helvetica", 7.0)
        pdf.drawString(420.0, PAGE_HEIGHT - 60.0, "Conrad Electronic SE")
        pdf.setFont("Helvetica-Bold", 12.0)
        pdf.drawString(42.0, PAGE_HEIGHT - 100.0, title)
        pdf.setFont("Helvetica", 8.0)
        top = 130.0
        for line in text_lines:
            pdf.drawString(42.0, PAGE_HEIGHT - top, line)
            top += 12.0
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


# --------------------------------------------------------------------------- layout C: order-confirmation e-mail


def confirmation_item(quantity, unit, article, description, price, total, delivery="Lieferung: Mi ., 15.05.2019"):
    """One table line of a made-up order confirmation (and its "Lieferung:" line, unless delivery is None)."""
    lines = [f"{quantity} {unit} {article} {description} {price} {total}"]
    return lines + ([delivery] if delivery else [])


def confirmation_lines(order_no="1000000001", received="13.05.2019 18:30:00", items=None, totals=None,
                       money="point") -> list[str]:
    """The text lines of page 1 of a made-up Conrad "Bestelleingangsbestätigung" e-mail (ADR 0018).

    Invented person, addresses from example.org/example.com, invented order number. ``money`` is "point"
    (``EUR 1.23``, 2017 on) or "comma" (``1,23 €``, until 2017); it only changes the default lines.
    """
    if items is None:
        if money == "point":
            items = (confirmation_item(10, "Stück", "1000101", "TESTKLEMME 2POL RM 5,08", "EUR 0.51", "EUR 5.10")
                     + confirmation_item(2, "Set(s)", "1000102", "TEST-WIDERSTAND 1/4W 10K 100ST", "EUR 2.06", "EUR 4.12")
                     + confirmation_item(100, "Stück", "1000103", "TESTKONTAKT 0,2 - 0,5", "EUR 0.06822", "EUR 6.82"))
        else:
            items = (confirmation_item(10, "Stück", "1000101", "TESTKLEMME 2POL RM 5,08", "0,51 €", "5,10 €", None)
                     + confirmation_item(20, "Stück", "1000104", "TESTSTIFTLEISTE 1 X 36 RM 2,54", "0,41 €", "8,20 €", None))
    if totals is None:
        totals = ["Versandkosten EUR 0.00", "Gesamtpreis EUR 16.04"] if money == "point" else \
                 ["Versandkosten 0,00 €", "Gesamtpreis 13,30 €"]
    total_line = totals[-1].replace("Gesamtpreis", "Gesamtsumme dieser Bestellung:")
    return [
        "Von: Conrad Electronic <bestellung@example.com>",
        f"Betreff: Conrad Electronic Ihre Bestelleingangsbestätigung Nr {order_no}",
        "Datum: 13. Mai 2019 um 18:30:05 MESZ",
        "An: Erika Musterfrau <erika@example.org>",
        "Vielen Dank für Ihre Bestellung, Frau Musterfrau",
        total_line,
        "Bestellinformation",
        "Rechnungsadresse Lieferadresse",
        "Erika Musterfrau Erika Musterfrau",
        "Musterweg 1 Musterweg 1",
        "12345 Musterstadt 12345 Musterstadt",
        "Bestellübersicht:",
        f"Bestellnummer: {order_no}",
        f"Bestelleingang: {received}",
        "Versand: Standardversand (Lieferung innerhalb 1-3 Werktagen)",
        "Menge Artikel Bezeichnung Einzelpreis Summe",
        *items,
        *totals,
        "Ihr Conrad Team",
    ]


TERMS_PAGE = [
    "Allgemeine Geschäftsbedingungen",
    "Die Rechnung wird mit der Lieferung versandt. Mindestbestellwert EUR 10.00.",
    "Gesamtpreis EUR 99.99 gilt nur als Beispiel und wird nicht gelesen.",
    "Widerrufsbelehrung",
]


def make_layout_c_pdf(lines: list[str] | None = None, extra_pages: list[list[str]] | None = None, **values) -> bytes:
    """A made-up order-confirmation e-mail as Apple Mail prints it: plain text lines, no bold title, then the terms."""
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    pages = [lines if lines is not None else confirmation_lines(**values)]
    pages += extra_pages if extra_pages is not None else [TERMS_PAGE]
    for page in pages:
        pdf.setFont("Helvetica", 8.0)
        top = 40.0
        for line in page:
            pdf.drawString(42.0, PAGE_HEIGHT - top, line)
            top += 12.0
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_invoice_with_order_pdf(order_no="1000000001", invoice_no="9700000101", date="15.05.2019",
                                article="1000101", quantity="10", unit="0,50", total="5,00") -> bytes:
    """A made-up layout-B invoice that names its order like the real ones ("Interne Vermerke: D_IN <number>")."""
    rows = [note(f"Interne Vermerke: D_IN {order_no}"),
            item(article, "TESTKLEMME 2POL RM 5,08", "19", quantity, unit, total),
            netto("4,20", "19,0", "19", "0,80"), legend("19", "19")]
    return make_layout_b_pdf(invoice_no, date, [rows], endbetrag=total)


# --------------------------------------------------------------------------- layout C, 2015 template (word positions)

C2015_PAGE = (842.0, 1191.0)
C2015_X = {"menge": 75.0, "artikel": 113.0, "desc": 159.0, "einzel_euro": 425.0, "einzel_right": 453.0,
           "summe_euro": 506.0, "summe_euro_split": 527.0, "summe_right": 534.0, "label": 387.0}
C2015_PITCH = 5.5  # rows of one item
C2015_SIZE = 5.0


def c2015_item(rows, price, total, price_row, total_rows=None):
    """One item of the 2015 template. ``rows``: (menge, artikel, desc) per text row, "" for empty cells.

    ``price_row``: the row of the unit price (and of the line total, unless ``total_rows`` = (row of "€", row of the
    amount) splits it, as seen in the real template)."""
    return {"rows": rows, "price": price, "total": total, "price_row": price_row, "total_rows": total_rows}


def c2015_standard_items():
    """Made-up items with the shapes of the real 2015 e-mail: quantity above and unit below the article number, a split
    line total, "<MPN> 1 St.", a "N St." with N > 1, a Pack on one row, an item without MPN."""
    return [
        c2015_item([("", "", "Keramik-Kondensator 22 µF 16 V (Test)"), ("50", "", ""),
                    ("", "1000301", "3.2 x 2.5 mm Testhersteller TEST-SERIE"), ("Stück", "", ""),
                    ("", "", "TST100022 1 St.")], "0,40", "20,00", price_row=2, total_rows=(1, 3)),
        c2015_item([("10", "", "Induktivität SMD 2.2 µH Testhersteller"), ("", "1000302", ""),
                    ("Stück", "", "TSTL-2R2M 10 St.")], "0,45", "4,50", price_row=1),
        c2015_item([("", "", "Flexible Steckbrücken Test-Set"), ("1 Pack", "1000303", ""),
                    ("", "", "Länge 100 mm")], "7,09", "7,09", price_row=1),
        c2015_item([("1", "", ""), ("", "1000304", "Verbindungskabel TEST-CB 25 cm"), ("Stück", "", "")],
                   "7,99", "7,99", price_row=1),
    ]


def make_layout_c2015_pdf(items=None, shipping="5,95", vat="7,27", endbetrag="45,53", order_no="1000000003",
                          received="17.09.2015 20:13:39", extra_rows=(), header_total=None) -> bytes:
    """A made-up 2015 order-confirmation e-mail, drawn word by word at the positions of the real template.

    ``extra_rows``: (label, amount) rows added to the totals (e.g. a voucher). Invented person and addresses."""
    from reportlab.pdfgen import canvas

    items = c2015_standard_items() if items is None else items
    width, height = C2015_PAGE
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))

    def text(x, top, value, right=False):
        pdf.setFont("Helvetica", C2015_SIZE)
        y = height - top - C2015_SIZE * 0.8
        (pdf.drawRightString if right else pdf.drawString)(x, y, value)

    header = [
        "Von: Conrad Electronic <bestellung@example.com>",
        "Betreff: Conrad Electronic Ihre Bestelleingangsbestätigung",
        "An: Erika Musterfrau <erika@example.org>",
        "Vielen Dank für Ihre Bestellung, Frau Musterfrau",
        f"Gesamtsumme dieser Bestellung: € {endbetrag if header_total is None else header_total}",
        "Bestellinformation",
        "Erika Musterfrau, Musterweg 1, 12345 Musterstadt",
        "Bestellübersicht:",
        f"Bestellnummer: {order_no}",
        f"Bestelleingang: {received}",
        "Versand: Normalversand",
    ]
    top = 60.0
    for line in header:
        text(75.0, top, line)
        top += 12.0
    head = 440.0
    for label, x in (("Menge", 75.0), ("Artikel", 113.0), ("Bezeichnung", 159.0), ("Einzelpreis", 416.0), ("Summe", 501.0)):
        text(x, head, label)
    top = head + 20.0
    for entry in items:
        for index, (menge, artikel, desc) in enumerate(entry["rows"]):
            row_top = top + index * C2015_PITCH
            if menge:
                text(C2015_X["menge"], row_top, menge)
            if artikel:
                text(C2015_X["artikel"], row_top, artikel)
            if desc:
                text(C2015_X["desc"], row_top, desc)
        price_top = top + entry["price_row"] * C2015_PITCH
        text(C2015_X["einzel_euro"], price_top, "€")
        text(C2015_X["einzel_right"], price_top, entry["price"], right=True)
        if entry["total_rows"]:
            euro_row, amount_row = entry["total_rows"]
            text(C2015_X["summe_euro_split"], top + euro_row * C2015_PITCH, "€")
            text(C2015_X["summe_right"], top + amount_row * C2015_PITCH, entry["total"], right=True)
        else:
            text(C2015_X["summe_euro"], price_top, "€")
            text(C2015_X["summe_right"], price_top, entry["total"], right=True)
        top += (len(entry["rows"]) - 1) * C2015_PITCH + 20.0
        text(C2015_X["desc"], top, "Lieferung in 1 bis 3 Tagen")
        top += 21.0
    top += 20.0
    for label, amount in [("Versandkostenpauschale", shipping), *extra_rows, ("Mehrwertsteuer", vat)]:
        if amount is None:
            continue
        text(C2015_X["label"], top, label)
        text(C2015_X["summe_euro"], top, "€")
        text(C2015_X["summe_right"], top, amount, right=True)
        top += 20.0
    top += 20.0
    text(C2015_X["summe_euro_split"], top - 5.0, "€")  # the real template prints "€", label and amount on three rows
    text(C2015_X["label"], top, "Endbetrag")
    text(C2015_X["summe_right"], top + 6.0, endbetrag, right=True)
    text(C2015_X["label"], top + 30.0, "Gewählte Zahlungsart:")
    pdf.showPage()
    for line in TERMS_PAGE:  # a second page with terms, as in the real e-mail
        text(75.0, 60.0 + 12.0 * TERMS_PAGE.index(line), line)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
