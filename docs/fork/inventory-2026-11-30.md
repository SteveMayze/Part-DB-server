# Server inventory (phase P1, 2026-11-30)

Read-only snapshot of `<server-host>`, taken over SSH as `<service-user>` without sudo. **Nothing was changed.**
Output was scrubbed: real names are replaced by tokens, addresses by `<ip>`. The second, Django-based app on the
server is called "the other app" here; it is not part of this fork and must not be touched.

## 1. System

| Item | Value |
|---|---|
| CPU architecture | `x86_64`, 4 cores |
| OS | Debian GNU/Linux 13 (trixie), kernel 6.12 |
| Memory | 3724 MB total, about 850 MB used, 2870 MB available (idle) |
| Swap | 1.5 GB partition, 0 used; memory pressure near zero |
| `/` | 27 GB SD card, 35 % used (17 GB free) |
| `/u01` | separate mount point, 916 GB disk, 1 % used |
| Podman | 5.4.2 |
| systemd | 257 |
| Linger for `<service-user>` | `yes` (user services start at boot without a login) |

## 2. What runs as `<service-user>`

Quadlet files (`~/.config/containers/systemd/`): `caddy.container`, `postgres.container`, `gateway.network`,
`db.network`, the other app's container, `<old-app-repo>-web.container`.

User units (`~/.config/systemd/user/`): `pg-dump.{service,timer}`, `restic-backup.{service,timer}`, the other app's
backup service and timer, `<old-app-repo>-backup.{service,timer}`. All timers are enabled through
`timers.target.wants/`. The units with long hexadecimal names are Podman's own health-check timers, one per container.

Containers (all `Up`, `healthy`):

| Container | Image | Memory limit | Memory in use (idle) | Published port |
|---|---|---|---|---|
| `caddy` | `docker.io/library/caddy:2.11.2` | 256 MiB | 17 MB | 80, 443 on all addresses |
| `postgres` | `docker.io/library/postgres:17.11-trixie` | 1 GiB | 10 MB | none (only on the `db` network) |
| the other app | locally built | 512 MiB | 162 MB | 8890 on localhost |
| `<old-app-repo>-web` | `localhost/<old-app-repo>:current` | 512 MiB | 106 MB | 8891 on localhost |

Podman secrets (names): `postgres-superuser-password`, `restic-repo-password`, the other app's database password,
`partsdb-db-password`.

Networks: `gateway`, `db`, `podman` (all bridge). Named volumes: none (everything uses bind mounts under `/u01`).

Listening TCP ports on the host: 22, 80, 443, 8889, 8890, 8891.

## 3. Networks and `TRUSTED_PROXIES`

`gateway.network` does **not** declare a `Subnet=`. Podman picked a /24 on its own, and it can change if the network
is ever recreated. (`db.network` does declare one.)

Consequence for P3: use `TRUSTED_PROXIES=private_ranges` (Symfony 7.4 keyword for all private address ranges).
Alternative: ask `<gateway-repo>` to pin the gateway subnet and use that. **Decided: `private_ranges`**
([ADR 0002](decisions/0002-trusted-proxies-private-ranges.md)).

## 4. PostgreSQL

- Health check: `healthy`.
- Version: PostgreSQL 17.11 (Debian 17.11-1.pgdg13+2), x86_64.
- Databases: `partsdb` (old app), `postgres`, the other app's database. **No `partdb` yet** (created in P4 by the gateway).
- Roles: `partsdb` (old app), `postgres`, the other app's role.
- ICU collations available: yes (871).
- `max_connections` 50, 10 in use at idle; `shared_buffers` 256 MB.

## 5. The old parts app: everything P2 has to remove

Rootless, as `<service-user>` (P2 part 2, no sudo):

