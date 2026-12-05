"""CLI and Glean SDK factory (`glean-idx --connector connector:create_connector`)."""

from __future__ import annotations

import os
from pathlib import Path

from glean.indexing.models import IndexingMode

from genio_notes_glean.connector import DATASOURCE_NAME, DEFAULT_APP_URL, GenioNotesConnector
from genio_notes_glean.export_client import GenioExportClient


def create_connector() -> GenioNotesConnector:
    export_path = os.environ.get("GENIO_EXPORT_PATH", "fixtures/sample-export.json")
    app_url = os.environ.get("GENIO_APP_URL", DEFAULT_APP_URL)
    return GenioNotesConnector(
        name=DATASOURCE_NAME,
        data_client=GenioExportClient(Path(export_path).expanduser()),
        app_url=app_url,
    )


def main() -> None:
    mode = os.environ.get("GENIO_INDEX_MODE", "full").lower()
    connector = create_connector()
    connector.configure_datasource()
    connector.index_data(
        mode=IndexingMode.INCREMENTAL if mode == "incremental" else IndexingMode.FULL
    )


if __name__ == "__main__":
    main()
