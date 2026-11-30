# ADR 0003: Retire the old parts app completely, without a final backup

- Status: accepted
- Date: 2026-11-30

## Context

Phase P2 removes the old, self-written parts app (`<old-app-repo>`). The P1 inventory
(`docs/fork/inventory-2026-11-30.md`, section 5) found a rootless deployment (container, backup timer, images, secret,
folders, database `partsdb`) and a leftover of an earlier rootful deployment (a disabled Quadlet file under
`/etc/containers/systemd/`). P2 step 2 offers an optional last dump and tar of its data, kept for 30 days.

## Decision

Owner, 2026-11-30:
1. Remove **all** of the old app, the rootless and the rootful deployment alike.
2. **No final backup**: skip P2 step 2. Its data has no value.

## Consequences

- P2 deletes permanently. The list of what goes is still shown and confirmed before deleting (`CLAUDE.md` section 6),
  and P2 still starts only after the gateway part A and the owner's "go".
- The nightly dumps under `/u01/data/backups/postgres/partsdb/` (owned by `<gateway-repo>`) are not kept either;
  removing them is part of the gateway request part A.
- Removing the rootful leftover needs sudo and stays an owner step.
