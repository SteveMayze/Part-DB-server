"""Stage 2: plan and apply supplier documents through Part-DB's API (phase I5; ADR 0006, 0007, 0008).

`make_plan` only reads. `apply_plan` executes exactly that plan. Rules:

- A line is matched to an existing part by **supplier + supplier part number** (the invoice supplier only, ADR 0008;
  the parsers give no manufacturer part number). Several parts with the same number: CONFLICT, nothing is applied.
- Existing part, one lot in the chosen storage location: ADD STOCK to that lot; otherwise ADD LOT (a new lot).
- The net unit price replaces the price for quantity 1 of that supplier (Part-DB keeps one price per quantity, I1).
- Every part on a document gets its own **private** copy of the PDF, attachment type "Invoice" (ADR 0007).
- Supplier entries the tool did not create (for example DigiKey's) are never changed (ADR 0008). Since DigiKey is an
  invoice supplier too (PI3, ADR 0014), a DigiKey line may match a DigiKey entry that enrichment added: the stock is
  added to that part, but its prices are kept. An entry counts as the tool's own only if it has no product link and
  one price, for quantity 1 (that is all the tool ever writes).
- A document whose tag `doc:<number>` already exists in Part-DB is refused unless forced. Forced (after an apply
  that stopped half-way), lines whose part already carries the tag are DONE and skipped; a part that was created
  but has no order detail yet (same name, carries the tag) is REPAIRed (lot, order detail, price added); the rest
  is applied.
- Documents that say ``skip_existing`` (Conrad order confirmations, ADR 0018) never touch a part that exists: a line
  whose supplier part number belongs to a part, or to a part created earlier in the same run, is SKIP_EXISTS (no
  stock, lot, price, tag or attachment). DONE and REPAIR work as for invoices.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from .api import PartDB, same_text, tag_list
from .csv_export import Row, rows_for_document
from .mapping import Mapping

ATTACHMENT_TYPE = "Invoice"
NEW, SAME_AS_NEW, ADD_LOT, ADD_STOCK, CONFLICT, DONE = "NEW", "SAME_AS_NEW", "ADD_LOT", "ADD_STOCK", "CONFLICT", "DONE"
REPAIR = "REPAIR"
SKIP_EXISTS = "SKIP_EXISTS"
_FOUR = Decimal("0.0001")


@dataclass
class Action:
    doc_no: str
    line_no: int | str  # the position on the document, else the count of its part lines
    row: Row
    kind: str
    part_iri: str | None = None
    part_label: str = ""
    lot_iri: str | None = None
    orderdetail_iri: str | None = None
    price_iri: str | None = None
    old_price: Decimal | None = None
    first: "Action | None" = None  # SAME_AS_NEW: the action that creates the part
    candidates: list[str] = field(default_factory=list)
    keep_price: bool = False  # the matched supplier entry was not created by the tool (ADR 0008, 0014)

    @property
    def price_changes(self) -> bool:
        if self.keep_price:
            return False
        return self.old_price is None or self.old_price.quantize(_FOUR) != self.row.price.quantize(_FOUR)

    def describe(self) -> str:
        if self.kind == NEW:
            return "NEW part"
        if self.kind == SAME_AS_NEW:
            return f"ADD STOCK to the new part of {self.first.doc_no} line {self.first.line_no}"
        if self.kind == ADD_LOT:
            return f"ADD LOT to part #{_id(self.part_iri)}"
        if self.kind == ADD_STOCK:
            return f"ADD STOCK to lot #{_id(self.lot_iri)} of part #{_id(self.part_iri)}"
        if self.kind == REPAIR:
            return f"REPAIR part #{_id(self.part_iri)} (created before without lot or order detail)"
        if self.kind == DONE:
            return f"DONE before: part #{_id(self.part_iri)} already carries doc:{self.doc_no} (skipped)"
        if self.kind == SKIP_EXISTS:
            if self.first is not None:
                return f"SKIPPED (exists: created in this run by {self.first.doc_no} line {self.first.line_no})"
            return "SKIPPED (exists: " + ", ".join(f"part #{_id(c)}" for c in self.candidates) + ")"
        return "CONFLICT: parts " + ", ".join(f"#{_id(c)}" for c in self.candidates) + " have this number"


@dataclass
class DocumentPlan:
    doc: dict
    pdf: Path
    actions: list[Action]
    already_applied: list[str]  # part IRIs that carry doc:<number>

    @property
    def doc_no(self) -> str:
        return str(self.doc["invoice_no"])


@dataclass
class Plan:
    documents: list[DocumentPlan]
    location: str
    location_iri: str | None
    create: list[str]  # human-readable list of structures that apply will create

    @property
    def conflicts(self) -> list[Action]:
        return [a for d in self.documents for a in d.actions if a.kind == CONFLICT]

    @property
    def already_applied(self) -> list[DocumentPlan]:
        return [d for d in self.documents if d.already_applied]


def _id(iri: str | None) -> str:
    return (iri or "?").rstrip("/").rsplit("/", 1)[-1]


def _price_entry(api: PartDB, orderdetail: dict) -> tuple[str | None, Decimal | None]:
    """IRI and value of the price for quantity 1 (as one price per minimum quantity is allowed)."""
    for entry in orderdetail.get("pricedetails") or []:
        detail = api.get(entry) if isinstance(entry, str) else entry
        if Decimal(str(detail.get("min_discount_quantity") or 1)) == 1:
            return detail.get("@id"), Decimal(str(detail.get("price")))
    return None, None


def _entry_of_the_tool(api: PartDB, orderdetail: dict) -> bool:
    """True for an order detail as the tool writes it: no product link and one price, for quantity 1."""
    if (orderdetail.get("supplier_product_url") or "").strip():
        return False
    prices = orderdetail.get("pricedetails") or []
    if len(prices) > 1:
        return False
    return all(Decimal(str((api.get(p) if isinstance(p, str) else p).get("min_discount_quantity") or 1)) == 1
               for p in prices)


def make_plan(api: PartDB, docs: list[tuple[dict, Path]], mapping: Mapping, location: str = "") -> Plan:
    """Read-only. Documents are planned oldest first, so the newest price wins."""
    docs = sorted(docs, key=lambda d: (d[0].get("invoice_date") is None, d[0].get("invoice_date") or 0))
    create: list[str] = []

    location_iri, missing = api.find_path("storage_locations", location) if location.strip() else (None, [])
    if missing:
        create.append(f"storage location {location!r}")
        location_iri = None
    location_ready = bool(location.strip()) and not missing

    planned_paths: set[tuple[str, str]] = set()
    supplier_iris: dict[str, str | None] = {}
    new_parts: dict[tuple[str, str], Action] = {}
    plans: list[DocumentPlan] = []

    for doc, pdf in docs:
        rows = rows_for_document(doc, mapping, location=location)
        doc_tag = f"doc:{doc['invoice_no']}"
        applied = [p["@id"] for p in api.parts_with_tag(doc_tag)]
        orphans = [part for part in (api.get(iri) for iri in applied) if not part.get("orderdetails")]
        actions = []
        for line_no, row in enumerate(rows, 1):
            if row.supplier not in supplier_iris:
                supplier_iris[row.supplier] = api.find_by_name("suppliers", row.supplier)
                if not supplier_iris[row.supplier]:
                    create.append(f"supplier {row.supplier!r}")

            key = (row.supplier.casefold(), row.spn.casefold())
            matches = api.orderdetails_for(supplier_iris[row.supplier], row.spn)
            part_iris = sorted({m["part"] if isinstance(m["part"], str) else m["part"]["@id"] for m in matches})
            action = Action(doc_no=str(doc["invoice_no"]), line_no=row.position or line_no, row=row, kind=NEW)
            if doc.get("skip_existing") and part_iris:
                tagged = [iri for iri in part_iris
                          if any(t.casefold() == doc_tag.casefold() for t in tag_list(api.get(iri).get("tags")))]
                if tagged:  # created by this document in an earlier (stopped) apply
                    action.kind, action.part_iri = DONE, tagged[0]
                else:
                    action.kind, action.candidates = SKIP_EXISTS, part_iris
                actions.append(action)
                continue
            if len(part_iris) > 1:
                action.kind, action.candidates = CONFLICT, part_iris
            elif part_iris:
                part = api.get(part_iris[0])
                action.part_iri, action.part_label = part["@id"], part.get("name", "")
                if any(t.casefold() == doc_tag.casefold() for t in tag_list(part.get("tags"))):
                    action.kind = DONE
                    actions.append(action)
                    continue
                order = next(m for m in matches if (m["part"] if isinstance(m["part"], str) else m["part"]["@id"]) == part["@id"])
                action.orderdetail_iri = order["@id"]
                full_order = api.get(order["@id"])
                action.price_iri, action.old_price = _price_entry(api, full_order)
                action.keep_price = not _entry_of_the_tool(api, full_order)
                lots = [lot for lot in part.get("partLots") or []
                        if location_ready and _relation(lot.get("storage_location")) == location_iri
                        or not location.strip() and not lot.get("storage_location")]
                if len(lots) == 1:
                    action.kind, action.lot_iri = ADD_STOCK, lots[0]["@id"]
                else:
                    action.kind = ADD_LOT
            elif any(same_text(o.get("name"), row.name) for o in orphans):
                orphan = next(o for o in orphans if same_text(o.get("name"), row.name))
                orphans.remove(orphan)
                action.kind, action.part_iri, action.part_label = REPAIR, orphan["@id"], orphan.get("name", "")
                lots = orphan.get("partLots") or []
                action.lot_iri = lots[0]["@id"] if lots else None
                new_parts[key] = action
            elif key in new_parts and doc.get("skip_existing"):
                action.kind, action.first = SKIP_EXISTS, new_parts[key]
            elif key in new_parts:
                action.kind, action.first = SAME_AS_NEW, new_parts[key]
                action.old_price = new_parts[key].row.price
            else:
                new_parts[key] = action
            if action.kind in (NEW, REPAIR):  # only these give a part its category and footprint
                for kind, path, label in (("categories", row.category, "category"), ("footprints", row.footprint, "footprint")):
                    if path and (kind, path) not in planned_paths:
                        planned_paths.add((kind, path))
                        if api.find_path(kind, path)[1]:
                            create.append(f"{label} {path!r}")
            actions.append(action)
        plans.append(DocumentPlan(doc=doc, pdf=pdf, actions=actions, already_applied=applied))

    if not api.find_by_name("attachment_types", ATTACHMENT_TYPE):
        create.append(f"attachment type {ATTACHMENT_TYPE!r}")
    return Plan(documents=plans, location=location, location_iri=location_iri, create=create)


def _relation(value: Any) -> str | None:
    return value.get("@id") if isinstance(value, dict) else (value or None)


def _append_note(old: str, note: str) -> str:
    return note if not (old or "").strip() else f"{old.rstrip()}\n\n---\n\n{note}"


def _with_tags(old: str, new: list[str]) -> str:
    tags = tag_list(old)
    return ",".join(tags + [t for t in new if t.casefold() not in {x.casefold() for x in tags}])


def apply_plan(api: PartDB, plan: Plan, say: Callable[[str], None] = print) -> list[str]:
    """Executes the plan in order. Returns the IRIs of the parts touched. Stops at the first error (ApiError)."""
    location_iri = api.ensure_path("storage_locations", plan.location) if plan.location.strip() else None
    type_iri = api.ensure_by_name("attachment_types", ATTACHMENT_TYPE, {"filetype_filter": "application/pdf"})
    suppliers: dict[str, str] = {}
    paths: dict[tuple[str, str], str | None] = {}

    def path_iri(kind: str, path: str) -> str | None:
        if path and (kind, path) not in paths:
            paths[(kind, path)] = api.ensure_path(kind, path)
        return paths.get((kind, path))

    touched: list[str] = []
    for document in plan.documents:
        pdf_bytes = document.pdf.read_bytes()
        doc_parts: list[str] = []
        for action in document.actions:
            row = action.row
            if action.kind == SKIP_EXISTS:  # nothing is written, and the part gets no copy of the PDF (ADR 0018)
                say(f"  {action.doc_no} line {action.line_no}: {action.describe()}")
                continue
            supplier_iri = suppliers.get(row.supplier) or api.ensure_by_name("suppliers", row.supplier)
            suppliers[row.supplier] = supplier_iri
            lot_text = f"doc:{action.doc_no}"
            if action.kind == DONE:
                say(f"  {action.doc_no} line {action.line_no}: part #{_id(action.part_iri)} done before, skipped")
            elif action.kind == REPAIR:
                if not action.lot_iri:
                    action.lot_iri = api.create("part_lots", {"part": action.part_iri, "amount": row.amount, "description": lot_text,
                                                              **({"storage_location": location_iri} if location_iri else {})})["@id"]
                order = api.create("orderdetails", {"part": action.part_iri, "supplier": supplier_iri, "supplierpartnr": row.spn})
                action.orderdetail_iri = order["@id"]
                action.price_iri = api.create("pricedetails", {"orderdetail": order["@id"], "price": f"{row.price.quantize(_FOUR):f}",
                                                               "price_related_quantity": 1, "min_discount_quantity": 1})["@id"]
                say(f"  {action.doc_no} line {action.line_no}: repaired part #{_id(action.part_iri)}")
            elif action.kind == NEW:
                data = {"name": row.name, "description": row.description, "tags": ",".join(row.tags),
                        "needs_review": True, "comment": "\n\n---\n\n".join(row.notes)}
                category = path_iri("categories", row.category)
                if category:
                    data["category"] = category
                footprint = path_iri("footprints", row.footprint)
                if footprint:
                    data["footprint"] = footprint
                if row.mpn:
                    data["manufacturer_product_number"] = row.mpn
                part = api.create("parts", data)
                action.part_iri = part["@id"]
                lot = api.create("part_lots", {"part": part["@id"], "amount": row.amount, "description": lot_text,
                                               **({"storage_location": location_iri} if location_iri else {})})
                action.lot_iri = lot["@id"]
                order = api.create("orderdetails", {"part": part["@id"], "supplier": supplier_iri, "supplierpartnr": row.spn})
                action.orderdetail_iri = order["@id"]
                price = api.create("pricedetails", {"orderdetail": order["@id"], "price": f"{row.price.quantize(_FOUR):f}",
                                                    "price_related_quantity": 1, "min_discount_quantity": 1})
                action.price_iri = price["@id"]
                say(f"  {action.doc_no} line {action.line_no}: created part #{_id(part['@id'])} ({row.amount} pcs)")
            else:
                if action.kind == SAME_AS_NEW:
                    first = action.first
                    action.part_iri, action.lot_iri = first.part_iri, first.lot_iri
                    action.orderdetail_iri, action.price_iri = first.orderdetail_iri, first.price_iri
                if action.kind in (ADD_STOCK, SAME_AS_NEW) and action.lot_iri:
                    lot = api.get(action.lot_iri)  # read again: the stock may have changed since the plan
                    api.patch(action.lot_iri, {"amount": (lot.get("amount") or 0) + row.amount,
                                               "comment": _append_note(lot.get("comment") or "", f"{lot_text}: +{row.amount}")})
                else:
                    api.create("part_lots", {"part": action.part_iri, "amount": row.amount, "description": lot_text,
                                             **({"storage_location": location_iri} if location_iri else {})})
                part = api.get(action.part_iri)
                api.patch(action.part_iri, {"tags": _with_tags(part.get("tags") or "", row.tags),
                                            "comment": _append_note(part.get("comment") or "", row.notes[0])
                                            if row.notes[0] not in (part.get("comment") or "") else part.get("comment")})
                if action.price_changes:
                    value = f"{row.price.quantize(_FOUR):f}"
                    if action.price_iri:
                        api.patch(action.price_iri, {"price": value})
                    else:
                        api.create("pricedetails", {"orderdetail": action.orderdetail_iri, "price": value,
                                                    "price_related_quantity": 1, "min_discount_quantity": 1})
                say(f"  {action.doc_no} line {action.line_no}: part #{_id(action.part_iri)} +{row.amount} pcs"
                    + (" (price updated)" if action.price_changes else ""))
            if action.part_iri not in doc_parts:
                doc_parts.append(action.part_iri)

        name = f"Invoice {document.doc_no}"
        for part_iri in doc_parts:
            existing = [a for a in api.get(part_iri).get("attachments") or []
                        if isinstance(a, dict) and a.get("name") == name]
            if not existing:
                api.upload_private_pdf(part_iri, type_iri, name, document.pdf.name, pdf_bytes)
        say(f"  {document.doc_no}: private copy of the PDF attached to {len(doc_parts)} part(s)")
        touched += [p for p in doc_parts if p not in touched]
    return touched
