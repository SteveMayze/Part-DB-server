"""The part-import web app (PI6, ADR 0011) against the in-memory fake Part-DB. Synthetic documents only."""

from __future__ import annotations

import io
import ipaddress
import logging
import re

import pytest

flask = pytest.importorskip("flask")  # the [web] extra
import flask.testing  # noqa: E402

import mouser_fixtures as mx  # noqa: E402
from fake_partdb import FakePartDB  # noqa: E402
from partdb_invoice_import.api import ApiError  # noqa: E402
from partdb_invoice_import.web import COOKIE_NAME, auth, create_app  # noqa: E402
from partdb_invoice_import.web.settings import SettingsError, WebSettings, load_web_settings  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

TOKEN = "test-token-not-real"
PASSWORD = "correct horse battery"
HASH = generate_password_hash(PASSWORD, method="pbkdf2:sha256:1000")  # fast for tests; the tool makes scrypt


class PrefixClient(flask.testing.FlaskClient):
    """Calls every page under /part-import, as a browser does with the app's links (the cookie's path)."""

    def open(self, *args, **kwargs):
        if args and isinstance(args[0], str) and not args[0].startswith("/part-import"):
            args = ("/part-import" + args[0],) + args[1:]
        return super().open(*args, **kwargs)


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


class Backend:
    """The fake Part-DB as a transport, plus `api/tokens/current` and a switch for "Part-DB is down"."""

    def __init__(self):
        self.fake = FakePartDB(token=TOKEN)
        self.down = False

    def __call__(self, method, url, headers, body):
        if self.down:
            raise ApiError(method, "/api", 0, "no connection")
        if url.endswith("/api/tokens/current"):
            return 200, b'{"name": "test"}'
        return self.fake(method, url, headers, body)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(auth, "sleep", waits.append)
    auth.reset_failures()
    settings = WebSettings(partdb_url="https://server.example.internal/part-db/",
                           public_url="https://server.example.internal/part-db/", token=TOKEN, password_hash=HASH,
                           secret_key="k" * 40, upload_dir=tmp_path / "uploads",
                           trusted_proxies=(ipaddress.ip_network("10.0.0.0/8"),),
                           cookie_secure=False)
    settings.upload_dir.mkdir()
    backend, clock = Backend(), Clock()
    app = create_app(settings, transport=backend, clock=clock)
    app.config["TESTING"] = True
    app.test_client_class = PrefixClient
    return app, backend, clock, settings, waits


def _csrf(client, path="/login"):
    page = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def _login(client):
    response = client.post("/login", data={"csrf": _csrf(client), "password": PASSWORD})
    assert response.status_code == 302
    return response


def _upload(client, data=None, name="m.pdf", location="Shelf->Box 1"):
    data = mx.make_invoice_pdf(mx.standard_lines()) if data is None else data
    return client.post("/upload", data={"csrf": _csrf(client, "/"), "supplier": "auto", "location": location,
                                        "documents": [(io.BytesIO(data), name)]},
                       content_type="multipart/form-data")


def _fingerprint(page):
    return re.search(r'name="plan" value="([0-9a-f]{64})"', page).group(1)


def _batches(settings):
    return [p for p in settings.upload_dir.iterdir() if p.is_dir()]


# --------------------------------------------------------------------------- login, CSRF, health


def test_health_answers_without_login_and_without_partdb(setup):
    app, backend, *_ = setup
    backend.down = True
    response = app.test_client().get("/healthz")
    assert response.status_code == 200 and response.get_json() == {"status": "ok"}


@pytest.mark.parametrize("method, path", [("get", "/"), ("get", "/plan"), ("post", "/upload"), ("post", "/apply"),
                                          ("post", "/cancel")])
def test_every_page_needs_the_login(setup, method, path):
    app, backend, *_ = setup
    response = getattr(app.test_client(), method)(path)
    assert response.status_code == 302 and response.headers["Location"].endswith("/part-import/login")
    assert backend.fake.writes() == []


