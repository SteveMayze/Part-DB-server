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

## Part A2: correct the Part-DB address in ADR 0008 (docs only, 2026-11-30)

Background: when part A was done, ADR 0008 in this repository recorded that Part-DB would **reuse the old address**
`/parts-db/`. The owner has since decided otherwise (Part-DB fork, ADR 0004): Part-DB is served at **`/part-db/`**,
matching the upstream project's name and part B below. The old address stays retired and answers 404.

1. Read-only first: report every place in this repository that says or assumes Part-DB reuses `/parts-db/`
   (ADR 0008, `CLAUDE.md`, `README.md`, design docs, templates, variables, tests). Confirm on the server that nothing
   was deployed for it: the live Caddyfile has neither `/parts-db` nor `/part-db`, and `/parts-db/` still gives 404.
2. Add a new ADR "Part-DB is served at /part-db/" that supersedes the reuse statement of ADR 0008. Do not edit
   ADR 0008's decision text or delete it; only mark the superseded point with a pointer to the new ADR, following
   this repository's ADR rules.
3. Update `CLAUDE.md` (decisions log), `README.md` and any doc or test from step 1 so they say `/part-db/`. If a
   template or variable for the reuse was already added, remove it (part B adds the real route later).
4. Ask the owner, do not assume: should `/parts-db/` redirect to `/part-db/`? Default: **no**, keep 404, because the
   old app was not in use.
5. `make check`. No deploy is needed if step 1 found nothing live; if something was live, rehearse and deploy as usual.

Acceptance: no document, template, variable or test in this repository says Part-DB uses `/parts-db/`; the new ADR
supersedes that point of ADR 0008; `/parts-db/` still gives 404 (or redirects, if the owner chose that);
`make check` passes.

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

---

## Part C: containers have no internet access (found in Part-DB's phase I4, 2026-12-02)

Background: Part-DB's info providers (for example Reichelt) fetch part data from the internet. On 2026-12-02 every
search failed with `Could not resolve host`. A read-only diagnosis from the Part-DB side found:

- **No container on the `gateway` and `db` networks can reach the internet**, not only Part-DB: name lookups of
  public names fail in `caddy`, in the other app container and in `part-db-web`, and a TCP connection to a public address
  fails at once (`Couldn't connect ... after 0 ms`). Names of other containers (`postgres`) still resolve.
- The server itself has an IPv4 default route (from DHCP, NetworkManager). A throw-away container on Podman's
  **default** network, started on 2026-12-02, reached a public web site without problems.
- Both networks are plain bridge networks (`internal=false`, no options, no extra routes; `[Network]` has only
  `NetworkName=`). Rootless Podman 5.4.2, netavark, pasta.
- The **shared rootless network namespace** (one `pasta` process, started at boot, 2 s after
  `network-online.target`) has the container subnets but **no default route at all**
  (`podman unshare --rootless-netns ip -4 route`).
- Likely cause (not proven): `pasta` copies the host's routes **once, when it starts**. At boot it started before
  the DHCP IPv4 route was in place (`network-online.target` was reached earlier), and it never learns routes that
  appear later. Everything has run without internet since the last boot; nothing needed it until now.

1. Read-only first: confirm the findings above on the server (routes in the shared namespace, a public name lookup
   from `caddy` and from `part-db-web`, the boot order of `network-online.target`, the DHCP lease and the first
   `pasta` process). Check whether anything of the gateway (certificates, offsite backup, updates) needed outbound
   access from a container and silently failed.
2. Immediate repair (needs the owner's go: **all four containers stop briefly**): the shared namespace is only
   rebuilt when no container uses it any more. Stop every rootless container of `<service-user>`
   (Part-DB first, the database last), check that the old `pasta` process is gone, start them again (database
   first), and repeat the checks of step 1. Expect `default via ...` in the shared namespace and a successful
   lookup of a public name from `part-db-web`.
3. Lasting fix, so the next boot does not bring the problem back. Propose and let the owner choose, for example:
   - make the user services wait until the host really has an IPv4 default route (a small `wait-for-default-route`
     unit that the Quadlets order after), or make `NetworkManager-wait-online` wait for IPv4
     (`ipv4.may-fail=no` on the connection), which needs sudo: owner's step; or
   - another way you find in the Podman or pasta documentation for this version.
   Record the choice in an ADR. Test it with a **reboot** of the server, then the checks of step 1.
4. Add a check to the gateway's status command: "containers reach the internet: yes/no" (a public name lookup from
   one container), so the problem shows up without someone needing an info provider.

Acceptance: after a reboot, `part-db-web` resolves and reaches a public web site; the shared namespace has a
default route; the status command reports it; ADR and `CLAUDE.md` updated. The Part-DB side then re-runs the
Reichelt search of its phase I4.
