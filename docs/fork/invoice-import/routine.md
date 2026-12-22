# Routine: import supplier documents into Part-DB

A checklist for each batch of Conrad invoices, Reichelt order confirmations, DigiKey, ELV or Mouser invoices, and
for the one-off back-fill of Conrad order-confirmation e-mails (section at the end). Commands run from the repository
root on the Mac; the screens are those of `https://<server-host>/part-db/`. Background and options:
[`tools/invoice-import/README.md`](../../../tools/invoice-import/README.md).

There are two routes. The **API route** (`plan` and `apply`, the default since phase I6) adds stock to parts you
already have and attaches the invoice to each part. The **CSV route** (fallback, at the end) creates new parts only.
Keep real documents and the CSVs made from them in `local/` (never committed), for example `local/invoices/`.

## Once

- [ ] The tool is installed: `make -C tools/invoice-import venv` (creates the tool's private Python folder; normal
      output ends with `Successfully installed ...`).
- [ ] Reichelt provider set up: **Tools -> Info providers**, Reichelt, **Settings**: enabled, and **include VAT
      off**. The tool writes net prices; with VAT on, the provider's prices are 19 % higher than the imported ones.
- [ ] Nothing to create by hand: categories, footprints, suppliers (`Conrad`, `Reichelt`, `DigiKey`, `ELV`, `Mouser`), storage
      locations and the attachment type `Invoice` are created by the tool when missing, with the names from its
      mapping (ADR 0007). Keep the supplier names `Conrad`, `Reichelt` and `DigiKey` exactly: the import and the info
      providers find them by name (`DigiKey` without a hyphen, as Part-DB's DigiKey provider writes it).
- [ ] **A Part-DB user `importer`** for the API route (its own user, so its token can only do what an editor can,
      and its changes are visible as its own in the event log):
  1. As admin: **System -> Users**, create a new user. **Username** `importer`; **Group** `users` (upstream's
     built-in group with the "Editor" rights: parts, stock, categories, locations, footprints, suppliers,
     attachment types; no import, no user administration); a long password in **New password** and its
     confirmation; untick **User needs to change password**. Tab **Permissions**, section **API**: **Access API**
     and **Manage API tokens** = Allow. Save. (Proven by the contract check: these rights are enough.)
     If the group `users` was renamed or changed on the server, tell Claude before going on.
  2. Log out, log in as `importer` (a private browser window is easiest). Menu at the top right: **User settings**,
     section **API tokens**, **Create new API token**: a name (for example `invoice-import Mac`), access level
     **Edit**, the expiry date as offered (one year; put a reminder in your calendar). Create. The token is shown
     **once**: copy it.
  3. On the Mac, store it in the Keychain without it appearing on screen or in the shell history:

         security add-generic-password -s partdb-invoice-import -a importer -w

     What it does: asks twice for a password; paste the token both times. Normal output: nothing. If the item
     exists already (a renewed token), add `-U` to replace it.
  4. Create `local/invoice-import.toml` (never committed) with Part-DB's address as in the browser:

         base_url = "https://<server-host>/part-db/"
         ca_file = "local/caddy-root.pem"
         [token]
         keychain_service = "partdb-invoice-import"
         keychain_account = "importer"

     `ca_file` (above `[token]`, or TOML counts it as part of that section): the gateway's Caddy signs the server's
     certificate with its own small certificate authority. The Mac trusts it (its root certificate is in the
     Keychain), but the tool's Python only knows the public authorities. Export the root certificate once, from the
     repository root:

         security find-certificate -a -c "Caddy Local Authority" -p > local/caddy-root.pem

     What it does: copies the public root certificate(s) named "Caddy Local Authority ..." from the Keychain into a
     file (nothing secret). Normal output: nothing; the file starts with `-----BEGIN CERTIFICATE-----`. Without it
     the tool stops with `CERTIFICATE_VERIFY_FAILED`. If the gateway ever creates a new Caddy root, export it again.

  5. Check: `tools/invoice-import/.venv/bin/partdb-invoice-import plan local/invoices/<a document>.pdf` prints a
     plan and `Dry run: nothing was written.` (macOS may ask once whether `security` may read the item: Allow).
     `HTTP 401` means the token is wrong or expired; `HTTP 403`, the permissions above are missing.

## Each batch

1. **Back up.** `make -C deploy/podman backup-now`
   What it does: runs the gateway's database dump now. Normal output ends with a list of the newest `partdb-....dump`
   files; the newest one has the current time (UTC). Note its name: it is your way back (see "Undo"). If it fails,
   stop here and look at `make -C deploy/podman status`.

2. **Plan (dry run).**

   ```sh
   tools/invoice-import/.venv/bin/partdb-invoice-import plan local/invoices/<file>.pdf --location "<shelf>-><box>"
   ```

   What it does: reads the PDF(s), asks Part-DB (read only) which parts exist already, and prints per line what
   `apply` would do: `NEW part`, `ADD STOCK to lot #n of part #m`, `ADD LOT to part #m`, or `CONFLICT`, with the old
   and new price, and what would be created. Nothing is written. Check it against the paper document.
   - `ALREADY APPLIED`: this document is in Part-DB already (also when it came in through the CSV route). Do not
     apply it again.
   - `CONFLICT`: several parts have this supplier part number. Merge or correct them in Part-DB first.
   - `(price kept)`: a DigiKey line matched a part whose DigiKey entry came from enrichment (it has a product link
     and DigiKey's price breaks). The stock goes to that part; its DigiKey prices are not changed (ADR 0014).
   - `REFUSED ...`: a PDF could not be read (the reason is named); nothing was planned. DigiKey order confirmations
     and free re-deliveries ("THIS IS A CORRECTION", no payment due) are refused on purpose: their parts are on
     another invoice. Import that invoice instead. Conrad order-confirmation e-mails: see the last section.
   - `SKIPPED (exists: part #n)`: Conrad order-confirmation e-mails only. That article is in Part-DB already; nothing
     about that part changes.
   - `WARNING ...`: the totals of a document do not add up. Compare with the paper document first.
   - `SKIPPED (kit)` / `SKIPPED (not a part: <word>)`: an ELV kit, or a line on the supplier's skip list (power
     supply, home-automation device, ...). It is not imported. If a real component was skipped, take its word out of
     the list in `local/invoice-import-map.yaml` (README, "Skipped lines") and plan again. An ELV invoice of kits
     only plans nothing.
   - `NOTE: ...`: for information only, no action needed (a rounding cent, the 2020 VAT rate, an English Reichelt
     confirmation, only the invoice page of a Conrad delivery-note bundle was read, DigiKey shipping costs, a DigiKey
     line with nothing shipped, an ELV bonus credit, freight or packaging, an ELV line not delivered, Mouser handling, freight or tariff,
     a Mouser line with a pending quantity).

3. **Apply.** The same command with `apply` instead of `plan`. It shows the plan again and asks; type `yes`.
   Normal output: one line per document line (`created part #..`, `part #.. +N pcs`), `private copy of the PDF
   attached to N part(s)` and `Done: N part(s) written.` New parts are marked "Needs review".
   - `STOPPED: Part-DB answered ...`: part of the plan may be written. Run the same `apply` again with `--force`: lines
     already written show as `DONE before` and are skipped, the rest is applied. Check the stock of the line where it
     stopped.
   - Without `--location` the stock has no place; set it later in Part-DB ("Change location").

4. **Find the batch.** Open one imported part and click its tag `doc:<number>`, or go to
   `https://<server-host>/part-db/en/parts/by_tag/doc:<number>`. This list is where the next steps start.

   **Actions on a list:** the action bar is hidden until you select parts. Tick the box in the header row (left of
   **Name**) to select all, or tick single rows. A bar appears above the table ("N parts selected", a drop-down
   list of actions and **Submit**). The list shows only a few actions at a time: scroll, or click into it and type
   part of the name (for example `bulk`). A greyed-out action means your user lacks that permission.
   - CSV route: forgot "Mark all imported parts as Needs review"? Select all, action **Set Needs Review Status**.

5. **Enrich.** Two kinds of information, kept apart (ADR 0008): what you **bought** (supplier, article number,
   price paid, amount, location) comes from the invoice and stays as imported; what the part **is** (manufacturer,
   MPN, datasheet, picture, parameters) may come from any info provider.

   In the batch list, select the parts, action **Bulk Info Provider Import**. In step 1 set up two search rows
   (**Add Mapping** for the second; a lower number is tried first, the next only if nothing is found):

   | Priority | Search field | Provider |
   |---|---|---|
   | 1 | **Supplier: Reichelt (SPN)** (Reichelt batches only) | Reichelt |
   | 1 | **Supplier: DigiKey (SPN)** (DigiKey batches only; DigiKey invoices before 2018 carry no MPN) | DigiKey |
   | 2 | **Manufacturer Part Number (MPN)** | DigiKey |

   In step 2, for each part found: **Update part**, review, **Save** (twice, as the page says), then **Complete**.
   Applying the Reichelt result gives the part its MPN; then click **Research All Pending Parts**, so the parts not
   found yet are searched again by MPN, at DigiKey too.
   - A DigiKey result **adds DigiKey as a second supplier** with DigiKey's price. Keep it (owner's choice, ADR 0008:
     a reference for reordering). The Reichelt entry and your purchase are not changed.
   - The providers fill manufacturer, MPN, picture, datasheet and parameters; Reichelt fills **no** category or
     footprint.
   - Not found (in I4, 3 of 4 Reichelt articles): open the part's **Update part** page. It starts with the part's
     **name** as keyword; replace it with the Reichelt article number, or a shorter form of it (without the value
     part, for example), or an MPN you know.
   - A red "Transport error" means the server cannot reach the internet: see
     `docs/prompts/GATEWAY-REQUEST-PART-DB.md`, part C.
   - Conrad: no Conrad provider (it needs a business API key); use the MPN row with DigiKey once a part has an MPN.
   - Mouser: Mouser invoices carry the MPN, so the DigiKey row (search by MPN) finds most parts. Part-DB also has a
     Mouser provider; it needs a Mouser API key and is not set up (not part of PI5). A Mouser result would add a
     second Mouser entry with Mouser's price breaks, like DigiKey's (ADR 0008).
   - ELV: no ELV provider in Part-DB. ELV invoices carry no MPN; enrich by hand (the part's **Update part** page with
     a manufacturer part number you know) or leave the part as imported.

