# Old parts app decommissioned (phase P2, 2026-11-30)

Decision: [ADR 0003](decisions/0003-retire-old-app-without-backup.md) (everything goes, no final backup).
Inventory of what had to go: [inventory-2026-11-30.md](inventory-2026-11-30.md), section 5.

## Who removed what

The removal was done before this phase's session started, by the owner and the `<gateway-repo>` session
(request part A, its ADR 0008). This session only verified the result, read-only, as `<service-user>`.
It deleted nothing.

## Verification (read-only, 2026-11-30)

| Item from the P1 list | State now |
|---|---|
| Quadlet `<old-app-repo>-web.container` | gone; `<old-app-repo>-web.service` "could not be found" |
| Backup service, timer and `timers.target.wants` link | gone |
| Container `<old-app-repo>-web` | gone |
| Images `localhost/<old-app-repo>:*` | gone; no dangling images |
| Podman secret `partsdb-db-password` | gone |
| `~/<old-app-repo>/` and `~/bin/<old-app-repo>-manage` | gone |
| `/u01/apps/<old-app-repo>`, `/u01/data/<old-app-repo>` | gone |
| `/u01/data/backups/postgres/partsdb/` | gone |
| Database and role `partsdb` | gone (only `postgres` and the other app's remain) |
| Port 8891 | no longer listening |
| Rootful leftover `/etc/containers/systemd/<old-app-repo>.container.rootful-disabled` | gone |
| Proxy route `/<old-app-repo>/` and `/<old-app-repo>` | 404 |
| Other references in the service user's units and scripts | none found |
| Other app, Caddy, PostgreSQL | all `healthy` |

Root's image store (owner check below, run by the owner with sudo on 2026-11-30): no image of the old app.

`<old-app-repo>` repository: retirement note added and archived on GitHub (done by the owner in that repository).

## Owner check (sudo)

    sudo podman images --format '{{.Repository}}:{{.Tag}}' | grep -i '<old-app-repo>'

What this does: lists root's own Podman images and shows only those of the old app. It changes nothing.
Normal output: nothing (that was the result). If lines appear, remove them with `sudo podman rmi <name:tag>` (deletes those images only).
