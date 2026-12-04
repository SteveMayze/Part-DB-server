"""Settings for the API commands (plan, apply): local/invoice-import.toml, untracked.

    base_url = "https://server.example.internal/part-db/"   # Part-DB's address, as in the browser
    # ca_file = "local/ca.pem"     # only if the server's certificate is not trusted by this Mac
    [token]
    keychain_service = "partdb-invoice-import"   # macOS Keychain item: service ...
    keychain_account = "importer"                # ... and account (the Part-DB user)
    # env = "PARTDB_TOKEN"                       # or: an environment variable that holds the token

The token itself is never in this file, never on a command line and never printed.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .parsers.errors import ParserError

DEFAULT_CONFIG = Path("local/invoice-import.toml")


@dataclass(frozen=True)
class Settings:
    base_url: str
    token: str
    ca_file: str | None = None

    def __repr__(self) -> str:  # never show the token, not even in a traceback
        return f"Settings(base_url={self.base_url!r}, token=<hidden>, ca_file={self.ca_file!r})"


def _keychain(service: str, account: str) -> str:
    """Read a generic password from the macOS Keychain (the `security` tool prints it to the pipe, not the screen)."""
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ParserError("CONFIG_TOKEN_MISSING", f"Keychain kann nicht gelesen werden ({exc.__class__.__name__}).") from exc
    if result.returncode != 0 or not result.stdout.strip():
        raise ParserError(
            "CONFIG_TOKEN_MISSING",
            f"Kein Token im Schlüsselbund für Dienst {service!r} und Konto {account!r}.",
        )
    return result.stdout.strip()


def load_settings(path: Path | None = None, environ: dict | None = None) -> Settings:
    path = Path(path or DEFAULT_CONFIG)
    environ = os.environ if environ is None else environ
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ParserError("CONFIG_INVALID", f"{path} fehlt (Vorlage: tools/invoice-import/README.md).") from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ParserError("CONFIG_INVALID", f"{path} kann nicht gelesen werden ({exc.__class__.__name__}).") from exc

    base_url = str(data.get("base_url") or "").strip()
    parts = urlsplit(base_url)
    if parts.scheme not in ("https", "http") or not parts.netloc:
        raise ParserError("CONFIG_INVALID", f"{path}: base_url muss eine vollständige Adresse sein (https://...).")
    if parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost"):
        raise ParserError("CONFIG_INVALID", f"{path}: http:// nur für diesen Rechner (127.0.0.1); sonst https://.")
    if not base_url.endswith("/"):
        base_url += "/"

    token_cfg = data.get("token") or {}
    if not isinstance(token_cfg, dict):
        raise ParserError("CONFIG_INVALID", f"{path}: [token] muss ein Abschnitt sein.")
    token = ""
    if token_cfg.get("env"):
        token = (environ.get(str(token_cfg["env"])) or "").strip()
    if not token and token_cfg.get("keychain_service"):
        token = _keychain(str(token_cfg["keychain_service"]), str(token_cfg.get("keychain_account") or ""))
    if not token:
        raise ParserError("CONFIG_TOKEN_MISSING", f"{path}: kein Token (weder Umgebungsvariable noch Schlüsselbund).")

    ca_file = data.get("ca_file")
    if ca_file and not Path(str(ca_file)).is_file():
        raise ParserError("CONFIG_INVALID", f"{path}: ca_file {ca_file!r} fehlt (Pfad relativ zum Aufrufordner, "
                                            "meist dem Repository).")
    return Settings(base_url=base_url, token=token, ca_file=str(ca_file) if ca_file else None)
