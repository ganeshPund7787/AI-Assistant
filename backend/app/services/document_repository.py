import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DB_PATH = DATA_DIR / "documents.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id       TEXT PRIMARY KEY,
    original_filename TEXT NOT NULL,
    stored_filename   TEXT NOT NULL UNIQUE,
    file_type         TEXT NOT NULL CHECK (file_type IN ('pdf', 'txt')),
    file_size         INTEGER NOT NULL CHECK (file_size > 0),
    uploaded_at       TEXT NOT NULL,
    processing_status TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (processing_status IN ('uploaded', 'processed', 'failed'))
)
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, then close."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db() -> None:
    with _connect() as connection:
        connection.execute(SCHEMA)


def add_document(
    document_id: str,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    file_size: int,
    uploaded_at: str | None = None,
) -> None:
    """Insert a document. An ID that already exists is left unchanged."""
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO documents (document_id, original_filename,
                stored_filename, file_type, file_size, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO NOTHING
            """,
            (
                document_id,
                original_filename,
                stored_filename,
                file_type,
                file_size,
                uploaded_at or datetime.now(timezone.utc).isoformat(),
            ),
        )


def list_documents() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT * FROM documents ORDER BY uploaded_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_document(document_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM documents WHERE document_id = ?", (document_id,)
        ).fetchone()
    return dict(row) if row else None


def set_status(document_id: str, processing_status: str) -> None:
    # A status update must never hide the extraction result or its error.
    try:
        with _connect() as connection:
            connection.execute(
                "UPDATE documents SET processing_status = ? WHERE document_id = ?",
                (processing_status, document_id),
            )
    except sqlite3.Error:
        logger.exception("Could not update status of %s", document_id)


def delete_document(document_id: str) -> None:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM documents WHERE document_id = ?", (document_id,)
        )