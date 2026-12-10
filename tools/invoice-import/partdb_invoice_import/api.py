"""The only module that talks to Part-DB's REST API (request shapes proven in I1 and I5 against v2.21.3).

Everything goes through `PartDB.request`, which sends one JSON request through a *transport*: a function
`(method, url, headers, body) -> (status, body)`. The real transport uses urllib; the tests use a fake one.
The token is only put into the Authorization header, never into a message or an exception.
"""

from __future__ import annotations

import base64
import http.client
import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Callable, Iterable
from urllib.parse import quote, urlencode, urlsplit

Transport = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]
PATH_SEPARATOR = "->"


class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, detail: str = ""):
        self.method, self.path, self.status, self.detail = method, path, status, detail
        hint = {401: " (token wrong or expired)", 403: " (token level or permissions too low)"}.get(status, "")
        self._hint = hint
        super().__init__(f"{method} {path} -> HTTP {status}{hint}{': ' + detail if detail else ''}")

    @property
    def plain(self) -> str:
        """For the web pages and the status: what happened, without request details (status 0 = no answer at all)."""
        if self.status == 0:
            return "Part-DB cannot be reached right now (it may be restarting or being upgraded)."
        return f"Part-DB refused the request: HTTP {self.status}{self._hint}"


def urllib_transport(ca_file: str | None = None, timeout: float = 60.0) -> Transport:
    context = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()

    def send(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except urllib.error.URLError as exc:
            hint = ""
            if "CERTIFICATE_VERIFY_FAILED" in str(exc.reason):
                hint = ("; this Mac's Python does not trust the server's certificate: set ca_file in the settings "
                        "(see the README, 'Settings and token')")
            raise ApiError(method, urlsplit(url).path, 0, f"no connection ({exc.reason}){hint}") from None
        except (OSError, http.client.HTTPException) as exc:  # the connection broke or timed out while waiting
            raise ApiError(method, urlsplit(url).path, 0, f"no answer ({type(exc).__name__})") from None

    return send


def _detail(body: bytes) -> str:
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return ""
    text = data.get("hydra:description") or data.get("detail") or data.get("message") or ""
    return " ".join(str(text).split())[:300]


def same_text(a: str | None, b: str | None) -> bool:
    """Part-DB's text filters are case-insensitive LIKE (`%` and `_` are wildcards): compare results exactly."""
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def tag_list(tags: str | None) -> list[str]:
    return [t.strip() for t in (tags or "").split(",") if t.strip()]


class PartDB:
    def __init__(self, base_url: str, token: str, transport: Transport, host: str = ""):
        """`host`: the Host header to send when base_url is an internal address that Part-DB does not answer to
        (its TRUSTED_HOSTS lists only the public name; anything else gets HTTP 400)."""
        self._host = host
        self._base = base_url if base_url.endswith("/") else base_url + "/"
        parts = urlsplit(self._base)
        self._origin = f"{parts.scheme}://{parts.netloc}"
        self._token = token
        self._send = transport

    def __repr__(self) -> str:
        return f"PartDB({self._base!r}, token=<hidden>)"

    # ------------------------------------------------------------------ transport

    def _url(self, path: str) -> str:
        # IRIs from the server ("/part-db/api/parts/1" behind the proxy) start at the origin; our own paths
        # ("api/parts") are relative to base_url.
        return self._origin + path if path.startswith("/") else self._base + path

    def request(self, method: str, path: str, data: dict | None = None, ok: Iterable[int] = (200, 201, 204)) -> Any:
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/ld+json"}
        if self._host:
            headers["Host"] = self._host
        body = None
        if data is not None:
            headers["Content-Type"] = "application/merge-patch+json" if method == "PATCH" else "application/ld+json"
            body = json.dumps(data).encode("utf-8")
        status, raw = self._send(method, self._url(path), headers, body)
        if status not in ok:
            raise ApiError(method, urlsplit(self._url(path)).path, status, _detail(raw))
        return json.loads(raw) if raw else None

    def get(self, iri: str) -> dict:
        return self.request("GET", iri)

    def collection(self, kind: str, **filters: Any) -> list[dict]:
        """All members of /api/<kind> matching the filters, following the pages."""
        path = f"api/{kind}?" + urlencode({**filters, "itemsPerPage": 100}, quote_via=quote)
        members: list[dict] = []
        while path:
            page = self.request("GET", path)
            members += page.get("hydra:member") or []
            path = (page.get("hydra:view") or {}).get("hydra:next") or ""
        return members

    def create(self, kind: str, data: dict) -> dict:
        return self.request("POST", f"api/{kind}", data)

    def patch(self, iri: str, data: dict) -> dict:
        return self.request("PATCH", iri, data)

    def token_info(self) -> dict:
        return self.request("GET", "api/tokens/current")

    # ------------------------------------------------------------------ structures (category, location, ...)

    def find_path(self, kind: str, path: str) -> tuple[str | None, list[str]]:
        """(IRI of the deepest existing level, names of the levels still missing) for "A->B->C"."""
        names = [n.strip() for n in path.split(PATH_SEPARATOR) if n.strip()]
        parent: str | None = None
        for depth, name in enumerate(names):
            hits = [m for m in self.collection(kind, name=name) if same_text(m.get("name"), name)
                    and _iri(m.get("parent")) == parent]
            if not hits:
                return parent, names[depth:]
            parent = hits[0]["@id"]
        return parent, []

    def ensure_path(self, kind: str, path: str) -> str | None:
        if not path.strip():
            return None
        parent, missing = self.find_path(kind, path)
        for name in missing:
            parent = self.create(kind, {"name": name, **({"parent": parent} if parent else {})})["@id"]
        return parent

    def find_by_name(self, kind: str, name: str) -> str | None:
        hits = [m for m in self.collection(kind, name=name) if same_text(m.get("name"), name)]
        return hits[0]["@id"] if hits else None

    def ensure_by_name(self, kind: str, name: str, extra: dict | None = None) -> str:
        return self.find_by_name(kind, name) or self.create(kind, {"name": name, **(extra or {})})["@id"]

    # ------------------------------------------------------------------ parts

    def orderdetails_for(self, supplier_iri: str | None, spn: str) -> list[dict]:
        """Order details with exactly this supplier part number and supplier."""
        if not supplier_iri:
            return []
        return [o for o in self.collection("orderdetails", supplierpartnr=spn)
                if same_text(o.get("supplierpartnr"), spn) and _iri(o.get("supplier")) == supplier_iri]

    def parts_with_tag(self, tag: str) -> list[dict]:
        return [p for p in self.collection("parts", tags=tag) if any(same_text(t, tag) for t in tag_list(p.get("tags")))]

    def upload_private_pdf(self, part_iri: str, type_iri: str, name: str, filename: str, data: bytes) -> dict:
        encoded = base64.b64encode(data).decode("ascii")
        return self.create("attachments", {
            "_type": "Part", "element": part_iri, "attachment_type": type_iri, "name": name,
            "upload": {"data": f"data:application/pdf;base64,{encoded}", "filename": filename, "private": True},
        })


def _iri(value: Any) -> str | None:
    """A relation comes back as an IRI string or as an embedded object with "@id"."""
    if isinstance(value, dict):
        return value.get("@id")
    return value or None
