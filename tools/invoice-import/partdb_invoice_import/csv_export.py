"""Parsed documents -> rows of a Part-DB part import CSV ("Tools -> Import parts").

Column rules: docs/fork/invoice-import/spike-2026-12-02.md ("Final CSV column mapping") and ADR 0007.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable

from .mapping import Mapping
from .parsers.describe import _extract_packaging, suggest_part_fields

# Part-DB column names (documented upstream in docs/usage/import_export.md; a test checks they still exist there).
COLUMNS = (
    "name", "description", "category", "footprint", "manufacturer", "mpn", "tags", "needs_review",
    "storage_location", "amount", "supplier", "spn", "price", "notes",
)
NAME_LIMIT = 60
_FOUR = Decimal("0.0001")


@dataclass
class Row:
    supplier: str
    spn: str
    name: str
    description: str
    category: str
    footprint: str
    mpn: str
    amount: int
    price: Decimal
    location: str
    tags: list[str]
    notes: list[str]
    document_date: Any = None
    documents: list[str] = field(default_factory=list)
    position: str = ""  # the line's position on the document (not a CSV column), for plan and apply output

    def cells(self) -> dict[str, str]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "footprint": self.footprint,
            "manufacturer": "",
            "mpn": self.mpn,
            "tags": ",".join(self.tags),
            "needs_review": "1",
            "storage_location": self.location,
            "amount": str(self.amount),
            "supplier": self.supplier,
            "spn": self.spn,
            # net unit price, "." as decimal separator, no thousands separator (a grouped number crashes the import)
            "price": f"{self.price.quantize(_FOUR):f}",
            "notes": "\n\n---\n\n".join(self.notes),
        }


def part_name(line: dict[str, Any], suggestion: dict[str, Any], footprint: str) -> str:
    """MPN, else "<value> <type> [<footprint>]", else the description cut to 60 characters, else the SPN."""
    if (line.get("mf_part_no") or "").strip():
        return line["mf_part_no"].strip()
    if suggestion.get("value") and suggestion.get("part_type"):
        return " ".join(x for x in (suggestion["value"], suggestion["part_type"], footprint) if x)
    description = " ".join((line.get("description") or "").split())
    if description:
        return description if len(description) <= NAME_LIMIT else description[: NAME_LIMIT - 1].rstrip() + "…"
    return line.get("supplier_part_no") or "?"


def document_notes(doc: dict[str, Any], supplier: str) -> str:
    date = doc.get("invoice_date")
    kind = {"invoice": "invoice", "order_confirmation": "order confirmation"}.get(doc.get("document_type"), doc.get("document_type"))
    warnings = doc.get("warnings") or []
    lines = [
        "Imported from a supplier document (partdb-invoice-import).",
        "",
        f"- Supplier: {supplier}",
        f"- Document: {doc.get('invoice_no')} ({kind}, {date.isoformat() if date else 'no date'})",
        f"- File: {doc.get('file_name')}",
    ]
    if warnings:
        lines.append(f"- Parser warnings ({len(warnings)}):")
        lines += [f"  - {w}" for w in warnings]
    else:
        lines.append("- Parser warnings: none")
    return "\n".join(lines)


def apply_skip_list(doc: dict[str, Any], mapping: Mapping) -> dict[str, Any]:
    """Moves lines that match the supplier's skip list (ADR 0015) from ``lines`` to ``skipped``; returns the doc."""
    keep, skipped = [], list(doc.get("skipped") or [])
    for line in doc["lines"]:
        word = mapping.skip_word(doc["supplier"], line.get("supplier_part_no") or "", line.get("description") or "")
        if word:
            skipped.append({**line, "reason": "not a part", "skip_word": word})
        else:
            keep.append(line)
    doc["lines"], doc["skipped"] = keep, skipped
    return doc


def skipped_text(item: dict[str, Any]) -> str:
    reason = item.get("reason", "")
    if item.get("skip_word"):
        reason += f": {item['skip_word']}"
    return f"SKIPPED ({reason}) {item.get('description', '')}"


def category_text(doc: dict[str, Any], line: dict[str, Any]) -> str:
    """The supplier's own category text of a line: the parser's (Mouser), or for Conrad's order e-mails of 2012-2015
    (layout C-2015) the first word of the description ("Linear-IC", "Spannungsregler"; ADR 0018, CO6 addendum).

    Taken here and not in the parser, so the parser results of earlier documents stay exactly as they were."""
    if line.get("supplier_category"):
        return line["supplier_category"]
    if doc.get("layout") == "C-2015":
        words = (line.get("description") or "").split()
        return words[0] if words else ""
    return ""


def rows_for_document(doc: dict[str, Any], mapping: Mapping, location: str = "") -> list[Row]:
    supplier = mapping.supplier(doc["supplier"])
    notes = document_notes(doc, supplier)
    tags = [f"import:{supplier.casefold()}", f"doc:{doc['invoice_no']}"]
    rows = []
    for line in doc["lines"]:
        description = line.get("description") or ""
        suggestion = suggest_part_fields(description, existing_part_types=[])
        # describe.py looks for a package only when it found a part type; for the footprint, use the same
        # package detection for parts without a known type too (an IC "... SOIC-14").
        packaging = suggestion.get("packaging") or (_extract_packaging(description, "") if not suggestion.get("part_type") else "")
        footprint = mapping.footprint(packaging)
        rows.append(
            Row(
                supplier=supplier,
                spn=line["supplier_part_no"],
                name=part_name(line, suggestion, footprint),
                description=line.get("description") or "",
                category=(mapping.supplier_category(doc["supplier"], category_text(doc, line))
                          or mapping.category(suggestion.get("part_type") or "", description)),
                footprint=footprint,
                mpn=(line.get("mf_part_no") or "").strip(),
                amount=int(line["quantity"]),
                price=Decimal(line["unit_price"]),
                location=location,
                tags=list(tags),
                notes=[notes],
                document_date=doc.get("invoice_date"),
                documents=[doc["invoice_no"]],
                position=str(line.get("position") or ""),
            )
        )
    return rows


def merge_same_spn(rows: Iterable[Row]) -> list[Row]:
    """One row per supplier + supplier part number: amounts added, price of the newest document, tags and notes kept."""
    merged: dict[tuple[str, str], Row] = {}
    for row in rows:
        key = (row.supplier, row.spn.casefold())
        if key not in merged:
            merged[key] = row
            continue
        target = merged[key]
        target.amount += row.amount
        if row.document_date and (not target.document_date or row.document_date >= target.document_date):
            target.price, target.document_date = row.price, row.document_date
        target.tags += [t for t in row.tags if t not in target.tags]
        target.notes += [n for n in row.notes if n not in target.notes]
        target.documents += [d for d in row.documents if d not in target.documents]
    return list(merged.values())


def write_csv(rows: Iterable[Row], delimiter: str = ";") -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, delimiter=delimiter, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    for row in rows:
        writer.writerow(row.cells())
    return out.getvalue()
