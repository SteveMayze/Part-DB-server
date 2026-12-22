"""`partdb-invoice-import csv`: golden files, safety rules, merging, mapping (phase I3). Synthetic documents only."""

import csv
import io
import os
import re
from decimal import Decimal
from pathlib import Path

import pytest

import conrad_fixtures as fx
import digikey_fixtures as dx
import elv_fixtures as ex
import mouser_fixtures as mx
import reichelt_fixtures as rx
from partdb_invoice_import.cli import main
from partdb_invoice_import.csv_export import COLUMNS, Row, part_name, write_csv
from partdb_invoice_import.mapping import load_mapping
from test_conrad_layout_a import LAYOUT_A_TEXT
from test_conrad_layouts import discount_doc, split_doc_1of2, split_doc_2of2

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden"
REPO = HERE.parents[2]
UPSTREAM_DOC = REPO / "docs" / "usage" / "import_export.md"


def reichelt_doc(**override):
    values = dict(
        document_no="I-000002", reference="P0000002", date="08.01.2030",
        rows=[
            rx.item("TST 0805 1 10K", "SMD-Widerstand, 0805, 10 kOhm", "1", "100", "0,02", "2,00"),
            rx.item("TST LED 3MM RT", "LED, 3 mm, bedrahtet, rot", "1", "20", "0,06", "1,20"),
            rx.item("TST KERKO 100N", "Keramik-Kondensator 100 nF", "1", "50", "0,05", "2,50"),
            rx.item("TST SOT23 BC847", "Transistor NPN SMD SOT23", "1", "10", "0,10", "1,00"),
        ],
        warenwert_gross="6,70", warenwert_net="5,63",
    )
    values.update(override)
    return rx.make_order_confirmation_pdf(**values)


DOCUMENTS = {
    "conrad-layout-a": lambda: fx.make_layout_a_pdf(LAYOUT_A_TEXT.splitlines()[1:]),
    "conrad-layout-b": discount_doc,
    "conrad-layout-c": lambda: fx.make_layout_c_pdf(),
    "conrad-layout-c2015": lambda: fx.make_layout_c2015_pdf(),
    "conrad-layout-c2012": lambda: fx.make_layout_c2015_pdf(  # the 2012-2015 cases of CO6 (ADR 0018)
        items=fx.c2012_items(), rows_before_shipping=[("Gewährter Rabatt durch|den Gutschein", "-7,50")],
        vat="7,24", endbetrag="45,35", received="10.07.2015 09:00:00"),
    "reichelt-order": reichelt_doc,
    "digikey-d3": lambda: dx.make_invoice_pdf(dx.standard_lines(), layout="D3"),
    "elv-e2": lambda: ex.make_invoice_pdf(ex.standard_lines()),
    "mouser-m2": lambda: mx.make_invoice_pdf(mx.standard_lines()),
}


def _write(tmp_path, name, data):
    path = tmp_path / f"{name}.pdf"
    path.write_bytes(data)
    return path


def _run(argv):
    return main([str(a) for a in argv])


def _read(path, delimiter=";"):
    return list(csv.DictReader(io.StringIO(Path(path).read_text(encoding="utf-8")), delimiter=delimiter))


# --------------------------------------------------------------------------- upstream contract


def test_columns_are_documented_upstream():
    """Catches an upstream rename of an import column on the next upstream sync."""
    text = UPSTREAM_DOC.read_text(encoding="utf-8")
    missing = [c for c in COLUMNS if f"**`{c}`**" not in text]
    assert missing == [], f"columns no longer documented in {UPSTREAM_DOC.relative_to(REPO)}: {missing}"


# --------------------------------------------------------------------------- golden files


