"""Integration test against a real, throw-away Part-DB (the pinned image; local/spike/up.sh). Phase I5.

Runs only with `make test-partdb` (marker `partdb`), which sets PARTDB_TEST_URL and PARTDB_TEST_TOKEN_FILE (a file
holding an Edit API token; the token is never on a command line). Every run uses new made-up document and article
numbers, so it can be repeated on the same instance. Never point it at the real server.
"""

import os
import random
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import digikey_fixtures as dx
import elv_fixtures as ex
import mouser_fixtures as mx
import reichelt_fixtures as rx
from partdb_invoice_import import cli

pytestmark = pytest.mark.partdb

URL = os.environ.get("PARTDB_TEST_URL", "")
TOKEN_FILE = os.environ.get("PARTDB_TEST_TOKEN_FILE", "")


@pytest.fixture(scope="module")
def numbers():
    if not URL or not TOKEN_FILE:
        pytest.fail("PARTDB_TEST_URL and PARTDB_TEST_TOKEN_FILE are not set: run `make test-partdb`")
    assert urlsplit(URL).hostname in ("127.0.0.1", "localhost"), "only a throw-away Part-DB on this Mac"
    run = random.randrange(1000, 9999)
    return {"doc1": f"I-99{run}1", "doc2": f"I-99{run}2", "spn_a": f"TST {run} 10K", "spn_b": f"TST {run} LED",
            "spn_c": f"TST {run} 1N4148", "location": f"Integrationstest {run}->Kiste 1",
            "dk1": f"77{run}01", "dk2": f"77{run}02", "dk_a": f"TST-{run}-1-ND", "dk_b": f"TST-{run}-2-ND",
            "dk_c": f"TST-{run}-3-ND", "elv": f"VKTEST{run}01", "elv_a": f"97{run}1", "elv_b": f"97{run}2",
            "mouser": f"88{run}01", "mo_a": f"999-TST{run}C", "mo_b": f"999-TST{run}R"}


@pytest.fixture(scope="module")
def run_cli(numbers, tmp_path_factory):
    folder = tmp_path_factory.mktemp("live")
    config = folder / "settings.toml"
    config.write_text(f'base_url = "{URL}"\n[token]\nenv = "PARTDB_LIVE_TOKEN"\n', encoding="utf-8")
    os.environ["PARTDB_LIVE_TOKEN"] = Path(TOKEN_FILE).read_text(encoding="utf-8").strip()

    def invoke(capsys, command, pdf: Path, *extra):
        code = cli.main([command, str(pdf), "--location", numbers["location"], "--config", str(config), *extra])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    yield invoke
    os.environ.pop("PARTDB_LIVE_TOKEN", None)