def test_login_cookie_flags_and_logout(setup):
    app, *_ = setup
    client = app.test_client()
    response = _login(client)
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith(COOKIE_NAME + "=") and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Path=/part-import/" in cookie
    assert client.get("/").status_code == 200
    client.post("/logout", data={"csrf": _csrf(client, "/")})
    assert client.get("/").status_code == 302


def test_cookie_is_secure_by_default(setup):
    app, backend, clock, settings, _ = setup
    secure = create_app(WebSettings(**{**settings.__dict__, "cookie_secure": True}), transport=backend, clock=clock)
    secure.test_client_class = PrefixClient
    client = secure.test_client()
    response = client.post("/login", data={"csrf": _csrf(client), "password": PASSWORD})
    assert "Secure" in response.headers["Set-Cookie"]


def test_wrong_password_waits_longer_each_time(setup):
    app, _, _, _, waits = setup
    client = app.test_client()
    for _ in range(4):
        assert client.post("/login", data={"csrf": _csrf(client), "password": "wrong"}).status_code == 401
    assert waits == [1.0, 2.0, 4.0]
    _login(client)
    assert auth.delay_for(40) == auth.MAX_DELAY


def test_post_without_csrf_is_refused(setup):
    app, backend, *_ = setup
    client = app.test_client()
    assert client.post("/login", data={"password": PASSWORD}).status_code == 400
    _login(client)
    response = client.post("/upload", data={"supplier": "auto", "documents": [(io.BytesIO(
        mx.make_invoice_pdf(mx.standard_lines())), "m.pdf")]}, content_type="multipart/form-data")
    assert response.status_code == 400
    assert client.post("/apply", data={"csrf": "forged"}).status_code == 400
    assert backend.fake.writes() == []


def test_security_headers(setup):
    app, *_ = setup
    response = app.test_client().get("/login")
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"] == "DENY" and response.headers["Cache-Control"] == "no-store"


# --------------------------------------------------------------------------- upload, plan, apply


def test_upload_plan_apply_and_upload_deleted(setup):
    app, backend, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    assert _upload(client).status_code == 302
    page = client.get("/plan").get_data(as_text=True)
    assert page.count("NEW part") == 3 and "80000001" in page and "Fracht 20.00" in page
    assert "storage location &#39;Shelf-&gt;Box 1&#39;" in page or "Shelf-&gt;Box 1" in page
    assert backend.fake.writes() == []  # plan reads only
    assert len(_batches(settings)) == 1
    response = client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(page)})
    done = response.get_data(as_text=True)
    assert response.status_code == 200 and "Done: 3 part(s) written" in done
    assert len(backend.fake.all("parts")) == 3 and len(backend.fake.all("attachments")) == 3
    assert "https://server.example.internal/part-db/en/parts/by_tag/doc:80000001" in done
    assert re.search(r'https://server\.example\.internal/part-db/en/part/\d+', done)
    assert _batches(settings) == []  # deleted after apply
    again = client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(page)})
    assert again.status_code == 409  # nothing left to apply


def test_apply_refused_when_partdb_changed_since_the_plan(setup):
    app, backend, *_ = setup
    client = app.test_client()
    _login(client)
    _upload(client)
    page = client.get("/plan").get_data(as_text=True)
    # someone adds a part with the same Mouser number in Part-DB meanwhile
    supplier = backend.fake.add("suppliers", name="Mouser", parent=None)
    part = backend.fake.add("parts", name="other", tags="", comment="")
    backend.fake.add("orderdetails", part=part, supplier=supplier, supplierpartnr="999-EXCAP0805")
    before = len(backend.fake.writes())
    response = client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(page)})
    text = response.get_data(as_text=True)
    assert response.status_code == 409 and "Part-DB changed since the plan was shown" in text
    assert "ADD LOT to part" in text and len(backend.fake.writes()) == before
    # the new plan can be applied
    assert client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(text)}).status_code == 200


