"""Drives the part-import pages through the test container (called by container-test.sh). Standard library only,
plus the synthetic Mouser invoice of the tool's tests. Requests look like the gateway's: the prefix is stripped from
the path and sent as X-Forwarded-Prefix, with X-Forwarded-Proto https (the session cookie is Secure, so it is handled
here by hand). Made-up document only; prints ok/FAIL lines and exits 1 on a failure.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "invoice-import" / "tests"))
import mouser_fixtures as mx  # noqa: E402

BASE = os.environ["PART_IMPORT_TEST_URL"]
PASSWORD = os.environ["PART_IMPORT_TEST_PASSWORD"]
PARTDB = os.environ["PART_IMPORT_TEST_PARTDB"]
TOKEN = Path(os.environ["PART_IMPORT_TEST_TOKEN_FILE"]).read_text().strip()
HEADERS = {"X-Forwarded-Prefix": "/part-import", "X-Forwarded-Proto": "https", "X-Forwarded-Host": "server.example.internal"}
failed = False
cookie = ""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def check(label: str, condition: bool) -> None:
    global failed
    print(f"  {'ok  ' if condition else 'FAIL'}  {label}")
    failed |= not condition


def call(path: str, data: bytes | None = None, content_type: str = "") -> tuple[int, dict, str]:
    global cookie
    headers = dict(HEADERS)
    if cookie:
        headers["Cookie"] = cookie
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        response = opener.open(request, timeout=60)
    except urllib.error.HTTPError as exc:
        response = exc
    for value in response.headers.get_all("Set-Cookie") or []:
        if value.startswith("part_import_session="):
            cookie = value.split(";", 1)[0]
            set_cookie = value
            call.last_cookie = set_cookie
    return response.status, dict(response.headers), response.read().decode("utf-8", "replace")


def form(fields: dict) -> bytes:
    return urllib.parse.urlencode(fields).encode()


def csrf(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def multipart(fields: dict, filename: str, data: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="documents"; filename="{filename}"\r\n'
                 f"Content-Type: application/pdf\r\n\r\n".encode() + data + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


import urllib.parse  # noqa: E402

status, headers, _ = call("/")
check("not logged in: redirect to the login under /part-import/", status == 302 and headers.get("Location", "").endswith("/part-import/login"))
status, _, page = call("/login")
check("login page links under the prefix", 'action="/part-import/login"' in page)
status, _, _ = call("/login", form({"password": PASSWORD}))
check("login without the CSRF token refused", status == 400)
status, headers, _ = call("/login", form({"csrf": csrf(call("/login")[2]), "password": PASSWORD}))
check("login works", status == 302)
flags = getattr(call, "last_cookie", "")
check("cookie: Secure, HttpOnly, SameSite=Lax, path /part-import/",
      all(f in flags for f in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/part-import/")))
status, _, page = call("/")
check("upload page with Part-DB's storage locations", status == 200 and "<datalist" in page and "cannot be reached" not in page)
status, headers, _ = call("/static/style.css")
check("static files load under the prefix", status == 200 and headers.get("Content-Type", "").startswith("text/css"))

run = random.randrange(1000, 9999)
invoice, spn = f"8{run}001", f"999-TSTCT{run}"
pdf = mx.make_invoice_pdf([mx.line(spn, f"CTMPN-{run}", "Example Corp 50V 0.1uF X7R 0805",
                                   "Kondensator aus mehreren Keramikschichten MLCC - SMD/SMT", 10, "0.021")],
                          invoice_no=invoice)
body, kind = multipart({"csrf": csrf(page), "supplier": "auto", "location": f"Containertest {run}->Box 1"}, "ctest.pdf", pdf)
status, headers, _ = call("/upload", body, kind)
check("upload accepted", status == 302 and headers.get("Location", "").endswith("/part-import/plan"))
status, _, plan = call("/plan")
check("plan shows a NEW part", status == 200 and "NEW part" in plan)
fingerprint = re.search(r'name="plan" value="([0-9a-f]{64})"', plan).group(1)
status, _, done = call("/apply", form({"csrf": csrf(plan), "plan": fingerprint}))
check("apply writes 1 part", status == 200 and "Done: 1 part(s) written" in done)
check("links use the public Part-DB address", f"https://server.example.internal/part-db/en/parts/by_tag/doc:{invoice}" in done)

request = urllib.request.Request(f"{PARTDB}api/orderdetails?supplierpartnr={spn}",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/ld+json"})
with urllib.request.urlopen(request, timeout=30) as response:
    members = json.load(response)["hydra:member"]
check("the part is in Part-DB (over the internal address, no prefix)", len(members) == 1)
part = members[0]["part"] if members else ""
if part:
    request = urllib.request.Request(PARTDB.rstrip("/") + (part if isinstance(part, str) else part["@id"]),
                                     headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/ld+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        attachments = json.load(response).get("attachments") or []
    check("the invoice PDF is attached", len(attachments) == 1)

body, kind = multipart({"csrf": csrf(call("/")[2]), "supplier": "auto", "location": ""}, "ctest.pdf", pdf)
call("/upload", body, kind)
status, _, again = call("/plan")
check("the same document again: ALREADY APPLIED, no apply button", "ALREADY APPLIED" in again and 'name="plan"' not in again)
status, _, _ = call("/logout", form({"csrf": csrf(again)}))
check("logout", status == 302 and call("/")[0] == 302)

sys.exit(1 if failed else 0)