@pytest.fixture(scope="module")
def pdfs(numbers, tmp_path_factory):
    folder = tmp_path_factory.mktemp("pdfs")
    first = rx.make_order_confirmation_pdf(
        document_no=numbers["doc1"], reference="P0000001", date="10.01.2030",
        rows=[rx.item(numbers["spn_a"], "SMD-Widerstand, 0805, 10 kOhm", "1", "100", "0,02", "2,00"),
              rx.item(numbers["spn_b"], "LED, 3 mm, bedrahtet, rot", "1", "20", "0,06", "1,20")],
        warenwert_gross="3,20", warenwert_net="2,69")
    second = rx.make_order_confirmation_pdf(
        document_no=numbers["doc2"], reference="P0000002", date="11.01.2030",
        rows=[rx.item(numbers["spn_a"], "SMD-Widerstand, 0805, 10 kOhm", "1", "200", "0,03", "6,00"),
              rx.item(numbers["spn_c"], "Diode 1N4148", "1", "10", "0,05", "0,50")],
        warenwert_gross="6,50", warenwert_net="5,46",
        # PI2: the overlapping document is one of the forms found on the real samples
        language="en", joined_heading=True, net_split=True, supplier_line="reichelt elektronik GmbH")
    # PI3: DigiKey, the oldest layout with its quirks (quantity joined to the part number, a tracking line printed
    # over an item row, shipping), then the newest layout with the MPN, overlapping one part.
    dk_first = dx.make_invoice_pdf(
        [dx.line(numbers["dk_a"], "RES SMD 10K OHM 1% 1/8W 0805", 100, "0.01350"),
         dx.line(numbers["dk_b"], "CAP CER 100NF 50V X7R 0603", 50, "0.02200")],
        layout="D1", invoice_no=numbers["dk1"], date="13-JAN-2030", charges=[("Versandkosten", "18.00")],
        overprint_line=2)
    dk_second = dx.make_invoice_pdf(
        [dx.line(numbers["dk_a"], "RES SMD 10K OHM 1% 1/8W 0805", 200, "0.01200", mfg="Example Resistors / RX-10K"),
         dx.line(numbers["dk_c"], "DIODE GEN PURP 100V 200MA SOD123", 10, "0.09000", mfg="Example Diodes / DX-4148")],
        layout="D3", invoice_no=numbers["dk2"], date="14-JAN-2030")
    # PI4: ELV, gross prices, a kit with "Bausatz" on a wrapped row and a power supply from the skip list.
    elv = ex.make_invoice_pdf(
        [ex.line(numbers["elv_a"], "Keramikkondensator 100nF 50V", 20, "0,12"),
         ex.line(numbers["elv_b"], "Transistor BC547C TO-92", 10, "0,25"),
         ex.line("970003", "ELV Prototypenadapter für Testbauteile", 1, "9,95", more=["PAD9,", "Bausatz"]),
         ex.line("970004", "Steckernetzteil 5V, 2 A", 1, "7,95")],
        invoice_no=numbers["elv"], date="16.01.2030")
    # PI5: Mouser, net prices, the MPN from the row below, the category from Mouser's own category text.
    mouser = mx.make_invoice_pdf(
        [mx.line(numbers["mo_a"], f"MPN-{numbers['mo_a']}", "Example Corp 50V 0.1uF X7R 0805",
                 "Kondensator aus mehreren Keramikschichten MLCC - SMD/SMT", 100, "0.021"),
         mx.line(numbers["mo_b"], f"MPN-{numbers['mo_b']}", "Example Corp General Purpose Chip",
                 "Dickfilmwiderstände - SMD", 50, "0.012", reference="R1")],
        invoice_no=numbers["mouser"])
    paths = {name: folder / f"{name}.pdf" for name in ("first", "second", "dk_first", "dk_second", "elv", "mouser")}
    for name, data in (("first", first), ("second", second), ("dk_first", dk_first), ("dk_second", dk_second),
                       ("elv", elv), ("mouser", mouser)):
        paths[name].write_bytes(data)
    return paths


def _api():
    from partdb_invoice_import.api import PartDB, urllib_transport

    return PartDB(URL, Path(TOKEN_FILE).read_text(encoding="utf-8").strip(), urllib_transport())


def _part(api, spn, supplier_name="Reichelt"):
    supplier = api.find_by_name("suppliers", supplier_name)
    orders = api.orderdetails_for(supplier, spn)
    return [api.get(o["part"] if isinstance(o["part"], str) else o["part"]["@id"]) for o in orders]


def test_1_plan_writes_nothing(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["first"])
    assert code == 0 and out.count("NEW part") == 2 and "Dry run: nothing was written" in out
    assert _part(_api(), numbers["spn_a"]) == []


def test_2_apply_creates_the_parts(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "apply", pdfs["first"], "--yes")
    assert code == 0, out
    api = _api()
    (part,) = _part(api, numbers["spn_a"])
    assert part["needs_review"] is True and f"doc:{numbers['doc1']}" in part["tags"]
    assert [lot["amount"] for lot in part["partLots"]] == [100]
    attachments = [a for a in part["attachments"] if isinstance(a, dict)]
    assert [(a["name"], a.get("private")) for a in attachments] == [(f"Invoice {numbers['doc1']}", True)]


def test_3_apply_again_is_refused(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "apply", pdfs["first"], "--yes")
    assert code == 2 and "ALREADY APPLIED" in out
    assert len(_part(_api(), numbers["spn_a"])) == 1


