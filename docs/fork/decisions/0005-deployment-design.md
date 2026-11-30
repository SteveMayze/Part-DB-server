# ADR 0005: Deployment design (files in `deploy/podman/`)

- Status: accepted
- Date: 2026-11-30
- Phase: P3. The plan calls this "ADR 0002-deployment-design"; numbers 0002 to 0004 were taken by then.

## Context

Part-DB runs on `<server-host>` as a rootless Podman container of `<service-user>`, next to the gateway (Caddy,
PostgreSQL) and the other app, which were all deployed the same way: Ansible from the Mac, `make` targets, rootless
Quadlet units, no sudo, a mount guard for `/u01`. Facts from the P1 inventory: `docs/fork/inventory-2026-11-30.md`.

## Decision

1. **Same tooling as the other repositories.** Ansible (`ansible-core` in a private virtual environment
   `deploy/podman/.venv-infra`, excluded through `.git/info/exclude`), playbooks `deploy.yml`, `status.yml`,
   `rollback.yml`, `render.yml`, and `make -C deploy/podman <target>`. Real values only in `local/inventory.ini` and
   `local/vars.yml`, written by `make local-setup` from `local/tokens.env`.
2. **Official image, pinned** to `v2.21.3` and its multi-arch index digest; no `AutoUpdate=`.
3. **Unit** `part-db-web.container`: networks `gateway` (the proxy reaches `part-db-web:80`) and `db`; **no published
   port**; `UserNS=keep-id:uid=33,gid=33` so uploads belong to `<service-user>` on the host; bind mounts
   `/u01/data/part-db/{uploads,media}`; `Wants=`/`After=postgres.service`; mount guard and `StartLimitIntervalSec=0`.
4. **`APP_ENV=docker`** instead of the plan's `prod`: it is upstream's container setting (`config/packages/doctrine.yaml`
   uses the prod configuration for it) and sends the logs to stderr, so they land in the journal.
5. **Secrets.** `partdb-app-secret` (32 random bytes, hex) and `partdb-database-url` (built on the server from the
   gateway's `partdb-db-password`, rebuilt automatically when that password changes). Both are generated inside
   pipes, `no_log`, injected with `Secret=...,type=env`. The gateway's password is checked to be letters and digits
   only, so it is safe inside a URL.
6. **Capabilities**: `DropCapability=ALL`, then only `CHOWN DAC_OVERRIDE NET_BIND_SERVICE SETGID SETUID`, plus
   `NoNewPrivileges=true`. Proven on the server with throw-away containers (owner's OK, 2026-11-30). With each
   capability of Podman's default set removed one at a time:

   | Removed | Result |
   |---|---|
   | `CHOWN` | PHP-FPM cannot hand its socket to `www-data`, 503 |
   | `DAC_OVERRIDE` | PHP-FPM cannot create its socket, 503 |
   | `NET_BIND_SERVICE` | Apache cannot listen on port 80, the container exits |
   | `SETGID` | Apache and PHP-FPM workers cannot switch group, no answer |
   | `SETUID` | the container exits |
   | `FOWNER`, `FSETID`, `KILL`, `SETFCAP`, `SETPCAP`, `SYS_CHROOT`, `AUDIT_WRITE` | no difference |

   With the five kept: login page 200, health check healthy, a wrong `Host` gets 400, `/` behind the prefix
   redirects to `https://<host>/part-db/en/`, asset links start with `/part-db/build/`, an upload written in the
   container belongs to `<service-user>` on the host, about 60 MB memory and 60 processes at idle, and `podman stop`
   ends cleanly in 1.4 s with exit code 0 (also without `KILL`).
7. **Health check** `curl ... -H Host:localhost http://127.0.0.1/en/login`. It needs no login, but it does need the
   database: with an unmigrated database the page answers 500 (table `settings_entry` missing). So "healthy" also
   means "database reachable and migrated". `localhost` is always part of `TRUSTED_HOSTS` for this check.
8. **`TRUSTED_HOSTS` is written with `[.]` instead of `\.`**. The Quadlet generator (Podman 5.4.2) silently drops a
   whole `Environment=` line with a backslash in it: no warning, the variable simply never reaches the container.
   `bin/render-test.sh` now checks that every `Environment=` key of the unit reaches the generated `podman run`.
9. **Migrations only from `make deploy`** (`DB_AUTOMIGRATE=false`): start the new image, and only if
   `doctrine:migrations:up-to-date` reports pending migrations, run the gateway's `pg-dump.service` (fresh dump),
   then migrate. The output goes to a 0600 log under `/u01/apps/part-db/`, never to the screen, because the first
   migration prints the initial admin password. `make logs` hides every line that mentions a password.
10. **Rollback** installs the previous image recorded in `/u01/apps/part-db/DEPLOYED`. If the current version
    migrated, Part-DB is left stopped and the owner restores the pre-migration dump with the gateway's
    `make pg-restore` (the gateway owns restores), then starts Part-DB.
11. **Limits**: 768 MiB memory, 512 processes (threads count). Measured again under load in P5.
12. **App settings** (owner, 2026-11-30): language `en`, time zone `Europe/Berlin`, base currency `EUR`;
    `CHECK_FOR_UPDATES=0` (upgrades follow the documented procedure).

## Consequences

- `make -C deploy/podman check` runs the token check, gitleaks, yamllint, Ansible syntax checks, about 50 checks on
  the rendered unit and the server's Quadlet generator dry run (read only, temporary folder).
- `deploy` refuses until the gateway's part B has created the `partdb` database, role and password secret (P4).
- `backup-now` only dumps the database for now; `restore-drill` and `upgrade` are placeholders until P6.
- Not proven yet, in P5: the real PostgreSQL connection, the route through Caddy, natural sorting with ICU, memory
  under load, a cold boot.
