"""Real Postgres implementation of `deskpilot.knowledge_base.KbStore`.

Deliberately untouched by the default unit-test gate (AGENTS.md: no network calls,
ever, in `tests/`) — same pattern as `deskpilot.pg_ticket_store`. The original PDF
bytes live in the table so the admin can open what was uploaded.
"""

import uuid
from datetime import datetime, timezone

import psycopg

from deskpilot.knowledge_base import FAILED, PROCESSING, READY, KbDocument

# Everything but the file itself, which can be megabytes and is only read on request.
_COLUMNS = (
    "id, title, filename, status, failure_reason, page_count, chunk_count, size_bytes, uploaded_at"
)


def _doc(row) -> KbDocument:  # pragma: no cover
    return KbDocument(*row)


class PgKbStore:  # pragma: no cover
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def ensure_schema(self) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_documents (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    status TEXT NOT NULL,
                    failure_reason TEXT,
                    page_count INTEGER,
                    chunk_count INTEGER,
                    size_bytes INTEGER NOT NULL,
                    content BYTEA NOT NULL,
                    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )

    def create(self, title: str, filename: str, content: bytes) -> KbDocument:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                f"""
                INSERT INTO kb_documents (id, title, filename, status, size_bytes, content,
                                          uploaded_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING {_COLUMNS}
                """,
                (
                    str(uuid.uuid4()),
                    title,
                    filename,
                    PROCESSING,
                    len(content),
                    content,
                    datetime.now(timezone.utc),
                ),
            ).fetchone()
        return _doc(row)

    def list_documents(self) -> list[KbDocument]:
        with psycopg.connect(self._dsn) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM kb_documents ORDER BY uploaded_at DESC, id"
            ).fetchall()
        return [_doc(row) for row in rows]

    def get(self, doc_id: str) -> KbDocument | None:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM kb_documents WHERE id = %s", (doc_id,)
            ).fetchone()
        return _doc(row) if row else None

    def get_file(self, doc_id: str) -> bytes | None:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                "SELECT content FROM kb_documents WHERE id = %s", (doc_id,)
            ).fetchone()
        return bytes(row[0]) if row else None

    def mark_ready(self, doc_id: str, page_count: int, chunk_count: int) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                """
                UPDATE kb_documents
                SET status = %s, failure_reason = NULL, page_count = %s, chunk_count = %s
                WHERE id = %s
                """,
                (READY, page_count, chunk_count, doc_id),
            )

    def mark_failed(self, doc_id: str, reason: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "UPDATE kb_documents SET status = %s, failure_reason = %s WHERE id = %s",
                (FAILED, reason, doc_id),
            )

    def delete(self, doc_id: str) -> bool:
        with psycopg.connect(self._dsn) as conn:
            deleted = conn.execute("DELETE FROM kb_documents WHERE id = %s", (doc_id,)).rowcount
        return deleted > 0

    def fail_unfinished(self, reason: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "UPDATE kb_documents SET status = %s, failure_reason = %s WHERE status = %s",
                (FAILED, reason, PROCESSING),
            )
