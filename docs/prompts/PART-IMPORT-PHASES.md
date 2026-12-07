# Phased plan: more suppliers and the part-import web app (invoice-import phase I7)

How to use this file: open a **new Claude Code session in this repository** for each phase and say
"Read CLAUDE.md, then do phase PIn of docs/prompts/PART-IMPORT-PHASES.md". `CLAUDE.md` always applies; where this
file and `CLAUDE.md` disagree, `CLAUDE.md` wins. This plan details phase I7 of `INVOICE-IMPORT-PHASES.md`
(ADR 0006 points 8 and 9). Background: the tool in `tools/invoice-import/` (I0-I6 done) and the close-out
`CLOSEOUT-2026-12-05.md`.

Every phase ends with a **hard stop** and the end-of-phase report from `CLAUDE.md` section 6. Do not start the next
phase until the owner says "go". The supplier phases (PI2-PI5) and the web phases (PI6-PI10) are independent
tracks after PI1; the owner may reorder them or interleave them.

## Owner decisions taken before this plan (2026-12-07)

1. **Where the code lives:** in this fork (recommended by Claude, confirmed in PI0, ADR 0011). Reason: the parsers, the
   API client, the command-line tool and the web app change together, and Part-DB's upgrade check (`make upgrade`,
   `invoice-import-contract`) must test all of them against the same image. Separation is kept at the deployment
   level instead: the web app gets its **own** deploy folder, Makefile, container, unit, secrets and folder on the
   server, and shares nothing with `deploy/podman/` except this repository. If it ever needs its own repository,
   `git subtree split` can move `tools/invoice-import/` out with its history.
2. **Login:** the web app has **its own password**, like the other two apps. Single sign-on is a separate, later
   project of the owner; nothing here should block it (keep the login in one module).
3. **Name and address:** `part-import`, served at `https://<server-host>/part-import/`, listed on the gateway's
   home page. Not "invoice", because invoices also concern the tax tool and a planned further app.
4. **Suppliers:** besides Conrad, add Reichelt invoices, Mouser, DigiKey and ELV, and keep the design open for more.
   Real samples are in `local/samples/<Supplier>/` (folders `Conrad`, `DigiKey`, `ELV`, `Mouser`, `Reichelt`;
   never tracked).
5. **Mouser and DigiKey: order history first.** Where the supplier's order history still offers an export (CSV/XLSX)
   of an order, that export is the preferred input; it carries clean part numbers and prices without PDF layout
   guessing. DigiKey removes old orders from its history, so orders older than that window may exist only as PDFs:
   PI1 finds out how far back each history goes and whether a PDF parser is still needed for the older documents.
   **Replaced after PI1 (ADR 0012):** both sites export only lists of orders or invoices, without part lines, so
   Mouser and DigiKey are imported from their **invoice PDFs**.
6. **ELV kits are not recorded.** Kit lines on an ELV document are recognised and skipped: they do not become parts,
   they appear in the plan as `SKIPPED (kit)` and still count in the check of line totals against the document total.

**Changed after the PI1 survey (owner, 2026-12-07, ADR 0012):** no Reichelt invoice exists as a PDF (Reichelt sends it
on paper), so PI2 fixes the Reichelt **order-confirmation** parser instead and also reads the invoice page of Conrad
delivery-note bundles; the supplier phases run in the order Reichelt, DigiKey, ELV, Mouser (renumbered below);
Display Visions (one invoice) gets no parser for now. Findings: `docs/fork/invoice-import/survey-2026-12-07.md`.

## Ground rules for this plan

- Work on a short branch off `deploy` (`feat/part-import-piN`), PR **inside the fork** with
  `gh pr create --repo <fork-owner>/Part-DB-server --base deploy`. Never commit to `master`. Never touch upstream.
- No upstream-tracked file is edited. `git diff --stat master...HEAD` lists only fork-only paths.
- **Privacy:** no real invoice, document number, customer number, address, name or price in any tracked file, test,
  fixture, commit message or report. Real PDFs live only in `local/` and are used only for checks whose output is
  scrubbed (file numbers instead of names, digits replaced by `#`), as `make test-samples` already does.
- The command-line tool on the Mac keeps working at every step; the web app is a second way in, not a replacement.
- The web app is **its own service**: it never edits, restarts or reads the files of `part-db-web`, and Part-DB keeps
  working when the web app is stopped or broken. It talks to Part-DB only through Part-DB's REST API.
- The owner is new to some of this: explain in plain language the first time they appear: a web framework, a
  container image and a `Containerfile`, building an image, CSRF protection, a password hash, a session cookie.

