from pathlib import Path

from genio_notes_glean.documents import write_markdown


def test_write_markdown_mirrors_to_drive_dir(tmp_path: Path, monkeypatch):
    local = tmp_path / "docs"
    drive = tmp_path / "drive"
    monkeypatch.setenv("GENIO_DOC_DIR", str(local))
    monkeypatch.setenv("GENIO_DRIVE_DIR", str(drive))
    path = write_markdown("# Hello\n", title="Office Hours", collection="Sample course")
    assert path == local / "Sample course" / "Office Hours.md"
    assert path.read_text(encoding="utf-8") == "# Hello\n"
    mirrored = drive / "Sample course" / "Office Hours.md"
    assert mirrored.exists()
    assert mirrored.read_text(encoding="utf-8") == "# Hello\n"
