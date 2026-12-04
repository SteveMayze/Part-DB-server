"""Prepare a fresh throw-away Part-DB for the contract check (deploy/podman/bin/invoice-import-contract.sh).

    prepare-partdb.py --url http://127.0.0.1:8091/ --dir <private folder holding admin-password>

1. Logs in as admin with the initial password and does the forced password change (new password -> admin-password).
2. Creates the user `importer` exactly as the routine tells the owner to (docs/fork/invoice-import/routine.md):
   group "users" (upstream's Editor preset), plus "API -> Access API" and "API -> Manage API tokens" = Allow.
3. Logs in as importer and creates an API token of level Edit (-> importer-token).
Only this Mac's addresses are accepted. Secrets go into files in --dir (mode 600); nothing secret is printed.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from partdb_web import Web, messages  # noqa: E402

API = "user_admin_form[permissions][blanko][api]"


def fail(text: str) -> None:
    print(f"prepare: FAILED: {text}")
    sys.exit(1)


def login_with_forced_change(url: str, user: str, password_file: Path) -> Web:
    web = Web(url)
    old = password_file.read_text(encoding="utf-8").strip()
    landed, _, page = web.login(user, old)
    if "/login" in landed:
        fail(f"login as {user} refused: {messages(page)}")
    if landed.endswith("/user/settings") and "form" in Web.forms(page):
        new = secrets.token_urlsafe(18)
        web.submit("/en/user/settings", "form", {"form[old_password]": old, "form[new_password][first]": new,
                                                "form[new_password][second]": new}, page=page)
        password_file.write_text(new, encoding="utf-8")
        web = Web(url)
        landed, _, page = web.login(user, new)
        if "/login" in landed or landed.endswith("/user/settings"):
            fail(f"password change for {user} did not work: {messages(page)}")
    return web


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True)
    parser.add_argument("--dir", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)

    admin = login_with_forced_change(args.url, "admin", args.dir / "admin-password")
    print("prepare: admin ready")

    _, _, page = admin.get("/en/group/3/edit")
    group_name = dict(Web.forms(page).get("group_admin_form", {}).get("fields", [])).get("group_admin_form[name]")
    if group_name != "users":
        fail(f"group 3 is {group_name!r}, expected the built-in 'users' group (Editor preset)")

    password_file = args.dir / "importer-password"
    password_file.write_text(secrets.token_urlsafe(18), encoding="utf-8")
    password = password_file.read_text(encoding="utf-8")
    landed, _, page = admin.submit("/en/user/new", "user_admin_form", {
        "user_admin_form[name]": "importer", "user_admin_form[group]": "3",
        "user_admin_form[new_password][first]": password, "user_admin_form[new_password][second]": password,
        f"{API}[access_api]": "true", f"{API}[manage_tokens]": "true",
    }, drop=("user_admin_form[need_pw_change]",))
    if "/user/new" in landed:
        fail(f"user importer not created: {messages(page)}")
    print("prepare: user importer created (group users, API access, manage tokens)")

    importer = login_with_forced_change(args.url, "importer", password_file)
    _, _, page = importer.get("/en/user/api_token/create")
    forms = Web.forms(page)
    name = next((n for n in forms if any(k.endswith("[level]") for k, _ in forms[n]["fields"])), None)
    if not name:
        fail("importer cannot open the API token page (permissions?)")
    level = next(k for k, _ in forms[name]["fields"] if k.endswith("[level]"))
    _, _, page = importer.submit("/en/user/api_token/create", name, {f"{name}[name]": "contract-edit", level: "2"}, page=page)
    match = re.search(r'value="([^"]{20,})"\s+readonly', page)
    if not match:
        fail(f"no token shown after creating it: {messages(page)}")
    (args.dir / "importer-token").write_text(match.group(1), encoding="utf-8")
    print("prepare: Edit token of importer saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
