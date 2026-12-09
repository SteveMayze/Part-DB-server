"""How test-samples finds the real documents (runs on made-up empty files, no real data)."""

from pathlib import Path

from test_local_samples import _id, _registered_supplier_for, collect_samples


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_sub_folders_are_searched_and_numbered_per_supplier(tmp_path):
    for rel in ["old.pdf", "Conrad/b.pdf", "Conrad/a.PDF", "Mouser/order.csv", "Mouser/x.pdf",
                "ELV/2025/c.pdf", "ELV/notes.txt", ".hidden/z.pdf", "Conrad/.DS_Store", ".DS_Store"]:
        _touch(tmp_path / rel)

    found = [(label, number, path.relative_to(tmp_path).as_posix()) for label, number, path in collect_samples(tmp_path)]

    assert found == [
        ("", 1, "old.pdf"),
        ("Conrad", 1, "Conrad/a.PDF"),
        ("Conrad", 2, "Conrad/b.pdf"),
        ("ELV", 1, "ELV/2025/c.pdf"),
        ("Mouser", 1, "Mouser/order.csv"),
        ("Mouser", 2, "Mouser/x.pdf"),
    ]


def test_no_folder_means_no_samples(tmp_path):
    assert collect_samples(None) == []
    assert collect_samples(tmp_path / "missing") == []


def test_folder_name_maps_to_the_registered_supplier():
    assert _registered_supplier_for("Conrad") == "Conrad Electronic SE"
    assert _registered_supplier_for("reichelt") == "Reichelt"
    assert _registered_supplier_for("mouser") == "Mouser"
    assert _registered_supplier_for("Display Visions") is None
    assert _registered_supplier_for("Electronic") is None


def test_not_for_import_files_are_collected_and_labelled(tmp_path):
    _touch(tmp_path / "Reichelt" / "a.pdf")
    _touch(tmp_path / "Reichelt" / "not-for-import" / "tracking.pdf")

    found = collect_samples(tmp_path)

    assert [_id(item) for item in found] == ["Reichelt file 1", "Reichelt file 2 (not for import)"]
