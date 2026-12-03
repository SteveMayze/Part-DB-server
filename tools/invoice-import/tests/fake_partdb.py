"""A small in-memory stand-in for Part-DB's REST API, as a transport for `api.PartDB` (phase I5 unit tests).

It behaves like v2.21.3 where the importer depends on it (checked against the throw-away instance in I1 and I5):
JSON-LD with "@id" IRIs under a path prefix, filters `name` (whole name, case-insensitive), `supplierpartnr` and
`tags` (LIKE, case-insensitive), pages of `itemsPerPage`, nested objects refused, one price per minimum quantity,
and the Authorization header required.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

PREFIX = "/part-db"
KINDS = ("parts", "part_lots", "orderdetails", "pricedetails", "categories", "footprints", "storage_locations",
         "suppliers", "attachment_types", "attachments")
STRUCTURES = ("categories", "footprints", "storage_locations", "suppliers", "attachment_types")


class FakePartDB:
    def __init__(self, token: str = "test-token"):
        self.token = token
        self.data: dict[str, dict[int, dict]] = {k: {} for k in KINDS}
        self.next_id = 1
        self.requests: list[tuple[str, str]] = []
        self.fail_on: tuple[str, str] | None = None  # (method, kind) answered with 500 once

    # ------------------------------------------------------------------ helpers for tests

    def iri(self, kind: str, ident: int) -> str:
        return f"{PREFIX}/api/{kind}/{ident}"

    def add(self, kind: str, **fields) -> str:
        ident = self.next_id
        self.next_id += 1
        self.data[kind][ident] = {"@id": self.iri(kind, ident), "id": ident, **fields}
        return self.iri(kind, ident)

    def get(self, iri: str) -> dict:
        kind, ident = iri.split("/api/")[1].split("/")
        return self.data[kind][int(ident)]

    def all(self, kind: str) -> list[dict]:
        return list(self.data[kind].values())

    def writes(self) -> list[tuple[str, str]]:
        return [r for r in self.requests if r[0] != "GET"]

    # ------------------------------------------------------------------ transport

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        parts = urlsplit(url)
        self.requests.append((method, parts.path))
        if headers.get("Authorization") != f"Bearer {self.token}":
            return 401, json.dumps({"detail": "Invalid credentials."}).encode()
        assert parts.path.startswith(PREFIX + "/api/"), parts.path
        segments = parts.path[len(PREFIX) + 5:].split("/")
        kind = segments[0]
        if self.fail_on == (method, kind):
            self.fail_on = None
            return 500, json.dumps({"detail": "simulated failure"}).encode()
        payload = json.loads(body) if body else None
        if method == "GET" and len(segments) == 1:
            return self._collection(kind, parse_qs(parts.query))
        if method == "GET":
            return 200, json.dumps(self._view(kind, self.data[kind][int(segments[1])])).encode()
        if method == "POST":
            return self._post(kind, payload, headers)
        if method == "PATCH":
            assert headers.get("Content-Type") == "application/merge-patch+json"
            self.data[kind][int(segments[1])].update(payload)
            return 200, json.dumps(self._view(kind, self.data[kind][int(segments[1])])).encode()
        return 405, b"{}"

    def _collection(self, kind: str, query: dict) -> tuple[int, bytes]:
        items = list(self.data[kind].values())
        for key, (value,) in ((k, v) for k, v in query.items() if k not in ("itemsPerPage", "page")):
            wanted = value.casefold()
            if key == "name":
                items = [i for i in items if (i.get("name") or "").casefold() == wanted]
            else:  # LIKE '%value%'
                items = [i for i in items if wanted in (i.get(key) or "").casefold()]
        size = int(query.get("itemsPerPage", ["30"])[0])
        page = int(query.get("page", ["1"])[0])
        chunk = items[(page - 1) * size: page * size]
        view = {}
        if page * size < len(items):
            view["hydra:next"] = f"{PREFIX}/api/{kind}?itemsPerPage={size}&page={page + 1}"
        return 200, json.dumps({"hydra:totalItems": len(items), "hydra:member": [self._view(kind, i) for i in chunk],
                                "hydra:view": view}).encode()

    def _view(self, kind: str, item: dict) -> dict:
        out = dict(item)
        if kind == "parts":
            part = item["@id"]
            out["partLots"] = [dict(l) for l in self.all("part_lots") if l["part"] == part]
            out["orderdetails"] = [self._view("orderdetails", o) for o in self.all("orderdetails") if o["part"] == part]
            out["attachments"] = [dict(a) for a in self.all("attachments") if a["element"] == part]
        if kind == "orderdetails":
            out["pricedetails"] = [p["@id"] for p in self.all("pricedetails") if p["orderdetail"] == item["@id"]]
        return out

    def _post(self, kind: str, payload: dict, headers: dict) -> tuple[int, bytes]:
        assert headers.get("Content-Type") == "application/ld+json"
        for key, value in payload.items():
            if isinstance(value, dict) and key != "upload":
                return 400, json.dumps({"detail": f'Nested documents for attribute "{key}" are not allowed.'}).encode()
        if kind == "pricedetails":
            same = [p for p in self.all("pricedetails") if p["orderdetail"] == payload["orderdetail"]
                    and p["min_discount_quantity"] == payload["min_discount_quantity"]]
            if same:
                return 422, json.dumps({"detail": "This value is already used."}).encode()
        if kind == "attachments":
            upload = payload.pop("upload")
            assert upload["data"].startswith("data:application/pdf;base64,")
            payload["private"] = upload["private"]
            payload["filename"] = upload["filename"]
        if kind == "parts":
            payload.setdefault("tags", "")
            payload.setdefault("comment", "")
        if kind == "part_lots":
            payload.setdefault("comment", "")
        if kind in STRUCTURES:
            payload.setdefault("parent", None)
        iri = self.add(kind, **payload)
        return 201, json.dumps(self._view(kind, self.get(iri))).encode()
