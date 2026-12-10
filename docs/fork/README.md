# This fork of Part-DB

This repository is a personal **deployment fork** of [Part-DB](https://github.com/Part-DB/Part-DB-server). It does not
change Part-DB's code. It adds only the files needed to run the official Part-DB image on a small home server:

- as a **rootless Podman container** (a container run by an ordinary Linux user, without root rights on the host),
- started and supervised by a **Quadlet** (a small text file that Podman turns into a normal systemd service),
- with the **shared PostgreSQL** database server that already runs there,
- behind the existing reverse proxy (the web server that receives all browser traffic and forwards it to the apps),
- served at `https://<server-host>/part-db/`.

The rules for working in this repository are in [`CLAUDE.md`](../../CLAUDE.md). The plan is in
[`docs/prompts/PART-DB-PODMAN-PHASES.md`](../prompts/PART-DB-PODMAN-PHASES.md).

## Where things are

| Path | What it is |
|---|---|
| `CLAUDE.md` | Ground rules (privacy, upstream compatibility, branches). |
| `docs/prompts/` | The phased plan and requests to other repositories. |
| `docs/fork/` | This guide, [deployment](deployment.md) (with backups and hardening), [upgrades](upgrade.md), [upstream sync](upstream-sync.md), [fork changes](FORK_CHANGES.md), [decisions](decisions/). |
| `deploy/podman/` | `Makefile`, Ansible playbooks, the Quadlet template, helper scripts in `bin/` ([guide](deployment.md)). |
| `deploy/part-import/` | Deployment of the part-import web app ([guide](part-import.md)). |
| `tools/invoice-import/` | Tool that turns supplier PDFs into Part-DB parts (from phase I2 on; see below). The web app's code is in `partdb_invoice_import/web/`. |
| `local/` | **Your real values. Never committed.** Exists only on your Mac. `local/invoices/` holds real supplier PDFs for manual checks. |

## Importing parts from supplier PDFs

The parsers of the earlier parts app read Conrad invoices and Reichelt order confirmations. They are being moved into
this fork as a small Python tool in `tools/invoice-import/` that runs on your Mac, not on the server. Stage 1 turns a
PDF into a CSV file for Part-DB's "Tools -> Import parts" screen; stage 2 writes through Part-DB's API, adds stock
to parts you already have and attaches the invoice PDF. Real invoices go into `local/invoices/` only (never committed;
the `/local/` line in `.git/info/exclude` already covers it). Plan:
[`docs/prompts/INVOICE-IMPORT-PHASES.md`](../prompts/INVOICE-IMPORT-PHASES.md), decision:
[ADR 0006](decisions/0006-invoice-import.md).

Stage 1 works now. Once (creates the tool's private Python folder): `make -C tools/invoice-import venv`. Then:

```sh
tools/invoice-import/.venv/bin/partdb-invoice-import csv local/invoices/*.pdf --location "Shelf->Box 3" --out local/import.csv
```

and import `local/import.csv` in Part-DB under **Tools -> Import parts**. **Import every document only once:** the
CSV import always creates new parts, so a second import (or a part bought again) gives duplicates. Details, options
and the import settings: [`tools/invoice-import/README.md`](../../tools/invoice-import/README.md).
Stage 2 (`plan` and `apply`, phase I5) writes through Part-DB's API instead: a part bought again gets more stock, not
a duplicate, and each part gets a private copy of the invoice. It is tested against a local copy of Part-DB; its
first use on the server is phase I6.

The whole routine as a checklist (backup, CSV, import, enrichment, review, undo):
[`invoice-import/routine.md`](invoice-import/routine.md).

The same import in the browser, from any device: the web app at `https://<server-host>/part-import/`
([guide](part-import.md)).

## Tokens: why the docs say `<server-host>` instead of a real name

The fork is public. So tracked files never contain real host names, addresses, user names or account names. They use
**tokens** instead:

| Token | Meaning | Example value used in docs |
|---|---|---|
| `<server-host>` | DNS name of the home server | `server.example.internal` |
| `<server-ip>` | its LAN address | `192.0.2.10` |
| `<service-user>` | the Linux user that runs all containers | `svc-apps` |
| `<admin-user>` | your sudo-capable login | `example-admin` |
| `<fork-owner>` | GitHub account that owns this fork | `example-owner` |
| `<gateway-repo>` | the repository that owns the reverse proxy and PostgreSQL | `home-gateway` |
| `<old-app-repo>` | the earlier self-written parts app (being retired) | `parts-db` |
| `<backup-target>` | the offsite backup target (NAS) | `nas.example.internal` |

The real values live only in `local/tokens.env`. Scripts read them from there when they run.

## First-time setup on a new clone

Run these from the repository root (the folder that contains `CLAUDE.md`).

1. **Fetch-only upstream remote.** A "remote" is a named address of another copy of the repository.
   ```sh
   git remote add upstream https://github.com/Part-DB/Part-DB-server.git   # what this does: lets you fetch upstream
   git remote set-url --push upstream DISABLED                              # makes any push to upstream fail
   git config remote.origin.gh-resolved base                                # makes gh use the fork, not upstream
   ```
   With a current `gh` (2.21 or newer) the last line can be `gh repo set-default <fork-owner>/Part-DB-server` instead.
   Check: `git remote -v` shows `upstream ... DISABLED (push)`.

2. **Keep `local/` out of git.** It is excluded in `.git/info/exclude`, a per-clone ignore list that is never committed
   (so upstream's `.gitignore` stays untouched):
   ```sh
   mkdir -p local && chmod 700 local                                # private folder for real values
   printf '/local/\n' >> .git/info/exclude                         # tell git to ignore it in this clone
   git check-ignore -v local/tokens.env                            # proves it: prints ".git/info/exclude:...:/local/"
   ```

3. **Your real values.** Copy the example and edit the copy in a text editor (never paste the values into a chat):
   ```sh
   cp docs/fork/tokens.env.example local/tokens.env
   chmod 600 local/tokens.env
   open -e local/tokens.env        # opens it in TextEdit; replace each example value, save
   ```
   If a real value is a common word that the docs use anyway, leave it empty; its check is then off.
   How values are matched (upper/lower case ignored):
   - single names (user names, repository names) only as a **whole word**: `name` is found in `/home/name/` and
     `name@host`, but not inside an unrelated longer word such as a class name;
   - host names, addresses and e-mail addresses anywhere; host names also by their first part
     (`server` in `server.example.internal`), as a whole word.

4. **Install the guards** (needs `gitleaks`: `brew install gitleaks`):
   ```sh
   make -C deploy/podman hooks
   ```
   Normal output: `installed pre-commit` and `installed commit-msg`. The hooks are copies, so run this again whenever
   `deploy/podman/bin/pre-commit` changes (the old copies are kept next to them as `.bak.<date>`). From now on every `git commit` is checked:
   - `gitleaks` looks for anything that resembles a password, token or key;
   - the token check refuses any added line, or commit message line, containing a value from `local/tokens.env`,
     the GitHub account of `origin`, or your git e-mail address and name. It shows the file and line, never the value.

   If a commit is refused: open the file at the line shown, replace the real value with its token, `git add` it and
   commit again. **Never** use `git commit --no-verify` to get past it.

5. **Check the fork's files** at any time: `make -C deploy/podman token-scan`. It checks every file the fork
   changed since its branch point with upstream (the fork's own files), not upstream's code: upstream's files are
   public, contain other people's names and e-mail addresses, and the fork never edits them. Files that upstream
   changed after the last sync (brought in by `git fetch upstream`) are not the fork's and are skipped too. Normal output: `scan-tracked: OK, no real value found in tracked files.`
   While finishing an upstream merge, files taken unchanged from upstream are skipped by the commit check too.

## Branches in one paragraph

`master` is an exact copy of upstream's `master` and only ever moves forward to follow it. `deploy` is the fork's
own branch (the default branch on GitHub): `master` plus the fork's files. New work goes on a short branch off
`deploy` and comes back through a pull request **inside the fork**. Never open anything against upstream. How to take
in new upstream versions: [upstream-sync.md](upstream-sync.md).

## Tool versions on the Mac

Use the native Apple-silicon builds of `gh` and `gitleaks` from Homebrew in `/opt/homebrew/bin` (`gh` 2.21 or newer).
Older Intel copies in `/usr/local/bin` run under Rosetta and cannot start Apple's `git`
(`xcrun: error: unable to load libxcrun`): `gh pr create` then fails, and `gitleaks git --staged` silently scans
nothing and reports "no leaks found". The pre-commit hook therefore always pipes the staged lines into
`gitleaks stdin`, which works with either build. Check with `which gh gitleaks` in a new terminal window:
both should be under `/opt/homebrew/bin`.