def test_apply_only_the_plan_shown(setup):
    app, backend, *_ = setup
    client = app.test_client()
    _login(client)
    _upload(client)
    client.get("/plan")
    response = client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": "0" * 64})
    assert response.status_code == 400 and backend.fake.writes() == []


def test_document_applied_before_is_refused(setup):
    app, backend, *_ = setup
    client = app.test_client()
    _login(client)
    _upload(client)
    page = client.get("/plan").get_data(as_text=True)
    client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(page)})
    _upload(client)
    page = client.get("/plan").get_data(as_text=True)
    assert "ALREADY APPLIED" in page and "Apply would be refused" in page and 'name="plan"' not in page


@pytest.mark.parametrize("data, name, text", [
    (b"just text, not a PDF", "fake.pdf", "is not a PDF"),
    (b"%PDF-1.4\n" + b"0" * (20 * 1024 * 1024), "big.pdf", "larger than 20 MB"),
])
def test_wrong_file_type_or_too_large_is_refused(setup, data, name, text):
    app, _, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    response = _upload(client, data=data, name=name)
    assert response.status_code == 400 and text in response.get_data(as_text=True)
    assert _batches(settings) == []


def test_unreadable_document_gives_the_refusal_page(setup):
    app, _, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    _upload(client, data=mx.make_invoice_pdf(mx.standard_lines(), title="Auftragsbestätigung"))
    response = client.get("/plan")
    text = response.get_data(as_text=True)
    assert response.status_code == 422 and "MOUSER_UNSUPPORTED_DOCUMENT_TYPE" in text
    assert "not an original invoice" in text and _batches(settings) == []


def test_confirmation_with_its_invoice_gives_the_refusal_page(setup):
    """ADR 0018, D6: the same batch check as the command line."""
    import conrad_fixtures as fx
    app, _, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    client.post("/upload", data={"csrf": _csrf(client, "/"), "supplier": "auto", "location": "Shelf->Box 1",
                                 "documents": [(io.BytesIO(fx.make_layout_c_pdf()), "c.pdf"),
                                               (io.BytesIO(fx.make_invoice_with_order_pdf()), "i.pdf")]},
                content_type="multipart/form-data")
    response = client.get("/plan")
    text = response.get_data(as_text=True)
    assert response.status_code == 422 and "CONRAD_CONFIRMATION_HAS_INVOICE" in text


def test_unknown_conrad_template_gets_its_own_hint(setup):
    """ADR 0018, Q5: no "credit note or scanned PDF" hint for an order e-mail in an unknown template."""
    import conrad_fixtures as fx
    app, _, _, _, _ = setup
    client = app.test_client()
    _login(client)
    lines = fx.confirmation_lines(totals=["Versandkosten EUR 0.00", "Summe EUR 16.04"])
    _upload(client, data=fx.make_layout_c_pdf(lines=lines), name="c.pdf")
    text = client.get("/plan").get_data(as_text=True)
    assert "CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN" in text and "template the tool does not know" in text
    assert "credit note" not in text


def test_uploads_expire_and_go_on_logout(setup):
    app, _, clock, settings, _ = setup
    client = app.test_client()
    _login(client)
    _upload(client)
    assert len(_batches(settings)) == 1
    clock.now += 31 * 60
    assert client.get("/plan").status_code == 302  # expired: back to the upload page
    assert _batches(settings) == []
    _upload(client)
    client.post("/logout", data={"csrf": _csrf(client, "/")})
    assert _batches(settings) == []


def test_file_names_are_made_safe(setup):
    app, _, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    _upload(client, name="../../etc/passwd.pdf")
    (folder,) = _batches(settings)
    assert sorted(p.name for p in folder.iterdir()) == ["batch.json", "passwd.pdf"]


def test_partdb_down_shows_a_banner(setup):
    app, backend, *_ = setup
    client = app.test_client()
    _login(client)
    backend.down = True
    page = client.get("/").get_data(as_text=True)
    assert "Part-DB cannot be reached right now" in page


