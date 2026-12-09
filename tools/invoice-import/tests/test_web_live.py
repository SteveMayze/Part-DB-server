"""The web app driven through its pages against the throw-away Part-DB on this Mac (PI6, point 6).

Runs with `make test-partdb`. Part-DB is reached at its own address with no X-Forwarded-Prefix (as the container will
reach `http://part-db-web:80/` on the internal network), while the links shown to the user use the public address
with `/part-db/`.
"""

from __future__ import annotations

import io
import os
import random
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")

import mouser_fixtures as mx  # noqa: E402
from partdb_invoice_import.api import PartDB, urllib_transport  # noqa: E402
from partdb_invoice_import.web import auth, create_app  # noqa: E402
from partdb_invoice_import.web.settings import WebSettings  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

pytestmark = pytest.mark.partdb
URL = os.environ.get("PARTDB_TEST_URL", "")
TOKEN_FILE = os.environ.get("PARTDB_TEST_TOKEN_FILE", "")
PUBLIC = "https://server.example.internal/part-db/"
PASSWORD = "a password only for this test"


@pytest.fixture
def client(tmp_path, monkeypatch):
    if not URL or not TOKEN_FILE:
        pytest.fail("PARTDB_TEST_URL and PARTDB_TEST_TOKEN_FILE are not set: run `make test-partdb`")
    assert urlsplit(URL).hostname in ("127.0.0.1", "localhost"), "only a throw-away Part-DB on this Mac"
    monkeypatch.setattr(auth, "sleep", lambda seconds: None)
    (tmp_path / "up").mkdir()
    settings = WebSettings(partdb_url=URL, public_url=PUBLIC, token=Path(TOKEN_FILE).read_text().strip(),
                           password_hash=generate_password_hash(PASSWORD, method="pbkdf2:sha256:1000"),
                           secret_key="s" * 40, upload_dir=tmp_path / "up", cookie_secure=False)
    app = create_app(settings)
    from test_web import PrefixClient
    app.test_client_class = PrefixClient
    return app.test_client(), settings


def _csrf(client, path):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def test_web_plan_apply_attachments_and_public_links(client):
    web, settings = client
    run = random.randrange(1000, 9999)
    invoice = f"89{run}01"
    pdf = mx.make_invoice_pdf([mx.line(f"999-WEB{run}C", f"WEBMPN-{run}", "Example Corp 50V 0.1uF X7R 0805",
                                       "Kondensator aus mehreren Keramikschichten MLCC - SMD/SMT", 10, "0.021")],
                              invoice_no=invoice)
    assert web.post("/login", data={"csrf": _csrf(web, "/login"), "password": PASSWORD}).status_code == 302
    page = web.get("/").get_data(as_text=True)
    assert "<datalist" in page  # storage locations read from Part-DB
    response = web.post("/upload", data={"csrf": _csrf(web, "/"), "supplier": "mouser",
                                         "location": f"Webtest {run}->Box 1",
                                         "documents": [(io.BytesIO(pdf), "web.pdf")]},
                        content_type="multipart/form-data")
    assert response.status_code == 302
    plan = web.get("/plan").get_data(as_text=True)
    assert "NEW part" in plan, plan
    fingerprint = re.search(r'name="plan" value="([0-9a-f]{64})"', plan).group(1)
    done = web.post("/apply", data={"csrf": _csrf(web, "/"), "plan": fingerprint}).get_data(as_text=True)
    assert "Done: 1 part(s) written" in done, done
    ident = re.search(r'https://server\.example\.internal/part-db/en/part/(\d+)"', done).group(1)
    assert f'{PUBLIC}en/parts/by_tag/doc:{invoice}"' in done
    api = PartDB(URL, settings.token, urllib_transport())
    part = api.get(f"api/parts/{ident}")
    assert part["manufacturer_product_number"] == f"WEBMPN-{run}"
    attachments = [a if isinstance(a, dict) else api.get(a) for a in part["attachments"]]
    assert [a["name"] for a in attachments] == [f"Invoice {invoice}"]
    assert list(Path(settings.upload_dir).iterdir()) == []
    # the same document again: refused on the plan page
    web.post("/upload", data={"csrf": _csrf(web, "/"), "supplier": "auto", "location": "",
                              "documents": [(io.BytesIO(pdf), "web.pdf")]}, content_type="multipart/form-data")
    again = web.get("/plan").get_data(as_text=True)
    assert "ALREADY APPLIED" in again and 'name="plan"' not in again
