# Routine: import supplier documents into Part-DB (CSV route)

A checklist for each batch of Conrad invoices or Reichelt order confirmations. Commands run from the repository
root on the Mac; the screens are those of `https://<server-host>/part-db/`. Background and options:
[`tools/invoice-import/README.md`](../../../tools/invoice-import/README.md).

Keep real documents and the CSVs made from them in `local/` (never committed), for example `local/invoices/`.

## Once

- [ ] The tool is installed: `make -C tools/invoice-import venv` (creates the tool's private Python folder; normal
      output ends with `Successfully installed ...`).
- [ ] Reichelt provider set up: **Tools -> Info providers**, Reichelt, **Settings**: enabled, and **include VAT
      off**. The CSV carries net prices; with VAT on, the provider's prices are 19 % higher than the imported ones.
- [ ] Nothing to create by hand: categories, footprints, suppliers (`Conrad`, `Reichelt`) and storage locations are
      created by the import ("Create unknown data structures"), with the names from the tool's mapping (ADR 0007).
      Keep the supplier names `Conrad` and `Reichelt` exactly: the bulk info-provider import finds them by name.

## Each batch

1. **Back up.** `make -C deploy/podman backup-now`
   What it does: runs the gateway's database dump now. Normal output ends with a list of the newest `partdb-....dump`
   files; the newest one has the current time (UTC). Note its name: it is your way back (see "Undo"). If it fails,
   stop here and look at `make -C deploy/podman status`.

2. **Make the CSV.**

   ```sh
   tools/invoice-import/.venv/bin/partdb-invoice-import csv local/invoices/<file>.pdf \
       --location "<shelf>-><box>" --out local/import.csv
   ```

   What it does: reads the PDF(s) and writes one row per document line. Normal output: a table with one line per
   document and `N row(s) written to local/import.csv`.
   - `REFUSED ...`: no CSV was written. The message names the file and the reason (for example a credit note).
   - `WARNINGS ...`: the CSV is written, but the totals of a document do not add up. Compare with the paper
     document before importing, or import and correct the parts named in the warning.
   - `local/import.csv exists`: an earlier CSV is still there; choose another `--out` or add `--force`.
   - Leave out `--location` if the parts have no place yet; it can be set later ("Change location").

3. **Import.** **Tools -> Import parts**: choose `local/import.csv`, format `auto`, **CSV separator** `;`,
   **Path delimiter** `->`, tick **Create unknown data structures**, **Mark all imported parts as "Needs review"**
   and **Abort on invalid data**, then **Import**. Normal result: a list of the imported parts. An error stops the
   whole file (nothing imported), so fixing it and importing again is safe.
   **Import every document only once**: a second import creates every part a second time.

4. **Find the batch.** Open one imported part and click its tag `doc:<number>`, or go to
   `https://<server-host>/part-db/en/parts/by_tag/doc:<number>`. This list is where the next steps start.

   **Actions on a list:** the action bar is hidden until you select parts. Tick the box in the header row (left of
   **Name**) to select all, or tick single rows. A bar appears above the table ("N parts selected", a drop-down
   list of actions and **Submit**). The list shows only a few actions at a time: scroll, or click into it and type
   part of the name (for example `bulk`). A greyed-out action means your user lacks that permission.
   - Forgot "Mark all imported parts as Needs review" in step 3? Select all, action **Set Needs Review Status**.

5. **Enrich.** Two kinds of information, kept apart (ADR 0008): what you **bought** (supplier, article number,
   price paid, amount, location) comes from the invoice and stays as imported; what the part **is** (manufacturer,
   MPN, datasheet, picture, parameters) may come from any info provider.

   In the batch list, select the parts, action **Bulk Info Provider Import**. In step 1 set up two search rows
   (**Add Mapping** for the second; a lower number is tried first, the next only if nothing is found):

   | Priority | Search field | Provider |
   |---|---|---|
   | 1 | **Supplier: Reichelt (SPN)** (Reichelt batches only) | Reichelt |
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

6. **Review.** For each part: name, category (`Unsorted` means the tool did not know the type: use the action
   **Change category** in the list), footprint, amount, location and price against the document. The notes show the
   document and any parser warning. When a part is right, clear the flag: action **Unset Needs Review Status**.

## Undo an import

- **Some or all parts of one batch:** open the batch list (step 4), select the parts, action **Delete**, confirm.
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