def test_logs_carry_no_document_data(setup, caplog):
    app, *_ = setup
    client = app.test_client()
    caplog.set_level(logging.DEBUG)
    _login(client)
    _upload(client, name="secret-name.pdf")
    page = client.get("/plan").get_data(as_text=True)
    client.post("/apply", data={"csrf": _csrf(client, "/"), "plan": _fingerprint(page)})
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "plan: 1 document(s), 3 line(s)" in text and "apply: 3 part(s) written" in text
    for secret in ("80000001", "secret-name", "999-EX", TOKEN, PASSWORD):
        assert secret not in text


# --------------------------------------------------------------------------- prefix and proxy headers


def test_prefix_with_and_without_the_proxy_stripping_it(setup):
    app, *_ = setup
    client = flask.testing.FlaskClient(app, app.response_class)  # no automatic prefix here
    assert client.get("/part-import/healthz").status_code == 200
    assert client.get("/healthz").status_code == 200
    assert 'action="/part-import/login"' in client.get("/part-import/login").get_data(as_text=True)


def test_forwarded_headers_only_from_a_trusted_proxy(setup):
    app, *_ = setup
    client = flask.testing.FlaskClient(app, app.response_class)
    headers = {"X-Forwarded-Prefix": "/elsewhere", "X-Forwarded-Proto": "https"}
    untrusted = client.get("/login", headers=headers, environ_base={"REMOTE_ADDR": "203.0.113.5"})
    assert 'action="/part-import/login"' in untrusted.get_data(as_text=True)
    trusted = client.get("/login", headers=headers, environ_base={"REMOTE_ADDR": "10.1.2.3"})
    assert 'action="/elsewhere/login"' in trusted.get_data(as_text=True)


# --------------------------------------------------------------------------- settings


def test_settings_from_environment_and_files(tmp_path):
    for name, value in (("token", TOKEN), ("hash", HASH), ("key", "x" * 40), ("short", "x" * 10)):
        (tmp_path / name).write_text(value + "\n", encoding="utf-8")
    env = {"PART_IMPORT_PARTDB_URL": "http://part-db-web:80", "PART_IMPORT_TOKEN_FILE": str(tmp_path / "token"),
           "PART_IMPORT_PASSWORD_HASH_FILE": str(tmp_path / "hash"),
           "PART_IMPORT_SECRET_KEY_FILE": str(tmp_path / "key"), "PART_IMPORT_UPLOAD_DIR": str(tmp_path),
           "PART_IMPORT_PARTDB_PUBLIC_URL": "https://server.example.internal/part-db/"}
    settings = load_web_settings(env)
    assert settings.partdb_url == "http://part-db-web:80/" and settings.prefix == "/part-import"
    assert settings.cookie_secure and settings.trusts("10.0.0.2") and not settings.trusts("203.0.113.5")
    assert TOKEN not in repr(settings) and HASH not in repr(settings)
    for change, word in ((("PART_IMPORT_SECRET_KEY_FILE", str(tmp_path / "short")), "32 characters"),
                         (("PART_IMPORT_PASSWORD_HASH_FILE", str(tmp_path / "token")), "password hash"),
                         (("PART_IMPORT_TOKEN_FILE", ""), "not set"),
                         (("PART_IMPORT_PARTDB_URL", "part-db-web"), "full address")):
        with pytest.raises(SettingsError, match=word):
            load_web_settings({**env, change[0]: change[1]})


def test_password_tool_writes_only_the_hash_owner_only(tmp_path, monkeypatch, capsys):
    from partdb_invoice_import.web import passwd
    from werkzeug.security import check_password_hash
    answers = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(passwd.getpass, "getpass", lambda prompt: next(answers))
    target = tmp_path / "password-hash"
    assert passwd.main([str(target)]) == 0
    stored = target.read_text(encoding="utf-8").strip()
    assert stored.startswith("scrypt:") and check_password_hash(stored, PASSWORD)
    assert (target.stat().st_mode & 0o777) == 0o600 and PASSWORD not in capsys.readouterr().err
    for first, second in (("short", "short"), (PASSWORD, PASSWORD + "x")):
        answers = iter([first, second])
        assert passwd.main([str(target)]) == 2
    assert target.read_text(encoding="utf-8").strip() == stored  # a refused entry leaves the old hash


