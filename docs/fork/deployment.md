# Deploying Part-DB: plain-language guide

This guide explains the files in `deploy/podman/`, how a deployment works, and the daily commands. Every command is
run **on your Mac, from the repository root** (the folder with `CLAUDE.md`). They connect to the server as
`<service-user>` over SSH and **never use sudo**.

Why it is built this way: [ADR 0005](decisions/0005-deployment-design.md).

## Words used here

- **Container**: a packaged program with everything it needs (here: Part-DB with Apache and PHP), running isolated
  on the server. The package itself is the **image**; it comes from Part-DB's official Docker Hub account.
- **Rootless Podman**: Podman runs the container as the ordinary user `<service-user>`, not as root. Even if Part-DB
  were broken into, the attacker would only have that user's rights.
- **Quadlet**: a short text file (`part-db-web.container`) that tells Podman how to run the container. systemd (the
  service manager of Linux) turns it into the service `part-db-web.service`, which starts at boot and restarts after
  a crash.
- **Podman secret**: a value (a password, a key) stored by Podman on the server and handed to the container as an
  environment variable when it starts. It never appears in a file of this repository, in the unit file or on screen.
- **Ansible playbook**: a list of steps that Ansible runs over SSH on the server. The playbooks check before they
  change anything, and only change what is not already as it should be.
- **Migration**: a change to the database structure that a new Part-DB version needs. It runs once per version.

## The files

| File in `deploy/podman/` | What it is |
|---|---|
| `Makefile` | The commands (`make -C deploy/podman help` lists them). |
| `group_vars/all.yml` | All settings with their defaults: image version, address, language, limits. No real names. |
| `vars.example.yml`, `inventory.example.ini` | Examples with fake values. The real ones are in `local/` (never tracked). |
| `templates/part-db-web.container.j2` | The Quadlet unit, as a template filled in from the settings. |
| `deploy.yml` | The deployment (details below). |
| `status.yml` | A read-only overview. |
| `rollback.yml` | Back to the previous version. |
| `render.yml` | Fills in the template on the Mac, for the tests. |
| `bin/render-test.sh` | Tests the filled-in unit file and asks the server's Quadlet to translate it (dry run). |
| `bin/remote.sh` | Small server commands: logs, console, start/stop, dry run, dump now. |
| `bin/local-setup.sh` | Writes `local/inventory.ini` and `local/vars.yml` from `local/tokens.env`. |

## One-time setup on the Mac

```sh
make -C deploy/podman ansible-setup   # installs Ansible into deploy/podman/.venv-infra (ignored by git)
make -C deploy/podman local-setup     # writes local/inventory.ini and local/vars.yml from local/tokens.env
make -C deploy/podman check           # all checks; ends with "check: ALL PASSED"
```

`ansible-setup` needs Python 3 (already on the Mac). The folder `.venv-infra` is excluded from git in
`.git/info/exclude`; on a new clone add the line `/deploy/podman/.venv-infra/` there (and `/deploy/podman/build/`).
`local-setup` never overwrites an existing file and prints no real value.

## Before the first deployment

The gateway repository must have done request part B (`docs/prompts/GATEWAY-REQUEST-PART-DB.md`): the database and
role `partdb`, the secret `partdb-db-password`, and the route `/part-db/`. Check it with:

```sh
make -C deploy/podman status
```

Normal output: `network gateway yes`, `network db yes`, `secret partdb-db-password yes`, `database partdb yes`.

## What `make deploy` does

Rehearse first: `make -C deploy/podman deploy-check` shows what would change and changes nothing.
Then `make -C deploy/podman deploy`. In order:

1. **Refuses** (and changes nothing) when: the git tree has uncommitted changes; a setting is still an example value;
   `/u01` is not mounted; the `gateway` or `db` network, the `partdb` database, its password secret or a healthy
   PostgreSQL is missing.
2. **Folders**: creates `/u01/apps/part-db` and `/u01/data/part-db/{uploads,media,backups}` if they are missing.
   Existing folders are left alone.
3. **Secrets**, created on the server:
   - `partdb-app-secret`: 32 random bytes from the server's random generator, piped straight into `podman secret
     create`. Symfony uses it to sign cookies and forms.
   - `partdb-database-url`: the database address with the password. The password is read from the gateway's secret
     `partdb-db-password` inside a pipe and the address is piped into the new secret. If the gateway ever changes the
     password, the next deploy notices and rebuilds this secret.

   Both steps are marked `no_log` in Ansible, so even Ansible's own output never shows them. Nobody, including
   Claude, ever sees either value.
4. **Image**: pulls the pinned `part-db1` image if it is not on the server yet.
5. **Unit**: installs `~/.config/containers/systemd/part-db-web.container` (the previous file is kept next to it,
   with `~` at the end) and lets systemd re-read it.
6. **Start**: starts or restarts Part-DB, but only if something changed or it was not running.
7. **Migrations**: if the database needs any, it first runs the gateway's dump service (`pg-dump.service`), which
   writes a fresh `partdb-<time>.dump` under `/u01/data/backups/postgres/partdb/`, then migrates. The migration output
   goes into a private file `/u01/apps/part-db/migrate-<time>.log` (readable only by `<service-user>`), never to
   the screen. The **first** migration creates the user `admin` and prints its initial password there.
8. **Health**: waits until the container's health check passes (the login page answers 200).
9. **Record**: writes `/u01/apps/part-db/DEPLOYED` (version, previous version, whether it migrated, which dump).

### The first admin password

After the first deploy, read it yourself on the server (it is not shown by any command here):

```sh
ssh <service-user>@<server-host> 'grep -i password /u01/apps/part-db/migrate-*.log'
```

Then log in at `https://<server-host>/part-db/` as `admin`, change the password at once, and consider turning on
two-factor login (user settings).

