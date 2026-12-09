"""Uploaded documents between plan and apply (PI6, point 3).

One *batch* per upload: a folder `<upload dir>/<random id>/` with the PDFs and `batch.json` (supplier, storage
location, time, the plan's fingerprint). In the container the upload folder is a memory folder (tmpfs), so nothing
reaches the disk. A batch is deleted after apply, on logout, and when it is older than the timeout.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


class UploadError(ValueError):
    pass


def safe_name(name: str, taken: set[str]) -> str:
    """A plain file name for the stored copy: no folders, only simple characters, ends in .pdf, unique."""
    base = _NAME_RE.sub("_", (name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip(" .") or "document"
    stem = base[:-4] if base.lower().endswith(".pdf") else base
    stem = stem[:80] or "document"
    candidate, n = f"{stem}.pdf", 2
    while candidate.casefold() in {t.casefold() for t in taken}:
        candidate, n = f"{stem}-{n}.pdf", n + 1
    return candidate


def is_pdf(data: bytes) -> bool:
    """Checked by content, not by name: a PDF starts with %PDF- (within its first bytes) and has an end marker."""
    head = data[:1024]
    return b"%PDF-" in head and head.lstrip().startswith(b"%PDF-") and b"%%EOF" in data[-2048:]


@dataclass
class Batch:
    root: Path
    ident: str
    supplier: str = "auto"
    location: str = ""
    created: float = field(default_factory=time.time)
    files: list[str] = field(default_factory=list)
    fingerprint: str = ""

    @property
    def folder(self) -> Path:
        return self.root / self.ident

    def paths(self) -> list[Path]:
        return [self.folder / name for name in self.files]

    def save(self) -> None:
        data = {"supplier": self.supplier, "location": self.location, "created": self.created, "files": self.files,
                "fingerprint": self.fingerprint}
        (self.folder / "batch.json").write_text(json.dumps(data), encoding="utf-8")

    def delete(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


class UploadStore:
    def __init__(self, root: Path, timeout: float, clock=time.time):
        self.root = Path(root)
        self.timeout = timeout
        self.clock = clock

    def create(self, files: list[tuple[str, bytes]], supplier: str, location: str) -> Batch:
        batch = Batch(root=self.root, ident=secrets.token_urlsafe(24), supplier=supplier, location=location,
                      created=self.clock())
        batch.folder.mkdir(mode=0o700)
        taken: set[str] = set()
        for name, data in files:
            stored = safe_name(name, taken)
            taken.add(stored)
            (batch.folder / stored).write_bytes(data)
            batch.files.append(stored)
        batch.save()
        return batch

    def get(self, ident: str | None) -> Batch | None:
        if not ident or not _ID_RE.match(ident):
            return None
        meta = self.root / ident / "batch.json"
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        batch = Batch(root=self.root, ident=ident, supplier=data["supplier"], location=data["location"],
                      created=data["created"], files=list(data["files"]), fingerprint=data.get("fingerprint", ""))
        if self.clock() - batch.created > self.timeout:
            batch.delete()
            return None
        return batch

    def sweep(self) -> int:
        """Deletes every batch older than the timeout (and stray folders); returns how many went."""
        gone = 0
        for folder in self.root.iterdir() if self.root.is_dir() else []:
            if not folder.is_dir() or not _ID_RE.match(folder.name):
                continue
            try:
                created = json.loads((folder / "batch.json").read_text(encoding="utf-8"))["created"]
            except (OSError, ValueError, KeyError):
                created = folder.stat().st_mtime
            if self.clock() - created > self.timeout:
                shutil.rmtree(folder, ignore_errors=True)
                gone += 1
        return gone
