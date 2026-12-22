# CLAUDE.md: ground rules for this fork of Part-DB

This repository is a **personal deployment fork** of upstream Part-DB (`https://github.com/Part-DB/Part-DB-server`).
Its purpose is to run Part-DB on a small home server (`<server-host>`) as a **rootless Podman container managed by a
Quadlet**, using the **shared PostgreSQL** that already runs there, behind the existing reverse proxy, with application
files under `/u01/apps` and data under `/u01/data`.

The fork carries **deployment files and documentation only**. Application code is upstream's; changing it is avoided.
For any work on upstream code, upstream's own agent rules apply as well: @AGENTS.md

> Note: upstream's `.gitignore` lists `CLAUDE.md`. This file is tracked on purpose with `git add -f CLAUDE.md`.
> Do **not** edit `.gitignore` to change that (see rule 2). Once tracked, the ignore entry has no effect on it.

The owner has little Podman and Linux administration experience. Explain every concept in plain language the first time
it appears, give each command with a one-line "what this does", and say what normal output looks like and what to do if
it fails.

## 1. Privacy and secrets (highest priority)

The fork is **public**. Nothing personal or identifying may appear in any tracked file, commit message, branch name,
test fixture, log excerpt or report.

Never commit, print or paste into a report:
- passwords, tokens, API keys, `APP_SECRET`, database URLs with a password, SSH keys, the sudo password;
- real host names, domain names, IP or MAC addresses, user names, e-mail addresses, the GitHub account name of the fork,
  names of the owner's NAS or other devices, serial numbers;
- anything from the server's data folders, database dumps or backups.

Rules:
1. **Tokens, not real values.** Tracked files use the tokens below. Real values live only in `local/` (never tracked,
   excluded through `.git/info/exclude`, not through `.gitignore`).

   | Token | Meaning | Example value allowed in docs |
   |---|---|---|
   | `<server-host>` | DNS name of the home server | `server.example.internal` |
   | `<server-ip>` | its LAN address | `192.0.2.10` (RFC 5737 documentation range) |
   | `<service-user>` | the rootless Linux user that runs all containers | `svc-apps` |
   | `<admin-user>` | the owner's sudo-capable login | `example-admin` |
   | `<fork-owner>` | GitHub account that owns this fork | `example-owner` |
   | `<gateway-repo>` | the repository that owns the reverse proxy and the shared PostgreSQL | `home-gateway` |
   | `<old-app-repo>` | the owner's earlier, self-written parts app (being decommissioned) | `parts-db` |
   | `<backup-target>` | the offsite backup target (NAS) | `nas.example.internal` |

   Only the example values in the right-hand column, `example.com/.org/.net/.invalid/.internal` names and the
   `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24` ranges may appear in tracked files.
   Generic paths (`/u01/apps`, `/u01/data`), container, network, database and secret names are not identifying and may be used.
2. `local/tokens.env` maps each token to its real value (created by the owner, see `docs/fork/README.md`). Scripts and
   playbooks read real values from `local/` at run time; they never write them into tracked files.
3. Secrets are generated **on the server** (Podman secrets) and travel only through pipes. Never on a command line that
   ends up in shell history or logs, never in a unit file, never in an `Environment=` line (`no_log: true` in Ansible).
4. A pre-commit hook (installed in P0) runs a secret scanner (`gitleaks`) and a token check that refuses any staged
   line containing a real value from `local/tokens.env`. A finding blocks the commit. Never bypass it with `--no-verify`.
5. Reports and command output shown to the owner are scrubbed first (addresses, user names, anything key-like).
   Never print `systemctl cat`, unit files, `podman inspect` or `env` output unfiltered.
6. If something sensitive is ever committed or pushed: stop and tell the owner. Do not try to hide it with a new commit.
   Rewriting history and rotating the secret are the owner's decisions.

## 2. Stay backward compatible with upstream

- **Prefer new files over edits.** Fork-only material lives in new paths that upstream does not use:
  `CLAUDE.md`, `docs/prompts/`, `docs/fork/`, `deploy/podman/`, `deploy/part-import/`, `tools/invoice-import/`.
  Do not use the names `scripts/`, `db/`, `docker-data/` or `docker-compose.yaml`: upstream's `.gitignore` ignores them.
