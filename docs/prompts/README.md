# docs/prompts: Claude Code prompts for this fork

| File | What it is |
|---|---|
| `ANALYSIS-2026-11-29.md` | Can Part-DB run rootless with Podman, Quadlet and PostgreSQL on the home server? Findings and reasons. |
| `PART-DB-PODMAN-PHASES.md` | The plan: phases P0 to P7, one Claude Code session per phase. |
| `GATEWAY-REQUEST-PART-DB.md` | What the repository owning the proxy and PostgreSQL must do (part A: retire the old app; part B: add Part-DB). Pasted into a session there. |
| `ANALYSIS-INVOICE-IMPORT-2026-12-01.md` | Can the supplier-PDF parsers of `<old-app-repo>` feed Part-DB without changing upstream code? Findings, options, mapping. |
| `INVOICE-IMPORT-PHASES.md` | The plan for the PDF import: phases I0 to I7, one Claude Code session per phase. |
| `PART-IMPORT-PHASES.md` | Phase I7 in detail: more suppliers and the `part-import` web app, phases PI0 to PI10. |
| `GATEWAY-REQUEST-PART-IMPORT.md` | What the gateway must do for the web app (route `/part-import/`, home-page entry). Pasted into a session there (PI8). |
| `CLOSEOUT-2026-12-05.md`, `CLOSEOUT-2026-12-10.md` | What runs and what is still open, after P0-P7 and after PI0-PI10. |
| `CONRAD-ORDER-CONFIRMATIONS.md` | Conrad order-confirmation e-mails before July 2020 (no PDF invoice then): phases CO0 to CO2. Samples in `local/samples/Conrad/pre-2020/`. |
| `CONRAD-CONFIRMATION-2015.md` | The older 2015 template of those e-mails: phases CO3 (investigation) and CO4 (implementation). |
| `CONRAD-CONFIRMATIONS-2012-2015.md` | The nine older e-mails of that template (2012 to 2015) and the 2008-2011 e-mails that are not read: phases CO5 (analysis) and CO6 (implementation). Samples in `local/samples/Conrad/2008-2015/`. |

Start each session with: "Read CLAUDE.md, then do phase Pn of docs/prompts/PART-DB-PODMAN-PHASES.md."
For the PDF import: "Read CLAUDE.md, then do phase In of docs/prompts/INVOICE-IMPORT-PHASES.md."
For more suppliers and the web app: "Read CLAUDE.md, then do phase PIn of docs/prompts/PART-IMPORT-PHASES.md."
For the Conrad e-mails: "Read CLAUDE.md, then do phase COn of docs/prompts/CONRAD-ORDER-CONFIRMATIONS.md."
For the Conrad e-mails of 2012 to 2015: "Read CLAUDE.md, then do phase COn of docs/prompts/CONRAD-CONFIRMATIONS-2012-2015.md."
New prompts for this fork are written to this folder. They follow `CLAUDE.md`: tokens instead of real host names,
addresses and user names.
