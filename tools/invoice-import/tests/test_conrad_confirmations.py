"""Conrad order-confirmation e-mails before July 2020 (layout C, ADR 0018). Made-up documents only."""

from decimal import Decimal

import pytest

import conrad_fixtures as fx
from fake_partdb import FakePartDB
from partdb_invoice_import.api import PartDB
from partdb_invoice_import.csv_export import apply_skip_list
from partdb_invoice_import.importer import ADD_STOCK, DONE, NEW, SAME_AS_NEW, SKIP_EXISTS, apply_plan, make_plan
from partdb_invoice_import.mapping import load_mapping
from partdb_invoice_import.parsers.conrad import CONFIRMATION_CUTOFF, ConradInvoiceParser
from partdb_invoice_import.parsers.errors import ParserError
from partdb_invoice_import.reading import check_batch, read_document
from partdb_invoice_import.report import plan_lines
from test_conrad_layout_a import LAYOUT_A_TEXT
from test_conrad_layouts import discount_doc
from test_importer import BASE, TOKEN, run  # noqa: F401  (run is a fixture)

item = fx.confirmation_item


def parse(pdf: bytes, name: str = "bestaetigung.pdf") -> dict:
    return ConradInvoiceParser().parse_pdf(pdf, filename=name)


def refused(call) -> str:
    with pytest.raises(ParserError) as caught:
        call()
    return caught.value.code


def text_doc(lines) -> dict:
    return ConradInvoiceParser().parse_invoice_text("\n".join(lines))


# --------------------------------------------------------------------------- reading


def test_point_format_document():
    doc = parse(fx.make_layout_c_pdf())
    assert (doc["layout"], doc["document_type"], doc["document_title"]) == ("C", "order_confirmation",
                                                                            "Bestelleingangsbestätigung")
    assert doc["invoice_no"] == "BE-1000000001" and doc["order_numbers"] == ["1000000001"]
    assert doc["invoice_date"].isoformat() == "2019-05-13"
    assert doc["gross_total"] == Decimal("16.04") and doc["net_total"] is None
    assert doc["warning_codes"] == [] and doc["skip_existing"] is True
    first, second, third = doc["lines"]
    assert (first["supplier_part_no"], first["quantity"], first["line_total_gross"]) == ("1000101", 10, Decimal("5.10"))
    assert first["gross_unit_price"] == Decimal("0.5100") and first["unit_price"] == Decimal("0.4286")  # / 1.19
    assert first["vat_rate"] == Decimal("19") and first["tax_class"] == ""
    assert third["printed_unit_price_gross"] == Decimal("0.06822")  # five decimals, "." is no thousands mark
    assert third["unit_price"] == Decimal("0.0573")
    assert [l["position"] for l in doc["lines"]] == ["1", "2", "3"]
    assert any("19 % angenommen" in n for n in doc["notes"])


def test_comma_format_document():
    doc = parse(fx.make_layout_c_pdf(money="comma"))
    assert doc["gross_total"] == Decimal("13.30") and doc["warning_codes"] == []
    assert [(l["supplier_part_no"], l["unit_price"]) for l in doc["lines"]] == [("1000101", Decimal("0.4286")),
                                                                                 ("1000104", Decimal("0.3445"))]


def test_comma_format_with_thousands():
    lines = fx.confirmation_lines(money="comma", items=item(1, "Stück", "1000105", "TESTGERÄT", "1.209,95 €",
                                                            "1.209,95 €", None),
                                  totals=["Versandkosten 0,00 €", "Gesamtpreis 1.209,95 €"])
    assert text_doc(lines)["gross_total"] == Decimal("1209.95")