- **Do not edit upstream-tracked files** (code, `config/`, `.env`, `Dockerfile`, `.gitignore`, `.github/workflows/`,
  `composer.*`, `package.json`, upstream docs). If a change is truly unavoidable it must (a) keep upstream's default
  behaviour unchanged when the fork's settings are absent, (b) be as small as possible, (c) be listed in
  `docs/fork/FORK_CHANGES.md` with the reason, and (d) be approved by the owner first.
- Configure Part-DB only through what upstream already supports: environment variables, Podman secrets, mounted
  volumes and the official image `docker.io/jbtronics/part-db1` pinned to a release tag (and digest).
- Check before finishing any phase: `git diff --stat upstream/master...HEAD` lists only fork-only paths, or exactly
  the files in `FORK_CHANGES.md`.

## 3. Never toward upstream

- **Never open a pull request, issue or comment against `Part-DB/Part-DB-server`** (or any other upstream repository),
  and never push to it. No exceptions, also not "just a draft".
- The `upstream` remote is fetch-only: its push URL is set to an invalid value (`git remote set-url --push upstream DISABLED`).
- `gh` is pinned to the fork: `gh repo set-default <fork-owner>/Part-DB-server`. Every `gh pr create` names the fork
  explicitly: `--repo <fork-owner>/Part-DB-server --base deploy`. If a command would target upstream, stop and ask.
- GitHub Actions stay **disabled** in the fork (repository setting). Upstream's workflows would try to publish to
  upstream's Docker Hub account and fail. Never edit upstream workflow files to "fix" them.

## 4. Branches and the upstream sync workflow

- `master` is an **exact mirror** of `upstream/master`. No fork commits ever land on it; it only moves by fast-forward.
- `deploy` is the fork's working branch (GitHub default branch of the fork): `master` plus fork-only commits.
  Feature work happens on short branches off `deploy` (`feat/...`, `docs/...`) merged back by PR **inside the fork**.
- Sync (also scripted in `deploy/podman/bin/sync-upstream.sh` from P0 on):

      git fetch upstream --tags --prune
      git switch master
      git merge --ff-only upstream/master      # fails loudly if master ever diverged: stop and ask
      git push origin master --tags
      git switch deploy
      git merge --no-ff master -m "Merge upstream master (<version>)"
      git push origin deploy

  Use merge, never rebase, on `deploy` (it is published). Because the fork only adds files, a conflict means an
  upstream file was changed: resolve in favour of upstream and re-apply the fork change from `FORK_CHANGES.md`.
- Syncing the fork does **not** change the running server: the deployed version is the pinned image tag in
  `deploy/podman/group_vars/all.yml`. Upgrading is a separate, deliberate step (see `docs/fork/upgrade.md`).

## 5. Who owns what

- `<gateway-repo>` owns the reverse proxy (Caddy), the `gateway` and `db` networks, the one `postgres` container,
  creating databases, roles and their password secrets, nightly dumps and the offsite backup. **This repository
  contains no Caddy configuration and never creates or drops databases or roles.** What Part-DB needs from the
  gateway is written as a request document (`docs/prompts/GATEWAY-REQUEST-PART-DB.md`) that the owner runs in a
  session in that repository, under its own rules.
- `<old-app-repo>` (the earlier self-written parts app) is being decommissioned; its data has no value.
- This repository owns: the Part-DB container unit, its secrets `partdb-app-secret` and `partdb-database-url`, its
  folders `/u01/apps/part-db` and `/u01/data/part-db`, and its attachment backup.
- It also owns the part-import web app (ADR 0011): the container unit `part-import-web`, its secrets
  `part-import-partdb-token`, `part-import-password-hash` and `part-import-secret-key`, and the folder
  `/u01/apps/part-import` (configuration only; the app keeps no data and has no data folder or backup). It never
  edits, restarts or reads the files of `part-db-web`; it talks to Part-DB only through the REST API.

## 6. How to work

- One phase at a time (`docs/prompts/PART-DB-PODMAN-PHASES.md`), with a hard stop and an end-of-phase report: done,
  commits, checks, deviations, open questions, what was not verified. Each acceptance criterion is marked met /
  not met / not verifiable here, with evidence. Wait for the owner's "go".
