# part-import on the server: what runs, deploy, roll back, change secrets, remove

The web app **part-import** (ADR 0011, design ADR 0017) lets you upload a supplier invoice in the browser, check the
plan and apply it to Part-DB, from any device. It is the same import as the command-line tool
(`tools/invoice-import/README.md`, "The web app part-import"), packed into a container. All commands run on the Mac
from the repository root, as the service user over SSH, **without sudo**. Everything here uses the same server and user
as Part-DB (`local/inventory.ini`, `local/vars.yml`).

## What runs

| What | Where |
|---|---|
| Container `part-import-web` (systemd user service `part-import-web.service`, a Quadlet) | the service user's Podman |
| Image `localhost/part-import-web:<commit>` | built on the server from one commit (`make build`); no registry |
| Network | `gateway` only: the proxy reaches the app as `part-import-web:8000`; the app reaches Part-DB as `part-db-web:80`. No published port, not on the `db` network |
| Secrets (Podman secrets, mounted as files readable only by the app) | `part-import-partdb-token`, `part-import-password-hash`, `part-import-secret-key` |
| Folder | `/u01/apps/part-import`: `DEPLOYED` (what runs, and the previous image), `mapping.yaml`, `build-tmp/` (temporary build files). **No data folder, no backup**: the app keeps no data |
| Uploads | a memory folder (tmpfs, 160 MB) inside the container, only between plan and apply; gone at every restart |
| Address | `https://<server-host>/part-import/` (the route belongs to the gateway: `docs/prompts/GATEWAY-REQUEST-PART-IMPORT.md`) |

Hardening, all checked by `make check` on the rendered unit and by `make container-test` on a running container:
read-only image files, **no Linux capabilities at all** (a Python web server on port 8000 needs none), no new
privileges, runs as user 10001 inside the container (not root), memory 512 MB and 128 processes at most, health check
on `/healthz` (answers also while Part-DB is down; after 3 failures the container is killed and systemd restarts it),
the `/u01` mount guard. It does not depend on Part-DB: stopping either one does not stop the other.

## First deployment (phase PI9)

1. **Build** the image of the current commit on the server (on the `deploy` branch, nothing uncommitted):

       make -C deploy/part-import build

   What it does: sends the committed tool and `Containerfile` (a `git archive`, nothing else from the Mac) to the
   server and runs `podman build` there, with temporary files on `/u01`. It pulls the pinned Python base image and
   the locked packages (`deploy/part-import/requirements.lock`). Normal output: pip's install lines, then `built:`,
   the image ID, its size, free space before and after. Building the same commit again does nothing.
   If it fails: the output names the step; nothing is installed or started by a build.

2. **Secrets** (owner's step, prompts on the server):

       make -C deploy/part-import secrets

   First create the web app's **own** API token in Part-DB: log in as `importer`, user menu -> **Settings** ->
   **API tokens**, a new token with level **Edit**, named for example `part-import web`. Keep the page open. The
   command then
   - makes a random signing key (`part-import-secret-key`),
   - asks you to paste the token (nothing is shown) (`part-import-partdb-token`),
   - asks for the admin password twice, at least 12 characters (`part-import-password-hash`; only the hash is kept,
     made by the image's own tool in a container without network).

   Normal output: one line per secret, `created` / `stored` / `kept`. Run it again: it keeps what exists.

3. **Deploy**:

       make -C deploy/part-import deploy-check     # rehearsal: shows what would change, changes nothing
       make -C deploy/part-import deploy

   It refuses (and changes nothing) when the tree is dirty, `/u01` is missing, the `gateway` network or a secret is
   missing, or the image of this commit was not built. Then it copies your mapping (`local/invoice-import-map.yaml`,
   or an empty one: the defaults), checks it with the image, installs the unit, starts the app and waits for the
   health check. Normal end: `part-import <commit> is healthy.`

4. **Status**: `make -C deploy/part-import status` (read only): secrets (names only), service, container,
   read-only, capabilities (`0000000000000000`), user, memory, uploads folder, `reaches Part-DB` (`yes`, or `NO:` and
   the reason), failed logins since the last start, published ports (0), images, `DEPLOYED`.

## Updating

After a change is merged into `deploy`: `git switch deploy && git pull`, then `make -C deploy/part-import build`
and `make -C deploy/part-import deploy`. The previous image stays on the server for a rollback.

When Part-DB is upgraded (`docs/fork/upgrade.md`), the app needs nothing: `make -C deploy/podman upgrade` first runs
the app's container against the new Part-DB on the Mac (login, upload, plan, apply) and stops if that fails.

## Upgrading: newer Python and packages

Do this every few months, for security fixes. It needs Podman on the Mac (`podman machine start`).

1. **Rehearse** (changes nothing): `make -C deploy/part-import upgrade REHEARSE=1`. It looks up the newest Python 3.13
   image and packages, then runs all tests; about four minutes. Normal end: `REHEARSAL OK. Nothing was changed.`
2. **Prepare**, on the clean `deploy` branch: `make -C deploy/part-import upgrade`. The same, plus one commit on a branch
   `upgrade/part-import-<date>`. If it says `NOTHING NEW`, you are done.
3. Push, open the pull request in the fork and merge it (the commands are printed), then `git switch deploy && git pull`.
4. `make -C deploy/part-import build deploy-check`, then `make -C deploy/part-import deploy` and `status`.

If the new image misbehaves: `make -C deploy/part-import rollback` (next section). If a test fails in step 1 or 2,
nothing is changed; the name of the failed test says what broke. A new Python series (3.14) is a manual change of the
`Containerfile`.

## Roll back

    make -C deploy/part-import rollback        # asks you to type ROLLBACK

Installs the unit with the previous image (recorded in `/u01/apps/part-import/DEPLOYED`) and restarts it. No data
is involved. The next `make deploy` installs the current commit again.

## Logs

    make -C deploy/part-import logs            # N=300 for more lines; IP addresses are replaced by <ip>

You see gunicorn's access lines (method, path, status) and the app's own lines, for example `plan: 1 document(s),
6 line(s)`, `apply: 6 part(s) written`, `login failed`. They never contain file names, document numbers, prices, the
token or the password.

## Change the password

    make -C deploy/part-import secrets WHAT=password

Asks for the new password twice, on the server, and restarts the app. The old password stops working at once.
Forgot it? The same command; you do not need the old one.

## Rotate the Part-DB token

1. In Part-DB (as `importer`), create a new token, level **Edit**.
2. `make -C deploy/part-import secrets WHAT=token` and paste it; the app restarts with it.
3. Check: the upload page shows no red banner (`Part-DB refused the request ... token wrong or expired`).
4. In Part-DB, delete the old token. The Mac tool's token (in the Keychain) is a different one and keeps working.

`WHAT=key` makes a new signing key: everybody is logged out; use it if you think a session cookie was stolen.

## Remove it completely

Owner's decision; nothing of Part-DB is touched. In this order, on the server as the service user:

    systemctl --user stop part-import-web.service
    rm ~/.config/containers/systemd/part-import-web.container   # the unit; a backup may exist next to it, ending in ~
    systemctl --user daemon-reload
    podman secret rm part-import-partdb-token part-import-password-hash part-import-secret-key
    podman images localhost/part-import-web                     # look first, then remove them:
    podman rmi $(podman images -q localhost/part-import-web)
    rm -r /u01/apps/part-import                                 # DEPLOYED, mapping.yaml, build-tmp: no data

Then delete the web app's token in Part-DB (as `importer`), and ask the gateway repository to remove the route and
the home-page entry.
