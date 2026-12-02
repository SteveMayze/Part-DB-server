# docs/prompts: Claude Code prompts for this fork

| File | What it is |
|---|---|
| `ANALYSIS-2026-11-29.md` | Can Part-DB run rootless with Podman, Quadlet and PostgreSQL on the home server? Findings and reasons. |
| `PART-DB-PODMAN-PHASES.md` | The plan: phases P0 to P7, one Claude Code session per phase. |
| `GATEWAY-REQUEST-PART-DB.md` | What the repository owning the proxy and PostgreSQL must do (part A: retire the old app; part B: add Part-DB). Pasted into a session there. |
| `ANALYSIS-INVOICE-IMPORT-2026-12-01.md` | Can the supplier-PDF parsers of `<old-app-repo>` feed Part-DB without changing upstream code? Findings, options, mapping. |
| `INVOICE-IMPORT-PHASES.md` | The plan for the PDF import: phases I0 to I7, one Claude Code session per phase. |

Start each session with: "Read CLAUDE.md, then do phase Pn of docs/prompts/PART-DB-PODMAN-PHASES.md."
For the PDF import: "Read CLAUDE.md, then do phase In of docs/prompts/INVOICE-IMPORT-PHASES.md."
New prompts for this fork are written to this folder. They follow `CLAUDE.md`: tokens instead of real host names,
addresses and user names.