- Read-only inspection before any change on the server. Never overwrite or remove a file on the server that this
  repository does not own. Back up before replacing, and say where the backup is.
- Rehearse before applying: `ansible-playbook --syntax-check` and `--check`, and the Quadlet generator dry run on the
  rendered unit. At least one test per feature exercises the real rendered file.
- Routine deploys run as `<service-user>` with **no sudo**. Anything that needs sudo is the owner's step: label it
  clearly and give the exact command and what it changes.
- Deleting on the server, dropping data, and anything else that cannot be undone: show what will go and ask first.
- After each owner decision: add an ADR in `docs/fork/decisions/` (never delete an old one; mark it superseded) and
  add a line to the decisions log below.

## 7. Layout of fork-only files

    CLAUDE.md                     these rules (force-added)
    docs/prompts/                 phased Claude Code prompts and cross-repo requests
    docs/fork/                    README, upgrade.md, upstream-sync.md, FORK_CHANGES.md, decisions/
    deploy/podman/                Makefile, Ansible playbooks, Quadlet templates, bin/ helper scripts
    deploy/part-import/           the part-import web app: Containerfile, Makefile, playbooks, Quadlet (ADR 0011)
    tools/invoice-import/         supplier-PDF import tool (Python, runs on the Mac; ADR 0006); web/ is the web app
    local/                        real values (tokens.env, inventory.ini, vars.yml, invoices/) - never tracked

## 8. Decisions log (details in `docs/fork/decisions/`)

- 2026-11-29: Fork created to replace the self-written `<old-app-repo>`. Target: official upstream image, rootless
  Podman + Quadlet as `<service-user>`, shared PostgreSQL 17 (database and role `partdb`), served at
  `https://<server-host>/part-db/` through the existing gateway, files under `/u01/apps/part-db` and data under
  `/u01/data/part-db`. The old app is removed first (phase P2). Plan: `docs/prompts/PART-DB-PODMAN-PHASES.md`.
- 2026-11-30: Privacy rule scope: tracked file contents, commit messages and branch names. The owner's name and e-mail
  as git author details of commits are accepted. GitHub Actions disabled on the fork (API). See ADR 0001.
- 2026-11-30: `TRUSTED_PROXIES=private_ranges`, because the gateway network has no fixed subnet (P1). See ADR 0002.
- 2026-11-30: The old parts app goes completely (rootless and rootful), with no final backup (P2 step 2 skipped).
  See ADR 0003.
- 2026-11-30: Part-DB stays at `/part-db/` (not the old app's address, as the gateway's ADR 0008 had said); the gateway
  corrects that through request part A2. See ADR 0004.
- 2026-11-30: Deployment design (P3): Ansible + Quadlet like the other apps, image `v2.21.3` pinned by digest,
  `APP_ENV=docker`, capabilities only `CHOWN DAC_OVERRIDE NET_BIND_SERVICE SETGID SETUID` (proven by test), language
  `en`, time zone `Europe/Berlin`, currency `EUR`. Quadlet drops `Environment=` lines with a backslash. See ADR 0005.
- 2026-12-02: Supplier-PDF import (I0): fork-only Python tool in `tools/invoice-import/`, runs on the Mac; stage 1
  CSV, stage 2 REST API. Parsers copied from the archived `<old-app-repo>` under AGPL-3.0. Stage 2 uses a Part-DB user
  `importer`, token in the macOS Keychain, invoice PDF attached to every part on it. Next supplier: Reichelt invoices.
  Web front end planned for I7 (own ADR). Plan: `docs/prompts/INVOICE-IMPORT-PHASES.md`. See ADR 0006.
- 2026-12-02: Invoice import after the I1 spike: English category tree with fallback `Unsorted`, flat normalised
  footprints, suppliers named `Conrad` and `Reichelt`; stage 2 gives every part its own **private** copy of the invoice
  PDF (replaces ADR 0006 point 7). Findings: `docs/fork/invoice-import/spike-2026-12-02.md`. See ADR 0007.
- 2026-12-03: Enrichment after a CSV import (I4): invoice data (supplier, article number, price, amount) stays as
  imported; part data may come from any provider (Reichelt by article number, then DigiKey by MPN). Extra supplier
  entries from DigiKey are kept for now. Mapping gets `description_keywords` (jumper wires -> Breadboard).
  See ADR 0008.
