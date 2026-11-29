# Request for `<gateway-repo>`: retire the old parts app, then add Part-DB

Paste **one part at a time** into a new Claude Code session in `<gateway-repo>`. That repository's `CLAUDE.md`
applies in full (secrets, one phase at a time, rehearse before applying, end-of-phase report, ADR after each decision).
Tokens such as `<server-host>` are explained in the Part-DB fork's `CLAUDE.md`; in the gateway session use the
real values from that repository's own `local/` files.

Context: the owner replaces the self-written parts app (container `parts-db-web`, route `/parts-db`, database and
role `partsdb`, secret `partsdb-db-password`, data `/u01/data/parts-db`) with the open-source **Part-DB** from a
fork. The old app is not in use and its data has no value. Part-DB runs as a rootless Quadlet of `<service-user>`,
container `part-db-web`, Apache listening on port 80 inside the container, no published port.

---

## Part A: retire the old parts app (Part-DB plan, phase P2 part 1)

1. Read-only first: report every place this repository refers to the old app (Caddyfile template, `partsdb_upstream`,
   `portal_apps`, `restic_backup_paths` default and the owner's `local/vars.yml`, docs, tests, ADRs).
2. Remove the `/parts-db` redirect and `handle_path` block, the `partsdb_upstream` variable (keep a comment in the ADR,
   not in the file), and the portal entry. Update the tests that check portal routes. Remove
   `/u01/data/parts-db/backups` from the default `restic_backup_paths` and tell the owner to remove it from
   `local/vars.yml` too (owner edits that file).
3. Rehearse (`make check`, render, `caddy validate`), then `make deploy`. Verify: `/parts-db/` gives 404, the portal no
   longer lists it, the other app still works (`make smoke`).
4. Database, **only after the old app's container has been stopped** (Part-DB plan P2 part 2, step 3; ask the owner
   to confirm): give the owner the exact commands to drop the old database and role as the superuser via `podman exec`
   (this repository's playbooks never drop anything). Before dropping, check nothing is connected. Afterwards the
   nightly dump no longer includes `partsdb`; old `partsdb` dump files stay under the retention rules unless the owner
   says to delete them. The Podman secret `partsdb-db-password` is removed by the owner after the drop
   (`podman secret rm partsdb-db-password`).
5. ADR: "parts-db retired, replaced by Part-DB" (supersedes the parts-db parts of ADR 0003); update `CLAUDE.md` and
   `README.md`.

Acceptance: no route, variable, portal entry, backup path, database, role or secret of the old app remains; the
other app and the platform are healthy; `make check` passes.

---

## Part B: platform prerequisites for Part-DB (Part-DB plan, phase P4)

1. Database: `make pg-create-app APP=partdb` (role and database `partdb`, secret `partdb-db-password`). Confirm the
   role owns the database and therefore schema `public` (PostgreSQL 15+), because a Part-DB migration runs
   `CREATE COLLATION numeric (provider = icu, locale = 'en-u-kn-true')`. Confirm ICU collations exist.
2. Route, in `ansible/templates/Caddyfile.j2`, following the existing pattern:

       redir /part-db /part-db/ 308
       handle_path /part-db/* {
           reverse_proxy {{ partdb_upstream }} {
               # handle_path strips the prefix; Part-DB rebuilds its URLs from this header.
               header_up X-Forwarded-Prefix /part-db
           }
       }

   with `partdb_upstream: part-db-web:80` in `group_vars/all.yml`, and a portal entry
   (`name: Part-DB`, `path: /part-db/`, a short description). Extend the tests to cover the header.
3. Tell the Part-DB side which value to use for `TRUSTED_PROXIES`: the `gateway` network's subnet if it is fixed,
   otherwise `private_ranges` (Symfony's keyword for all private address ranges; safe here because the app
   publishes no port and is reachable only through the proxy).
4. Backups: add `/u01/data/part-db/backups` to the default `restic_backup_paths` and ask the owner to add it to
   `local/vars.yml`. The nightly `pg_dump` covers `partdb` automatically.
5. Deploy order: create the database now. Deploy the route either now (it answers 502 until the container exists)
   or after Part-DB's phase P5 reports a healthy container; ask the owner which.
6. Note for the follow-ups list: `pg-restore-drill.sh` reports `DRILL_OK` for a dump with 0 tables; Part-DB's P5 checks
   the table count by hand until that is fixed here.

Acceptance: `partdb` database, role and secret exist (names only shown); the rendered Caddyfile validates and the
tests cover the new route and header; the backup path is in the default list; ADR and `CLAUDE.md` updated.
