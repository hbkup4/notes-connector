"""Glean Indexing SDK entrypoint.

    glean-idx datasource configure --connector connector:GenioNotesConnector
    glean-idx run --connector connector:create_connector
"""

from genio_notes_glean.cli import create_connector
from genio_notes_glean.connector import GenioNotesConnector

__all__ = ["GenioNotesConnector", "create_connector"]
