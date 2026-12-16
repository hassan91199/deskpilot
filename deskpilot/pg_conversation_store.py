"""Real Postgres implementation of `deskpilot.conversations_store.ConversationStore`.

Deliberately untouched by the default unit-test gate (AGENTS.md: no network
calls, ever, in `tests/`) — same pattern as `deskpilot.pg_ticket_store`.
"""

import psycopg
from psycopg.types.json import Jsonb

from deskpilot.conversations_store import Conversation, ConversationSummary, Turn


class PgConversationStore:  # pragma: no cover
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def ensure_schema(self) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id UUID PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    started_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS turns (
                    id SERIAL PRIMARY KEY,
                    conversation_id UUID NOT NULL REFERENCES conversations(id),
                    seq INTEGER NOT NULL,
                    user_query TEXT NOT NULL,
                    reply TEXT NOT NULL,
                    events_json JSONB NOT NULL,
                    ticket_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    UNIQUE (conversation_id, seq)
                )
                """
            )

    def save_turn(
        self,
        conversation_id: str,
        account_id: str,
        user_query: str,
        reply: str,
        events: list[dict],
        ticket_id: str | None,
    ) -> Turn:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "INSERT INTO conversations (id, account_id) VALUES (%s, %s) "
                "ON CONFLICT (id) DO NOTHING",
                (conversation_id, account_id),
            )
            owner = conn.execute(
                "SELECT account_id FROM conversations WHERE id = %s", (conversation_id,)
            ).fetchone()[0]
            if owner != account_id:
                raise ValueError("a conversation belongs to one account")
            seq, created_at = conn.execute(
                """
                INSERT INTO turns (conversation_id, seq, user_query, reply, events_json, ticket_id)
                SELECT %s, COALESCE(MAX(seq), 0) + 1, %s, %s, %s, %s
                FROM turns WHERE conversation_id = %s
                RETURNING seq, created_at
                """,
                (conversation_id, user_query, reply, Jsonb(events), ticket_id, conversation_id),
            ).fetchone()
        return Turn(conversation_id, seq, user_query, reply, events, ticket_id, created_at)

    def list_conversations(self, account_id: str | None = None) -> list[ConversationSummary]:
        query = """
            SELECT c.id, c.account_id, c.started_at,
                   (SELECT user_query FROM turns t WHERE t.conversation_id = c.id
                    ORDER BY seq LIMIT 1),
                   (SELECT COUNT(*) FROM turns t WHERE t.conversation_id = c.id),
                   COALESCE((SELECT array_agg(ticket_id ORDER BY seq) FROM turns t
                             WHERE t.conversation_id = c.id AND ticket_id IS NOT NULL), '{}'),
                   (SELECT MAX(created_at) FROM turns t WHERE t.conversation_id = c.id) AS last_at
            FROM conversations c
            WHERE EXISTS (SELECT 1 FROM turns t WHERE t.conversation_id = c.id)
        """
        params: tuple = ()
        if account_id is not None:
            query += " AND c.account_id = %s"
            params = (account_id,)
        query += " ORDER BY last_at DESC"
        with psycopg.connect(self._dsn) as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            ConversationSummary(str(r[0]), r[1], r[2], r[3], int(r[4]), list(r[5])) for r in rows
        ]

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        with psycopg.connect(self._dsn) as conn:
            head = conn.execute(
                "SELECT id, account_id, started_at FROM conversations WHERE id = %s",
                (conversation_id,),
            ).fetchone()
            if head is None:
                return None
            rows = conn.execute(
                """
                SELECT seq, user_query, reply, events_json, ticket_id, created_at
                FROM turns WHERE conversation_id = %s ORDER BY seq
                """,
                (conversation_id,),
            ).fetchall()
        turns = [Turn(str(head[0]), r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows]
        return Conversation(str(head[0]), head[1], head[2], turns)

    def ticket_turns(self) -> dict[str, tuple[str, int]]:
        with psycopg.connect(self._dsn) as conn:
            rows = conn.execute(
                "SELECT ticket_id, conversation_id, seq FROM turns WHERE ticket_id IS NOT NULL"
            ).fetchall()
        return {r[0]: (str(r[1]), r[2]) for r in rows}
