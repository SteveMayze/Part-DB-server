"""Login for the one admin user (ADR 0011, point 3), and CSRF protection. Kept in one module, so a later single
sign-on can replace the login without touching the pages.

- The password is checked against a hash (Werkzeug's scrypt format); the password itself is never stored.
- After a failed attempt every further attempt waits longer (1, 2, 4, ... up to 30 seconds), across all browsers,
  until a login succeeds; it slows down guessing.
- CSRF: every form carries a random token that also sits in the signed session cookie; a POST without the matching
  token is refused. It stops another web page from sending a form here in the owner's name.
"""

from __future__ import annotations

import functools
import hmac
import secrets
import threading
import time
from typing import Callable

from flask import abort, redirect, request, session, url_for
from werkzeug.security import check_password_hash

MAX_DELAY = 30.0
_lock = threading.Lock()
_failures = 0
sleep: Callable[[float], None] = time.sleep  # replaced in tests


def delay_for(failures: int) -> float:
    return 0.0 if failures <= 0 else min(MAX_DELAY, float(2 ** (failures - 1)))


def check_login(password: str, password_hash: str) -> bool:
    """True if the password matches. Waits first when earlier attempts failed."""
    global _failures
    with _lock:
        wait = delay_for(_failures)
    if wait:
        sleep(wait)
    ok = bool(password) and check_password_hash(password_hash, password)
    with _lock:
        _failures = 0 if ok else _failures + 1
    return ok


def reset_failures() -> None:
    global _failures
    with _lock:
        _failures = 0


def log_in() -> None:
    session.clear()
    session["user"] = "admin"
    session["csrf"] = secrets.token_urlsafe(32)
    session.permanent = True


def logged_in() -> bool:
    return session.get("user") == "admin"


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if not logged_in():
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf() -> None:
    """Refuses (HTTP 400) a POST whose form token does not match the session's."""
    sent = request.form.get("csrf", "")
    expected = session.get("csrf", "")
    if not sent or not expected or not hmac.compare_digest(sent, expected):
        abort(400, "The form has expired or did not come from this app. Reload the page and try again.")
