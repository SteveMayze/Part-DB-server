"""partdb-invoice-import: supplier PDFs -> Part-DB.

    partdb-invoice-import csv <pdf>... [--supplier auto|conrad|reichelt|digikey|elv|mouser] [--location "Shelf->Box 3"]
                              [--category-map map.yaml] [--out import.csv] [--delimiter ";"] [--merge-same-spn] [--force]
    partdb-invoice-import plan <pdf>... [--location ...] [--supplier ...] [--category-map ...] [--config ...]
    partdb-invoice-import apply <pdf>... [same options] [--yes] [--force]
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from . import __version__
from .api import ApiError, PartDB, urllib_transport
from .config import DEFAULT_CONFIG, load_settings
from .csv_export import apply_skip_list, merge_same_spn, rows_for_document, skipped_text, write_csv
from .importer import CONFLICT, apply_plan, make_plan
from .mapping import load_mapping
from .parsers.errors import CODES, ParserError
from .reading import SUPPLIER_CHOICES, read_document

EXIT_OK, EXIT_REFUSED = 0, 2


def _say(*parts: str) -> None:
    print(*parts, file=sys.stderr)


def _money(value) -> str:
    return "-" if value is None else f"{Decimal(value):.2f}"


def _summary(docs: list[dict], mapping) -> list[str]:
    header = ("file", "supplier", "document", "date", "lines", "skipped", "quantity", "lines net", "doc net", "doc gross",
              "warnings")
    table = [header]
    for doc in docs:
        lines_net = sum((Decimal(l["unit_price"]) * l["quantity"] for l in doc["lines"]), Decimal("0"))
        date = doc.get("invoice_date")
        table.append((
            doc["file_name"], mapping.supplier(doc["supplier"]), str(doc["invoice_no"]), date.isoformat() if date else "-",
            str(len(doc["lines"])), str(len(doc.get("skipped") or [])), str(sum(l["quantity"] for l in doc["lines"])),
            _money(lines_net),
            _money(doc.get("net_total")), _money(doc.get("gross_total")), str(len(doc.get("warnings") or [])),
        ))
    widths = [max(len(r[i]) for r in table) for i in range(len(header))]
    numeric = {4, 5, 6, 7, 8, 9, 10}
    out = []
    for n, r in enumerate(table):
        out.append("  ".join(c.rjust(w) if i in numeric else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))).rstrip())
        if n == 0:
            out.append("  ".join("-" * w for w in widths))
    return out


def cmd_csv(args: argparse.Namespace) -> int:
    out = None if args.out == "-" else Path(args.out)
    if out is not None and out.exists() and not args.force:
        _say(f"REFUSED: {out} exists. Use --force to overwrite it, or choose another --out.")
        return EXIT_REFUSED
    if len(args.delimiter) != 1:
        _say("REFUSED: --delimiter must be one character, for example ';' or ','.")
        return EXIT_REFUSED
    try:
        mapping = load_mapping(Path(args.category_map) if args.category_map else None)
    except ParserError as exc:
        _say(f"REFUSED: {exc.code}: {exc}")
        return EXIT_REFUSED

    docs, failed = [], []
    for pdf in args.pdfs:
        try:
            docs.append(read_document(Path(pdf), supplier=args.supplier))
        except ParserError as exc:
            failed.append((Path(pdf).name, exc))
    if failed:
        _say(f"REFUSED: {len(failed)} of {len(args.pdfs)} file(s) could not be read, so no CSV was written:")
        for name, exc in failed:
            _say(f"  {name}: {exc.code}: {exc}")
            _say(f"      ({CODES.get(exc.code, '')})")
        return EXIT_REFUSED

    docs = [apply_skip_list(doc, mapping) for doc in docs]
    rows = [row for doc in docs for row in rows_for_document(doc, mapping, location=args.location)]
    before = len(rows)
    if args.merge_same_spn:
        rows = merge_same_spn(rows)
    text = write_csv(rows, delimiter=args.delimiter)

    for line in _summary(docs, mapping):
        _say(line)
    _say("")
    warned = [(doc["file_name"], w) for doc in docs for w in (doc.get("warnings") or [])]
    if warned:
        _say(f"WARNINGS ({len(warned)}): the CSV is written, and each warning is also in the notes of its parts. Check these:")
        for name, warning in warned:
            _say(f"  {name}: {warning}")
        _say("")
    skipped = [(doc["file_name"], item) for doc in docs for item in (doc.get("skipped") or [])]
    if skipped:
        _say(f"SKIPPED ({len(skipped)}): lines that are no parts, not in the CSV (counted in the totals check):")
        for name, item in skipped:
            _say(f"  {name}: line {item.get('position', '?')} {item.get('supplier_part_no', '')}: {skipped_text(item)}")
        _say("")
    noted = [(doc["file_name"], n) for doc in docs for n in (doc.get("notes") or [])]
    if noted:
        _say(f"NOTES ({len(noted)}), for information only:")
        for name, note in noted:
            _say(f"  {name}: {note}")
        _say("")
    merged = f" ({before - len(rows)} merged by --merge-same-spn)" if args.merge_same_spn else ""
    if out is None:
        sys.stdout.write(text)
        _say(f"{len(rows)} row(s){merged} written to standard output.")
    else:
        out.write_text(text, encoding="utf-8")
        _say(f"{len(rows)} row(s){merged} written to {out}.")
    _say(f'Import it in Part-DB: Tools -> Import parts, CSV separator "{args.delimiter}", Path delimiter "->", and tick')
    _say("'Create unknown data structures', 'Mark all imported parts as \"Needs review\"' and 'Abort on invalid data'.")
    return EXIT_OK


def _read_all(pdfs: list[str], supplier: str) -> tuple[list[tuple[dict, Path]], list]:
    docs, failed = [], []
    for pdf in pdfs:
        try:
            docs.append((read_document(Path(pdf), supplier=supplier), Path(pdf)))
        except ParserError as exc:
            failed.append((Path(pdf).name, exc))
    return docs, failed


def _print_plan(plan, mapping) -> None:
    for line in _summary([d.doc for d in plan.documents], mapping):
        _say(line)
    _say("")
    for document in plan.documents:
        flag = f"   ALREADY APPLIED ({len(document.already_applied)} part(s) carry doc:{document.doc_no})" \
            if document.already_applied else ""
        _say(f"{document.doc_no} ({document.pdf.name}){flag}")
        shown = []  # (position, text): part lines and skipped lines in the order of the document
        for a in document.actions:
            price = f"{a.row.price:.4f}"
            if a.kind not in ("NEW", "DONE", "REPAIR") and a.kind != CONFLICT:
                if a.keep_price:  # supplier entry from enrichment: its prices stay (ADR 0008, 0014)
                    price = f"{price} (price kept)"
                else:
                    price = f"{a.old_price:.4f} -> {price}" if a.old_price is not None and a.price_changes \
                        else (f"{price} (set)" if a.old_price is None else f"{price} (unchanged)")
            shown.append((a.line_no, f"  {a.line_no:>3}  {a.row.spn:<22.22}  {a.row.amount:>6}  {price:<24}  {a.describe()}"))
        for item in document.doc.get("skipped") or []:
            shown.append((item.get("position", ""), f"  {item.get('position', ''):>3}  {item.get('supplier_part_no', ''):<22.22}  "
                                                    f"{item.get('quantity', ''):>6}  {'':<24}  {skipped_text(item)}"))
        if all(str(position).isdigit() for position, _ in shown):
            shown.sort(key=lambda entry: int(entry[0]))  # stable: lines without a position keep their order
        for _, text in shown:
            _say(text)
        for warning in document.doc.get("warnings") or []:
            _say(f"       WARNING: {warning}")
        for note in document.doc.get("notes") or []:
            _say(f"       NOTE: {note}")
    if plan.create:
        _say("")
        _say("Will be created: " + "; ".join(plan.create))


def _api_command(args: argparse.Namespace, execute: bool) -> int:
    try:
        mapping = load_mapping(Path(args.category_map) if args.category_map else None)
        settings = load_settings(Path(args.config))
    except ParserError as exc:
        _say(f"REFUSED: {exc.code}: {exc}")
        return EXIT_REFUSED
    docs, failed = _read_all(args.pdfs, args.supplier)
    if failed:
        _say(f"REFUSED: {len(failed)} of {len(args.pdfs)} file(s) could not be read, so nothing was planned:")
        for name, exc in failed:
            _say(f"  {name}: {exc.code}: {exc}")
        return EXIT_REFUSED
    docs = [(apply_skip_list(doc, mapping), pdf) for doc, pdf in docs]
    numbers = [str(d["invoice_no"]) for d, _ in docs]
    if len(set(numbers)) != len(numbers):
        _say("REFUSED: the same document was given twice.")
        return EXIT_REFUSED

    api = PartDB(settings.base_url, settings.token, urllib_transport(settings.ca_file))
    try:
        plan = make_plan(api, docs, mapping, location=args.location)
    except ApiError as exc:
        _say(f"REFUSED: Part-DB answered: {exc}")
        return EXIT_REFUSED
    _print_plan(plan, mapping)
    _say("")
    problems = []
    if plan.conflicts:
        problems.append(f"{len(plan.conflicts)} CONFLICT line(s): merge or fix those parts in Part-DB first")
    if plan.already_applied and not args.force:
        problems.append("document(s) already applied: " + ", ".join(d.doc_no for d in plan.already_applied)
                        + " (use --force only if the earlier apply stopped half-way)")
    if not execute:
        _say("Dry run: nothing was written." + (" Apply would be refused: " + "; ".join(problems) + "." if problems else
             " To apply, run the same command with 'apply' instead of 'plan'."))
        return EXIT_OK
    if problems:
        _say("REFUSED: " + "; ".join(problems) + ". Nothing was written.")
        return EXIT_REFUSED
    if not args.yes:
        _say("Back up first if you have not: make -C deploy/podman backup-now")
        try:
            answer = input("Apply this plan to Part-DB? Type 'yes': ")
        except EOFError:
            answer = ""
        if answer.strip().lower() != "yes":
            _say("Cancelled: nothing was written.")
            return EXIT_REFUSED
    try:
        touched = apply_plan(api, plan, say=_say)
    except ApiError as exc:
        _say(f"STOPPED: Part-DB answered: {exc}")
        _say("Part of the plan may already be written. Find it by the tag doc:<number> (see the routine, 'Undo').")
        return EXIT_REFUSED
    _say(f"Done: {len(touched)} part(s) written. Find them by the tag doc:<number>; new parts are marked 'Needs review'.")
    return EXIT_OK


def cmd_plan(args: argparse.Namespace) -> int:
    return _api_command(args, execute=False)


def cmd_apply(args: argparse.Namespace) -> int:
    return _api_command(args, execute=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="partdb-invoice-import",
        description="Turn supplier PDFs (Conrad invoices, Reichelt order confirmations) into data for Part-DB.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "csv",
        help="write a CSV for Part-DB's 'Tools -> Import parts'",
        description="Write a CSV for Part-DB's 'Tools -> Import parts' (one row = one new part with one lot and one "
        "price). Nothing is written if any PDF cannot be read. Importing always creates new parts: a part bought "
        "again becomes a second part.",
    )
    p.add_argument("pdfs", nargs="+", metavar="PDF", help="supplier documents; several are merged into one CSV")
    p.add_argument("--supplier", choices=["auto", *SUPPLIER_CHOICES], default="auto",
                   help="expected supplier; 'auto' (default) detects it, otherwise a mismatch is refused")
    p.add_argument("--location", default="", metavar="PATH",
                   help='storage location of all parts, levels separated by "->", e.g. "Shelf->Box 3" (default: none)')
    p.add_argument("--category-map", metavar="YAML",
                   help="mapping file whose sections replace the defaults (e.g. a file under local/)")
    p.add_argument("--out", default="import.csv", metavar="FILE", help="output file, '-' for standard output (default: import.csv)")
    p.add_argument("--delimiter", default=";", help="CSV delimiter (default: ';'); choose the same as 'CSV separator' in Part-DB")
    p.add_argument("--merge-same-spn", action="store_true",
                   help="one row per supplier part number across all documents (amounts added, newest price)")
    p.add_argument("--force", action="store_true", help="overwrite --out if it exists")
    p.set_defaults(func=cmd_csv)

    for name, func, text in (
        ("plan", cmd_plan, "dry run: show what 'apply' would do in Part-DB (reads only, writes nothing)"),
        ("apply", cmd_apply, "write the documents into Part-DB through its API, after showing the plan"),
    ):
        q = sub.add_parser(name, help=text, description=text[0].upper() + text[1:] + ". A part bought before (same "
                           "supplier and supplier part number) gets more stock instead of a duplicate; every part gets "
                           "a private copy of the PDF. Settings and token: --config (see the README).")
        q.add_argument("pdfs", nargs="+", metavar="PDF", help="supplier documents, applied oldest first")
        q.add_argument("--supplier", choices=["auto", *SUPPLIER_CHOICES], default="auto",
                       help="expected supplier; 'auto' (default) detects it, otherwise a mismatch is refused")
        q.add_argument("--location", default="", metavar="PATH",
                       help='storage location for the stock, levels separated by "->" (created if missing; default: none)')
        q.add_argument("--category-map", metavar="YAML", help="mapping file whose sections replace the defaults")
        q.add_argument("--config", default=str(DEFAULT_CONFIG), metavar="TOML",
                       help=f"settings file with Part-DB's address and where the token is (default: {DEFAULT_CONFIG})")
        if name == "apply":
            q.add_argument("--yes", action="store_true", help="do not ask for confirmation (for scripts and tests)")
            q.add_argument("--force", action="store_true",
                           help="apply although parts already carry doc:<number> (only after an apply that stopped half-way)")
        else:
            q.set_defaults(force=False, yes=False)
        q.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