6. **Review.** For each part: name, category (`Unsorted` means the tool did not know the type: use the action
   **Change category** in the list), footprint, amount, location and price against the document. The notes show the
   document and any parser warning. When a part is right, clear the flag: action **Unset Needs Review Status**.

## Conrad order-confirmation e-mails before July 2020 (back-fill, ADR 0018)

Until July 2020 Conrad sent no PDF invoice, only an e-mail "Ihre Bestelleingangsbestätigung Nr. ...". The tool reads
these e-mails for orders **up to and including 2020-07-20**. A one-off job: do it once, in this order.

1. **Save each e-mail as PDF.** In Apple Mail select the message, menu **File -> Export as PDF...**, save it into a
   folder under `local/` (for example `local/invoices/conrad-orders/`). Keep the name Mail suggests. Normal result:
   a PDF of two or more pages (the e-mail, then Conrad's terms). Do not print to PDF from the browser or edit it.
2. **Import the Conrad invoices first** (the usual batch above), then the e-mails. An e-mail never adds stock to a
   part that exists, so parts that came in through an invoice are skipped automatically.
3. **Back up** (step 1 above), then **plan** the e-mails, for example a year at a time:

   ```sh
   tools/invoice-import/.venv/bin/partdb-invoice-import plan local/invoices/conrad-orders/*.pdf --location "<shelf>-><box>"
   ```

   What it shows besides the usual: the document number `BE-<order number>`; `NOTE: MwSt.-Satz 19 % angenommen`
   (the e-mail names no rate, so the net price assumes 19 %; prices from these e-mails are indicative, and a voucher
   is shown as a note only); and per line
   - `NEW part`: created, with stock, the price and a private copy of the e-mail as PDF;
   - `SKIPPED (exists: part #n)`: the article is in Part-DB already (bought again later, or added by hand). Nothing
     changes on that part. If you want the old purchase counted, correct the stock by hand afterwards;
   - `SKIPPED (exists: created in this run by BE-... line n)`: the same article in an older e-mail of this run; the
     older one created the part, this one adds nothing;
   - `SKIPPED (free)`: a free item (total 0.00);
   - `SKIPPED (not a part: <word>)`: on the `Conrad` skip list (ink, smoke detectors, tools, test
     leads, batteries, ...). To import such a line after all, copy that list into `local/invoice-import-map.yaml`
     without the word (README, "Skipped lines").
4. **Refused** (nothing of the batch is planned; leave the named file out and plan again):
   - `CONRAD_CONFIRMATION_HAS_INVOICE`: the batch holds the e-mail **and** the Conrad invoice of the same order. The
     invoice wins (it shows what was delivered and billed). Leave the e-mail out.
   - `CONRAD_CONFIRMATION_AFTER_CUTOFF`: an order after 2020-07-20. Conrad sent a PDF invoice for it: import that.
   - `CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN`: an order e-mail in a template the tool does not know (all known ones,
     2012 to 2020, are read). Keep the file; Claude can teach the reader its template.
   - `CONRAD_LINE_UNREADABLE` with "läuft auf der nächsten Seite weiter": the order table of the e-mail continues on a
     second page, which the tool does not read. Keep the file and tell Claude. Other `CONRAD_LINE_UNREADABLE`
     messages name the row that could not be read (an unknown unit or totals row, for example).
   - The e-mails of 2008 to 2011 (order receipts "Zugangsbestätigung", dispatch notices "Ausgangsbestätigung") are not
     read (owner, CO5): add the few wanted parts by hand.
   - An e-mail whose invoice was imported in an earlier batch is **not** refused (Part-DB does not know order
     numbers), but all its lines then show `SKIPPED (exists: ...)`, so applying it changes nothing.
5. **Apply** as in step 3 above, then find, enrich and review the new parts as usual (steps 4-6). The parts'
   comment says "order confirmation".
   For a template the tool learnt recently (2012-2015, CO6), apply **one** e-mail first, check its parts in Part-DB
   (name, MPN, description, category, stock, price, attachment), then apply the rest. A `NOTE: Lieferzeile nicht
   erkannt: ...` in the plan means a delivery text the tool has not seen before; the line itself is read.

Do not use the CSV route for these e-mails: it cannot see Part-DB, so it would create parts you already have.

## Fallback: the CSV route

When the API route cannot be used (no token at hand, Part-DB's API changed after an upgrade). It always creates
**new** parts: a part bought before becomes a second part, and a document imported twice gives every part twice.
Needs an admin login (upstream reserves "Import parts" for admins). Instead of steps 2 and 3 above:

1. **Make the CSV.**

   ```sh
   tools/invoice-import/.venv/bin/partdb-invoice-import csv local/invoices/<file>.pdf \
       --location "<shelf>-><box>" --out local/import.csv
   ```

   Normal output: a table with one line per document and `N row(s) written to local/import.csv`. `REFUSED ...`:
   no CSV was written (the reason is named). `WARNINGS ...`: the CSV is written, but the totals of a document do not
   add up. `local/import.csv exists`: choose another `--out` or add `--force`.

2. **Import.** **Tools -> Import parts**: choose `local/import.csv`, format `auto`, **CSV separator** `;`,
   **Path delimiter** `->`, tick **Create unknown data structures**, **Mark all imported parts as "Needs review"**
   and **Abort on invalid data**, then **Import**. An error stops the whole file (nothing imported).
   **Import every document only once.** The parts get no copy of the invoice.

## Undo an import

- **Some or all parts of one batch:** open the batch list (step 4), select the parts, action **Delete**, confirm.
  For parts that existed before (`ADD STOCK`, `ADD LOT`), do not delete the part: open it and take the document's
  lot or amount back (the lot's description or comment says `doc:<number>`), remove the tag and the attachment.
  Categories, footprints, suppliers and locations the import created stay (empty); delete them under **Edit** if
  unwanted.
- **Everything since the backup** (only if many things went wrong): restore the dump from step 1 with the gateway's
  `make pg-restore DB=partdb DUMP=<name>` in the gateway repository. This puts the **whole** Part-DB back to the time
  of the dump: every change made since then by anyone is lost. Stop Part-DB first (`make -C deploy/podman stop`)
  and start it afterwards (`make -C deploy/podman start`).

## Findings from the first real run (phase I4, 2026-12-02)

- Backup, CSV and import worked for one Conrad invoice and two Reichelt order confirmations, without errors.
- The import option "Mark all imported parts as Needs review" is easy to miss: the action in step 4 sets it afterwards.
- The action bar of a part list is hidden until parts are selected, and the action list scrolls (step 4).
- **No container could reach the internet** after the last boot of the server (gateway request part C, repaired
  by the gateway). Every provider search failed with "Transport error" until then.
- Reichelt bulk search by article number: **1 of 4** found. One article number with a space was found, so a space
  alone is not the cause (I1 had suspected it). The provider puts the number into Reichelt's address unencoded; the
  cause of the misses is not proven (Reichelt refuses scripted test searches, so it could not be checked from the
  Mac). Searching by hand with the article number works for some.
- Categories: the jumper wires had no known type; the tool now maps words of the description too
  (`description_keywords`, ADR 0008). On the four sample PDFs `Unsorted` went from 8 of 19 rows to 5.
- DigiKey works after setting up a **Production** app with the Product Information API and connecting OAuth.
- Not checked: whether the Reichelt provider's price equals the imported net price ("include VAT" off).

## Findings from the first API run (phase I6, 2026-12-04)

- Python on the Mac did not trust the server's certificate (`CERTIFICATE_VERIFY_FAILED`): the gateway's Caddy signs
  it with its own local authority, which only the Mac's Keychain trusts. Fixed with `ca_file` ("Once", step 4).
- `plan` over all four sample PDFs: the three documents imported through CSV in I4 showed `ALREADY APPLIED` with
  every line `DONE before`, so no duplicates; the new Conrad invoice showed 4 `NEW part` lines (none of its articles
  had been bought before).
- `apply` of that one invoice: 4 parts created, a private copy of the PDF attached to each, the missing storage
  location and the attachment type `Invoice` created.
- `plan` listed categories to create for lines that were already done; fixed (only new or repaired parts count).
