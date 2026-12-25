import logging
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.services.document_repository import get_connection

logger = logging.getLogger(__name__)


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """Same connection as the documents, with database errors turned into a 500."""
    try:
        with get_connection() as connection:
            yield connection
    except sqlite3.Error:
        logger.exception("Chat database error")
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Could not access the chat history.",
        ) from None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_session() -> str:
    session_id = str(uuid.uuid4())
    with _db() as connection:
        connection.execute(
            "INSERT INTO chat_sessions (session_id, created_at) VALUES (?, ?)",
            (session_id, _now()),
        )
    return session_id


def list_sessions() -> list[dict]:
    """All sessions, newest first. The title is the first question asked."""
    with _db() as connection:
        rows = connection.execute(
            """
            SELECT s.session_id, s.created_at,
                (SELECT COUNT(*) FROM chat_messages m
                 WHERE m.session_id = s.session_id) AS message_count,
                (SELECT content FROM chat_messages m
                 WHERE m.session_id = s.session_id AND m.role = 'user'
                 ORDER BY m.message_id LIMIT 1) AS first_question
            FROM chat_sessions s
            ORDER BY s.created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def session_exists(session_id: str) -> bool:
    with _db() as connection:
        row = connection.execute(
            "SELECT 1 FROM chat_sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
    return row is not None


def get_recent_messages(session_id: str, limit: int) -> list[dict]:
    """The latest `limit` messages, oldest first."""
    with _db() as connection:
        rows = connection.execute(
            """
            SELECT role, content FROM (
                SELECT message_id, role, content FROM chat_messages
                WHERE session_id = ? ORDER BY message_id DESC LIMIT ?
            ) ORDER BY message_id ASC
            """,
            (session_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_all_messages(session_id: str) -> list[dict]:
    with _db() as connection:
        rows = connection.execute(
            """
            SELECT message_id, role, content, created_at FROM chat_messages
            WHERE session_id = ? ORDER BY message_id ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_exchange(session_id: str, question: str, answer: str) -> None:
    """Save the question and its answer together, or neither."""
    now = _now()
    with _db() as connection:
        connection.executemany(
            """
            INSERT INTO chat_messages (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            [
                (session_id, "user", question, now),
                (session_id, "assistant", answer, now),
            ],
        )


def delete_session(session_id: str) -> None:
    """Delete a session and its messages. Documents and vectors are not touched."""
    with _db() as connection:
        connection.execute(
            "DELETE FROM chat_messages WHERE session_id = ?", (session_id,)
        )
        connection.execute(
            "DELETE FROM chat_sessions WHERE session_id = ?", (session_id,)
        )