## Daily commands

| Command | What it does |
|---|---|
| `make -C deploy/podman status` | Read-only overview: networks, secrets (names only), database, service, container, memory, versions. |
| `make -C deploy/podman logs` | The last 100 log lines (`N=500` for more). Lines that mention a password are hidden. |
| `make -C deploy/podman console CMD="partdb:users:list"` | Runs one Part-DB console command inside the container. |
| `make -C deploy/podman restart` | Restarts Part-DB (also `start`, `stop`). |
| `make -C deploy/podman backup-now` | Database dump now. Attachment backups arrive in phase P6. |
| `make -C deploy/podman rollback` | Back to the previous version (asks you to type `ROLLBACK`). |

Directly on the server (as `<service-user>`): `systemctl --user status part-db-web` shows the service,
`journalctl --user -u part-db-web -f` follows the log (Ctrl+C stops following), `podman ps` lists the containers.

## Where the data lives

| What | Where | Backed up by |
|---|---|---|
| Parts, users, everything in the database | the `partdb` database in the shared PostgreSQL | the gateway's nightly dump (02:15) and offsite copy |
| Uploaded attachments | `/u01/data/part-db/uploads` | from phase P6 (archive into `backups/`, then offsite) |
| Generated images (thumbnails) | `/u01/data/part-db/media` | from phase P6 |
| Deploy records, migration logs | `/u01/apps/part-db` | not needed |
| The two Part-DB secrets | Podman's secret store of `<service-user>` | can be recreated by the next deploy |

All of these files belong to `<service-user>` on the server. Inside the container the same user is called `www-data`.

## Rolling back

`make -C deploy/podman rollback` installs the previous image.

- If the current version did not change the database, Part-DB starts again on the old version.
- If it **did** migrate, the old version cannot work with the new database layout. Part-DB is then left stopped,
  and the command prints the two steps to finish: restore the dump taken just before the migration with the gateway's
  `make pg-restore DB=partdb DUMP=...` (in the gateway repository), then `make -C deploy/podman start`.

Afterwards put the old tag and digest back into `group_vars/all.yml` (branch and pull request). Otherwise the next
deploy installs the newer version again.

## Upgrading (until phase P6 adds `docs/fork/upgrade.md`)

1. Sync the fork (`make -C deploy/podman sync`) and read upstream's release notes.
2. On a branch, set `partdb_image_tag` and `partdb_image_digest` in `group_vars/all.yml`. The digest of a tag is shown
   on Docker Hub (`jbtronics/part-db1`, tab Tags, the "index digest"), or on the server with
   `podman pull docker.io/jbtronics/part-db1:<tag>` followed by `podman image inspect --format '{{.Digest}}' docker.io/jbtronics/part-db1:<tag>`.
3. **Contract check of the invoice import** (phase I6): before the pull request, on the Mac,

       make -C deploy/podman invoice-import-contract IMAGE=docker.io/jbtronics/part-db1:<new tag>

   What it does: starts a throw-away Part-DB from the **new** image on this Mac only (port 8091, removed at the end,
   also on failure), creates an `importer` user with an Edit token exactly as the import routine does, and runs the
   tool's golden-file and unit tests, a CSV import through "Tools -> Import parts" and plan/apply through the API.
   It needs the tool's virtual environment (`make -C tools/invoice-import venv`) and Podman running (`podman machine
   start`). Normal output ends with `== CONTRACT OK: <image>`; it takes about a minute after the image is pulled.
   **Upgrade only if it passes.** If it fails, the test name says what changed (an import column, an API field, a
   permission); fix the tool on a branch first, or stay on the current version. Without `IMAGE=` it checks the
   pinned image (useful after changes to the tool).
4. `make -C deploy/podman check`, pull request in the fork, merge, then `make -C deploy/podman deploy`.

## If something fails

- **`deploy` refuses at "dirty git tree"**: commit or stash your changes first.
- **"A setting is still the example value"**: run `make -C deploy/podman local-setup`.
- **The health check does not pass**: `make -C deploy/podman logs N=200`, then `make -C deploy/podman status`.
- **After a reboot Part-DB does not start**: `/u01` may not be mounted. The service retries every 10 seconds and
  starts once the disk is there (`systemctl --user status part-db-web` shows "mountpoint" failures until then).
