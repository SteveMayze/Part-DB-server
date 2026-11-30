# ADR 0001: Purpose of the fork and its ground rules

- Status: accepted
- Date: 2026-11-29

## Context

The owner's earlier, self-written parts app (`<old-app-repo>`) is to be replaced by Part-DB. Part-DB has to run on
the home server `<server-host>` the same way as the other apps there: rootless Podman managed by a Quadlet as
`<service-user>`, the shared PostgreSQL 17 owned by `<gateway-repo>`, the existing reverse proxy, application files
under `/u01/apps` and data under `/u01/data`. The feasibility analysis (`docs/prompts/ANALYSIS-2026-11-29.md`) found
that the official image supports all of this through environment variables, secrets and volumes.

## Decision

1. Fork upstream Part-DB and use the fork only for **deployment files and documentation**. Run the official image
   `docker.io/jbtronics/part-db1`, pinned to a release tag and digest. No change to upstream code.
2. The fork is public, so **nothing identifying is tracked**: tokens such as `<server-host>` in tracked files, real
   values only in the untracked `local/`. A pre-commit and commit-msg guard (gitleaks plus a token check) enforces it.
   Scope (owner, 2026-11-30): the rule covers file contents, commit messages and branch names. The owner's name and
   e-mail address as git **author** details of commits are accepted.
3. **Upstream compatibility:** fork material lives in new paths (`CLAUDE.md`, `docs/prompts/`, `docs/fork/`,
   `deploy/podman/`). Upstream-tracked files are changed only when unavoidable, with approval, and listed in
   `FORK_CHANGES.md`.
4. **Never toward upstream:** no pull requests, issues or comments against upstream; the `upstream` remote is
   fetch-only (push URL `DISABLED`); `gh` is pinned to the fork; GitHub Actions stay disabled in the fork.
5. **Branches:** `master` is an exact mirror of `upstream/master` (fast-forward only); `deploy` is the default
   branch with the fork's commits; work goes through short branches and pull requests inside the fork; upstream is
   taken in with `deploy/podman/bin/sync-upstream.sh` (merge, never rebase).
6. **Ownership:** `<gateway-repo>` owns the proxy, the networks, PostgreSQL, databases, roles and the offsite backup.
   This repository owns only the Part-DB unit, its two secrets, its folders and its attachment backup.
7. Work proceeds in phases P0 to P7 (`docs/prompts/PART-DB-PODMAN-PHASES.md`), each ending with a report and the
   owner's "go".

## Consequences

- Upstream updates merge without conflicts as long as the fork changes no upstream file.
- Deployments are reproducible from the pinned image; syncing the fork never changes the server.
- Every commit needs `gitleaks` on the Mac and the hooks installed (`make -C deploy/podman hooks`).
- Upstream's `.gitignore` ignores `CLAUDE.md`, so it is tracked with `git add -f`; the names `scripts/`, `db/`,
  `docker-data/` and `docker-compose.yaml` cannot be used for fork files.