@pytest.mark.parametrize("name", sorted(DOCUMENTS))
def test_golden_csv(tmp_path, name):
    pdf = _write(tmp_path, name, DOCUMENTS[name]())
    out = tmp_path / "out.csv"
    assert _run(["csv", pdf, "--out", out, "--location", "Lager->Kiste 1"]) == 0
    golden = GOLDEN / f"{name}.csv"
    actual = out.read_text(encoding="utf-8")
    if os.environ.get("UPDATE_GOLDEN") == "1":
        golden.parent.mkdir(exist_ok=True)
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8"), f"differs from {golden.name}; review, then UPDATE_GOLDEN=1"


def test_golden_conrad_a_content(tmp_path):
    """The rules themselves, so the golden file is not trusted blindly."""
    rows = _read(GOLDEN / "conrad-layout-a.csv")
    assert list(rows[0]) == list(COLUMNS)
    first, second = rows
    assert first["supplier"] == "Conrad" and first["spn"] == "1000101"
    assert first["price"] == "0.0924" and first["amount"] == "50"
    assert first["footprint"] == "SOIC-14"
    assert first["category"] == "Semiconductors->ICs"  # an IC: from the description start "IC " (PI4)
    assert first["tags"] == "import:conrad,doc:9700000001"
    assert first["needs_review"] == "1" and first["storage_location"] == "Lager->Kiste 1"
    assert "- Document: 9700000001 (invoice, 2030-01-03)" in first["notes"]
    assert "- File: conrad-layout-a.pdf" in first["notes"]
    assert second["category"] == "Connectors->Socket headers"
    assert second["price"] == "0.1239"  # 5,90 / 40 = 0,1475 gross / 1,19


def test_golden_reichelt_content():
    rows = {r["spn"]: r for r in _read(GOLDEN / "reichelt-order.csv")}
    resistor = rows["TST 0805 1 10K"]
    assert (resistor["name"], resistor["category"], resistor["footprint"]) == ("10k Widerstand 0805", "Passive->Resistors", "0805")
    assert rows["TST KERKO 100N"]["category"] == "Passive->Capacitors"
    assert rows["TST LED 3MM RT"]["category"] == "Optoelectronics->LEDs"
    assert (rows["TST SOT23 BC847"]["category"], rows["TST SOT23 BC847"]["footprint"]) == ("Semiconductors->Transistors", "SOT-23")
    assert all(r["supplier"] == "Reichelt" and r["tags"] == "import:reichelt,doc:I-000002" for r in rows.values())


def test_several_documents_in_one_csv(tmp_path):
    pdfs = [_write(tmp_path, n, DOCUMENTS[n]()) for n in sorted(DOCUMENTS)]
    out = tmp_path / "all.csv"
    assert _run(["csv", *pdfs, "--out", out]) == 0
    # Conrad A, B (bag skipped), C, C-2015, C-2012 (licence and tool skipped), Reichelt, DigiKey, ELV (kit, power
    # supply out), Mouser
    assert len(_read(out)) == 2 + 2 + 3 + 4 + 3 + 4 + 4 + 2 + 3


# --------------------------------------------------------------------------- safety


def test_unreadable_file_means_no_csv_at_all(tmp_path, capsys):
    good = _write(tmp_path, "good", discount_doc())
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"this is not a PDF")
    out = tmp_path / "out.csv"
    assert _run(["csv", good, bad, "--out", out]) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert "REFUSED: 1 of 2 file(s)" in err and "bad.pdf: PDF_UNREADABLE" in err


def test_parser_error_means_no_csv(tmp_path, capsys):
    rows = [fx.item("1000201", "Testartikel", "19", "1", "1,19", "1,19"), fx.netto("1,00", "19,0", "19", "0,19"), fx.legend("19", "19")]
    credit_note = _write(tmp_path, "gutschrift", fx.make_layout_b_pdf("9700000020", "10.01.2030", [rows], "1,19", title="Gutschrift"))
    out = tmp_path / "out.csv"
    assert _run(["csv", credit_note, "--out", out]) == 2
    assert not out.exists()
    assert "CONRAD_UNSUPPORTED_DOCUMENT_TYPE" in capsys.readouterr().err


