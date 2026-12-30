# KiCad access to Part-DB over HTTP: research prompt (KH0)

**Research only. Nothing is changed in this phase**, in any repository, on the server or on any computer.
Start the session in this repository with:
"Read CLAUDE.md, then do phase KH0 of docs/prompts/KICAD-HTTP-ACCESS.md."

## The question

KiCad reads parts from Part-DB's KiCad API at `https://<server-host>/part-db/en/kicad-api/`. The gateway's Caddy serves
this with a certificate from a private authority, which KiCad rejects. On the Windows PC it works after importing
a certificate. The owner expects that import to be short-lived, and harder to do on the MacBook.

Can this one API be offered over plain `http://` instead, what would that expose, and is it worth it?
The server is in a private home network and is not reachable from the internet. The owner knows that the API token
would then travel in plain text, and wants the impact assessed **before** deciding.

## Rules for this phase

- `CLAUDE.md` applies in full: privacy tokens, scrubbed output, plain language for a reader with little Linux experience.
- Allowed: reading files, reading documentation on the web, read-only commands on the server as `<service-user>`,
  and unauthenticated `GET`/`HEAD` requests with `curl` to `<server-host>`.
- Not allowed: editing, creating or committing files; deploys; restarts or reloads; `sudo`; changing trust stores, KiCad
  settings, firewall or router; creating, changing or using API tokens.
- Do not open `local/*.kicad_httplib`: it holds a real token. Never print a token or a private key. Do not read Caddy's
  private keys (`*.key`); certificates (`*.crt`) may be read.
- `<gateway-repo>` owns the Caddy configuration. Ask the owner for the path of its checkout, and only read there.
- If a check needs a change, a token, or a computer you are not running on, do not do it. Give the owner the exact
  command, say what it does and what normal output looks like, and list the point as "not verified".
- Mark every finding as **verified** (with file and line, command or link) or **assumed**.

## Starting points (from a first look on 2026-12-30; check them, do not take them as given)

1. Upstream documents this case in `docs/usage/eda_integration.md` (note "HTTPS with Self-Signed Certificates"). It
   names three ways out: HTTP on a local network, a publicly trusted certificate, or adding the certificate to the
   computer's trust store.
2. With default settings, Caddy's private authority has three levels: a **root** certificate valid for about 10 years,
   an **intermediate** for 7 days, and the **server certificate** for about 12 hours. Only the root is worth importing.
   If the intermediate or server certificate was imported on Windows, that explains "short-lived", and importing the
   root could solve the problem without HTTP.
3. `ApiTokenAuthenticator` is registered on the `main` firewall in `config/packages/security.yaml`, which has no path
   restriction. So a token read from the network probably works for **all of Part-DB**, not just the KiCad API,
   within the token's scope and its user's permissions.
4. `KiCadHelper.php` builds "Part-DB URL" and datasheet links as absolute addresses from the current request. Over HTTP
   they may become `http://` links, and KiCad may store them in schematics.
5. `REDIRECT_TO_HTTPS` is off by default in Part-DB; the redirect from HTTP to HTTPS most likely comes from Caddy.
6. The November inventory shows Caddy already listening on ports 80 and 443.

## What to find out

### 1. The certificate problem itself
- Which certificates does `<server-host>` present, who issued them, and how long are they valid? Are lifetimes changed in
  the gateway's Caddy configuration? When does the root expire?
- Is Caddy's data folder persistent and backed up? If it were lost, Caddy would create a new root and every computer
  would need a new import.
- Which certificate was imported on Windows, and into which store? (Command for the owner.)
- How does KiCad check certificates on macOS and on Windows, in the KiCad version the owner uses (ask)? Look in KiCad's
  source (`common/kicad_curl/`), its documentation and issue tracker. Does KiCad on macOS use the Keychain, a bundle
  file of its own, or an environment variable? **This decides whether the root import works on the MacBook.** If a
  bundle inside the app is used, does a KiCad update overwrite it?

### 2. Is HTTP technically possible?
- What does Caddy do today with `http://<server-host>/part-db/en/kicad-api/v1/`? Does it send HSTS?
- How would Caddy serve only this path over HTTP and keep redirecting everything else to HTTPS? Compare port 80 with a
  separate port. Check how an explicit `http://` site interacts with Caddy's automatic redirects. Show the configuration
  as a **sketch in the report only**.
- Which exact path pattern covers what KiCad calls (`/v1/`, `categories.json`, `parts/category/*.json`, `parts/*.json`)
  and nothing more? Can it be limited to `GET`/`HEAD` and to the home network's addresses? Does Caddy, behind rootless
  Podman, see the real client address?
- Does Part-DB work correctly behind it: `X-Forwarded-Proto`, `X-Forwarded-Prefix`, `TRUSTED_HOSTS`, `DEFAULT_URI`, cookies,
  and the links from starting point 4?
- Does KiCad accept an `http://` `root_url`? Any warning, or a planned removal?

### 3. Impact
- **Who could read the token?** Consider home Wi-Fi, wired network, guests and guest network, smart-home devices, a
  compromised computer, the MacBook in other networks, and VPN access. Say how realistic each is.
- **What could they do with it?** For each token scope (read-only, edit, admin, full), what is reachable over the
  existing HTTPS address: parts, prices, suppliers, attachments? In particular: can a read-only token download the
  **private invoice PDFs**, which hold name and address? Base this on the code and the permissions.
- **How far can that be reduced?** Consider a separate Part-DB user for KiCad with only the permissions the KiCad API needs
  (list them from `KiCadApiController.php` and `KiCadHelper.php`), a read-only token, an expiry date, and one token
  per computer.
- Do the `access_control` rules cover the KiCad API at its real address with the language prefix (`/en/kicad-api`)?
  The rule is written as `^/kicad-api`. If it does not match, which checks remain?
- Can someone on the network change the answers, for example datasheet links or part data?
- What happens to browser logins? Confirm that no password, session cookie or other app would use HTTP.
- Do Caddy or Part-DB write the `Authorization` header to a log?
- What must be maintained: gateway tests, Part-DB upgrades, future apps, single sign-on?

### 4. Compare the options
| | Option |
|---|---|
| A | HTTPS as today; import Caddy's **root** certificate on the MacBook and Windows PC |
| B | HTTP for the KiCad API path only, on port 80 |
| C | HTTP for the KiCad API path only, on a separate port |
| D | HTTP for all of Part-DB (for comparison: also exposes passwords and sessions) |
| E | HTTPS with a publicly trusted certificate (own domain, DNS challenge; server stays private) |

For each: does it work on both computers, effort now, upkeep, what is exposed, which repository changes, how to undo it.
Add another option only if it is clearly better.

## Report

Give the report in the session, with tokens instead of real names. Do not save it to a file unless the owner asks.

1. **Answer in five sentences or fewer**: is HTTP possible, what does it expose, what do you recommend and why.
2. The comparison table.
3. Impact: worst realistic case with the current setup and with a restricted KiCad user.
4. Findings for sections 1 to 3, each verified or assumed, with evidence.
5. What the owner must check or decide, with exact commands.
6. If the owner chose HTTP: which steps would follow, in which repository, how to test and how to undo them. Outline only.

Recommend what the evidence supports, even if that is not HTTP. Then **stop** and wait for the owner's decision.