def test_4_overlapping_document_adds_stock(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["second"])
    assert code == 0 and "ADD STOCK to lot" in out and "0.0168 -> 0.0252" in out
    assert "NOTE: Reichelt-Beleg in Sprache 'en' gelesen." in out
    code, out = run_cli(capsys, "apply", pdfs["second"], "--yes")
    assert code == 0, out
    api = _api()
    (part,) = _part(api, numbers["spn_a"])  # still one part
    assert [lot["amount"] for lot in part["partLots"]] == [300]
    assert part["tags"].endswith(f"doc:{numbers['doc1']},doc:{numbers['doc2']}")
    (order,) = [o for o in part["orderdetails"]]
    prices = [api.get(p) if isinstance(p, str) else p for p in order["pricedetails"]]
    assert [(str(p["price"]), p["min_discount_quantity"]) for p in prices] in ([("0.0252", 1)], [("0.02520", 1)])
    assert sorted(a["name"] for a in part["attachments"] if isinstance(a, dict)) == \
        [f"Invoice {numbers['doc1']}", f"Invoice {numbers['doc2']}"]
    assert all(a.get("private") for a in part["attachments"] if isinstance(a, dict))
    assert len(_part(api, numbers["spn_c"])) == 1


def test_6_digikey_oldest_layout_applies_and_is_refused_again(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["dk_first"])
    assert code == 0 and out.count("NEW part") == 2, out
    assert "NOTE: Versandkosten 18.00 (Kosten, kein Teil)." in out
    code, out = run_cli(capsys, "apply", pdfs["dk_first"], "--yes")
    assert code == 0, out
    api = _api()
    (part,) = _part(api, numbers["dk_b"], "DigiKey")
    assert [lot["amount"] for lot in part["partLots"]] == [50]
    assert f"doc:{numbers['dk1']}" in part["tags"]
    code, out = run_cli(capsys, "apply", pdfs["dk_first"], "--yes")
    assert code == 2 and "ALREADY APPLIED" in out


def test_7_digikey_newest_layout_adds_stock_and_brings_the_mpn(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["dk_second"])
    assert code == 0 and "ADD STOCK to lot" in out and out.count("NEW part") == 1, out
    code, out = run_cli(capsys, "apply", pdfs["dk_second"], "--yes")
    assert code == 0, out
    api = _api()
    (part,) = _part(api, numbers["dk_a"], "DigiKey")  # still one part
    assert [lot["amount"] for lot in part["partLots"]] == [300]
    (diode,) = _part(api, numbers["dk_c"], "DigiKey")
    assert (diode["name"], diode["manufacturer_product_number"]) == ("DX-4148", "DX-4148")
    category = diode["category"] if isinstance(diode["category"], str) else diode["category"]["@id"]
    assert api.get(category)["full_path"] in ("Semiconductors → Diodes", "Semiconductors->Diodes")


def test_8_elv_skips_kit_and_non_part_and_applies_once(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["elv"])
    assert code == 0 and out.count("NEW part") == 2, out
    assert "SKIPPED (kit) ELV Prototypenadapter" in out and "SKIPPED (not a part: Netzteil)" in out
    rows = [l.split()[0] for l in out.splitlines() if l.startswith("    ") and l.split()[0].isdigit()]
    assert rows == ["1", "2", "3", "4"]  # the document's positions, in its order (PI5)
    code, out = run_cli(capsys, "apply", pdfs["elv"], "--yes")
    assert code == 0, out
    api = _api()
    (part,) = _part(api, numbers["elv_a"], "ELV")
    assert [lot["amount"] for lot in part["partLots"]] == [20]
    assert _part(api, "970004", "ELV") == []  # the power supply was not imported
    (order,) = part["orderdetails"]
    prices = [api.get(p) if isinstance(p, str) else p for p in order["pricedetails"]]
    assert [round(float(p["price"]), 4) for p in prices] == [0.1008]  # net: 0,12 / 1.19
    code, out = run_cli(capsys, "apply", pdfs["elv"], "--yes")
    assert code == 2 and "ALREADY APPLIED" in out