def test_warnings_are_printed_and_written_into_the_notes(tmp_path, capsys):
    pdf = _write(tmp_path, "tampered", discount_doc(endbetrag="91,22"))
    out = tmp_path / "out.csv"
    assert _run(["csv", pdf, "--out", out]) == 0
    err = capsys.readouterr().err
    assert "WARNINGS (2)" in err and "Prüfung a" in err
    rows = _read(out)
    assert all("Parser warnings (2):" in r["notes"] and "Prüfung b" in r["notes"] for r in rows)


def test_existing_output_is_not_overwritten_without_force(tmp_path, capsys):
    pdf = _write(tmp_path, "doc", discount_doc())
    out = tmp_path / "out.csv"
    out.write_text("keep me", encoding="utf-8")
    assert _run(["csv", pdf, "--out", out]) == 2
    assert out.read_text(encoding="utf-8") == "keep me"
    assert _run(["csv", pdf, "--out", out, "--force"]) == 0
    assert out.read_text(encoding="utf-8").startswith("name;")


def test_supplier_option_refuses_a_mismatch(tmp_path, capsys):
    pdf = _write(tmp_path, "doc", discount_doc())
    assert _run(["csv", pdf, "--supplier", "reichelt", "--out", tmp_path / "x.csv"]) == 2
    assert "SUPPLIER_MISMATCH" in capsys.readouterr().err
    assert _run(["csv", pdf, "--supplier", "conrad", "--out", tmp_path / "y.csv"]) == 0


def test_standard_output_and_comma_delimiter(tmp_path, capsys):
    pdf = _write(tmp_path, "doc", discount_doc())
    assert _run(["csv", pdf, "--out", "-", "--delimiter", ","]) == 0
    captured = capsys.readouterr()
    rows = list(csv.DictReader(io.StringIO(captured.out), delimiter=","))
    assert len(rows) == 2 and rows[0]["spn"] == "1000201"  # the bag ("TASCHE") is on the Conrad skip list (ADR 0018)
    assert "written to standard output" in captured.err


# --------------------------------------------------------------------------- same part on several documents


def test_same_spn_on_two_documents_gives_two_rows_by_default(tmp_path):
    a, b = _write(tmp_path, "second", split_doc_2of2()), _write(tmp_path, "first", split_doc_1of2())
    out = tmp_path / "out.csv"
    assert _run(["csv", a, b, "--out", out]) == 0
    assert [r["amount"] for r in _read(out) if r["spn"] == "900001"] == ["32", "68"]


def test_merge_same_spn(tmp_path, capsys):
    a, b = _write(tmp_path, "second", split_doc_2of2()), _write(tmp_path, "first", split_doc_1of2())
    out = tmp_path / "out.csv"
    assert _run(["csv", a, b, "--out", out, "--merge-same-spn"]) == 0
    rows = [r for r in _read(out) if r["spn"] == "900001"]
    assert len(rows) == 1
    assert rows[0]["amount"] == "100"
    assert rows[0]["tags"] == "import:conrad,doc:9700000002,doc:9700000003"
    assert "9700000002" in rows[0]["notes"] and "9700000003" in rows[0]["notes"]
    assert "1 merged by --merge-same-spn" in capsys.readouterr().err


# --------------------------------------------------------------------------- mapping and rules


def test_category_map_override(tmp_path):
    override = tmp_path / "map.yaml"
    override.write_text("categories:\n  Widerstand: Bauteile->Widerstände\nfallback_category: Eingang\n", encoding="utf-8")
    pdf = _write(tmp_path, "r", reichelt_doc())
    out = tmp_path / "out.csv"
    assert _run(["csv", pdf, "--out", out, "--category-map", override]) == 0
    rows = {r["spn"]: r for r in _read(out)}
    assert rows["TST 0805 1 10K"]["category"] == "Bauteile->Widerstände"
    assert rows["TST KERKO 100N"]["category"] == "Passive->Capacitors"  # not overridden: default kept


