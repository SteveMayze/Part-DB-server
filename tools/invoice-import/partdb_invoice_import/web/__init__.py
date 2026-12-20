"""part-import: the web app for plan and apply (PI6, ADR 0011).

It adds no import logic of its own: documents are read with `reading.read_document`, the skip list applied with
`csv_export.apply_skip_list`, the plan made with `importer.make_plan` and written with `importer.apply_plan`, and
shown with `report` (the same tables as the command line).

Pages: login, upload, plan, apply (from a shown plan only; the plan is made again just before applying and apply is
refused if it changed), logout, and /healthz (answers without Part-DB). Run locally with
`make -C tools/invoice-import web`; in the container with gunicorn (`partdb_invoice_import.web:create_app()`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Callable

from flask import Flask, abort, redirect, render_template, request, session, url_for

from ..api import ApiError, PartDB, Transport, urllib_transport
from ..csv_export import apply_skip_list
from ..importer import Plan, apply_plan, make_plan
from ..mapping import load_mapping
from ..parsers.errors import CODES, ParserError
from ..reading import SUPPLIER_CHOICES, check_batch, read_document
from ..report import SUMMARY_HEADER, SUMMARY_NUMERIC, apply_problems, plan_lines, summary_table
from . import auth
from .settings import UPLOAD_FILES, UPLOAD_LIMIT, UPLOAD_TIMEOUT, WebSettings, load_web_settings
from .uploads import UploadStore, is_pdf

log = logging.getLogger("part_import")
COOKIE_NAME = "part_import_session"
STATUS_TTL = 30.0  # seconds a Part-DB status check is reused
SUPPLIERS = ["auto", *SUPPLIER_CHOICES]


class PrefixMiddleware:
    """Serves the app under its prefix (/part-import), whether or not the proxy strips it.

    X-Forwarded-Proto, -Host and -Prefix are believed only from a trusted proxy address (as Part-DB does with
    TRUSTED_PROXIES); from anyone else they are ignored.
    """

    def __init__(self, app, settings: WebSettings):
        self.app, self.settings = app, settings

    def __call__(self, environ, start_response):
        prefix = self.settings.prefix
        if self.settings.trusts(environ.get("REMOTE_ADDR")):
            forwarded = environ.get("HTTP_X_FORWARDED_PREFIX", "").strip()
            if forwarded:
                prefix = "/" + forwarded.strip("/") if forwarded.strip("/") else ""
            proto = environ.get("HTTP_X_FORWARDED_PROTO", "").split(",")[0].strip()
            if proto in ("http", "https"):
                environ["wsgi.url_scheme"] = proto
            host = environ.get("HTTP_X_FORWARDED_HOST", "").split(",")[0].strip()
            if host:
                environ["HTTP_HOST"] = host
        path = environ.get("PATH_INFO", "")
        if prefix and (path == prefix or path.startswith(prefix + "/")):
            path = path[len(prefix):] or "/"
        environ["SCRIPT_NAME"], environ["PATH_INFO"] = prefix, path
        return self.app(environ, start_response)


def fingerprint(plan: Plan) -> str:
    """What apply would do, as a hash: the same plan made again later must give the same value."""
    items = [[d.doc_no, sorted(d.already_applied)] + [
        [str(a.line_no), a.kind, a.part_iri, a.lot_iri, a.orderdetail_iri, a.price_iri, str(a.old_price), a.keep_price,
         a.row.spn, a.row.amount, str(a.row.price), a.row.name, a.row.category, a.row.footprint, a.row.mpn,
         a.first.line_no if a.first else None, sorted(a.candidates)]
        for a in d.actions] for d in plan.documents]
    data = json.dumps([items, plan.location, plan.location_iri, plan.create], default=str)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def create_app(settings: WebSettings | None = None, transport: Transport | None = None,
               clock: Callable[[], float] = time.time) -> Flask:
    settings = settings or load_web_settings()
    # pdfminer logs document text (numbers, names, prices) at debug level: never let it reach the logs
    for noisy in ("pdfminer", "pdfplumber"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if not log.handlers:  # the app's own lines (counts and outcomes only) to stderr, so to the journal
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("part-import %(levelname)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_NAME=COOKIE_NAME,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=settings.cookie_secure,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_PATH=(settings.prefix or "") + "/",  # not sent to Part-DB or other apps on the same host
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=UPLOAD_FILES * UPLOAD_LIMIT + 1024 * 1024,
    )
    app.wsgi_app = PrefixMiddleware(app.wsgi_app, settings)
    mapping = load_mapping(settings.mapping_file)  # a broken mapping stops the start, with its message
    store = UploadStore(settings.upload_dir, UPLOAD_TIMEOUT, clock=clock)
    send = transport or urllib_transport(settings.ca_file, timeout=60.0)
    probe = transport or urllib_transport(settings.ca_file, timeout=3.0)
    status = {"checked": 0.0, "ok": True, "message": ""}
    status_lock = threading.Lock()
    last_sweep = [0.0]

    def api(quick: bool = False) -> PartDB:
        return PartDB(settings.partdb_url, settings.token, probe if quick else send, host=settings.partdb_host)

    def partdb_state() -> tuple[bool, str]:
        """Part-DB reachable and the token accepted? Checked at most every STATUS_TTL seconds; shown as a banner."""
        with status_lock:
            if clock() - status["checked"] < STATUS_TTL:
                return status["ok"], status["message"]
        try:
            api(quick=True).token_info()
            ok, message = True, ""
        except ApiError as exc:
            ok, message = False, exc.plain
        except Exception:  # noqa: BLE001 - the banner must never break a page
            ok, message = False, "Part-DB cannot be reached right now."
        with status_lock:
            status.update(checked=clock(), ok=ok, message=message)
        return ok, message

    def public_link(path: str) -> str:
        return settings.public_url + path.lstrip("/")

    @app.context_processor
    def page_values():
        values = {"csrf_token": auth.csrf_token, "logged_in": auth.logged_in()}
        if auth.logged_in() and request.endpoint not in ("healthz", "static"):
            values["partdb_ok"], values["partdb_message"] = partdb_state()
        return values

    @app.before_request
    def housekeeping():
        if clock() - last_sweep[0] > 60:
            last_sweep[0] = clock()
            if store.sweep():
                log.info("expired uploads deleted")

    @app.after_request
    def headers(response):
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.endpoint != "static":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(400)
    @app.errorhandler(413)
    def refused(error):
        text = getattr(error, "description", "") if error.code == 400 else \
            f"The upload is too large (at most {UPLOAD_FILES} files of {UPLOAD_LIMIT // (1024 * 1024)} MB)."
        return render_template("message.html", title="Refused", text=text), error.code

    # ------------------------------------------------------------------ pages

    @app.get("/healthz")
    def healthz():
        """The app itself works; Part-DB's state is deliberately not part of it (ADR 0011, PI6 point 5)."""
        return {"status": "ok"}

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = ""
        if request.method == "POST":
            auth.check_csrf()
            if auth.check_login(request.form.get("password", ""), settings.password_hash):
                auth.log_in()
                log.info("login ok")
                return redirect(url_for("upload"))
            log.warning("login failed")
            error = "Wrong password."
        return render_template("login.html", error=error), (401 if error else 200)

    @app.post("/logout")
    def logout():
        auth.check_csrf()
        batch = store.get(session.get("batch"))
        if batch:
            batch.delete()
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @auth.login_required
    def upload():
        locations: list[str] = []
        try:
            members = api(quick=True).collection("storage_locations")
            locations = sorted({(m.get("full_path") or m.get("name") or "").replace(" → ", "->") for m in members} - {""})
        except Exception:  # noqa: BLE001 - free text still works without the list
            pass
        return render_template("upload.html", suppliers=SUPPLIERS, locations=locations)

    @app.post("/upload")
    @auth.login_required
    def receive():
        auth.check_csrf()
        supplier = request.form.get("supplier", "auto")
        if supplier not in SUPPLIERS:
            abort(400, "Unknown supplier.")
        location = " ".join(request.form.get("location", "").split())[:200]
        files = [f for f in request.files.getlist("documents") if f and f.filename]
        if not files:
            abort(400, "Choose at least one PDF file.")
        if len(files) > UPLOAD_FILES:
            abort(400, f"At most {UPLOAD_FILES} files at once.")
        received = []
        for number, item in enumerate(files, 1):
            data = item.read(UPLOAD_LIMIT + 1)
            if len(data) > UPLOAD_LIMIT:
                abort(400, f"File {number} is larger than {UPLOAD_LIMIT // (1024 * 1024)} MB.")
            if not is_pdf(data):
                abort(400, f"File {number} is not a PDF (checked by its content, not its name).")
            received.append((item.filename, data))
        old = store.get(session.get("batch"))
        if old:
            old.delete()
        batch = store.create(received, supplier, location)
        session["batch"] = batch.ident
        log.info("upload: %d file(s)", len(received))
        return redirect(url_for("plan"))

    def read_batch(batch):
        docs, failed = [], []
        for path in batch.paths():
            try:
                docs.append((apply_skip_list(read_document(path, supplier=batch.supplier), mapping), path))
            except ParserError as exc:
                failed.append((path.name, exc.code, CODES.get(exc.code, ""), str(exc)))
        return docs, failed

    def make(batch):
        """(plan, refusal): the plan of the batch, or why there is none."""
        docs, failed = read_batch(batch)
        if failed:
            return None, {"failed": failed}
        numbers = [str(d["invoice_no"]) for d, _ in docs]
        if len(set(numbers)) != len(numbers):
            return None, {"text": "The same document was uploaded twice."}
        try:
            check_batch([d for d, _ in docs])
        except ParserError as exc:
            return None, {"text": f"{exc.code}: {exc} ({CODES.get(exc.code, '')})"}
        try:
            return make_plan(api(), docs, mapping, location=batch.location), None
        except ApiError as exc:
            return None, {"text": exc.plain if exc.status == 0 else f"Part-DB answered: {exc}"}

    def plan_page(plan: Plan, batch, note: str = ""):
        documents = [{"doc_no": d.doc_no, "file": d.pdf.name, "already": len(d.already_applied),
                      "lines": plan_lines(d), "warnings": d.doc.get("warnings") or [],
                      "notes": d.doc.get("notes") or []} for d in plan.documents]
        return render_template("plan.html", header=SUMMARY_HEADER, numeric=SUMMARY_NUMERIC,
                               summary=summary_table([d.doc for d in plan.documents], mapping), documents=documents,
                               create=plan.create, problems=apply_problems(plan), location=batch.location,
                               note=note, fingerprint=batch.fingerprint)

    @app.get("/plan")
    @auth.login_required
    def plan():
        batch = store.get(session.get("batch"))
        if not batch:
            return redirect(url_for("upload"))
        result, refusal = make(batch)
        if refusal:
            batch.delete()
            session.pop("batch", None)
            log.info("plan refused")
            return render_template("refused.html", **refusal), 422
        batch.fingerprint = fingerprint(result)
        batch.save()
        log.info("plan: %d document(s), %d line(s)", len(result.documents),
                 sum(len(d.actions) for d in result.documents))
        return plan_page(result, batch)

    @app.post("/apply")
    @auth.login_required
    def apply():
        auth.check_csrf()
        batch = store.get(session.get("batch"))
        if not batch or not batch.fingerprint:
            return render_template("message.html", title="Nothing to apply",
                                   text="There is no plan to apply (it was applied, cancelled or is older than "
                                        f"{UPLOAD_TIMEOUT // 60} minutes). Upload the document again."), 409
        if request.form.get("plan") != batch.fingerprint:
            abort(400, "This is not the plan shown last. Reload the plan page.")
        result, refusal = make(batch)
        if refusal:
            return render_template("refused.html", **refusal), 422
        if fingerprint(result) != batch.fingerprint:
            batch.fingerprint = fingerprint(result)
            batch.save()
            log.info("apply refused: plan changed")
            return plan_page(result, batch, note="Part-DB changed since the plan was shown, so nothing was written. "
                                                 "This is the new plan: check it and apply again."), 409
        problems = apply_problems(result)
        if problems:
            return plan_page(result, batch, note="Apply refused: " + "; ".join(problems) + ". Nothing was written."), 409
        said: list[str] = []
        try:
            touched = apply_plan(api(), result, say=said.append)
        except ApiError as exc:
            batch.delete()
            session.pop("batch", None)
            log.warning("apply stopped: HTTP %s", exc.status)
            return render_template("applied.html", ok=False, said=said, error=exc.plain if exc.status == 0 else str(exc),
                                   parts=[], tags=[]), 502
        batch.delete()
        session.pop("batch", None)
        log.info("apply: %d part(s) written", len(touched))
        parts = [(iri.rstrip("/").rsplit("/", 1)[-1], public_link(f"en/part/{iri.rstrip('/').rsplit('/', 1)[-1]}"))
                 for iri in touched]
        tags = [(f"doc:{d.doc_no}", public_link(f"en/parts/by_tag/doc:{d.doc_no}")) for d in result.documents]
        return render_template("applied.html", ok=True, said=said, error="", parts=parts, tags=tags)

    @app.post("/cancel")
    @auth.login_required
    def cancel():
        auth.check_csrf()
        batch = store.get(session.get("batch"))
        if batch:
            batch.delete()
        session.pop("batch", None)
        return redirect(url_for("upload"))

    return app