- 2026-12-05: Files backup (P6): owner chose P6 before more invoice-import extensions. Nightly `tar` of `uploads/` and
  `media/` at 02:45 into `/u01/data/part-db/backups` (14 daily, 12 monthly), restore drill, guided `make upgrade`
  with the digest from Docker Hub, pg_dump and contract checks; `docs/fork/upgrade.md`. See ADR 0009.
- 2026-12-05: Hardening (P7): read-only container with memory folders for the cache and sessions,
  `HealthOnFailure=kill`; capabilities and logging unchanged (measured). Close-out:
  `docs/prompts/CLOSEOUT-2026-12-05.md`. See ADR 0010.
- 2026-12-07: P7 confirmed by the owner (browser checks, reboot, nightly backups). I7 planned as
  `docs/prompts/PART-IMPORT-PHASES.md`: suppliers Reichelt invoices, Mouser, DigiKey (order exports first), ELV (kits
  skipped), and the web app `part-import` at `/part-import/`: code in this fork (`web/` in the tool, deploy files in
  `deploy/part-import/`), Flask, one admin user with a password hash, a second API token of `importer`, Part-DB
  reached over the internal `gateway` network. See ADR 0011.
- 2026-12-07: Supplier survey (PI1): Mouser and DigiKey are imported from invoice PDFs (their history exports have no
  part lines); no Reichelt invoice exists as PDF, so PI2 fixes the order-confirmation parser and reads Conrad
  delivery-note bundles; order Reichelt, DigiKey, ELV, Mouser; no Display Visions parser for now. See ADR 0012.
- 2026-12-07: Reichelt and Conrad fixes (PI2): Reichelt columns from the heading's characters, English confirmations,
  2024 company name, VAT 16 %/5 % only for July-December 2020, up to 1 cent per line is rounding; Conrad reads the
  invoice page of delivery-note bundles; parser notes are printed, not written into parts; samples not meant for
  import go into `<Supplier>/not-for-import/` and must be refused. See ADR 0013.
