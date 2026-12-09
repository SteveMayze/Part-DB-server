"""Stage 2 (plan, apply) against the in-memory fake Part-DB. Synthetic documents only (phase I5)."""

from decimal import Decimal

import pytest

import reichelt_fixtures as rx
from fake_partdb import PREFIX, FakePartDB
from partdb_invoice_import import cli
from partdb_invoice_import.api import ApiError, PartDB
from partdb_invoice_import.config import Settings, load_settings
from partdb_invoice_import.importer import ADD_LOT, ADD_STOCK, CONFLICT, NEW, SAME_AS_NEW, apply_plan, make_plan
from partdb_invoice_import.mapping import load_mapping
from partdb_invoice_import.parsers.errors import ParserError
from partdb_invoice_import.reading import read_document
from test_csv_command import reichelt_doc

TOKEN = "test-token-not-real"
BASE = "https://server.example.internal/part-db/"


def second_order(**override):
    values = dict(
        document_no="I-000003", reference="P0000003", date="09.01.2030",
        rows=[rx.item("TST 0805 1 10K", "SMD-Widerstand, 0805, 10 kOhm", "1", "200", "0,03", "6,00"),
              rx.item("TST 1N4148", "Diode 1N4148", "1", "10", "0,05", "0,50")],
        warenwert_gross="6,50", warenwert_net="5,46",
    )
    values.update(override)
    return rx.make_order_confirmation_pdf(**values)


@pytest.fixture
def fake():
    return FakePartDB(token=TOKEN)


@pytest.fixture
def api(fake):
    return PartDB(BASE, TOKEN, fake)


def _docs(tmp_path, *pdfs):
    out = []
    for n, data in enumerate(pdfs):
        path = tmp_path / f"doc{n}.pdf"
        path.write_bytes(data)
        out.append((read_document(path), path))
    return out


def _plan(api, tmp_path, *pdfs, location="Lager->Kiste 1"):
    return make_plan(api, _docs(tmp_path, *pdfs), load_mapping(), location=location)


# --------------------------------------------------------------------------- plan


def test_plan_reads_only_and_lists_what_it_creates(api, fake, tmp_path):
    plan = _plan(api, tmp_path, reichelt_doc())
    assert [a.kind for a in plan.documents[0].actions] == [NEW] * 4
    assert fake.writes() == []
    assert "storage location 'Lager->Kiste 1'" in plan.create and "attachment type 'Invoice'" in plan.create
    assert "supplier 'Reichelt'" in plan.create



def test_lines_done_before_do_not_list_structures(api, fake, tmp_path):
    """A document applied before lists no category or footprint to create, even if one was removed since (I6)."""
    apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    fake.data["categories"].clear()
    fake.data["footprints"].clear()
    plan = _plan(api, tmp_path, reichelt_doc())
    assert {a.kind for a in plan.documents[0].actions} == {"DONE"}
    assert not [c for c in plan.create if c.startswith(("category", "footprint"))]

def test_requests_use_the_base_path_and_the_token(api, fake, tmp_path):
    _plan(api, tmp_path, reichelt_doc())
    assert fake.requests and all(path.startswith(PREFIX + "/api/") for _, path in fake.requests)


# --------------------------------------------------------------------------- apply


