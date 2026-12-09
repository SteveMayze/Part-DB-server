# Request for `<gateway-repo>`: add the part-import web app

Paste this into a new Claude Code session in `<gateway-repo>` (Part-DB fork plan `PART-IMPORT-PHASES.md`, phase PI8).
That repository's `CLAUDE.md` applies in full (secrets, one phase at a time, rehearse before applying, end-of-phase
report, ADR after each decision). Tokens such as `<server-host>` are explained in the Part-DB fork's `CLAUDE.md`; in
the gateway session use the real values from that repository's own `local/` files.

Context: the Part-DB fork adds a small web app, **part-import**, that turns supplier invoices (PDF, or order exports)
into parts in Part-DB through Part-DB's REST API. It is a **separate application**: its own rootless Quadlet of
`<service-user>`, container `part-import-web`, a Python web server listening on **port 8000** inside the container,
network `gateway` only, no published port, its own login and cookie. It keeps no data: no database, no data folder, no
backup path. It reaches Part-DB directly over the `gateway` network, not through the proxy.
Added after the fork's PI7 (2026-12-09): `GET /part-import/healthz` answers `{"status": "ok"}` without a login (useful
for `make smoke`); the app accepts the prefix stripped (`handle_path` with `X-Forwarded-Prefix`) or kept, and believes
`X-Forwarded-*` only from private addresses; its session cookie is limited to the path `/part-import/`.

---

## Part A: route and home-page entry

1. Read-only first: report how the existing apps are wired (Caddyfile template, upstream variables, `portal_apps`,
   tests, `make smoke`) and confirm nothing answers on `/part-import` yet (404).
2. Route, in `ansible/templates/Caddyfile.j2`, following the Part-DB pattern:

       redir /part-import /part-import/ 308
       handle_path /part-import/* {
           # Invoices are uploaded here; refuse anything larger before it reaches the app.
           request_body {
               max_size 25MB
           }
           reverse_proxy {{ partimport_upstream }} {
               # handle_path strips the prefix; the app rebuilds its URLs from this header.
               header_up X-Forwarded-Prefix /part-import
           }
       }

   with `partimport_upstream: part-import-web:8000` in `group_vars/all.yml`. Check with `caddy validate` that
   `request_body` is accepted at that place by the pinned Caddy version; if not, report and propose the nearest form.
3. Home-page entry in `portal_apps` (replace the commented example of a third app):

       - name: Part import
         path: /part-import/
         icon: "📥"
         description: Add parts to Part-DB from supplier invoices and order exports.

4. Tests on the **real rendered Caddyfile**: redirect without the slash, the prefix header (a client value is
   replaced), the size limit, the portal entry. `make smoke`: accept a 502 on `/part-import/` only with
   `PARTIMPORT_PENDING=1`, like Part-DB's `PARTDB_PENDING=1`; without it, expect the app's login page (200 or a
   redirect to its login under `/part-import/`).
5. Deploy order: ask the owner. Either deploy the route now (502 until the app is deployed, smoke with
   `PARTIMPORT_PENDING=1`), or only after the fork's phase PI9 reports a healthy container.
6. Not needed, state it in the ADR: no database or role (`pg-create-app` is not run), no Podman secret here, no
   `restic_backup_paths` change, no nightly dump change.
7. ADR "part-import web app served at /part-import/" and a decisions line in `CLAUDE.md`; update `README.md`.

Acceptance: the rendered Caddyfile validates; tests cover route, header, size limit and portal entry; `make check`
passes; after deploy, `make smoke` passes (with `PARTIMPORT_PENDING=1` until the app runs); `/part-db/` and
`/tax-healthcare/` unaffected.

---

## Note for later (not part of this request)

The owner plans single sign-on for all apps as a separate project. Nothing here should anticipate it; keep the
part-import route a plain reverse proxy like the others.
