# ADR 0010: Hardening of the Part-DB container (P7)

- Status: accepted
- Date: 2026-12-05
- Phase: P7 (hardening and close-out)

## Context

P7 lists experiments, each kept only if the app still passes the P5 checks: a read-only container with memory
folders for what Part-DB writes, fewer capabilities, a health-failure action, and log volume.

Measured on a throw-away copy (the pinned v2.21.3 with the server's restrictions) and on the server:
- At run time Part-DB writes only to `/var/www/html/var` (Symfony's cache, about 90-130 MB, rebuilt at start),
  `/var/lib/php/sessions` (logins, about 12 KB each), `/run` (Apache, PHP-FPM socket) and the two volumes.
  `podman diff` also lists files under `vendor/`, but they keep the image's time stamps and the read-only run proves
  nothing writes there.
- PHP never deletes old sessions in this image (`session.gc_probability = 0`, no cron in the container). Switching it
  on through an extra ini file did not remove old session files in a test (cause not found), so it was dropped.
  Sessions are cleared at every restart, as before.
- The image's automatic migration uses `sudo`, which cannot work with `NoNewPrivileges` (another reason migrations run
  through `make deploy`).
- Log volume: about 6,500 lines a day, 42 % of them the health check's request every 30 s. The journal's own size
  limits bound it.

## Decision

1. **Kept: `ReadOnly=true`**, with `Tmpfs=` for `/var/www/html/var` (256 MB cap, owned by the container user) and
   `/var/lib/php/sessions` (64 MB cap, about 5,000 sessions). Podman adds small memory folders for `/run`, `/tmp` and
   `/var/tmp` itself. Proven: the invoice-import contract check (login, forms, API, attachment upload, CSV import)
   passed against such a copy; on the server the P5 checks through the gateway passed, data survived a restart, and a
   write into the image's folders is refused.
2. **Kept: `HealthOnFailure=kill`.** After 3 failed health checks the container is killed and systemd restarts the
   service (`Restart=on-failure`). Proven with a throw-away unit on the server (exit 137, restarted each time).
   `restart` was not used: under systemd the unit should restart, not Podman inside it.
3. **Unchanged: capabilities.** The five in ADR 0005 were each proven necessary in P3; there is nothing left to drop.
4. **Unchanged: logging.** No `LogDriver` or size settings; the numbers above are the baseline.
5. Everything is a setting in `group_vars/all.yml` (`partdb_read_only`, the two sizes, `partdb_health_on_failure`).
   Rollback: `partdb_read_only: false` (or revert the commit), then `make deploy`.

## Consequences

- Restarts take longer to answer the first request (the cache is rebuilt), and the cache counts against the 768 MB
  memory limit. `make status` shows both memory folders and the number of sessions.
- A Part-DB version that writes somewhere new at run time would fail. The contract check (and so `make upgrade`)
  runs its throw-away Part-DB read-only with the same memory folders, so such a version fails there first.