def test_lieferung_lines_and_trailing_pages_are_not_read():
    doc = parse(fx.make_layout_c_pdf(extra_pages=[fx.TERMS_PAGE, fx.TERMS_PAGE]))
    assert len(doc["lines"]) == 3 and doc["gross_total"] == Decimal("16.04")
    assert not any("Lieferung" in n for n in doc["notes"])
    lines = fx.confirmation_lines(items=item(1, "Stück", "1000101", "TESTKLEMME", "EUR 1.00", "EUR 1.00",
                                             "Lieferung: Sa ., 18.05.2019 bis Di., 21.05.2019"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 1.00"])
    assert len(text_doc(lines)["lines"]) == 1


def test_sets_get_set_in_the_description_once():
    lines = fx.confirmation_lines(items=item(2, "Set(s)", "1000102", "TEST-WIDERSTAND 10K 100ST", "EUR 2.06", "EUR 4.12")
                                  + item(1, "Set(s)", "1000106", "CODIER-SET TEST", "EUR 1.00", "EUR 1.00")
                                  + item(3, "Stück", "1000107", "TESTBRÜCKEN", "EUR 1.00", "EUR 3.00"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 8.12"])
    doc = text_doc(lines)
    assert [(l["description"], l["quantity"]) for l in doc["lines"]] == [
        ("TEST-WIDERSTAND 10K 100ST (Set)", 2), ("CODIER-SET TEST", 1), ("TESTBRÜCKEN", 3)]


def test_leading_zero_article_number_is_kept():
    lines = fx.confirmation_lines(items=item(1, "Stück", "022191", "Kundenkarte PLUS+ Test", "EUR 14.95", "EUR 14.95"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 14.95"])
    assert text_doc(lines)["lines"][0]["supplier_part_no"] == "022191"


def test_voucher_subtotal_and_shipping():
    lines = fx.confirmation_lines(totals=["Rabatt durch Gutschein EUR -5.55", "Zwischensumme EUR 10.49",
                                          "Versandkosten EUR 5.95", "Gesamtpreis EUR 16.44", "inkl. gesetzl. MwSt.",
                                          "Eingelöster Gutscheincode TEST-CODE"])
    doc = text_doc(lines)
    assert doc["warning_codes"] == []
    assert doc["discount_total"] == Decimal("-5.55") and doc["charges_total"] == Decimal("5.95")
    assert any(n.startswith("Rabatt: Rabatt durch Gutschein -5,55 (nicht auf die Zeilen verteilt") for n in doc["notes"])
    assert [l["unit_price"] for l in doc["lines"]][0] == Decimal("0.4286")  # the voucher is not spread over lines


def test_mismatched_total_is_a_warning():
    doc = text_doc(fx.confirmation_lines(totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 17.04"]))
    assert doc["warning_codes"] == ["CONRAD_CHECK_A"] and "Gesamtpreise 16.04" in doc["warnings"][0]


def test_unit_price_that_does_not_match_is_a_warning():
    lines = fx.confirmation_lines(items=item(10, "Stück", "1000101", "TESTKLEMME", "EUR 0.60", "EUR 5.10"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 5.10"])
    assert text_doc(lines)["warning_codes"] == ["CONRAD_CHECK_D"]


def test_free_line_is_skipped_but_counted():
    lines = fx.confirmation_lines(items=item(1, "Stück", "1000101", "TESTKLEMME", "EUR 5.10", "EUR 5.10")
                                  + item(1, "Stück", "1000108", "TEST-GESCHENK", "EUR 0.00", "EUR 0.00"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 5.10"])
    doc = text_doc(lines)
    assert [l["supplier_part_no"] for l in doc["lines"]] == ["1000101"]
    assert [(s["supplier_part_no"], s["reason"], s["position"]) for s in doc["skipped"]] == [("1000108", "free", "2")]
    assert doc["warning_codes"] == []


@pytest.mark.parametrize("received, accepted", [("20.07.2020 23:59:59", True), ("21.07.2020 00:00:01", False)])
def test_cutoff(received, accepted):
    assert CONFIRMATION_CUTOFF.isoformat() == "2020-07-20"
    lines = fx.confirmation_lines(received=received)
    if accepted:
        assert text_doc(lines)["invoice_date"].isoformat() == "2020-07-20"
    else:
        assert refused(lambda: text_doc(lines)) == "CONRAD_CONFIRMATION_AFTER_CUTOFF"


def test_refusals():
    lines = fx.confirmation_lines()
    assert refused(lambda: text_doc([l.replace("Gesamtpreis EUR", "Gesamtpreis USD") for l in lines])) \
        == "CONRAD_MONEY_FORMAT_UNKNOWN"
    odd = lines[:17] + ["Mindermengenzuschlag nach Absprache"] + lines[17:]
    assert refused(lambda: text_doc(odd)) == "CONRAD_LINE_UNREADABLE"
    unit = [l.replace("10 Stück", "10 Meter") for l in lines]
    assert refused(lambda: text_doc(unit)) == "CONRAD_LINE_UNREADABLE"
    assert refused(lambda: text_doc([l for l in lines if not l.startswith("Bestellnummer:")])) \
        == "CONRAD_NO_DOCUMENT_NUMBER"
    both = lines + ["Pos. Art.-Nr. Bezeichnung", "Summe Nettowert 1,00"]
    assert refused(lambda: text_doc(both)) == "CONRAD_LAYOUT_AMBIGUOUS"


def test_refusal_does_not_quote_an_unknown_first_line():
    """Without the markers an e-mail is refused, and its greeting (the customer's name) is not repeated."""
    lines = [l for l in fx.confirmation_lines() if not l.startswith("Bestellübersicht")]
    lines.insert(0, "Vielen Dank für Ihre Bestellung, Frau Musterfrau")
    with pytest.raises(ParserError) as caught:
        text_doc(lines)
    assert caught.value.code == "CONRAD_UNSUPPORTED_DOCUMENT_TYPE"
    assert "Musterfrau" not in str(caught.value) and "Titel nicht erkannt" in str(caught.value)


def test_known_titles_are_still_quoted():
    with pytest.raises(ParserError) as caught:
        ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT.replace("Rechnung\n", "Gutschrift\n", 1))
    assert "Gutschrift" in str(caught.value)


def test_invoices_return_the_order_number_they_show():
    assert parse(fx.make_invoice_with_order_pdf())["order_numbers"] == ["1000000001"]
    assert parse(discount_doc())["order_numbers"] == []
    assert ConradInvoiceParser().parse_invoice_text(LAYOUT_A_TEXT)["order_numbers"] == []


# --------------------------------------------------------------------------- skip list


def test_skip_list_applies_to_confirmations_and_invoices():
    mapping = load_mapping()
    lines = fx.confirmation_lines(items=item(1, "Stück", "1000109", "HP TINTE TEST SCHWARZ", "EUR 30.00", "EUR 30.00")
                                  + item(1, "Stück", "1000110", "KNOPFZELLENHALTER TEST", "EUR 1.00", "EUR 1.00"),
                                  totals=["Versandkosten EUR 0.00", "Gesamtpreis EUR 31.00"])
    doc = apply_skip_list({**text_doc(lines), "supplier": ConradInvoiceParser.supplier}, mapping)
    assert [l["supplier_part_no"] for l in doc["lines"]] == ["1000110"]
    assert [(s["reason"], s["skip_word"]) for s in doc["skipped"]] == [("not a part", "Tinte")]
    # the same list filters Conrad invoices (owner, CO2): "TASCHE" is on it
    invoice = apply_skip_list({**parse(discount_doc()), "supplier": ConradInvoiceParser.supplier}, mapping)
    assert len(invoice["lines"]) == 2 and [s["skip_word"] for s in invoice["skipped"]] == ["Tasche"]


# --------------------------------------------------------------------------- batch check


def _read(tmp_path, *pdfs):
    out = []
    for n, data in enumerate(pdfs):
        path = tmp_path / f"doc{n}.pdf"
        path.write_bytes(data)
        out.append((read_document(path), path))
    return out


def test_confirmation_with_its_invoice_in_the_batch_is_refused(tmp_path):
    docs = _read(tmp_path, fx.make_layout_c_pdf(), fx.make_invoice_with_order_pdf())
    assert refused(lambda: check_batch([d for d, _ in docs])) == "CONRAD_CONFIRMATION_HAS_INVOICE"
    other = _read(tmp_path, fx.make_layout_c_pdf(), fx.make_invoice_with_order_pdf(order_no="1000000002"))
    check_batch([d for d, _ in other])  # another order: fine


def test_cli_refuses_the_batch(run, fake):  # noqa: F811
    code, out = run("plan", fx.make_layout_c_pdf(), fx.make_invoice_with_order_pdf())
    assert code == 2 and "CONRAD_CONFIRMATION_HAS_INVOICE" in out
    assert fake.requests == []


# --------------------------------------------------------------------------- importer (D6, D7)


@pytest.fixture
def fake():
    return FakePartDB(token=TOKEN)


@pytest.fixture
def api(fake):
    return PartDB(BASE, TOKEN, fake)


def _plan(api, tmp_path, *pdfs, location="Lager->Kiste 1"):
    docs = [(apply_skip_list(d, load_mapping()), p) for d, p in _read(tmp_path, *pdfs)]
    return make_plan(api, docs, load_mapping(), location=location)


def _existing_part(fake, article, amount=5):
    supplier = next((s["@id"] for s in fake.all("suppliers") if s["name"] == "Conrad"), None) \
        or fake.add("suppliers", name="Conrad", parent=None)
    part = fake.add("parts", name=f"Bestand {article}", tags="", comment="")
    lot = fake.add("part_lots", part=part, amount=amount, storage_location=None, description="", comment="")
    order = fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr=article)
    price = fake.add("pricedetails", orderdetail=order, price="0.1000", min_discount_quantity=1)
    return part, lot, price


def test_existing_article_is_skipped_and_untouched(api, fake, tmp_path):
    part, lot, price = _existing_part(fake, "1000101")
    plan = _plan(api, tmp_path, fx.make_layout_c_pdf())
    actions = plan.documents[0].actions
    assert [a.kind for a in actions] == [SKIP_EXISTS, NEW, NEW]
    assert actions[0].describe() == f"SKIPPED (exists: part #{part.rsplit('/', 1)[-1]})"
    shown = plan_lines(plan.documents[0])
    assert shown[0].kind == "SKIPPED" and shown[0].price == "" and shown[0].what.startswith("SKIPPED (exists: part #")

    apply_plan(api, plan, say=lambda _: None)
    assert fake.get(lot)["amount"] == 5 and fake.get(price)["price"] == "0.1000"
    assert fake.get(part)["tags"] == "" and fake.get(part)["comment"] == ""
    assert [a for a in fake.all("attachments") if a["element"] == part] == []
    new = [p for p in fake.all("parts") if p["@id"] != part]
    assert len(new) == 2 and all("doc:BE-1000000001" in p["tags"] for p in new)
    assert all(len([a for a in fake.all("attachments") if a["element"] == p["@id"] and a["private"]]) == 1 for p in new)


def test_same_article_in_two_confirmations_of_one_run(api, fake, tmp_path):
    older = fx.make_layout_c_pdf(order_no="1000000001", received="13.05.2019 10:00:00")
    newer = fx.make_layout_c_pdf(order_no="1000000002", received="01.06.2019 10:00:00")
    plan = _plan(api, tmp_path, newer, older)  # planned oldest first
    first, second = plan.documents
    assert first.doc_no == "BE-1000000001" and [a.kind for a in first.actions] == [NEW, NEW, NEW]
    assert [a.kind for a in second.actions] == [SKIP_EXISTS] * 3
    assert second.actions[0].describe() == "SKIPPED (exists: created in this run by BE-1000000001 line 1)"
    apply_plan(api, plan, say=lambda _: None)
    assert len(fake.all("parts")) == 3
    assert sorted(l["amount"] for l in fake.all("part_lots")) == [2, 10, 100]  # not added up


def test_confirmation_after_an_invoice_of_the_run_is_skipped_and_invoices_still_add_stock(api, fake, tmp_path):
    part, lot, _price = _existing_part(fake, "1000101")
    invoice = fx.make_invoice_with_order_pdf(order_no="1000000009", date="10.05.2019")
    plan = _plan(api, tmp_path, fx.make_layout_c_pdf(), invoice, location="")  # the existing lot has no location
    by_doc = {d.doc_no: [a.kind for a in d.actions] for d in plan.documents}
    assert by_doc["9700000101"] == [ADD_STOCK]  # unchanged invoice behaviour
    assert by_doc["BE-1000000001"] == [SKIP_EXISTS, NEW, NEW]
    apply_plan(api, plan, say=lambda _: None)
    assert fake.get(lot)["amount"] == 15  # 5 + the invoice's 10, nothing from the confirmation


def test_a_new_part_of_an_invoice_in_the_run_is_not_added_to_by_a_confirmation(api, fake, tmp_path):
    invoice = fx.make_invoice_with_order_pdf(order_no="1000000009", date="10.05.2019")
    second = fx.make_invoice_with_order_pdf(order_no="1000000008", invoice_no="9700000102", date="11.05.2019")
    plan = _plan(api, tmp_path, fx.make_layout_c_pdf(), invoice, second)
    kinds = [[a.kind for a in d.actions] for d in plan.documents]
    assert kinds[0] == [NEW] and kinds[1] == [SAME_AS_NEW]  # two invoices: added up as before
    assert kinds[2][0] == SKIP_EXISTS


def test_forced_reapply_marks_lines_of_this_confirmation_done(api, fake, tmp_path):
    pdf = fx.make_layout_c_pdf()
    apply_plan(api, _plan(api, tmp_path, pdf), say=lambda _: None)
    again = _plan(api, tmp_path, pdf)
    assert [a.kind for a in again.documents[0].actions] == [DONE] * 3
    assert again.already_applied


# --------------------------------------------------------------------------- 2015 template (ADR 0018, 2015 addendum)


def test_2015_template_is_read_from_word_positions():
    doc = parse(fx.make_layout_c2015_pdf())
    assert doc["layout"] == "C-2015" and doc["document_type"] == "order_confirmation"
    assert doc["invoice_no"] == "BE-1000000003" and doc["invoice_date"].isoformat() == "2015-09-17"
    assert doc["warning_codes"] == [] and doc["gross_total"] == Decimal("45.53")
    assert [(l["supplier_part_no"], l["quantity"]) for l in doc["lines"]] == [
        ("1000301", 50), ("1000302", 10), ("1000303", 1), ("1000304", 1)]
    first = doc["lines"][0]
    assert first["line_total_gross"] == Decimal("20.00")  # "€" and amount on different rows
    assert first["printed_unit_price_gross"] == Decimal("0.40") and first["unit_price"] == Decimal("0.3361")


def test_2015_descriptions_mpn_pieces_and_pack():
    lines = parse(fx.make_layout_c2015_pdf())["lines"]
    assert lines[0]["description"] == "Keramik-Kondensator 22 µF 16 V (Test) 3.2 x 2.5 mm Testhersteller TEST-SERIE TST100022"
    assert lines[0]["mf_part_no"] == "TST100022"  # the word before "1 St."; "1 St." itself is dropped
    assert lines[1]["description"].endswith("TSTL-2R2M 10 St.") and lines[1]["mf_part_no"] == "TSTL-2R2M"  # N > 1 kept
    assert lines[1]["quantity"] == 10  # not multiplied or divided by the pack size
    assert lines[2]["description"] == "Flexible Steckbrücken Test-Set Länge 100 mm (Pack)" and lines[2]["mf_part_no"] == ""
    assert lines[3]["mf_part_no"] == ""


def test_2015_vat_is_not_a_charge_but_a_check():
    doc = parse(fx.make_layout_c2015_pdf())
    assert doc["charges_total"] == Decimal("5.95")  # Versandkostenpauschale only
    wrong_vat = parse(fx.make_layout_c2015_pdf(vat="6,00"))
    assert wrong_vat["warning_codes"] == ["CONRAD_CHECK_F"]
    no_shipping = parse(fx.make_layout_c2015_pdf(shipping=None, vat="6,32", endbetrag="39,58"))
    assert no_shipping["warning_codes"] == [] and no_shipping["charges_total"] == Decimal("0.00")


def test_2015_wrong_total_is_a_warning():
    doc = parse(fx.make_layout_c2015_pdf(endbetrag="46,53", vat="7,43"))
    assert doc["warning_codes"] == ["CONRAD_CHECK_A"]


def test_2015_voucher_is_a_discount():
    doc = parse(fx.make_layout_c2015_pdf(extra_rows=[("Gutschein", "-5,00")], endbetrag="40,53", vat="6,47"))
    assert doc["warning_codes"] == [] and doc["discount_total"] == Decimal("-5.00")


def test_2015_mpn_needs_a_digit():
    items = fx.c2015_standard_items()[:1]
    items[0]["rows"][4] = ("", "", "Testgehäuse 1 St.")
    doc = parse(fx.make_layout_c2015_pdf(items=items, endbetrag="25,95", vat="4,14"))
    assert doc["lines"][0]["mf_part_no"] == "" and doc["lines"][0]["description"].endswith("Testgehäuse")


def test_2015_refusals():
    items = fx.c2015_standard_items()
    items[1]["rows"][1] = ("", "1000302 1000305", "")  # two article numbers in one block
    assert refused(lambda: parse(fx.make_layout_c2015_pdf(items=items))) == "CONRAD_LINE_UNREADABLE"
    assert refused(lambda: parse(fx.make_layout_c2015_pdf(header_total="45.53"))) == "CONRAD_MONEY_FORMAT_UNKNOWN"
    assert refused(lambda: parse(fx.make_layout_c2015_pdf(extra_rows=[("Mindermengenzuschlag", "2,00")]))) \
        == "CONRAD_LINE_UNREADABLE"
    assert refused(lambda: parse(fx.make_layout_c2015_pdf(received="21.07.2020 10:00:00"))) \
        == "CONRAD_CONFIRMATION_AFTER_CUTOFF"


def test_2015_template_needs_word_positions():
    lines = fx.confirmation_lines(totals=["Versandkostenpauschale € 5,95", "Mehrwertsteuer € 3,51", "Endbetrag € 21,99"])
    lines[5] = "Gesamtsumme dieser Bestellung: € 21,99"
    assert refused(lambda: text_doc(lines)) == "CONRAD_NO_WORD_POSITIONS"


def test_unknown_template_has_its_own_code():
    lines = fx.confirmation_lines(totals=["Versandkosten EUR 0.00", "Summe EUR 16.04"])
    assert refused(lambda: text_doc(lines)) == "CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN"


def test_later_templates_are_detected_as_before():
    assert parse(fx.make_layout_c_pdf())["layout"] == "C"
    assert parse(fx.make_layout_c_pdf(money="comma"))["layout"] == "C"
    # a "Gesamtpreis" in the terms after the table does not matter: the first totals word after the head decides
    assert parse(fx.make_layout_c2015_pdf())["layout"] == "C-2015"


def test_2015_mpn_names_the_part(api, fake, tmp_path):
    plan = _plan(api, tmp_path, fx.make_layout_c2015_pdf())
    rows = [a.row for a in plan.documents[0].actions]
    assert [r.mpn for r in rows] == ["TST100022", "TSTL-2R2M", "", ""]
    assert rows[0].name == "TST100022" and [a.kind for a in plan.documents[0].actions] == [NEW] * 4