| Phase | What | Runs where | Touches the server |
|---|---|---|---|
| PI0 | Decisions, ADR, layout, P7 close-out note | this repo | no |
| PI1 | Supplier survey on the real samples; sample test per supplier folder | Mac | no |
| PI2 | Reichelt order confirmations (fixes) and Conrad bundles | this repo | no |
| PI3 | DigiKey (supplier template) | this repo | no |
| PI4 | ELV (supplier template) | this repo | no |
| PI5 | Mouser (supplier template) | this repo | no |
| PI6 | Web app, local only (upload, plan, apply, login) | Mac + throw-away Part-DB | no |
| PI7 | Container image and deployment files (dry runs only) | this repo | no |
| PI8 | Gateway: route `/part-import/` and home-page entry | `<gateway-repo>` (`GATEWAY-REQUEST-PART-IMPORT.md`) | yes |
| PI9 | First deployment and verification | server | yes |
| PI10 | Upgrade safety, status, docs, close-out | this repo + server | yes (read only, then docs) |

---

## PI0: Decisions and layout (docs only)

Goal: every decision is recorded before code is written.

1. Record the end of P7: the owner's browser checks (login, private invoice PDF, upload, create/delete, search) all
   passed on 2026-12-07, the server reboot brought Part-DB back healthy, and the backup timer has produced nightly
   archives (`backup last result success`). Mark P7's acceptance as met and close-out follow-up 1 as done in
   `CLOSEOUT-2026-12-05.md` and `CLAUDE.md` section 9.