def test_upload_store_timeout_on_read_and_by_sweep(tmp_path):
    from partdb_invoice_import.web.uploads import UploadStore
    clock = Clock()
    store = UploadStore(tmp_path, timeout=1800, clock=clock)
    first = store.create([("a.pdf", b"%PDF-1.4 x %%EOF")], "auto", "")
    clock.now += 1801
    assert store.get(first.ident) is None and not first.folder.exists()  # read after the timeout: gone
    second = store.create([("b.pdf", b"%PDF-1.4 x %%EOF")], "auto", "")
    third = store.create([("c.pdf", b"%PDF-1.4 x %%EOF")], "auto", "")
    third.created = clock.now - 1801
    third.save()
    assert store.sweep() == 1 and second.folder.exists() and not third.folder.exists()
    assert store.get("../etc") is None


# --------------------------------------------------------------------------- Part-DB over the internal address


def test_part_db_is_asked_by_its_public_name_over_the_internal_address(tmp_path):
    """Part-DB's TRUSTED_HOSTS lists only its public name: any other Host header gets HTTP 400 (found in PI9).
    A real HTTP server, because urllib must really send the header."""
    import http.server
    import threading

    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get_all("Host")))
            good = self.headers["Host"] == "server.example.internal"
            self.send_response(200 if good else 400)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        auth.reset_failures()
        settings = WebSettings(partdb_url=f"http://127.0.0.1:{server.server_port}/",
                               public_url="https://server.example.internal/part-db/", token=TOKEN,
                               password_hash=HASH, secret_key="k" * 40, upload_dir=tmp_path, cookie_secure=False)
        app = create_app(settings)
        app.test_client_class = PrefixClient
        client = app.test_client()
        _login(client)
        page = client.get("/").get_data(as_text=True)
    finally:
        server.shutdown()
        server.server_close()
    assert seen and all(hosts == ["server.example.internal"] for _, hosts in seen)
    assert ("/api/tokens/current", ["server.example.internal"]) in seen
    assert "refused the request" not in page and "cannot be reached" not in page


def test_plan_while_part_db_is_down_says_so_plainly(setup):
    app, backend, _, settings, _ = setup
    client = app.test_client()
    _login(client)
    assert _upload(client).status_code == 302
    backend.down = True
    response = client.get("/plan")
    page = response.get_data(as_text=True)
    assert response.status_code == 422 and "Part-DB cannot be reached right now" in page
    assert "HTTP 0" not in page and "Part-DB answered" not in page
    assert _batches(settings) == []


def test_a_connection_that_breaks_counts_as_not_reachable():
    """Part-DB stopping in the middle of a request: no raw Python error (which would be an HTTP 500 page)."""
    import socket
    import threading

    from partdb_invoice_import.api import urllib_transport

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()

    def hang_up():
        connection, _ = listener.accept()
        connection.recv(1000)
        connection.close()

    threading.Thread(target=hang_up, daemon=True).start()
    with pytest.raises(ApiError) as caught:
        urllib_transport(timeout=5.0)("GET", f"http://127.0.0.1:{listener.getsockname()[1]}/api", {}, None)
    listener.close()
    assert caught.value.status == 0 and "cannot be reached" in caught.value.plain


def test_status_check_of_part_db(setup, capsys):
    from partdb_invoice_import.web.health import partdb

    _, backend, _, settings, _ = setup
    assert partdb(settings, backend) == 0 and capsys.readouterr().out == "yes\n"
    backend.down = True
    assert partdb(settings, backend) == 1
    assert capsys.readouterr().out.startswith("NO: Part-DB cannot be reached")
    assert partdb(settings, lambda *a: (401, b"{}")) == 1
    out = capsys.readouterr().out
    assert "HTTP 401 (token wrong or expired)" in out and TOKEN not in out and "example" not in out
