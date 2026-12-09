"""Health check for the container: `python -m partdb_invoice_import.web.health` (exit 0 = healthy).

Asks the app's own /healthz on 127.0.0.1:8000; it answers without Part-DB (ADR 0011). Used as the Quadlet HealthCmd,
because the slim Python image has no curl.
"""

from __future__ import annotations

import sys
import urllib.request


def main(url: str = "http://127.0.0.1:8000/healthz") -> int:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return 0 if response.status == 200 else 1
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
