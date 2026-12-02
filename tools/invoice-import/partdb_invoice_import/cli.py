"""partdb-invoice-import: supplier PDFs -> Part-DB.

    partdb-invoice-import csv <pdf>... [--supplier auto|conrad|reichelt] [--location "Shelf->Box 3"]
                              [--category-map map.yaml] [--out import.csv] [--delimiter ";"] [--merge-same-spn] [--force]
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from . import __version__
from .csv_export import merge_same_spn, rows_for_document, write_csv
from .mapping import load_mapping
from .parsers.errors import CODES, ParserError
from .reading import SUPPLIER_CHOICES, read_document

EXIT_OK, EXIT_REFUSED = 0, 2


def _say(*parts: str) -> None:
    print(*parts, file=sys.stderr)


def _money(value) -> str:
    return "-" if value is None else f"{Decimal(value):.2f}"


def _summary(docs: list[dict], mapping) -> list[str]:
    header = ("file", "supplier", "document", "date", "lines", "quantity", "lines net", "doc net", "doc gross", "warnings")
    table = [header]
    for doc in docs:
        lines_net = sum((Decimal(l["unit_price"]) * l["quantity"] for l in doc["lines"]), Decimal("0"))
        date = doc.get("invoice_date")
        table.append((
            doc["file_name"], mapping.supplier(doc["supplier"]), str(doc["invoice_no"]), date.isoformat() if date else "-",
            str(len(doc["lines"])), str(sum(l["quantity"] for l in doc["lines"])), _money(lines_net),
            _money(doc.get("net_total")), _money(doc.get("gross_total")), str(len(doc.get("warnings") or [])),
        ))
    widths = [max(len(r[i]) for r in table) for i in range(len(header))]
    numeric = {4, 5, 6, 7, 8, 9}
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
