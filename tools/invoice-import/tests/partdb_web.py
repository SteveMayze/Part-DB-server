"""A tiny browser stand-in for a throw-away Part-DB (contract check and live tests; proven in I1, now tracked).

Reads a form from a page, fills it and submits it (multipart, with file uploads), and handles Part-DB's stateless
CSRF protection the way its own JavaScript does. Standard library only. Never used against the real server: the
callers refuse any address other than this Mac.
"""

from __future__ import annotations

import base64
import html.parser
import http.cookiejar
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid

NAME_CHECK = re.compile(r"^[-_a-zA-Z0-9]{4,22}$")


class _Forms(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.cur, self.select = {}, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.cur = a.get("name") or f"#{len(self.forms)}"
            self.forms[self.cur] = {"action": a.get("action"), "fields": [], "options": {}}
        elif self.cur is None:
            return
        elif tag == "input" and a.get("name"):
            kind = a.get("type", "text")
            if kind in ("checkbox", "radio"):
                # Part-DB's tri-state permission boxes must always be sent with their current value (absent = reset).
                if "checked" in a or a.get("value") in ("true", "false", "indeterminate"):
                    self.forms[self.cur]["fields"].append((a["name"], a.get("value", "1")))
                self.forms[self.cur]["options"].setdefault(a["name"], []).append(a.get("value", "1"))
            elif kind not in ("submit", "button", "file", "reset"):
                self.forms[self.cur]["fields"].append((a["name"], a.get("value", "")))
        elif tag == "select" and a.get("name"):
            self.select = [a["name"], None, []]
        elif tag == "option" and self.select is not None:
            label = a.get("value", "")
            self.select[2].append(label)
            if "selected" in a or (self.select[1] is None and len(self.select[2]) == 1):
                self.select[1] = label
        elif tag == "textarea" and a.get("name"):
            self.forms[self.cur]["fields"].append((a["name"], ""))

    def handle_endtag(self, tag):
        if tag == "form":
            self.cur = None
        elif tag == "select" and self.select is not None and self.cur:
            self.forms[self.cur]["fields"].append((self.select[0], self.select[1] or ""))
            self.forms[self.cur]["options"][self.select[0]] = self.select[2]
            self.select = None


class Web:
    def __init__(self, base_url: str):
        parts = urllib.parse.urlsplit(base_url)
        if parts.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("partdb_web is only for a throw-away Part-DB on this Mac")
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.host = parts.hostname
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _request(self, path, data=None, headers=None):
        url = path if path.startswith("http") else self.origin + path
        try:
            response = self.opener.open(urllib.request.Request(url, data=data, headers=headers or {}))
        except urllib.error.HTTPError as exc:
            response = exc
        return response.geturl(), response.status, response.read().decode("utf-8", "replace")

    def get(self, path):
        return self._request(path)

    @staticmethod
    def forms(page):
        parser = _Forms()
        parser.feed(page)
        return parser.forms

    def _stateless_csrf(self, fields):
        """Fields that still hold a cookie name get a random token, and the matching cookie is set."""
        out = []
        for key, value in fields:
            if (key.endswith("_csrf_token") or key.endswith("[_token]")) and NAME_CHECK.match(value or ""):
                token = base64.b64encode(os.urandom(18)).decode()
                self.jar.set_cookie(http.cookiejar.Cookie(
                    0, f"{value}_{token}", value, None, False, self.host, False, False, "/", True,
                    False, None, False, None, None, {}))
                value = token
            out.append((key, value))
        return out

    def submit(self, path, form_name, values=None, files=None, drop=(), page=None):
        """GET path (or use page), take form form_name, override values, leave out the fields named in drop
        (an unticked checkbox must be absent), attach files {field: (filename, bytes, content type)}."""
        url, _, page = (self.origin + path, 0, page) if page else self.get(path)
        form = self.forms(page)[form_name]
        values = values or {}
        fields = [(k, v) for k, v in form["fields"] if k not in values and k not in drop]
        for key, value in values.items():
            if value is None:
                continue
            fields += [(key, x) for x in value] if isinstance(value, list) else [(key, value)]
        fields = self._stateless_csrf(fields)
        target = urllib.parse.urljoin(url, form["action"] or url)
        boundary = uuid.uuid4().hex
        body = b""
        for key, value in fields:
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'.encode() + str(value).encode() + b"\r\n"
        for key, (filename, data, ctype) in (files or {}).items():
            body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        return self._request(target, body, {"Content-Type": f"multipart/form-data; boundary={boundary}",
                                            "Origin": self.origin, "Referer": url})

    def login(self, user, password):
        _, _, page = self.get("/en/login")
        name = next(n for n, f in self.forms(page).items() if any(k == "_username" for k, _ in f["fields"]))
        return self.submit("/en/login", name, {"_username": user, "_password": password}, page=page)


def messages(page, limit=10):
    """Visible alert messages of a page (for error reports; never contains secrets)."""
    found = re.findall(r'<div[^>]*class="[^"]*alert[^"]*"[^>]*>(.*?)</div>', page, re.S)
    out = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m)).strip() for m in found]
    return [m for m in out if m][:limit]
