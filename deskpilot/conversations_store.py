"""Saved conversations for the admin side (DP-17): one row per chat, one per turn.

A turn keeps the question, the reply and the full event stream the agent produced
(tool calls, tool results, the final answer with its sources), so the admin trace
shows exactly what the customer-side "How it answered" panel shows. `InMemoryConversationStore`
is the unit-test double; `deskpilot.pg_conversation_store.PgConversationStore` is the real one.
"""

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol


@dataclass(frozen=True)
class Turn:
    conversation_id: str
    seq: int
    user_query: str
    reply: str
    events: list[dict]
    ticket_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class Conversation:
    id: str
    account_id: str
    started_at: datetime
    turns: list[Turn] = field(default_factory=list)


@dataclass(frozen=True)
class ConversationSummary:
    id: str
    account_id: str
    started_at: datetime
    first_question: str
    turn_count: int
    ticket_ids: list[str]


class ConversationStore(Protocol):
    def save_turn(
        self,
        conversation_id: str,
        account_id: str,
        user_query: str,
        reply: str,
        events: list[dict],
        ticket_id: str | None,
    ) -> Turn: ...

    def list_conversations(self, account_id: str | None = None) -> list[ConversationSummary]: ...

    def get_conversation(self, conversation_id: str) -> Conversation | None: ...

    def ticket_turns(self) -> dict[str, tuple[str, int]]:
        """Each ticket id -> (conversation id, turn number) of the chat that filed it."""
        ...


class InMemoryConversationStore:
    def __init__(self) -> None:
        self._conversations: dict[str, Conversation] = {}

    def save_turn(
        self,
        conversation_id: str,
        account_id: str,
        user_query: str,
        reply: str,
        events: list[dict],
        ticket_id: str | None,
    ) -> Turn:
        now = datetime.now(timezone.utc)
        conversation = self._conversations.get(conversation_id)
        if conversation is None:
            conversation = Conversation(conversation_id, account_id, now)
            self._conversations[conversation_id] = conversation
        elif conversation.account_id != account_id:
            raise ValueError("a conversation belongs to one account")
        turn = Turn(
            conversation_id=conversation_id,
            seq=len(conversation.turns) + 1,
            user_query=user_query,
            reply=reply,
            events=copy.deepcopy(events),
            ticket_id=ticket_id,
            created_at=now,
        )
        conversation.turns.append(turn)
        return turn

    def list_conversations(self, account_id: str | None = None) -> list[ConversationSummary]:
        found = [
            c
            for c in self._conversations.values()
            if account_id is None or c.account_id == account_id
        ]
        found.sort(key=lambda c: c.turns[-1].created_at, reverse=True)
        return [
            ConversationSummary(
                id=c.id,
                account_id=c.account_id,
                started_at=c.started_at,
                first_question=c.turns[0].user_query,
                turn_count=len(c.turns),
                ticket_ids=[t.ticket_id for t in c.turns if t.ticket_id],
            )
            for c in found
        ]

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        return self._conversations.get(conversation_id)

    def ticket_turns(self) -> dict[str, tuple[str, int]]:
        return {
            turn.ticket_id: (c.id, turn.seq)
            for c in self._conversations.values()
            for turn in c.turns
            if turn.ticket_id
        }