| Kind | Item |
|---|---|
| Container unit | `~/.config/containers/systemd/<old-app-repo>-web.container` → service `<old-app-repo>-web.service` (running) |
| Backup units | `~/.config/systemd/user/<old-app-repo>-backup.service` and `.timer` (daily 03:15), plus the link in `timers.target.wants/` |
| Container | `<old-app-repo>-web`, port 127.0.0.1:8891, networks `gateway` and `db` |
| Images | `localhost/<old-app-repo>` with tags `current`, `previous` and five commit tags (about 0.2 to 0.3 GB each, layers shared) |
| Podman secret | `partsdb-db-password` (remove only after the database is dropped) |
| Config folder | `~/<old-app-repo>/` (`DEPLOYED`, `config/env`, `config/storage_location`) |
| Helper script | `~/bin/<old-app-repo>-manage` |
| App folder | `/u01/apps/<old-app-repo>` (2 MB) |
| Data folder | `/u01/data/<old-app-repo>/` with `data/`, `media/`, `backups/` (32 MB) |

Decision: all of it goes, rootless and rootful, with no final backup
([ADR 0003](decisions/0003-retire-old-app-without-backup.md)).

Owned by `<gateway-repo>` (P2 part 1, request part A):

| Kind | Item |
|---|---|
| Proxy route | `handle_path /<old-app-repo>/*` → `reverse_proxy <old-app-repo>-web:8000`, plus `redir /<old-app-repo>` and the portal entry |
| Database and role | `partsdb` / `partsdb` (dropped by owner-run commands) |
| Nightly dumps | `/u01/data/backups/postgres/partsdb/` (written by `pg-dump`; the dump list and offsite backup paths should drop it) |

Rootful leftover (needs sudo, **owner step** in P2):

- `/etc/containers/systemd/<old-app-repo>.container.rootful-disabled`, owned by root. Its extension means the Quadlet
  generator ignores it: the system unit `<old-app-repo>.service` does not exist and nothing runs. Only the file remains.
- Root's image store (`/var/lib/containers`) cannot be read without sudo, so whether an old rootful image of the app
  is still there is **not verifiable here**.

## 6. Memory budget

Container limits today add up to 2.3 GiB (Caddy 256 MiB, PostgreSQL 1 GiB, two apps at 512 MiB each). Real use at idle
is far lower (about 300 MB for all four). Removing the old app frees its 512 MiB limit. With Part-DB at the planned
768 MiB, limits add up to about 2.5 GiB of 3.6 GiB, plus 1.5 GB swap. That fits. Measure again under load in P5.

## 7. Part-DB image (looked up in the registry from the Mac, not pulled on the server)

| Item | Value |
|---|---|
| Latest release | `v2.21.3`, published 2026-11-28 |
| Image | `docker.io/jbtronics/part-db1:v2.21.3` |
| Index digest (multi-arch) | `sha256:b0c48d5ff6722d2a76a3c228403ca9eacc2dec3e0b52580a09e193c6176d9794` |
| linux/amd64 digest | `sha256:cf9e90cf2df364d23eb90ff2647195ea96cbac0c12cdfb6fb5a62586a7132636` |
| amd64 download size | about 233 MB compressed |

Pin the index digest (`...:v2.21.3@sha256:b0c4...`); Podman then selects the amd64 image itself.

Pulled on the server as `<service-user>` with the owner's OK (P1 step 7):
`podman pull docker.io/jbtronics/part-db1:v2.21.3@sha256:b0c48d5f...d9794` succeeded. Podman reports the same index
digest, image ID `8a7a2297cd70`, `linux/amd64`, 708 MB unpacked. Rootless Podman keeps images on the SD card (`/`),
whose free space dropped from 17 GB to 16 GB. Nothing running was changed.

## Other observations (outside this fork's scope)

- A **rootful** copy of the other app still runs: `/etc/containers/systemd/` holds a root-owned Quadlet for it, the
  system service is active, and it answers on port 8889 on **all** addresses, next to the rootless copy on 8890.
  That belongs to the other app's repository, not this one. It costs memory and exposes a second, unproxied entry
  point on the LAN. Worth a look by the owner.
- `swapon` is not on `<service-user>`'s `PATH` (`/sbin/swapon` works). Harmless.
