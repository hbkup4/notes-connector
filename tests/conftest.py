from pathlib import Path

import pytest

from genio_notes_glean.export_client import GenioExportClient

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample-export.json"


@pytest.fixture
def export_path() -> Path:
    return FIXTURE


@pytest.fixture
def events(export_path: Path):
    return list(GenioExportClient(export_path).get_source_data())
