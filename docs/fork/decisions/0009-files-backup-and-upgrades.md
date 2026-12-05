# ADR 0009: Files backup with tar, restore drill, and the guided upgrade

- Status: accepted
- Date: 2026-12-05
- Phase: P6 (attachment backups, restore drill and upgrades)

## Context

The gateway dumps the `partdb` database each night (02:15) and copies the dump folders offsite with restic (from
11:00). Part-DB's files were not backed up: `uploads/` (private attachments, now the invoice PDFs of the import) and
`media/` (public attachments, thumbnails). The gateway already lists `/u01/data/part-db/backups` in its offsite paths
(request part B). Upstream offers `partdb:backup` (a zip of database, attachments and config).

Pinning needs the multi-arch digest of a tag. A `podman pull` by tag on the Mac records the arm64 image's digest
(found in P6), not the index digest that `group_vars/all.yml` pins.

## Decision

1. **Files backup with plain `tar` on the host**, not upstream's `partdb:backup`: it runs as the service user
   without entering the container (works while Part-DB is stopped), the container has no mount of the backups folder,
   the database is the gateway's, and the "config" part would only copy the image's default files (this fork
   configures Part-DB through the unit's environment and Podman secrets). Each archive carries `MANIFEST.sha256`.
2. **Schedule**: user timer `part-db-backup.timer` at 02:45 (after the dump at 02:15 plus up to 15 minutes, before
   the first offsite slot at 11:00), `Persistent=true`, mount guard. Installed and enabled by `make deploy`.
3. **Retention by name**: the newest 14 archives plus the first archive of each of the newest 12 months; only
   `part-db-files-*` archives are pruned.
4. **Restore drill** (`make restore-drill`): unpacks the newest archive into a scratch folder under
   `/u01/apps/part-db`, checks every file against the manifest, compares with the live folders; fails on damage or on
   a live file older than the archive that is missing from it. Never touches live folders.
5. **Guided upgrade** (`make upgrade TAG=… [REHEARSE=1]`, `docs/fork/upgrade.md`): on the Mac, checks the tag is
   newer, lists new migrations and changed upgrade notes, takes the **index digest from Docker Hub** (and checks a
   linux/amd64 variant), checks `pg_dump` in the image >= the server's PostgreSQL, runs the invoice-import contract
   check, then commits the version change on `upgrade/part-db-<tag>`. Deploy, verify and rollback stay manual steps.

## Consequences

- The offsite copy of a night holds the dump and the files archive of the same night.
- A real restore of files is a documented manual `tar` command (deployment.md, "Backups").
- The upgrade could only be rehearsed against the deployed v2.21.3: no newer release existed in P6.
- The old instruction "digest via `podman image inspect` after a pull by tag" is replaced (it gives a platform digest).
