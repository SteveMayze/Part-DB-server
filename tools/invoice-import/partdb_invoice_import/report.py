"""What `plan` shows, as data: shared by the command line (cli.py) and the web app (web/), so both show the same.

- `summary_table`: one row per document (lines, skipped, quantity, net totals against the document's totals).
- `plan_lines`: per document, the part lines and the skipped lines in the document's order, with what apply would do.
- `apply_problems`: why apply would be refused (conflicts, documents already applied).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .csv_export import skipped_text
from .importer import CONFLICT, SKIP_EXISTS, DocumentPlan, Plan

SUMMARY_HEADER = ("file", "supplier", "document", "date", "lines", "skipped", "quantity", "lines net", "doc net",
                  "doc gross", "warnings")
SUMMARY_NUMERIC = {4, 5, 6, 7, 8, 9, 10}


def money(value: Any) -> str:
    return "-" if value is None else f"{Decimal(value):.2f}"


def summary_table(docs: list[dict], mapping) -> list[tuple[str, ...]]:
    """The summary rows (without the header) of the given parsed documents."""
    rows = []
    for doc in docs:
        lines_net = sum((Decimal(l["unit_price"]) * l["quantity"] for l in doc["lines"]), Decimal("0"))
        date = doc.get("invoice_date")
        rows.append((
            doc["file_name"], mapping.supplier(doc["supplier"]), str(doc["invoice_no"]), date.isoformat() if date else "-",
            str(len(doc["lines"])), str(len(doc.get("skipped") or [])), str(sum(l["quantity"] for l in doc["lines"])),
            money(lines_net), money(doc.get("net_total")), money(doc.get("gross_total")),
            str(len(doc.get("warnings") or [])),
        ))
    return rows


@dataclass(frozen=True)
class PlanLine:
    position: str
    spn: str
    amount: str
    price: str
    what: str
    kind: str  # NEW, ADD_STOCK, ..., CONFLICT, or SKIPPED


def plan_lines(document: DocumentPlan) -> list[PlanLine]:
    """Part lines and skipped lines of one document, in the document's order where it has positions."""
    shown: list[PlanLine] = []
    for a in document.actions:
        if a.kind == SKIP_EXISTS:  # an existing part: nothing changes (ADR 0018)
            shown.append(PlanLine(str(a.line_no), a.row.spn, str(a.row.amount), "", a.describe(), "SKIPPED"))
            continue
        price = f"{a.row.price:.4f}"
        if a.kind not in ("NEW", "DONE", "REPAIR") and a.kind != CONFLICT:
            if a.keep_price:  # supplier entry from enrichment: its prices stay (ADR 0008, 0014)
                price = f"{price} (price kept)"
            else:
                price = f"{a.old_price:.4f} -> {price}" if a.old_price is not None and a.price_changes \
                    else (f"{price} (set)" if a.old_price is None else f"{price} (unchanged)")
        shown.append(PlanLine(str(a.line_no), a.row.spn, str(a.row.amount), price, a.describe(), a.kind))
    for item in document.doc.get("skipped") or []:
        shown.append(PlanLine(str(item.get("position", "")), str(item.get("supplier_part_no", "")),
                              str(item.get("quantity", "")), "", skipped_text(item), "SKIPPED"))
    if all(line.position.isdigit() for line in shown):
        shown.sort(key=lambda line: int(line.position))  # stable: lines without a position keep their order
    return shown


def apply_problems(plan: Plan, force: bool = False) -> list[str]:
    """Reasons why apply is refused; empty if it may go ahead."""
    problems = []
    if plan.conflicts:
        problems.append(f"{len(plan.conflicts)} CONFLICT line(s): merge or fix those parts in Part-DB first")
    if plan.already_applied and not force:
        problems.append("document(s) already applied: " + ", ".join(d.doc_no for d in plan.already_applied)
                        + " (use --force only if the earlier apply stopped half-way)")
    return problems