def test_apply_creates_parts_with_lot_order_price_and_private_pdf(api, fake, tmp_path):
    touched = apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    assert len(touched) == 4 and len(fake.all("parts")) == 4
    part = next(p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805")
    assert part["tags"] == "import:reichelt,doc:I-000002" and part["needs_review"] is True
    assert fake.get(part["category"])["name"] == "Resistors"
    assert fake.get(fake.get(part["category"])["parent"])["name"] == "Passive"
    lot = next(l for l in fake.all("part_lots") if l["part"] == part["@id"])
    assert lot["amount"] == 100 and fake.get(lot["storage_location"])["name"] == "Kiste 1"
    order = next(o for o in fake.all("orderdetails") if o["part"] == part["@id"])
    assert order["supplierpartnr"] == "TST 0805 1 10K" and fake.get(order["supplier"])["name"] == "Reichelt"
    price = next(p for p in fake.all("pricedetails") if p["orderdetail"] == order["@id"])
    assert (price["price"], price["min_discount_quantity"]) == ("0.0168", 1)
    attachments = fake.all("attachments")
    assert len(attachments) == 4 and all(a["private"] is True for a in attachments)  # ADR 0007: a copy per part
    assert {a["name"] for a in attachments} == {"Invoice I-000002"}
    assert fake.get(attachments[0]["attachment_type"])["name"] == "Invoice"


def test_rebought_part_gets_stock_not_a_duplicate(api, fake, tmp_path):
    apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    plan = _plan(api, tmp_path, second_order())
    kinds = {a.row.spn: a for a in plan.documents[0].actions}
    assert kinds["TST 0805 1 10K"].kind == ADD_STOCK and kinds["TST 1N4148"].kind == NEW
    assert kinds["TST 0805 1 10K"].old_price == Decimal("0.0168")
    apply_plan(api, plan, say=lambda _: None)
    assert len(fake.all("parts")) == 5
    part = next(p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805")
    lots = [l for l in fake.all("part_lots") if l["part"] == part["@id"]]
    assert [l["amount"] for l in lots] == [300]
    assert "doc:I-000003: +200" in lots[0]["comment"]
    assert part["tags"] == "import:reichelt,doc:I-000002,doc:I-000003"
    assert part["comment"].count("- Document:") == 2
    order = [o for o in fake.all("orderdetails") if o["part"] == part["@id"]]
    assert len(order) == 1
    assert [p["price"] for p in fake.all("pricedetails") if p["orderdetail"] == order[0]["@id"]] == ["0.0252"]
    assert sorted(a["name"] for a in fake.all("attachments") if a["element"] == part["@id"]) == \
        ["Invoice I-000002", "Invoice I-000003"]


def test_other_location_gives_a_new_lot(api, fake, tmp_path):
    apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    plan = _plan(api, tmp_path, second_order(), location="Lager->Kiste 2")
    action = plan.documents[0].actions[0]
    assert action.kind == ADD_LOT
    apply_plan(api, plan, say=lambda _: None)
    part = next(p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805")
    assert sorted(l["amount"] for l in fake.all("part_lots") if l["part"] == part["@id"]) == [100, 200]


def test_same_part_twice_in_one_run_is_one_part(api, fake, tmp_path):
    plan = _plan(api, tmp_path, second_order(), reichelt_doc())  # given newest first: planned oldest first
    assert [d.doc_no for d in plan.documents] == ["I-000002", "I-000003"]
    action = plan.documents[1].actions[0]
    assert action.kind == SAME_AS_NEW and action.price_changes
    apply_plan(api, plan, say=lambda _: None)
    part = [p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805"]
    assert len(part) == 1
    assert [l["amount"] for l in fake.all("part_lots") if l["part"] == part[0]["@id"]] == [300]
    assert [p["price"] for p in fake.all("pricedetails")
            if fake.get(p["orderdetail"])["part"] == part[0]["@id"]] == ["0.0252"]  # newest price wins


def test_other_suppliers_entries_are_not_touched(api, fake, tmp_path):
    """ADR 0008: a DigiKey entry with its price stays as it is; a match needs the invoice supplier."""
    apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    part = next(p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805")
    digikey = fake.add("suppliers", name="DigiKey", parent=None)
    dk_order = fake.add("orderdetails", part=part["@id"], supplier=digikey, supplierpartnr="TST 0805 1 10K")
    dk_price = fake.add("pricedetails", orderdetail=dk_order, price="0.0100", min_discount_quantity=1)
    apply_plan(api, _plan(api, tmp_path, second_order()), say=lambda _: None)
    assert fake.get(dk_price)["price"] == "0.0100"
    assert fake.get(dk_order)["supplierpartnr"] == "TST 0805 1 10K"
    assert len(fake.all("parts")) == 5


def test_digikey_invoice_adds_stock_to_an_enriched_part_but_keeps_its_prices(api, fake, tmp_path, capsys):
    """ADR 0014: a DigiKey entry added by enrichment (product link, price breaks) is matched, its prices stay."""
    import digikey_fixtures as dx

    apply_plan(api, _plan(api, tmp_path, reichelt_doc()), say=lambda _: None)
    part = next(p for p in fake.all("parts") if p["name"] == "10k Widerstand 0805")
    digikey = fake.add("suppliers", name="DigiKey", parent=None)
    dk_order = fake.add("orderdetails", part=part["@id"], supplier=digikey, supplierpartnr="TST-0001-1-ND",
                        supplier_product_url="https://www.digikey.example/detail/TST-0001-1-ND")
    breaks = [fake.add("pricedetails", orderdetail=dk_order, price=price, min_discount_quantity=qty)
              for price, qty in (("0.0100", 1), ("0.0080", 100))]
    invoice = dx.make_invoice_pdf(dx.standard_lines(), layout="D3")
    plan = _plan(api, tmp_path, invoice)
    first = plan.documents[0].actions[0]
    assert first.kind == ADD_STOCK and first.part_iri == part["@id"] and first.keep_price and not first.price_changes
    apply_plan(api, plan, say=lambda _: None)
    assert [fake.get(p)["price"] for p in breaks] == ["0.0100", "0.0080"]
    assert [l["amount"] for l in fake.all("part_lots") if l["part"] == part["@id"]] == [200]
    assert "doc:10000001" in fake.get(part["@id"])["tags"]


def test_entry_written_by_the_tool_gets_the_new_price(api, fake, tmp_path):
    """The other side of ADR 0014: the tool's own DigiKey entry (no link, one price) is updated as before."""
    import digikey_fixtures as dx

    apply_plan(api, _plan(api, tmp_path, dx.make_invoice_pdf(dx.standard_lines(), layout="D3")), say=lambda _: None)
    lines = dx.standard_lines()
    lines[0] = dx.line("TST-0001-1-ND", "RES SMD 10K OHM 1% 1/8W 0805", 100, "0.01200", mfg="Example / RX0805-10K")
    plan = _plan(api, tmp_path, dx.make_invoice_pdf(lines, layout="D3", invoice_no="10000002", date="16-JAN-2030"))
    first = plan.documents[0].actions[0]
    assert first.kind == ADD_STOCK and not first.keep_price and first.price_changes


def test_number_only_contained_in_another_is_no_match(api, fake, tmp_path):
    """Part-DB's filter is LIKE (wildcards, substrings): the tool compares the result exactly."""
    supplier = fake.add("suppliers", name="Reichelt", parent=None)
    other = fake.add("parts", name="other", tags="", comment="")
    fake.add("orderdetails", part=other, supplier=supplier, supplierpartnr="TST 0805 1 10K EXTRA")
    assert _plan(api, tmp_path, reichelt_doc()).documents[0].actions[0].kind == NEW


def test_two_parts_with_the_number_are_a_conflict(api, fake, tmp_path):
    supplier = fake.add("suppliers", name="Reichelt", parent=None)
    for name in ("a", "b"):
        part = fake.add("parts", name=name, tags="", comment="")
        fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="TST 0805 1 10K")
    action = _plan(api, tmp_path, reichelt_doc()).documents[0].actions[0]
    assert action.kind == CONFLICT and len(action.candidates) == 2


# --------------------------------------------------------------------------- command line


@pytest.fixture
def run(fake, tmp_path, monkeypatch, capsys):
    config = tmp_path / "settings.toml"
    config.write_text(f'base_url = "{BASE}"\n[token]\nenv = "PARTDB_TEST_TOKEN"\n', encoding="utf-8")
    monkeypatch.setenv("PARTDB_TEST_TOKEN", TOKEN)
    monkeypatch.setattr(cli, "urllib_transport", lambda ca_file=None: fake)

    def invoke(command, *pdfs, answer=None, extra=()):
        paths = []
        for n, data in enumerate(pdfs):
            path = tmp_path / f"cli{len(paths)}-{n}.pdf"
            path.write_bytes(data)
            paths.append(str(path))
        if answer is not None:
            monkeypatch.setattr("builtins.input", lambda prompt: answer)
        code = cli.main([command, *paths, "--location", "Lager->Kiste 1", "--config", str(config), *extra])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    return invoke


def test_cli_plan_is_a_dry_run(run, fake):
    code, out = run("plan", reichelt_doc())
    assert code == 0 and "NEW part" in out and "Dry run: nothing was written" in out
    assert fake.writes() == []


def test_cli_apply_asks_first(run, fake):
    code, out = run("apply", reichelt_doc(), answer="no")
    assert code == 2 and "Cancelled" in out and fake.writes() == []
    code, out = run("apply", reichelt_doc(), answer="yes")
    assert code == 0 and len(fake.all("parts")) == 4


def test_cli_apply_twice_is_refused_unless_forced(run, fake):
    assert run("apply", reichelt_doc(), extra=["--yes"])[0] == 0
    code, out = run("apply", reichelt_doc(), extra=["--yes"])
    assert code == 2 and "ALREADY APPLIED" in out and "already applied: I-000002" in out
    assert len(fake.all("parts")) == 4
    code, out = run("apply", reichelt_doc(), extra=["--yes", "--force"])
    assert code == 0 and out.count("done before, skipped") == 4
    assert len(fake.all("parts")) == 4
    assert sorted(l["amount"] for l in fake.all("part_lots")) == [10, 20, 50, 100]  # no stock added twice
    assert len(fake.all("attachments")) == 4  # the invoice is not uploaded a second time


def test_cli_force_completes_an_apply_that_stopped_half_way(run, fake):
    fake.fail_on = ("POST", "orderdetails")  # the first part is created, then Part-DB fails
    code, out = run("apply", reichelt_doc(), extra=["--yes"])
    assert code == 2 and "STOPPED" in out
    assert len(fake.all("parts")) == 1  # a part without order details: not matched by number on retry
    code, out = run("apply", reichelt_doc(), extra=["--yes", "--force"])
    assert code == 0 and "REPAIR part" in out
    assert len(fake.all("parts")) == 4  # the half-made part was completed, not duplicated
    assert sorted(l["amount"] for l in fake.all("part_lots")) == [10, 20, 50, 100]
    assert sorted(o["supplierpartnr"] for o in fake.all("orderdetails")) == \
        ["TST 0805 1 10K", "TST KERKO 100N", "TST LED 3MM RT", "TST SOT23 BC847"]


def test_cli_conflict_refuses_apply(run, fake):
    supplier = fake.add("suppliers", name="Reichelt", parent=None)
    for name in ("a", "b"):
        part = fake.add("parts", name=name, tags="", comment="")
        fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="TST 0805 1 10K")
    before = len(fake.writes())
    code, out = run("apply", reichelt_doc(), extra=["--yes"])
    assert code == 2 and "CONFLICT" in out and len(fake.writes()) == before


def test_cli_stops_on_an_error_and_says_how_to_find_the_rest(run, fake):
    fake.fail_on = ("POST", "attachments")
    code, out = run("apply", reichelt_doc(), extra=["--yes"])
    assert code == 2 and "STOPPED" in out and "HTTP 500" in out and "doc:<number>" in out


def test_cli_never_shows_the_token(run, fake):
    fake.token = "another-token"  # Part-DB refuses ours: 401
    code, out = run("plan", reichelt_doc())
    assert code == 2 and "HTTP 401" in out and "token wrong or expired" in out
    assert TOKEN not in out


def test_cli_same_document_twice_is_refused(run, fake):
    code, out = run("plan", reichelt_doc(), reichelt_doc())
    assert code == 2 and "the same document was given twice" in out


# --------------------------------------------------------------------------- settings


def test_settings_from_environment_and_hidden_in_repr(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text('base_url = "https://server.example.internal/part-db"\n[token]\nenv = "T"\n', encoding="utf-8")
    settings = load_settings(path, environ={"T": "secret-value"})
    assert settings.base_url.endswith("/part-db/") and settings.token == "secret-value"
    assert "secret-value" not in repr(settings) and "secret-value" not in repr(PartDB(settings.base_url, settings.token, None))


def test_settings_from_keychain(tmp_path, monkeypatch):
    import subprocess

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="from-keychain\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    path = tmp_path / "s.toml"
    path.write_text('base_url = "https://server.example.internal/part-db/"\n[token]\n'
                    'keychain_service = "partdb-invoice-import"\nkeychain_account = "importer"\n', encoding="utf-8")
    assert load_settings(path, environ={}).token == "from-keychain"
    assert calls == [["security", "find-generic-password", "-s", "partdb-invoice-import", "-a", "importer", "-w"]]


@pytest.mark.parametrize(
    "text, code",
    [
        ('base_url = "http://server.example.internal/part-db/"\n[token]\nenv = "T"\n', "CONFIG_INVALID"),
        ('base_url = "part-db"\n[token]\nenv = "T"\n', "CONFIG_INVALID"),
        ('base_url = "https://server.example.internal/part-db/"\n[token]\nenv = "UNSET"\n', "CONFIG_TOKEN_MISSING"),
        ("this is = not toml [", "CONFIG_INVALID"),
    ],
)
def test_settings_refused(tmp_path, text, code):
    path = tmp_path / "s.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ParserError) as exc:
        load_settings(path, environ={"T": "x"})
    assert exc.value.code == code


def test_ca_file_must_exist(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(f'base_url = "{BASE}"\nca_file = "{tmp_path}/none.pem"\n[token]\nenv = "T"\n', encoding="utf-8")
    with pytest.raises(ParserError) as exc:
        load_settings(path, environ={"T": "x"})
    assert exc.value.code == "CONFIG_INVALID" and "ca_file" in str(exc.value)


def test_certificate_error_gives_a_hint(monkeypatch):
    import ssl
    import urllib.error
    from partdb_invoice_import import api as api_module

    def refuse(*args, **kwargs):
        raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"))

    monkeypatch.setattr(api_module.urllib.request, "urlopen", refuse)
    with pytest.raises(ApiError) as exc:
        PartDB(BASE, TOKEN, api_module.urllib_transport()).token_info()
    assert "set ca_file" in str(exc.value) and TOKEN not in str(exc.value)


def test_missing_settings_file(tmp_path):
    with pytest.raises(ParserError) as exc:
        load_settings(tmp_path / "none.toml", environ={})
    assert exc.value.code == "CONFIG_INVALID"


def test_api_error_text_has_no_token(fake):
    fake.token = "other"
    with pytest.raises(ApiError) as exc:
        PartDB(BASE, TOKEN, fake).token_info()
    assert TOKEN not in str(exc.value) and exc.value.status == 401


def test_settings_object_compares_without_showing_token():
    assert "<hidden>" in repr(Settings(base_url=BASE, token="t"))


def test_entry_with_a_product_link_or_price_breaks_is_not_the_tools(api, fake):
    from partdb_invoice_import.importer import _entry_of_the_tool

    supplier = fake.add("suppliers", name="DigiKey", parent=None)
    part = fake.add("parts", name="x", tags="", comment="")
    plain = fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="A")
    fake.add("pricedetails", orderdetail=plain, price="1.0000", min_discount_quantity=1)
    linked = fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="B",
                      supplier_product_url="https://www.digikey.example/detail/B")
    fake.add("pricedetails", orderdetail=linked, price="1.0000", min_discount_quantity=1)
    from_ten = fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="C")
    fake.add("pricedetails", orderdetail=from_ten, price="1.0000", min_discount_quantity=10)
    assert [_entry_of_the_tool(api, api.get(o)) for o in (plain, linked, from_ten)] == [True, False, False]
