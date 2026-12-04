# Phased plan: run Part-DB rootless with Podman, Quadlet and the shared PostgreSQL

How to use this file: open a **new Claude Code session in this repository** for each phase and say
"Read CLAUDE.md, then do phase Pn of docs/prompts/PART-DB-PODMAN-PHASES.md". `CLAUDE.md` always applies; where this
file and `CLAUDE.md` disagree, `CLAUDE.md` wins. Background and reasons: `docs/prompts/ANALYSIS-2026-11-29.md`.

Every phase ends with a **hard stop** and the end-of-phase report from `CLAUDE.md` section 6. Do not start the next
phase until the owner says "go". Tokens such as `<server-host>` are defined in `CLAUDE.md` section 1; real values are
in `local/tokens.env`.

Order and where each phase runs:

| Phase | What | Runs in | Touches the server |
|---|---|---|---|
| P0 | Fork hygiene, guards, sync workflow | this repo | no |
| P1 | Read-only inventory of the server | this repo | read only |
| P2 | Decommission the old parts app | `<gateway-repo>` (request part A) + this repo | yes |
| P3 | Deployment files (templates, playbooks, tests) | this repo | no (dry runs only) |
| P4 | Platform prerequisites: database, route, backup path | `<gateway-repo>` (request part B) | yes |
| P5 | First deployment and verification | this repo | yes |
| P6 | Attachment backups, restore drill, upgrade procedure | this repo | yes |
| P7 | Hardening and close-out (optional) | this repo | yes |

---

## P0: Fork hygiene (local only)

Goal: the repository is safe to work in before anything else happens.

1. Inspect and report: remotes, branches, `git status`, whether `CLAUDE.md` is tracked, whether GitHub Actions are
   enabled for the fork (ask the owner to check the Actions tab if `gh` cannot tell).
2. Remotes: add `upstream` = `https://github.com/Part-DB/Part-DB-server.git`; set its push URL to `DISABLED`;
   `gh repo set-default <fork-owner>/Part-DB-server`. Show `git remote -v` (scrubbed: replace the account name
   with `<fork-owner>`).
3. Branches: keep `master` as the pristine mirror. Create `deploy` from `master`, push it, and ask the owner to make
   `deploy` the fork's default branch on GitHub (owner step: Settings, General, Default branch). Optionally protect
   `master` against direct pushes except fast-forwards from the sync script.
4. Local values: create `local/` and add `local/` to `.git/info/exclude` (not `.gitignore`). Add a tracked example
   `docs/fork/tokens.env.example` with fake values only; the owner copies it to `local/tokens.env` and fills in the
   real values (Claude never types them). Verify with `git check-ignore -v local/x` and `git status --ignored`.
