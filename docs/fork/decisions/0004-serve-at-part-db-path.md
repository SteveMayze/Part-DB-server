# ADR 0004: Part-DB is served at `/part-db/`, not at the old app's address

- Status: accepted
- Date: 2026-11-30

## Context

ADR 0001 and the plan serve Part-DB at `https://<server-host>/part-db/`. While retiring the old parts app, the
`<gateway-repo>` session recorded in its ADR 0008 that Part-DB would instead reuse the old app's address
`/<old-app-repo>/` (with Part-DB's own internal names). The two repositories therefore disagreed.

Options:
1. `/part-db/`: matches the upstream project's name, the container `part-db-web`, the folders `part-db` and the plan.
2. `/<old-app-repo>/`: old bookmarks keep working.

## Decision

Option 1 (owner, 2026-11-30). Part-DB is served at `/part-db/`; `DEFAULT_URI=https://<server-host>/part-db/` and
`X-Forwarded-Prefix /part-db`, as in the plan and in part B of `docs/prompts/GATEWAY-REQUEST-PART-DB.md`.
The old address `/<old-app-repo>/` keeps answering 404.

## Consequences

- No change to this repository's plan or request part B.
- `<gateway-repo>` corrects its ADR 0008 with a new ADR that supersedes the reuse statement: request **part A2** in
  `docs/prompts/GATEWAY-REQUEST-PART-DB.md`, run by the owner in a session there.
