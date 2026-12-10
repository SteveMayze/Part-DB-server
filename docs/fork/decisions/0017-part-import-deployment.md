# ADR 0017: Deployment design of the part-import web app (PI7)

- Status: accepted (design of PI7; the owner reviews it with the phase report)
- Date: 2026-12-09
- Phase: PI7 of `docs/prompts/PART-IMPORT-PHASES.md`; builds on ADR 0011 (names, framework, route), ADR 0005 and
  ADR 0010 (Part-DB's deployment and hardening, followed where they apply)
- Guide: `docs/fork/part-import.md`

## Context

PI6 made the web app and the owner used it on the Mac. PI7 prepares everything to run it on the server as the
service user, rootless, beside Part-DB, without touching the server yet (dry runs only).

## Decision

1. **Image**: built **on the server** from one commit (`make build`: a `git archive` of the commit, nothing
   uncommitted), tagged `localhost/part-import-web:<12-character commit>`, never pushed to or pulled from a registry
   (`Pull=never`). Temporary build files on `/u01`. The server is `x86_64`, the Mac `arm64`; the Mac builds its own
   copy only for `make container-test`.
2. **Base image**: the official `python:3.13.18-slim-trixie`, pinned by tag and multi-platform digest. Two stages:
   the app is installed into `/opt/part-import` in the first, and only that folder is copied into a fresh base image;
   no compiler is needed (all packages are ready-made wheels).
3. **Package versions** locked in `deploy/part-import/requirements.lock` (pip `--constraint`; made by `make lock` in
   the pinned base image). Not hash-locked: the wheels differ between `arm64` and `x86_64`, and a hash list for both
   would need a separate tool; the versions and the base digest are fixed, the image ID is recorded in `DEPLOYED`.
4. **Runs as** user 10001 inside the image, read-only, **no capabilities** (`DropCapability=ALL`, none added; proven by
   `make container-test`: `CapEff` and `CapBnd` 0), no new privileges, memory 512 MB, 128 processes, gunicorn with
   one worker and 4 threads (the login delay and the Part-DB banner are kept per process), port 8000 inside only.
5. **Secrets as files** (`type=mount`, owner uid 10001, mode 0400), never as environment variables. `make secrets`
   is the owner's step: the key is generated on the server; the token is pasted and the password typed at prompts on
   the server; the password hash is made by the image's own tool in a container without network. `WHAT=password|
   token|key` replaces one and restarts the app.
6. **Uploads** in a memory folder of 160 MB (the gateway allows 25 MB per request); no data folder, no backup.
7. **Mapping**: `deploy` copies `local/invoice-import-map.yaml`, or writes an empty one (the defaults), to
   `/u01/apps/part-import/mapping.yaml`, mounted read-only, and checks it with the image before restarting.
8. **Independent of Part-DB**: no `Wants=`, `After=` or `Requires=` on `part-db-web`; the health check (`python -m
   partdb_invoice_import.web.health`, the slim image has no curl) asks only the app's `/healthz`;
   `HealthOnFailure=kill`, `Restart=on-failure`, the `/u01` mount guard, `StartLimitIntervalSec=0` in `[Unit]`.
9. **Rollback**: the previous image tag is recorded in `DEPLOYED`; `make rollback` reinstalls the unit with it. Images
   are never deleted by the tooling.
10. **Shared with `deploy/podman`**: only `local/inventory.ini`, `local/vars.yml` (server, user, host name) and the
    Ansible installation in `deploy/podman/.venv-infra`. Own playbooks, unit, Makefile and checks.
11. **Logging**: the app's own lines (counts and outcomes only) go to stderr, so to the journal; pdfminer's debug
    output (it contains document text) is switched off. `make logs` replaces IP addresses.

## Rejected

- **Building on the Mac and copying the image**: the processor types differ; cross-building with emulation is slow and
  is not the image that was tested.
- **A registry** (local or public): one more service to run and secure for one image.
- **Secrets as environment variables** (as Part-DB does, because its image expects them): readable by every process
  in the container and in `podman inspect`; the app reads files instead.
- **Alpine base image**: smaller, but no ready-made wheels for some packages (musl), so a compiler would be needed.

## Consequences

- `make -C deploy/part-import check` must pass before a commit: secret scan, lint, syntax, 65 checks on the rendered
  unit and the server's Quadlet generator dry run without warnings.
- `make -C deploy/part-import container-test` proves the hardening and the whole flow on the Mac before PI9.
- Updating the base image or a package is a deliberate change: new digest or `make lock`, PR, `build`, `deploy`.

## Addendum 2026-12-10 (PI8/PI9)

- PI8 order (owner): the gateway route was deployed **first** (502 until the app ran), then PI9.
- Found in PI9: Part-DB answers only to its public host name (`TRUSTED_HOSTS`, ADR 0005), so every API request to
  `http://part-db-web:80/` got HTTP 400. The throw-away Part-DB of the tests has no such list. The app now sends the
  host name of `PART_IMPORT_PARTDB_PUBLIC_URL` as the `Host` header on the internal connection. Rejected: adding
  `part-db-web` to Part-DB's list (changes and restarts Part-DB for the other app, and loosens its setting).

## Addendum 2026-12-10 (PI10)

- PI9 acceptance met (owner: real import in the browser, banner while Part-DB was stopped, reboot).
- The contract check before a Part-DB upgrade also builds the web app's image and drives it against the new Part-DB,
  which now runs with the server's `TRUSTED_HOSTS`, so the PI9 problem would be found on the Mac.
- `make upgrade` prepares a tested branch and stops; build and deploy follow the merge. The plan said it also deploys:
  that would put unreviewed versions on the server.
- `make status` asks Part-DB from inside the container (`web.health --partdb`) and counts failed logins in the journal
  since the last start. The container's own health check stays independent of Part-DB.
