"""Settings of the web app: only environment variables and files the unit mounts (PI6, ADR 0011).

    PART_IMPORT_PARTDB_URL            Part-DB's address for the API, e.g. http://part-db-web:80/ (internal network)
    PART_IMPORT_PARTDB_PUBLIC_URL     Part-DB's address in the browser, for links, e.g. https://<server-host>/part-db/
                                      Its host name is also sent to PART_IMPORT_PARTDB_URL as the Host header:
                                      Part-DB answers only to its public name (TRUSTED_HOSTS)
                                      (default: PART_IMPORT_PARTDB_URL)
    PART_IMPORT_TOKEN_FILE            file with the API token of the Part-DB user `importer`
    PART_IMPORT_PASSWORD_HASH_FILE    file with the admin password hash (make it with: python -m
                                      partdb_invoice_import.web.passwd)
    PART_IMPORT_SECRET_KEY_FILE       file with at least 32 random characters, signs the session cookie
    PART_IMPORT_MAPPING_FILE          optional mapping file whose sections replace the defaults
    PART_IMPORT_PREFIX                the address prefix behind the proxy (default /part-import)
    PART_IMPORT_UPLOAD_DIR            where uploads wait between plan and apply: a memory folder (tmpfs) in the
                                      container; default: a new temporary folder
    PART_IMPORT_TRUSTED_PROXIES       networks whose X-Forwarded-* headers are believed (default: private ranges)
    PART_IMPORT_COOKIE_SECURE         1 (default): the session cookie is sent over HTTPS only; 0 only for the local
                                      test on http://127.0.0.1
    PART_IMPORT_CA_FILE               optional root certificate, only for an https:// Part-DB address

Secrets are read from files, never from the variables themselves; `__repr__` never shows them.
"""

from __future__ import annotations

import ipaddress
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

PRIVATE_RANGES = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,::1/128,fc00::/7"
UPLOAD_LIMIT = 20 * 1024 * 1024  # per file
UPLOAD_FILES = 10  # per batch
UPLOAD_TIMEOUT = 30 * 60  # seconds an upload waits for apply


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class WebSettings:
    partdb_url: str
    public_url: str
    token: str = field(repr=False)
    password_hash: str = field(repr=False)
    secret_key: str = field(repr=False)
    mapping_file: Path | None = None
    prefix: str = "/part-import"
    upload_dir: Path = Path(tempfile.gettempdir())
    trusted_proxies: tuple = ()
    cookie_secure: bool = True
    ca_file: str | None = None

    @property
    def partdb_host(self) -> str:
        """The Host header for API requests: Part-DB's public name, also over the internal address."""
        return urlsplit(self.public_url).netloc

    def trusts(self, address: str | None) -> bool:
        try:
            ip = ipaddress.ip_address((address or "").strip())
        except ValueError:
            return False
        return any(ip in network for network in self.trusted_proxies)


def _read_secret(environ: dict, name: str) -> str:
    path = (environ.get(name) or "").strip()
    if not path:
        raise SettingsError(f"{name} is not set (it names the file that holds the value).")
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SettingsError(f"{name}: the file cannot be read ({exc.strerror}).") from exc
    if not value:
        raise SettingsError(f"{name}: the file is empty.")
    return value


def _url(environ: dict, name: str, default: str = "") -> str:
    value = (environ.get(name) or default).strip()
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise SettingsError(f"{name} must be a full address (http://... or https://...).")
    return value if value.endswith("/") else value + "/"


def load_web_settings(environ: dict | None = None) -> WebSettings:
    environ = os.environ if environ is None else environ
    partdb_url = _url(environ, "PART_IMPORT_PARTDB_URL")
    public_url = _url(environ, "PART_IMPORT_PARTDB_PUBLIC_URL", partdb_url)
    secret_key = _read_secret(environ, "PART_IMPORT_SECRET_KEY_FILE")
    if len(secret_key) < 32:
        raise SettingsError("PART_IMPORT_SECRET_KEY_FILE: the key must have at least 32 characters.")
    password_hash = _read_secret(environ, "PART_IMPORT_PASSWORD_HASH_FILE")
    if not password_hash.startswith(("scrypt:", "pbkdf2:")):
        raise SettingsError("PART_IMPORT_PASSWORD_HASH_FILE does not hold a password hash "
                            "(make one with: python -m partdb_invoice_import.web.passwd).")
    prefix = "/" + (environ.get("PART_IMPORT_PREFIX") or "/part-import").strip().strip("/")
    mapping = (environ.get("PART_IMPORT_MAPPING_FILE") or "").strip()
    upload = (environ.get("PART_IMPORT_UPLOAD_DIR") or "").strip()
    upload_dir = Path(upload) if upload else Path(tempfile.mkdtemp(prefix="part-import-"))
    if not upload_dir.is_dir():
        raise SettingsError("PART_IMPORT_UPLOAD_DIR is not a folder.")
    try:
        proxies = tuple(ipaddress.ip_network(n.strip()) for n in
                        (environ.get("PART_IMPORT_TRUSTED_PROXIES") or PRIVATE_RANGES).split(",") if n.strip())
    except ValueError as exc:
        raise SettingsError("PART_IMPORT_TRUSTED_PROXIES must list networks such as 10.0.0.0/8.") from exc
    secure = (environ.get("PART_IMPORT_COOKIE_SECURE") or "1").strip() not in ("0", "false", "no")
    ca_file = (environ.get("PART_IMPORT_CA_FILE") or "").strip() or None
    return WebSettings(
        partdb_url=partdb_url, public_url=public_url, token=_read_secret(environ, "PART_IMPORT_TOKEN_FILE"),
        password_hash=password_hash, secret_key=secret_key, mapping_file=Path(mapping) if mapping else None,
        prefix="" if prefix == "/" else prefix, upload_dir=upload_dir, trusted_proxies=proxies,
        cookie_secure=secure, ca_file=ca_file,
    )