def test_9_mouser_mpn_category_and_applies_once(capsys, run_cli, pdfs, numbers):
    code, out = run_cli(capsys, "plan", pdfs["mouser"])
    assert code == 0 and out.count("NEW part") == 2 and "Fracht 20.00 (Kosten, kein Teil)." in out, out
    code, out = run_cli(capsys, "apply", pdfs["mouser"], "--yes")
    assert code == 0, out
    api = _api()
    (resistor,) = _part(api, numbers["mo_b"], "Mouser")
    assert (resistor["name"], resistor["manufacturer_product_number"]) == (f"MPN-{numbers['mo_b']}",) * 2
    category = resistor["category"] if isinstance(resistor["category"], str) else resistor["category"]["@id"]
    assert api.get(category)["full_path"] in ("Passive → Resistors", "Passive->Resistors")
    (order,) = resistor["orderdetails"]
    prices = [api.get(p) if isinstance(p, str) else p for p in order["pricedetails"]]
    assert [round(float(p["price"]), 4) for p in prices] == [0.012]  # net, as printed
    code, out = run_cli(capsys, "apply", pdfs["mouser"], "--yes")
    assert code == 2 and "ALREADY APPLIED" in out


# --------------------------------------------------------------------------- stage 1: the CSV route (phase I6)

ADMIN_PASSWORD_FILE = os.environ.get("PARTDB_TEST_ADMIN_PASSWORD_FILE", "")


def test_5_csv_from_the_tool_imports_through_the_import_form(numbers, tmp_path):
    """The contract of stage 1: Part-DB's "Tools -> Import parts" accepts the tool's CSV with the routine's settings."""
    if not ADMIN_PASSWORD_FILE:
        pytest.fail("PARTDB_TEST_ADMIN_PASSWORD_FILE is not set: run `make test-partdb` or the contract check")
    from partdb_web import Web, messages

    doc_no = numbers["doc1"].replace("I-99", "I-98")
    spn = numbers["spn_a"].replace("10K", "4K7")
    pdf = tmp_path / "csv.pdf"
    pdf.write_bytes(rx.make_order_confirmation_pdf(
        document_no=doc_no, reference="P0000005", date="12.01.2030",
        rows=[rx.item(spn, "SMD-Widerstand, 0805, 4,7 kOhm", "1", "100", "0,02", "2,00")],
        warenwert_gross="2,00", warenwert_net="1,68"))
    out = tmp_path / "import.csv"
    assert cli.main(["csv", str(pdf), "--location", numbers["location"], "--out", str(out)]) == 0

    web = Web(URL)
    landed, _, page = web.login("admin", Path(ADMIN_PASSWORD_FILE).read_text(encoding="utf-8").strip())
    assert "/login" not in landed and not landed.endswith("/user/settings"), messages(page)
    _, status, page = web.submit("/en/parts/import", "import", {
        "import[format]": "auto", "import[csv_delimiter]": ";", "import[path_delimiter]": "->",
        "import[part_needs_review]": "1", "import[create_unknown_datastructures]": "1",
        "import[abort_on_validation_error]": "1",
    }, files={"import[file]": ("import.csv", out.read_bytes(), "text/csv")})
    assert status == 200, messages(page)

    api = _api()
    parts = api.parts_with_tag(f"doc:{doc_no}")
    assert len(parts) == 1, f"import did not create the part: {messages(page)}"
    part = api.get(parts[0]["@id"])
    assert (part["name"], part["needs_review"]) == ("4,7k Widerstand 0805", True)
    category = part["category"] if isinstance(part["category"], str) else part["category"]["@id"]
    assert api.get(category)["full_path"] in ("Passive → Resistors", "Passive->Resistors")
    (lot,) = part["partLots"]
    assert lot["amount"] == 100
    (order,) = part["orderdetails"]
    assert order["supplierpartnr"] == spn
    prices = [api.get(p) if isinstance(p, str) else p for p in order["pricedetails"]]
    assert [round(float(p["price"]), 4) for p in prices] == [0.0168]