def test_invalid_category_map_is_refused(tmp_path, capsys):
    bad = tmp_path / "map.yaml"
    bad.write_text("kategorien:\n  Widerstand: X\n", encoding="utf-8")
    pdf = _write(tmp_path, "r", reichelt_doc())
    assert _run(["csv", pdf, "--out", tmp_path / "o.csv", "--category-map", bad]) == 2
    assert "MAPPING_INVALID" in capsys.readouterr().err


@pytest.mark.parametrize(
    "packaging, footprint",
    [("SOT23", "SOT-23"), ("sot-23", "SOT-23"), ("SO-8", "SOIC-8"), ("SOIC8", "SOIC-8"), ("DIL-8", "DIP-8"),
     ("DIP14", "DIP-14"), ("TO92", "TO-92"), ("QFN-32", "QFN-32"), ("0805", "0805"), ("SMD", ""), ("THT", ""), ("", "")],
)
def test_footprint_normalisation(packaging, footprint):
    assert load_mapping().footprint(packaging) == footprint


def test_category_lookup_ignores_case_and_falls_back():
    mapping = load_mapping()
    assert mapping.category("widerstand") == "Passive->Resistors"
    assert mapping.category("") == mapping.category("Gehäuse") == "Unsorted"
    assert mapping.supplier("Conrad Electronic SE") == "Conrad"


def test_description_keywords_after_known_types():
    mapping = load_mapping()
    jumper = "Flexible Drahtbrücken, 15 cm, Testmuster"
    assert mapping.category("", jumper) == "Development Boards->Dev Board Miscellaneous->Breadboard"
    assert mapping.category("Widerstand", "Widerstand mit Drahtbrücke") == "Passive->Resistors"  # type wins
    assert mapping.category("", "Gehäuse") == "Unsorted"


def test_description_keywords_override(tmp_path):
    override = tmp_path / "map.yaml"
    override.write_text("description_keywords:\n  Gehäuse: Mechanics->Enclosures\n", encoding="utf-8")
    mapping = load_mapping(override)
    assert mapping.category("", "Kunststoff-Gehäuse, grau") == "Mechanics->Enclosures"
    assert mapping.category("", "Flexible Drahtbrücken") == "Development Boards->Dev Board Miscellaneous->Breadboard"


def test_name_rules():
    assert part_name({"mf_part_no": "BC847B"}, {"value": "x", "part_type": "y"}, "") == "BC847B"
    assert part_name({"mf_part_no": ""}, {"value": "100nF", "part_type": "Kondensator"}, "0805") == "100nF Kondensator 0805"
    long = "Ein sehr langer Beschreibungstext eines Bauteils ohne erkannten Typ und ohne Wert darin"
    name = part_name({"description": long}, {"value": "", "part_type": ""}, "")
    assert len(name) == 60 and name.endswith("…")
    assert part_name({"description": "", "supplier_part_no": "1000201"}, {}, "") == "1000201"


def test_price_has_no_thousands_separator():
    row = Row(supplier="Conrad", spn="1", name="n", description="", category="Unsorted", footprint="", mpn="",
              amount=1, price=Decimal("1234.5"), location="", tags=[], notes=[])
    assert re.search(r";1234\.5000;", write_csv([row]))


def test_parser_notes_are_printed_but_not_written_into_the_parts(tmp_path, capsys):
    # 4 lines: a merchandise total 0,02 below the line sum is rounding, reported as a note (PI2).
    pdf = _write(tmp_path, "rounded", reichelt_doc(warenwert_gross="6,68", warenwert_net="5,61"))
    out = tmp_path / "out.csv"
    assert _run(["csv", pdf, "--out", out]) == 0
    err = capsys.readouterr().err
    assert "WARNINGS" not in err
    assert "NOTES (1), for information only:" in err and "Rundung" in err
    assert all("Parser warnings: none" in r["notes"] and "Rundung" not in r["notes"] for r in _read(out))
