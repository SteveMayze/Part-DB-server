"""Make the password hash for the web app's admin login (PI6, ADR 0011).

    python -m partdb_invoice_import.web.passwd              # prints the hash (to pipe into a Podman secret)
    python -m partdb_invoice_import.web.passwd <hash-file>  # writes it to the file (owner-only), replacing it

Asks for the password twice (nothing is shown while typing). Only the hash (Werkzeug's scrypt format) is printed or
written, and only once the password is accepted. The password itself is never written.
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

MIN_LENGTH = 12


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    first = getpass.getpass("New password for the part-import login: ")
    if len(first) < MIN_LENGTH:
        print(f"Refused: at least {MIN_LENGTH} characters.", file=sys.stderr)
        return 2
    if getpass.getpass("Same password again: ") != first:
        print("Refused: the two entries differ.", file=sys.stderr)
        return 2
    hashed = generate_password_hash(first, method="scrypt")
    if not argv:
        print(hashed)
        return 0
    target = Path(argv[0])
    temporary = target.with_name(target.name + ".new")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(hashed + "\n")
    os.replace(temporary, target)  # all or nothing
    print(f"Saved the hash in {target}.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
