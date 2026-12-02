"""Refuses a Python that cannot build the tool's virtual environment (used by the Makefile)."""

import platform
import subprocess
import sys

if sys.version_info < (3, 11):
    sys.exit(f"Python 3.11 or newer is needed, this is {platform.python_version()} ({sys.executable}).")

if platform.system() == "Darwin" and platform.machine() == "x86_64":
    arm = subprocess.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True).stdout.strip()
    if arm == "1":
        sys.exit(
            f"{sys.executable} is an Intel build running under Rosetta on an Apple-silicon Mac; installing pdfplumber"
            " then fails. Use a native Python, for example: make -C tools/invoice-import venv PYTHON=/usr/local/bin/python3.14"
        )
print(f"Python {platform.python_version()} {platform.machine()}: OK")
