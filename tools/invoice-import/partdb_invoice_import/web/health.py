"""Health check for the container: `python -m partdb_invoice_import.web.health` (exit 0 = healthy).

Asks the app's own /healthz on 127.0.0.1:8000; it answers without Part-DB (ADR 0011). Used as the Quadlet HealthCmd,
because the slim Python image has no curl.

With `--partdb` (used by `make status` and `make deploy`, never by the health check): asks Part-DB instead, with the
app's own settings and token, and prints `yes` or `NO: <reason>`. Reads only; shows neither token nor address.
"""

from __future__ import annotations

import sys
import urllib.request

from ..api import ApiError, PartDB, Transport, urllib_transport
from .settings import SettingsError, WebSettings, load_web_settings


def main(url: str = "http://127.0.0.1:8000/healthz") -> int:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return 0 if response.status == 200 else 1
    except OSError:
        return 1


def partdb(settings: WebSettings | None = None, transport: Transport | None = None) -> int:
    try:
        settings = settings or load_web_settings()
        PartDB(settings.partdb_url, settings.token, transport or urllib_transport(settings.ca_file, timeout=10.0),
               host=settings.partdb_host).token_info()
    except ApiError as exc:
        print(f"NO: {exc.plain}")
        return 1
    except SettingsError as exc:
        print(f"NO: {exc}")
        return 1
    print("yes")
    return 0


if __name__ == "__main__":
    sys.exit(partdb() if sys.argv[1:] == ["--partdb"] else main(*sys.argv[1:]))