- 2026-12-09: DigiKey invoices (PI3): invoices only (order confirmations and free re-deliveries refused), MPN but no
  manufacturer written, a DigiKey entry added by enrichment gets the stock but keeps its prices (the tool's own entry:
  no product link, one price for quantity 1), categories also from how the description starts
  (`description_prefixes`). PI2 acceptance met (owner's real apply 2026-12-09). See ADR 0014.
- 2026-12-09: After PI3 (owner): free re-deliveries stay refused; `IC ...` parts go to `Semiconductors->ICs`. PI3
  acceptance met (real DigiKey invoice applied, enrichment by DigiKey part number works). See ADR 0014, addendum.
- 2026-12-09: ELV invoices (PI4): lines that are no components are left out by a per-supplier skip list in the
  mapping (`skip_keywords`, default for ELV only), shown as `SKIPPED`; kits skipped as before; E1 is mostly net, E2
  gross. See ADR 0015.
- 2026-12-09: PI4 acceptance met (owner's real ELV apply: 8 parts, kits and non-parts skipped). Mouser invoices
  (PI5): MPN written, manufacturer not; Mouser's own category decides first (`supplier_categories`); plan lines show
  the document position, the summary a `skipped` column. See ADR 0016.
- 2026-12-09: PI5 acceptance met (owner's real Mouser apply: 6 parts); the owner enabled Part-DB's Mouser info
  provider (enrichment works, datasheet link included). See ADR 0016, addendum.
- 2026-12-09: PI6 acceptance met (owner used the web app on the Mac with a real Reichelt document). Deployment design
  of part-import (PI7): image built on the server from a commit, Python slim base pinned by digest, locked package
  versions, read-only, no capabilities, user 10001, secrets as files, independent of Part-DB. See ADR 0017.
- 2026-12-10: part-import rollout (PI8/PI9): gateway route deployed first (owner); the app reaches Part-DB over the
  internal network but sends its public host name, because of Part-DB's `TRUSTED_HOSTS`. See ADR 0017, addendum.
- 2026-12-10: PI9 acceptance met (owner's real import in the browser, banner seen, reboot). PI10: a Part-DB upgrade is
  checked against the web app's container too; web app upgrades go through a pull request like Part-DB's. See ADR 0017.
- 2026-12-20: Conrad order-confirmation e-mails (CO0): accepted up to Bestelleingang 2020-07-20 as layout C; 19 % VAT
  assumed; Conrad skip list and 0.00 lines skipped; vouchers as a note; `Set(s)` as ordered with "(Set)"; an article
  already in Part-DB or earlier in the run is skipped (`SKIPPED (exists)`), the invoice of the same order wins;
  private PDF copy per new part. Plan: `docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md`. See ADR 0018.
- 2026-12-20: After CO0 (owner): confirmation number `BE-<Bestellnummer>`; notes stay in the plan only; CSV route
  out of scope for the back-fill; skip list groups A, B and C (51 of 111 sample lines); the unsupported-type refusal
  stops quoting the page's first line. See ADR 0018, addendum.
- 2026-12-20: CO2 accepted (owner's real apply of an order-confirmation e-mail). The Conrad skip list applies to Conrad
  invoices too; parts already imported with such lines stay as they are. See ADR 0018, CO2 addendum.
- 2026-12-20: 2015 Conrad e-mail template (CO3/CO4): read inside layout C from word positions (`C-2015`); `€ 0,40`
  money format; `Mehrwertsteuer` only checks the 19 %; `Pack` like `Set(s)`; `1 St.` removed; the word before
  `N St.` becomes the MPN; new error for an unknown template. See ADR 0018, 2015 addendum.
- 2026-12-20: CO4 accepted (owner's real apply of the 2015 e-mail: 5 parts, 1 existing skipped). See ADR 0018.
- 2026-12-22: Conrad e-mails of 2012-2015 (CO5/CO6): items split by position (delivery rows `Auf Lager`,
  `sofort lieferbar`; unknown text read as a note), a wrapped voucher above the shipping row read with its sign, unit
  `Meter` like `Pack`, `Inhalt: 1 St.` removed, MPN beside a known manufacturer, `Linear-IC`/`Spannungsregler` ->
  ICs and `Pfostenverbinder` -> Pin headers, `Software`/`Presszange` skipped, a table running on to page 2 refused;
  footprints left for a later change; no reader for the 2008-2011 e-mails. See ADR 0018, CO6 addendum.
- 2026-12-22: CO6 accepted (owner's real applies after a backup: July 2015 and May 2014 e-mails with the CLI, the
  remaining confirmations through the web app, which now runs CO1-CO6). See ADR 0018, CO6 acceptance addendum.

## 9. Status (close-outs `docs/prompts/CLOSEOUT-2026-12-05.md` and `CLOSEOUT-2026-12-10.md`)

- Deployment plan P0-P7 done. Part-DB **v2.21.3** (digest pinned in `deploy/podman/group_vars/all.yml`) runs rootless
  and read-only at `https://<server-host>/part-db/` with the shared PostgreSQL 17. Nightly files backup at 02:45,
  restore drill, guided upgrades (`docs/fork/upgrade.md`).
- Invoice import I0-I6 done: plan/apply through the API is the routine (`docs/fork/invoice-import/routine.md`).
- P7 acceptance met (owner's browser checks, reboot and nightly backups confirmed 2026-12-07).
- part-import web app PI0-PI10 done: runs at `https://<server-host>/part-import/` (guide `docs/fork/part-import.md`).
- Conrad order-confirmation e-mails (`docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md`): CO0-CO2 done (layout C,
  ADR 0018; accepted 2026-12-20), including the 2015 template (`docs/prompts/CONRAD-CONFIRMATION-2015.md`, CO3-CO4,
  accepted 2026-12-20), and the e-mails of 2012-2015 (`docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md`, CO5-CO6,
  accepted 2026-12-22). Runs on the Mac (CLI) and in the web app (image with CO1-CO6, deployed by the owner
  2026-12-22). The 2008-2011 e-mails are not read (parts added by hand).
- Open follow-ups: see the close-out files; also footprints with a pin suffix (`SOT-23-5`) and packages that are not
  recognised (`describe.py`, CO5 Q6), and the owner's decision on the CO5 privacy finding (ADR 0018, CO6 addenda).