2. Confirm with the owner (multiple-choice questions, recommended option first):
   - Code location: this fork (recommended, see decision 1 above) or a separate repository.
   - **Web framework** (explain the term): a small one such as Flask (recommended: one process, one admin password,
     no database needed) or Django (familiar from the owner's other apps, but brings a database and more parts).
   - **Login**: one admin user, password set by the owner on the server and stored only as a **hash** (a one-way
     scramble of the password) in a Podman secret; signed session cookie with its own name (not Part-DB's or the tax
     tool's cookie names); a lockout delay after failed attempts. Recommended.
   - **Part-DB token for the web app**: a second API token of the existing `importer` user, used only by the web app
     (recommended: can be revoked without breaking the Mac), or a separate Part-DB user.
   - **How the web app reaches Part-DB**: directly over the internal `gateway` network as `http://part-db-web:80/`
     (recommended, no certificate needed; proven in PI6), or through `https://<server-host>/part-db/` with the gateway's
     public root certificate inside the container (the tool already supports `ca_file`).
3. Check the new paths are free and not ignored by upstream: `git ls-tree -d upstream/master deploy` and
   `git check-ignore -v deploy/part-import/x tools/invoice-import/partdb_invoice_import/web/x` (expect nothing).
4. Write `docs/fork/decisions/0011-part-import-web-app.md` (next free number) with the decisions above, the rejected
   options with reasons, and the names: container and unit `part-import-web`, secrets `part-import-partdb-token`,
   `part-import-password-hash`, `part-import-secret-key`, folder `/u01/apps/part-import` (configuration only; the app
   keeps **no data**, so there is no `/u01/data/part-import` and no backup), deploy folder `deploy/part-import/`,
   web code in `tools/invoice-import/partdb_invoice_import/web/` with its extra packages as an optional
   `[web]` dependency in `pyproject.toml`.
5. Update `CLAUDE.md`: section 2 and 7 (new fork-only path `deploy/part-import/`), section 5 (this repository now
   also owns `part-import-web`, its secrets and `/u01/apps/part-import`), section 8 (decision line). Update
   `INVOICE-IMPORT-PHASES.md` (I7 points to this plan) and `docs/prompts/README.md`.

Acceptance: ADR merged on `deploy`; `CLAUDE.md` lists the new path and the new ownership; no code yet.

---

## PI1: Supplier survey on the real samples

Goal: know what each supplier's documents look like before writing parsers, without putting real data anywhere.

1. Fix the sample test first: `tests/test_local_samples.py` looks only at the top of `INVOICE_SAMPLES_DIR`, so the
   new per-supplier folders are silently skipped today. Make it search sub-folders, report each file as
   `<Supplier> file N`, and use the folder name as the **expected supplier** (a Conrad PDF that is detected as
   another supplier fails). Folders without a parser yet are reported as "no parser", not failed.
2. Run it: existing Conrad and Reichelt samples must still pass. Report per file only: supplier folder, file number,
   detected parser, lines, warnings, pass/fail.
3. For each sample of DigiKey, ELV, Mouser and Reichelt, report (scrubbed, no content):
   - document type (invoice, order confirmation, delivery note, credit note) and language;
   - text PDF or scanned image (a scan has no text layer and cannot be parsed reliably: report, do not OCR);
   - which layout approach fits (plain text lines like Conrad layout A, or word positions like layout B);
   - currency and whether prices are net or gross, per unit or per line, and how VAT and shipping appear;
   - which identifiers each line carries: supplier part number, manufacturer part number (MPN), manufacturer,
     customs/origin data; whether lines wrap over two rows or pages;
   - lines that are not parts (shipping, small-quantity surcharge, kits, vouchers, deposits).
4. **Mouser and DigiKey order history** (decision 5): guide the owner through the export in each supplier's account
   (owner step; Claude does not log in to supplier sites). The owner saves the exports under
   `local/samples/<Supplier>/`. Survey them the same way (columns, currency, net or gross, one row per line or per
   shipment), and find out how far back each order history goes. Compare each export with the PDF of the same order
   where both exist (line count and totals only, scrubbed). Result per supplier: export reader only, or export reader
   plus a PDF parser for orders that are no longer in the history; the owner decides whether those older PDFs are
   worth a parser.
5. Supplier names: check which supplier names Part-DB's own info providers use (DigiKey, Mouser, Reichelt) so the
   import and later enrichment use the **same** supplier entry and do not create duplicates (ADR 0008 noted extra
   DigiKey supplier entries). Propose the names for `mappings/default.yaml`.
6. ELV (decision 6, kits are skipped): find out how a kit line can be recognised reliably on the samples (article
   number pattern, a word such as "Bausatz" in the description, a separate block on the document). Also check whether
   ELV sells finished modules or single components that are not kits, because those **are** recorded. If a line cannot
   be classified safely, the parser must flag it as a warning for the owner instead of guessing.
7. Write `docs/fork/invoice-import/survey-<date>.md` (no real data): one section per supplier with the findings, the
   chosen input (PDF and/or export), the proposed order of the supplier phases, and per supplier the open points.

Acceptance: survey file merged; the sample test covers every supplier folder; the owner has confirmed the order of
PI2-PI5 and the input type per supplier.

---

## Supplier template (PI2 Reichelt confirmations, PI3 DigiKey, PI4 ELV, PI5 Mouser)

Each supplier phase follows the same steps; the survey from PI1 fills in the details. Phase order is the owner's
choice from PI1 (ADR 0012). PI2 changes existing parsers rather than adding one: it uses the steps that apply
(fixes with a test per cause from the survey, synthetic fixtures for each awkward case, `make test-samples`).

1. **Parser module** `partdb_invoice_import/parsers/<supplier>.py` returning the same `dict` shape as the Conrad and
   Reichelt parsers (document header, lines, totals, warnings), with stable error codes (`<SUPPLIER>_...`) and the
   English explanations the CLI already shows. Mouser and DigiKey are read from their invoice PDFs (ADR 0012); the
   order-history exports are not used.
2. **Detection:** register it in `parsers/__init__.py` so `--supplier auto` recognises it and refuses a document it
   only half recognises. Add the supplier to the `--supplier` choices and to `mappings/default.yaml`
   (supplier name from PI1).
3. **Checks the parser must do**, like Conrad's: line totals add up to the document's net total; quantity times unit
   price equals the line total; non-part lines are separated (charges, not parts; ELV kits are skipped and reported
   as `SKIPPED (kit)` but counted in the totals check); a non-EUR document is **refused**
   with a clear message unless the owner decided otherwise in PI1 (Part-DB's base currency is EUR).
4. **Synthetic fixture** (`tests/<supplier>_fixtures.py`): a generator that draws a PDF (or writes an export file) with
   the survey's layout and made-up numbers, including the awkward cases found in PI1 (wrapped lines, page breaks,
   charges, credit notes refused).
5. **Tests:** parser tests on the fixtures; a golden CSV for stage 1; the registry test; `make test-samples` passes
   for every real file of this supplier (scrubbed output in the report).
6. **Stage 2 on the throw-away Part-DB:** `make test-partdb` extended with one document of this supplier (plan,
   apply, apply again refused, an overlapping part gets stock added, no duplicate).
7. **Real use, owner-driven:** one real document through `plan` and then `apply` on the server from the Mac, as in
   `routine.md`. Enrichment: does Part-DB's info provider for this supplier find the parts (DigiKey and Mouser need
   API keys: ask the owner; if none, note "not tested")?
8. Docs: supplier table in `tools/invoice-import/README.md`, `routine.md` notes for this supplier, CLAUDE.md
   decisions line only if a decision was taken.

Acceptance per supplier: all tests green; every real sample of the supplier passes `test-samples`; one real document
applied on the server with no duplicate parts; report scrubbed.

---

## PI6: The web app, local only

Goal: a small web app on the Mac that does what `plan` and `apply` do, with a login, tested against the throw-away
Part-DB. Nothing on the server.

1. Code in `tools/invoice-import/partdb_invoice_import/web/`, framework from PI0, installed with the `[web]` extra.
   It **reuses** the existing parsers, `importer.make_plan`, `importer.apply_plan` and the API client; it adds no
   second copy of any import logic.
2. Pages (English, plain, works on the iPad and iPhone too):
   - **Login** (one admin user; password checked against the hash; signed session cookie with its own name, `Secure`,
     `HttpOnly`, `SameSite=Lax`; a delay after failed attempts; logout).
   - **Upload**: one or more files, supplier `auto` or a fixed one, storage location (a list read from Part-DB's
     storage locations through the API, or free text), "merge same supplier part number".
   - **Plan**: the same table as `plan` prints (NEW part / ADD LOT / ADD STOCK / CONFLICT / SKIPPED), warnings, the summary
     (net totals vs document totals), and a refusal page with the error code and explanation.
   - **Apply**: only from a shown plan, with a confirm button. The app re-computes the plan just before applying and
     refuses if it differs from the one shown (someone changed Part-DB in between). Afterwards: links to the new or
     changed parts in Part-DB and to the parts filtered by the `doc:` tag, for the enrichment step.
3. Safety:
   - CSRF protection on every form (explain: it stops another web page from submitting a form here in your name).
   - Uploads only PDF (or the export types from PI1), a size limit (e.g. 20 MB per file), checked by content, not
     only by name.
   - Uploaded files are kept **only in a memory folder** (tmpfs) for the time between plan and apply, deleted after
     apply, on logout and after a timeout (e.g. 30 min). They are never written to `/u01`.
   - Logs carry no document numbers, names, prices or file names (same scrubbing as `test-samples`), never the token.
   - The app's prefix comes from configuration (`/part-import/` behind the gateway): it generates every link with
     the prefix and trusts `X-Forwarded-Proto` and `X-Forwarded-Prefix` only from the proxy, as Part-DB does.
4. Configuration only from environment variables and files mounted by the unit: Part-DB base URL, token file,
   password-hash file, secret-key file, mapping file, prefix. Nothing read from the Keychain in the web app.
5. **Health check** endpoint (`/healthz`) that answers when the app itself works, **even if Part-DB is down**
   (otherwise the container would be killed and restarted in a loop while Part-DB is being upgraded). Part-DB's state
   is shown as a banner on the pages instead.
6. Prove how the app reaches Part-DB (PI0 decision) on the throw-away Part-DB: plan and apply over the internal
   address without `X-Forwarded-Prefix`; attachments are uploaded and the links shown to the user point to the
   public `/part-db/` address. If the internal address does not work, stop and report; the fallback is the public
   address with the root certificate.
7. Tests: unit tests with the fake Part-DB (`tests/fake_partdb.py`), including login required on every page, CSRF
   refused, wrong file type refused, apply refused when the plan changed, upload deleted after apply; and the live
   test against the throw-away Part-DB driven through the web pages.
8. Run it on the Mac (bound to `127.0.0.1` only) and let the owner try it with a real document against the
   **throw-away** Part-DB.

Acceptance: tests green; the owner has used it locally; no token, password or real document data in logs, tests or
the report.

---

## PI7: Container image and deployment files (dry runs only)

Goal: everything needed to run the web app on the server exists and is rehearsed, without touching the server.

1. `deploy/part-import/Containerfile`: a small official Python base image pinned by tag **and digest**, a non-root
   user inside the image, the tool installed with `[web]`, a production web server (for example `gunicorn`, one or two
   workers), no build tools left in the final image. Explain what each line does.
2. Where the image is built: on the **server** as `<service-user>`, with temporary files on `/u01` (as the gateway's
   ADR 0006 and the tax tool do), because the Mac's processor type may differ from the server's. The build pulls
   only from the Python package index and the base image's registry. Record the built image's digest in
   `/u01/apps/part-import/DEPLOYED` like Part-DB.
3. `deploy/part-import/templates/part-import-web.container.j2` (Quadlet), following P3 and P7 of Part-DB:
   network `gateway` only (no `db`, no published port), `ReadOnly=true`, a tmpfs for uploads with a size cap,
   `DropCapability=ALL` (a Python app needs none; prove it), `NoNewPrivileges`, memory and process limits,
   `HealthCmd` on `/healthz` with `HealthOnFailure=kill`, the `/u01` mount guard used by the other app units
   (`ExecStartPre=/usr/bin/mountpoint -q /u01`, `Restart=on-failure`, `StartLimitIntervalSec=0` in `[Unit]`),
   `Wants=`/`After=` on Part-DB **not** required (independent), secrets mounted as files, no `Environment=` line with
   a secret.
4. Ansible playbooks and `deploy/part-import/Makefile` with the same verbs as Part-DB: `check`, `render`,
   `secrets` (owner step: generates the secret key on the server; asks for the admin password at a prompt **on the
   server** and stores only its hash; reads the Part-DB token from a prompt; nothing on a command line),
   `build`, `deploy`, `status`, `rollback` (previous image), `logs` (scrubbed). Inventory and real values from `local/`,
   shared with `deploy/podman` where they are the same (server, user), never copied into tracked files.
5. The mapping file: the owner's `local/invoice-import-map.yaml` (if it exists) is copied to
   `/u01/apps/part-import/mapping.yaml` by `deploy`; otherwise the tracked default is used. Mounted read-only.
6. Tests that use the **real rendered files**: render the unit and run the Quadlet generator dry run (as in
   `deploy/podman/bin/render-test.sh`); `ansible-playbook --syntax-check` and `--check`; build the image locally and
   start it read-only with fake secrets against the throw-away Part-DB (the PI6 web test, now through the container).
7. Docs: `docs/fork/part-import.md` (what runs, how to deploy, roll back, change the password, rotate the token,
   remove it completely) and the request document `docs/prompts/GATEWAY-REQUEST-PART-IMPORT.md` (already written;
   update it if anything changed).

Acceptance: `make -C deploy/part-import check` passes, including the generator dry run without warnings; the
container runs read-only with no capabilities on the Mac; no secret in any tracked or rendered file.

---

## PI8: Gateway route and home-page entry (in `<gateway-repo>`)

Owner pastes `docs/prompts/GATEWAY-REQUEST-PART-IMPORT.md` into a new session in `<gateway-repo>`. That repository's
rules apply. Order agreed with the owner: either deploy the route first (it answers 502 until the app exists, with a
`make smoke` exception like Part-DB's `PARTDB_PENDING=1`) or only after PI9 reports a healthy container.

Acceptance: as in the request document.

---

## PI9: First deployment and verification

Goal: the web app runs on the server and imports a real document.

1. Read-only first: server free space on `/u01` and the eMMC, `gateway` network present, Part-DB healthy
   (`make -C deploy/podman status`), nothing named `part-import` exists yet.
2. Owner steps, each explained: create the second API token for `importer` in Part-DB's UI; run
   `make -C deploy/part-import secrets` (prompts on the server for the token and the admin password).
3. `make -C deploy/part-import build`, then `deploy`. Verify: unit active, container healthy, read-only, no
   capabilities, memory within the limit, no published port (`22 80 443 8890` unchanged in `status`).
4. Through the gateway (after PI8): `/part-import/` redirects to the login, login works, a wrong password is delayed,
   CSRF refused without the token, the session cookie carries the prefix path, static files load under
   `/part-import/`, `/part-db/` unaffected.
5. Independence: stop `part-db-web` briefly (owner's go): the web app stays healthy and shows the banner; start it
   again: plan works. Stop `part-import-web`: Part-DB unaffected.
6. Owner: one real document through upload, plan and apply in the browser; check the parts in Part-DB; upload the
   same document again: refused as already imported.
7. Reboot (owner, optional): both apps come back by themselves.

Acceptance: each item met / not met / not verifiable here with evidence; report scrubbed.

---

## PI10: Upgrade safety, status and close-out

1. `make -C deploy/podman invoice-import-contract` also runs the web app's live test (through the container) against
   the new Part-DB image, so a Part-DB upgrade that breaks the web app is caught before it reaches the server.
   Update `docs/fork/upgrade.md`.
2. Upgrading the web app itself: `make -C deploy/part-import upgrade` rebuilds with a new pinned base image digest and
   the current code, runs the tests, deploys, and keeps the previous image for `rollback`.
3. `make -C deploy/part-import status`: unit, health, image digest, memory, tmpfs use, number of logins failed since
   start, Part-DB reachable yes/no.
4. Close-out: `CLAUDE.md` section 9, `docs/prompts/CLOSEOUT-<date>.md` with open follow-ups (for example the owner's
   single-sign-on project, more suppliers).

Acceptance: contract check covers the web app; status and upgrade documented and run once; close-out merged.
