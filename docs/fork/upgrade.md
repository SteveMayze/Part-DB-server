# Upgrading Part-DB

The server runs the image version pinned in `deploy/podman/group_vars/all.yml` (`partdb_image_tag` and
`partdb_image_digest`). Syncing the fork with upstream does **not** change it. An upgrade is a deliberate step in two
parts: part 1 on the Mac checks the new release and prepares the version change on a branch; part 2 merges it,
deploys and verifies. Every command runs on the Mac from the repository root; none needs sudo.

Words: the **tag** is the release name (`v2.22.0`); the **digest** (`sha256:…`) is the fingerprint of exactly that
image, so the server can never get a different image under the same name. A **migration** changes the database
structure for the new version; it runs once, during the deploy, after a fresh database dump.

## Part 1: check and prepare (Mac only)

1. **Sync the fork**, so the new release's files and tags are here:

       make -C deploy/podman sync

   Normal end: `deploy` was merged and pushed. If it stops at a conflict: stop and ask (see `upstream-sync.md`).

2. **Read the release notes** of every version between the deployed one and the new one
   (`https://github.com/Part-DB/Part-DB-server/releases`), and upstream's `docs/upgrade/` if it changed. Look for
   "breaking", new required settings, and a new minimum PostgreSQL version.

3. **Rehearse** (changes nothing, may be run any time):

       make -C deploy/podman upgrade TAG=v2.22.0 REHEARSE=1

   It checks, in order:
   - the new tag is newer than the deployed one;
   - what upstream changed in between: the number of new database migrations, and whether `docs/upgrade/` changed;
   - the image's digest, asked from Docker Hub, and that the image has a `linux/amd64` variant (the server's type);
   - `pg_dump` in the new image is the same or newer than the server's PostgreSQL (17). Part-DB's own backup
     command uses it; an older one cannot dump a newer server;
   - the **invoice-import contract check**: a throw-away Part-DB from the new image on this Mac (port 8091, removed
     at the end), with an `importer` user set up exactly as the import routine says, the tool's tests, a CSV import
     through "Tools -> Import parts" and plan/apply through the API; then the **part-import web app** is built and run
     in its container against that copy (login, upload, plan, apply). The copy is read-only like the server's
     (P7), so a version that writes somewhere new fails here. **Upgrade only if it passes.** If it fails, the
     test name says what changed (an import column, an API field, a permission): fix the tool on a branch first, or
     stay on the current version.

   Normal end: `REHEARSAL OK: every check passed for v2.22.0. Nothing was changed.` It needs Podman running
   (`podman machine start`) and the tool's environment (`make -C tools/invoice-import venv`).

4. **Prepare** (on the `deploy` branch, clean and pushed):

       make -C deploy/podman upgrade TAG=v2.22.0

   Runs the same checks, then creates the branch `upgrade/part-db-v2.22.0` with one commit that changes the two
   lines in `group_vars/all.yml`. It prints the next commands.

## Part 2: deploy and verify

5. `make -C deploy/podman check`, push the branch, open a pull request **in the fork**
   (`gh pr create --repo <fork-owner>/Part-DB-server --base deploy`), merge it, then `git switch deploy && git pull`.
6. **Back up now:** `make -C deploy/podman backup-now` (a database dump and a files archive; both names are shown).
7. **Rehearse the deploy:** `make -C deploy/podman deploy-check` (shows that the unit's image line changes).
8. **Deploy:** `make -C deploy/podman deploy`. It pulls the new image, restarts Part-DB, and if migrations are
   pending takes another dump and migrates (output in a private log on the server), then waits for the health check.
   The last lines say `Migrations run: yes, dump partdb-<time>.dump` or `no`. **Note that dump name.**
9. **Verify:**
   - `make -C deploy/podman status`: the service is active, the container healthy, `DEPLOYED` shows the new tag;
   - in the browser: log in, open a part with an attachment (the invoice PDF opens), create and delete a test part;
   - `make -C deploy/podman logs N=200`: no errors since the restart, in particular no "Read-only file system"
     (the container is read-only since P7; `deployment.md`, "Hardening");
   - the invoice import: `plan` on an already applied document says `ALREADY APPLIED` (reads only);
   - the web app: `make -C deploy/part-import status` shows `reaches Part-DB yes`.

## Rollback

If the new version does not work:

    make -C deploy/podman rollback         # asks you to type ROLLBACK

- **No migration ran** (step 8 said `no`): the previous image starts again. Done.
- **A migration ran:** the old version cannot use the new database layout. The rollback leaves Part-DB **stopped** and
  prints the two steps to finish: restore the dump from step 8 with the gateway's
  `make pg-restore DB=partdb DUMP=<that dump>` (in the gateway repository), then `make -C deploy/podman start`.
  Everything written to Part-DB after that dump is lost.
- Files (attachments) are not changed by upgrades, so they need no restore. If they ever must be restored, the
  newest archive is in `/u01/data/part-db/backups` (see `deployment.md`, "Backups").

Afterwards put the old tag and digest back in `group_vars/all.yml` (branch and pull request; `git revert` of the
upgrade commit does it). Otherwise the next deploy installs the newer version again.

## PostgreSQL rule

`pg_dump` must be the same major version as the server or newer. The gateway's nightly dump uses the `postgres`
container's own `pg_dump` (always the same version). The check in step 3 covers the one in the Part-DB image. If the
gateway ever upgrades PostgreSQL, update `db_server_version` in `group_vars/all.yml` and run the rehearsal again.

## Rehearsed

- 2026-12-05 (P6): no release newer than v2.21.3 existed, so only the rehearsal ran, against the deployed v2.21.3:
  every check passed (migrations 0, digest equal to the pinned one, pg_dump 18 >= 17, contract OK).
