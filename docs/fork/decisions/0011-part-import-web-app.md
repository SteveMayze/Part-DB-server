# ADR 0011: The part-import web app and more suppliers (I7)

- Status: accepted
- Date: 2026-12-07
- Phase: PI0 of `docs/prompts/PART-IMPORT-PHASES.md` (details phase I7 of `INVOICE-IMPORT-PHASES.md`)
- Builds on: ADR 0006 (points 8 and 9: more suppliers, web front end), ADR 0007, ADR 0008

## Context

The invoice import (I0-I6) runs as a command-line tool on the Mac. The owner wants more suppliers (Reichelt invoices,
Mouser, DigiKey, ELV) and a web app on the home server so a document can be imported from any device, including the
iPad and iPhone. The owner took six decisions on 2026-12-07 before the plan was written (listed in
`PART-IMPORT-PHASES.md`); PI0 asked the owner to confirm the remaining ones. All five questions were answered with
the recommended option.

## Decision

1. **Code location: this fork.** The web code lives in `tools/invoice-import/partdb_invoice_import/web/`, beside the
   parsers, the importer and the API client it reuses. Its extra Python packages are an optional `[web]` dependency
   in `tools/invoice-import/pyproject.toml`, so the Mac tool installs without them. The deployment files live in a
   folder of their own, `deploy/part-import/` (own `Makefile`, playbooks, Quadlet template, `Containerfile`), and
   share nothing with `deploy/podman/` except the repository and the inventory values in `local/`.
2. **Web framework: Flask.** One process, no database. The app keeps no data of its own.
3. **Login: one admin user.** The owner sets the password on the server; only its hash is stored, in a Podman secret.
   A signed session cookie with its own name (different from Part-DB's and the tax tool's), `Secure`, `HttpOnly`,
   `SameSite=Lax`; a delay after failed attempts. The login sits in one module so a later single sign-on (the owner's
   separate project) can replace it.
4. **Part-DB token: a second API token of the existing `importer` user**, used only by the web app. It can be revoked
   without breaking the Mac tool (whose token stays in the macOS Keychain).
5. **Route to Part-DB: the internal `gateway` network**, `http://part-db-web:80/`, with no certificate. PI6 proves it
   on the throw-away Part-DB (plan, apply, attachments, links shown with the public `/part-db/` address). If it does
   not work, PI6 stops and reports; the fallback is option B below.
6. **Earlier owner decisions (2026-12-07), recorded here:** name `part-import`, served at
   `https://<server-host>/part-import/` and listed on the gateway's home page; suppliers Conrad, Reichelt (order
   confirmations and invoices), Mouser, DigiKey and ELV, open for more; for Mouser and DigiKey the order-history export
   comes first, a PDF parser only for orders no longer in the history; ELV kit lines are skipped (`SKIPPED (kit)`) but
   counted in the totals check.

### Names

| What | Name |
|---|---|
| Container and systemd unit (Quadlet) | `part-import-web` |
| Podman secrets | `part-import-partdb-token`, `part-import-password-hash`, `part-import-secret-key` |
| Folder on the server | `/u01/apps/part-import` (configuration and `DEPLOYED` only) |
| Data folder and backup | none: the app keeps no data; uploads live in a memory folder between plan and apply |
| Deploy folder in this repository | `deploy/part-import/` |
| Web code | `tools/invoice-import/partdb_invoice_import/web/` |
| Python extra | `[web]` in `tools/invoice-import/pyproject.toml` |
| Address | `https://<server-host>/part-import/` (route by the gateway, `docs/prompts/GATEWAY-REQUEST-PART-IMPORT.md`) |

Checked in PI0: upstream has no `deploy/` folder (`git ls-tree -d upstream/master deploy` lists nothing) and
upstream's `.gitignore` ignores neither new path (`git check-ignore -v` finds no rule).

## Rejected options

- **A separate repository for the web app.** The parsers, the importer, the CLI and the web app change together, and
  Part-DB's upgrade check (`make upgrade`, `invoice-import-contract`) must test all of them against the same image. A
  second repository would need a copy of the parsers or a package dependency on this fork, and its own upgrade check.
  If ever needed, `git subtree split` can move `tools/invoice-import/` out with its history.
- **Django.** Familiar from the owner's other apps, but it brings a database, an admin site and more parts to
  configure, harden and back up, for an app with one user and no data.
- **Several users.** Would need a user store the app otherwise does not have. Single sign-on later covers more users.
- **A separate Part-DB user for the web app.** Would show the app's changes under another name in Part-DB's history,
  but needs a second user with the same permissions to maintain. A second token of `importer` is enough to revoke the
  web app alone.
- **B: Part-DB through the public address** `https://<server-host>/part-db/` with the gateway's root certificate in
  the container. Works (the tool supports `ca_file`), but sends internal traffic through the proxy and needs the
  certificate kept current in the image. Kept as the fallback if decision 5 fails in PI6.

## Consequences

- This repository now also owns `part-import-web`, its three secrets and `/u01/apps/part-import` (`CLAUDE.md`,
  section 5). It still owns no Caddy configuration: the gateway adds the route (PI8).
- The web app is independent of Part-DB: no `Requires=` on `part-db-web`, its health check answers while Part-DB is
  down, and stopping it does not affect Part-DB.
- The Mac command-line tool keeps working at every step; the web app is a second way in.
- Nothing to back up for the web app; the secrets can be recreated (`make -C deploy/part-import secrets`, PI7).
