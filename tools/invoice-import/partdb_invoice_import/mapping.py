"""Mapping tables: supplier names, categories, footprints (default: mappings/default.yaml, ADR 0007)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import yaml

from .parsers.errors import ParserError

_PACKAGE_RE = re.compile(r"^([A-Z]+)-?(\d+)$")


@dataclass
class Mapping:
    suppliers: dict[str, str] = field(default_factory=dict)
    categories: dict[str, str] = field(default_factory=dict)
    description_keywords: dict[str, str] = field(default_factory=dict)
    description_prefixes: dict[str, str] = field(default_factory=dict)
    skip_keywords: dict[str, list[str]] = field(default_factory=dict)  # supplier -> words of lines that are no parts
    # supplier -> {word in the supplier's own category text: category} (ADR 0016)
    supplier_categories: dict[str, dict[str, str]] = field(default_factory=dict)
    fallback_category: str = "Unsorted"
    rename_families: dict[str, str] = field(default_factory=dict)
    ignore_footprints: set[str] = field(default_factory=set)

    def supplier(self, parser_supplier: str) -> str:
        return self.suppliers.get(parser_supplier, parser_supplier)

    def category(self, part_type: str, description: str = "") -> str:
        """Known part type first, then how the description starts, then words in it, then the fallback."""
        wanted = (part_type or "").strip().casefold()
        for name, path in self.categories.items():
            if name.casefold() == wanted:
                return path
        text = (description or "").casefold()
        start = " ".join(text.split())
        for prefix in sorted(self.description_prefixes, key=len, reverse=True):  # longest first: "CONN HEADER" before "CONN"
            words = " ".join(prefix.casefold().split())
            if start == words or start.startswith(words + " "):
                return self.description_prefixes[prefix]
        for word, path in self.description_keywords.items():
            if word.casefold() in text:
                return path
        return self.fallback_category

    def supplier_category(self, supplier: str, text: str) -> str:
        """The category for a supplier's own category text (Mouser: "Dickfilmwiderstände - SMD"), or ''.

        The first word of the supplier's list found in the text wins (ignoring case, also inside longer words)."""
        if not (text or "").strip():
            return ""
        names = {supplier.casefold(), self.supplier(supplier).casefold()}
        wanted = text.casefold()
        for name, words in self.supplier_categories.items():
            if name.casefold() in names:
                for word, path in words.items():
                    if word.casefold() in wanted:
                        return path
        return ""

    def skip_word(self, supplier: str, article: str, description: str) -> str:
        """The skip-list word (ADR 0015) found in "<article> <description>" of a line, or ''."""
        names = {supplier.casefold(), self.supplier(supplier).casefold()}
        text = f"{article} {description}".casefold()
        for name, words in self.skip_keywords.items():
            if name.casefold() in names:
                for word in words:
                    if word.casefold() in text:
                        return word
        return ""

    def footprint(self, packaging: str) -> str:
        """SOT23 -> SOT-23, SO-8 -> SOIC-8, DIL-8 -> DIP-8, 0805 -> 0805, SMD -> '' (ADR 0007)."""
        text = (packaging or "").strip().upper()
        if not text or text in self.ignore_footprints:
            return ""
        match = _PACKAGE_RE.match(text)
        if not match or text.isdigit():
            return text
        family, number = match.groups()
        return f"{self.rename_families.get(family, family)}-{number}"


def _read_yaml(text: str, origin: str) -> dict:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ParserError("MAPPING_INVALID", f"{origin}: not valid YAML ({exc.__class__.__name__}).") from exc
    if not isinstance(data, dict):
        raise ParserError("MAPPING_INVALID", f"{origin}: expected sections such as 'categories:' at the top level.")
    unknown = set(data) - {"suppliers", "categories", "description_keywords", "description_prefixes", "fallback_category",
                       "footprints", "skip_keywords", "supplier_categories"}
    if unknown:
        raise ParserError("MAPPING_INVALID", f"{origin}: unknown section(s) {', '.join(sorted(unknown))}.")
    return data


def _apply(mapping: Mapping, data: dict, origin: str) -> None:
    for key in ("suppliers", "categories", "description_keywords", "description_prefixes"):
        section = data.get(key)
        if section is None:
            continue
        if not isinstance(section, dict) or not all(isinstance(v, str) and v.strip() for v in section.values()):
            raise ParserError("MAPPING_INVALID", f"{origin}: '{key}' must map names to non-empty text.")
        getattr(mapping, key).update({str(k): v.strip() for k, v in section.items()})
    skips = data.get("skip_keywords")
    if skips is not None:
        if not isinstance(skips, dict) or not all(
                isinstance(v, list) and all(isinstance(w, str) and w.strip() for w in v) for v in skips.values()):
            raise ParserError("MAPPING_INVALID", f"{origin}: 'skip_keywords' must map a supplier to a list of words.")
        mapping.skip_keywords.update({str(k): [w.strip() for w in v] for k, v in skips.items()})
    own = data.get("supplier_categories")
    if own is not None:
        if not isinstance(own, dict) or not all(
                isinstance(v, dict) and all(isinstance(c, str) and c.strip() for c in v.values()) for v in own.values()):
            raise ParserError("MAPPING_INVALID", f"{origin}: 'supplier_categories' must map a supplier to words and "
                                                 f"their categories.")
        mapping.supplier_categories.update({str(k): {str(w): c.strip() for w, c in v.items()} for k, v in own.items()})
    if "fallback_category" in data:
        value = data["fallback_category"]
        if not isinstance(value, str) or not value.strip():
            raise ParserError("MAPPING_INVALID", f"{origin}: 'fallback_category' must be non-empty text.")
        mapping.fallback_category = value.strip()
    footprints = data.get("footprints") or {}
    if not isinstance(footprints, dict):
        raise ParserError("MAPPING_INVALID", f"{origin}: 'footprints' must have 'rename_families' and/or 'ignore'.")
    if "rename_families" in footprints:
        mapping.rename_families.update({str(k).upper(): str(v).upper() for k, v in (footprints["rename_families"] or {}).items()})
    if "ignore" in footprints:
        mapping.ignore_footprints = {str(v).upper() for v in (footprints["ignore"] or [])}


def load_mapping(override: Path | None = None) -> Mapping:
    mapping = Mapping()
    default = resources.files("partdb_invoice_import").joinpath("mappings/default.yaml").read_text(encoding="utf-8")
    _apply(mapping, _read_yaml(default, "mappings/default.yaml"), "mappings/default.yaml")
    if override is not None:
        try:
            text = Path(override).read_text(encoding="utf-8")
        except OSError as exc:
            raise ParserError("MAPPING_INVALID", f"{override}: cannot be read ({exc.strerror}).") from exc
        _apply(mapping, _read_yaml(text, str(override)), str(override))
    return mapping