5. Guards: a pre-commit hook in `.git/hooks/pre-commit` (installed by `make -C deploy/podman hooks`, source tracked at
   `deploy/podman/bin/pre-commit`) that runs `gitleaks protect --staged` and refuses any staged line containing a
   value from `local/tokens.env` (case-insensitive, also each host name's first label). Prove it: a throw-away commit
   containing a real value is refused, then reset.
6. `deploy/podman/bin/sync-upstream.sh` implementing `CLAUDE.md` section 4 (refuses to run with a dirty tree,
   refuses if `master` is not an ancestor of `upstream/master`, never pushes anywhere but `origin`, prints the
   upstream version it merged). Add `docs/fork/upstream-sync.md` explaining it in plain language, including what to do
   on a conflict.
7. Docs: `docs/fork/README.md` (what this fork is, the tokens, first-time setup), `docs/fork/FORK_CHANGES.md`
   (upstream files changed by the fork: currently none), `docs/fork/decisions/0001-fork-purpose-and-rules.md`.
8. `git add -f CLAUDE.md` and commit everything on a branch off `deploy`; open the PR **in the fork**
   (`gh pr create --repo <fork-owner>/Part-DB-server --base deploy`).

Acceptance: `git diff --stat upstream/master...deploy` shows only fork-only paths; `git push upstream` fails;
the hook refuses a commit with a real value; the sync script runs once successfully (a no-op is fine); no real value
in any tracked file (`git grep -i -f <(cut -d= -f2- local/tokens.env)` finds nothing).

---

## P1: Read-only inventory of the server

Goal: facts, not assumptions. **Change nothing on the server.** Connect as `<service-user>` (SSH, no sudo).

Report, scrubbed:
1. CPU architecture (`uname -m`, expect `x86_64`), OS release, `free -m`, swap, `df -h /u01 /`, `mountpoint /u01`,
   Podman version, systemd version, `loginctl show-user <service-user> -p Linger`.
2. Quadlet files in `~/.config/containers/systemd/` and user units in `~/.config/systemd/user/` (names only, never
   contents), `systemctl --user list-units --type=service,timer` (names and states), `podman ps -a` (names, images,
   states), `podman images` (repositories, tags, sizes), `podman secret ls` (names only), `podman network ls`.
3. Networks: does `gateway` have a fixed subnet (`podman network inspect gateway --format '{{range .Subnets}}{{.Subnet}}{{end}}'`)?
   This decides `TRUSTED_PROXIES` (fixed subnet, or `private_ranges`).
4. PostgreSQL: healthy? version (`podman exec postgres psql -U postgres -XtAc 'select version()'`), list of databases
   (names only), is ICU available (`select count(*) from pg_collation where collprovider = 'i'`).
5. The old parts app: every piece that P2 must remove: containers, units, timers, images, folders under `~/` and
   `/u01`, its Podman secret, its database and role, published ports (`ss -ltn`, ports only), and whether the legacy
   **rootful** unit still exists (that part needs sudo and is the owner's step).
6. Memory in use per container (`podman stats --no-stream`), to size Part-DB's limit.
7. Optionally, with the owner's OK (it adds an image but changes nothing running): `podman pull` the pinned Part-DB
   release and record its digest; report the image size.

Acceptance: every item above answered or marked "not verifiable here" with the reason; no change made (state it).

---

## P2: Decommission the old parts app

The old app is not in use and its data has no value, so it goes **before** Part-DB arrives. This avoids any confusion
between `/parts-db` and `/part-db` in the proxy and frees memory.

Part 1, in `<gateway-repo>` (the owner pastes **part A** of `docs/prompts/GATEWAY-REQUEST-PART-DB.md` into a session
there): remove the `/parts-db` route, its upstream variable and its portal entry, remove its folder from the offsite
backup paths, deploy the gateway. Do this first, so the proxy never points at a container that is gone. The old
database and role are dropped later in the same gateway session (part A step 4), once step 3 below has stopped the
old container (owner-run commands; the gateway never drops anything by itself).

Part 2, in this repository, on the server as `<service-user>`, after part 1 is done:
1. Show the complete list of what will be removed (from P1) and ask for "go".
2. Optional, cheap insurance: one last database dump and a tar of the old data folder kept for 30 days under
   `/u01/data/_retired/parts-db-<date>/`. The owner decides (default: skip, the data has no value).
3. Stop and disable the old units and timers (`systemctl --user disable --now ...`), remove their Quadlet and unit
   files, `systemctl --user daemon-reload`, confirm the generated service is gone.
4. Remove its images, its Podman secret (only after the database is dropped), its config folder in the service user's
   home, its helper script, `/u01/apps/parts-db` and `/u01/data/parts-db`. Deletion is permanent: list first, ask, then
   delete. Never touch another app's folders (check every path against the old app's own names before removing).
5. **Owner step with sudo** if P1 found the legacy rootful unit: give the exact commands to stop, disable and remove it
   and its image, and what each changes.
6. In `<old-app-repo>`: no code change from here. Tell the owner the optional last steps: a "Retired, replaced by
   Part-DB" note in its README, then archive the repository on GitHub (Settings, Danger Zone, Archive).
7. Verify: no unit, container, image, secret, port, folder or database of the old app remains; the other app and the
   gateway are healthy; `https://<server-host>/parts-db/` returns 404; the portal page no longer lists it.

Acceptance: the verification list above, each with evidence; nothing belonging to another app changed.

---

## P3: Deployment files in the fork (no server changes)

Goal: everything needed to deploy, built and tested locally. Mirror the conventions the owner already knows from the
other apps on the server (Ansible from the Mac, `make` targets, rootless Quadlet, no sudo, mount guard).

Create under `deploy/podman/` (new files only):
- `Makefile` with: `hooks`, `check` (secret scan, token check, syntax checks, render and Quadlet dry run),
  `render`, `deploy`, `status`, `backup-now`, `restore-drill`, `rollback`, `logs`, `console CMD=...`, `upgrade`.
  Run from the repo root as `make -C deploy/podman <target>`; never touch upstream's top-level `Makefile`.
- `ansible.cfg`, `inventory.example.ini` (fake values), `group_vars/all.yml` (defaults, no real values), with real
  values read from `local/inventory.ini` and `local/vars.yml`.
- `templates/part-db-web.container.j2`, the Quadlet unit:
  - `Image=docker.io/jbtronics/part-db1:<pinned tag>@<digest>` (variables `partdb_image_tag`, `partdb_image_digest`),
    `AutoUpdate` off (upgrades are deliberate).
  - `ContainerName=part-db-web`, `Network=gateway.network` (the proxy reaches it as `part-db-web:80`) and
    `Network=db.network` (reaches PostgreSQL as `postgres:5432`). **No published port**.
  - `UserNS=keep-id:uid=33,gid=33`, `NoNewPrivileges=true`, `DropCapability=ALL` plus only the `AddCapability=`
    entries proven necessary (document each), `PodmanArgs=--memory=<limit> --pids-limit=<n>`.
  - Volumes: `/u01/data/part-db/uploads:/var/www/html/uploads`, `/u01/data/part-db/media:/var/www/html/public/media`.
  - Secrets: `partdb-app-secret` as `APP_SECRET`, `partdb-database-url` as `DATABASE_URL` (both `type=env`).
  - Environment: `APP_ENV=prod`, `DEFAULT_URI`, `TRUSTED_PROXIES`, `TRUSTED_HOSTS`, `DB_AUTOMIGRATE=false`,
    `DEFAULT_LANG` / `DEFAULT_TIMEZONE` / `BASE_CURRENCY` (owner's choice, for example `de`, `Europe/Berlin`, `EUR`),
    and nothing secret. Check upstream `docs/configuration.md` for each variable's name and meaning.
  - A health check that needs no login (find a suitable URL; prove it returns 200 when healthy).
  - `[Unit]`: `Wants=` and `After=postgres.service` (never `Requires=`), `StartLimitIntervalSec=0` in `[Unit]` (not
    `[Service]`, where systemd 257 ignores it). `[Service]`: the mount guard `ExecStartPre=/usr/bin/mountpoint -q /u01`,
    `Restart=on-failure`, `RestartSec=10`, generous `TimeoutStartSec`.
- Playbooks: `deploy.yml` (refuses: dirty tree, `/u01` not mounted, `gateway`/`db` network or `partdb-db-password`
  secret missing; creates folders `/u01/apps/part-db` and `/u01/data/part-db/{uploads,media,backups}` only if
  missing; generates `partdb-app-secret` and `partdb-database-url` on the server only if missing, by pipe, with
  `no_log`; pulls the pinned image; installs the unit; before migrating, triggers a fresh dump of `partdb` with the
  gateway's dump service and waits for it; runs `doctrine:migrations:migrate --no-interaction`; starts or restarts;
  waits for healthy), `status.yml` (read only), `rollback.yml` (previous tag, and optionally restore the pre-deploy
  dump through the gateway's restore command; ask for a typed confirmation).
- `bin/` helpers from P0, plus `render-test.sh`: renders all templates with the example values and runs the Quadlet
  generator dry run (`/usr/lib/systemd/system-generators/podman-system-generator --user --dryrun`, inside a
  throw-away Podman container if the Mac has no generator) and fails on any warning.
- `docs/fork/deployment.md`: plain-language guide (what each file is, first deploy, daily commands, where data
  lives, how to read logs, how the secrets were created without anyone seeing them).
- ADR `docs/fork/decisions/0002-deployment-design.md`.

Acceptance: `make -C deploy/podman check` passes; the rendered unit passes the Quadlet dry run without warnings;
`ansible-playbook --syntax-check` passes for every playbook; `git diff --stat upstream/master...HEAD` lists only
fork-only paths; no real value in any tracked file.

---

## P4: Platform prerequisites in the gateway

The owner pastes **part B** of `docs/prompts/GATEWAY-REQUEST-PART-DB.md` into a session in `<gateway-repo>`. That
session follows its own rules. Expected result, which this repo then only checks by name:
- database and role `partdb` and the Podman secret `partdb-db-password` exist (`make pg-create-app APP=partdb`);
- route `/part-db/` with `header_up X-Forwarded-Prefix /part-db` to `part-db-web:80`, the `/part-db` to `/part-db/`
  redirect, a portal entry; deployed **after** P5 has a healthy container, or deployed now and returning 502 until
  then (the gateway session decides with the owner);
- `/u01/data/part-db/backups` added to the offsite backup paths.

In this repo afterwards: run `make -C deploy/podman status` and report that the network, the secret and the database
exist (names only).

---

## P5: First deployment and verification

1. Rehearse: `ansible-playbook --check` on `deploy.yml`; show the planned changes.
2. `make -C deploy/podman deploy`. Explain each step's output as it happens.
3. First admin: Part-DB prints the initial `admin` password in the container log during the first migration.
   **Do not print it, quote it or put it in the report.** Give the owner the exact command to read it themselves on
   the server, then ask them to log in and change the password at once (and consider enabling 2FA).
4. Verify through the gateway, with evidence:
   - `https://<server-host>/part-db/` loads; CSS, JavaScript and images load under the prefix (no 404 in the browser
     console); login, logout and a form post work; links and redirects keep `/part-db/`;
   - create a category, a storage location and a part; upload an attachment (file appears under
     `/u01/data/part-db/uploads`, owned by `<service-user>` on the host);
   - natural sorting works (`DIP-4`, `DIP-8`, `DIP-16`) and `µ`/`μ` search behaves as documented for PostgreSQL;
   - the old cookie of the other app is unaffected (log in to both, both stay logged in);
   - data survives `systemctl --user restart part-db-web` and a server reboot (owner reboots); the container waits for
     `/u01` and for PostgreSQL after a cold boot;
   - the gateway's nightly dump now includes `partdb`, and its restore drill gives `DRILL_OK` **with more than 0
     tables** (the drill can pass on an empty dump; check the table count);
   - memory: `podman stats --no-stream` at idle and while browsing; adjust the limit if needed;
   - no new port is open on the server (`ss -ltn` shows the same listening ports as in P1).
5. Record versions (image tag and digest) and decisions in `CLAUDE.md` and an ADR.

Acceptance: every check above met, or explained with evidence.

---

## P6: Attachment backups, restore drill and upgrades

1. Attachments and config: a user timer `part-db-backup.timer` (after the nightly database dump, before the first
   offsite slot) that writes a dated archive of `uploads` and `media` into `/u01/data/part-db/backups`, using
   upstream's `partdb:backup` (attachments and config only, not the database, which the gateway dumps) or a plain
   `tar` if that is simpler; keep 14 daily and 12 monthly; mount guard as in the app unit.
2. `make -C deploy/podman restore-drill`: restore the newest archive into a scratch folder and compare file counts and
   checksums with the live folders; touches nothing live.
3. Upgrade procedure, written as `docs/fork/upgrade.md` and the `upgrade` target:
   sync the fork (`sync-upstream.sh`), read upstream's release notes and `docs/upgrade/`, bump `partdb_image_tag` and
   digest on a branch, PR in the fork, `make -C deploy/podman deploy` (fresh dump, migrate, health check),
   verify, and the rollback path (previous tag + restore the pre-upgrade dump). Note the PostgreSQL rule: `pg_dump`
   in the image must be the same or newer than the server; check this at every upgrade. Include the invoice-import
   contract check before the version bump (`make -C deploy/podman invoice-import-contract IMAGE=...`, added in the
   invoice-import phase I6; see `docs/fork/deployment.md`, "Upgrading"): upgrade only when it passes.
4. If a newer upstream release than the deployed one exists, rehearse one upgrade end to end.

Acceptance: a backup archive exists after the timer ran; the restore drill passes with real output; the upgrade
document is complete and, if possible, rehearsed once.

---

## P7: Hardening and close-out (optional)

Each item is an experiment with a rollback; keep only what is proven to work.
- `ReadOnly=true` with `Tmpfs=` for the paths Apache, PHP-FPM and Symfony write to (`/var/www/html/var`, `/run`,
  `/var/log/apache2`, `/tmp`); reduce `AddCapability=` to the minimum; `HealthOnFailure=restart`.
- Log volume: check `journalctl --user -u part-db-web` growth; set `LogDriver`/size if needed.
- Close-out: update `CLAUDE.md` (status, versions, open follow-ups), final ADR, a short `docs/prompts/CLOSEOUT-<date>.md`.

Acceptance: the app passes the P5 checks again after each kept hardening change.
