import unittest

from deskpilot.conversations_store import InMemoryConversationStore

EVENTS = [
    {"kind": "tool_call", "name": "search_docs", "arguments": {"query": "rotate"}},
    {"kind": "tool_result", "name": "search_docs", "result": {"matches": []}},
    {"kind": "final", "reply": "Done.", "ticket_id": None},
]


class InMemoryConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryConversationStore()

    def test_turns_in_one_conversation_are_numbered_in_order(self):
        first = self.store.save_turn(
            "c1", "acct-1", "How do I rotate a key?", "Steps.", EVENTS, None
        )
        second = self.store.save_turn("c1", "acct-1", "And revoke?", "Yes.", EVENTS, None)

        self.assertEqual((first.seq, second.seq), (1, 2))
        conversation = self.store.get_conversation("c1")
        self.assertEqual(
            [t.user_query for t in conversation.turns], ["How do I rotate a key?", "And revoke?"]
        )
        self.assertEqual(conversation.turns[0].events, EVENTS)

    def test_a_conversation_belongs_to_one_account(self):
        self.store.save_turn("c1", "acct-1", "q", "a", EVENTS, None)

        with self.assertRaises(ValueError):
            self.store.save_turn("c1", "acct-2", "q", "a", EVENTS, None)

    def test_unknown_conversation_is_none(self):
        self.assertIsNone(self.store.get_conversation("nope"))

    def test_list_is_newest_first_with_a_summary(self):
        self.store.save_turn("c1", "acct-1", "First question", "a", EVENTS, None)
        self.store.save_turn("c2", "acct-2", "Charged twice", "a", EVENTS, "TCK-1001")
        self.store.save_turn("c2", "acct-2", "Thanks", "a", EVENTS, None)

        summaries = self.store.list_conversations()

        self.assertEqual([s.id for s in summaries], ["c2", "c1"])
        self.assertEqual(summaries[0].account_id, "acct-2")
        self.assertEqual(summaries[0].first_question, "Charged twice")
        self.assertEqual(summaries[0].turn_count, 2)
        self.assertEqual(summaries[0].ticket_ids, ["TCK-1001"])
        self.assertEqual(summaries[1].ticket_ids, [])

    def test_list_can_be_limited_to_one_account(self):
        self.store.save_turn("c1", "acct-1", "q", "a", EVENTS, None)
        self.store.save_turn("c2", "acct-2", "q", "a", EVENTS, None)

        self.assertEqual([s.id for s in self.store.list_conversations("acct-1")], ["c1"])

    def test_ticket_turns_maps_each_ticket_to_its_conversation_and_turn(self):
        self.store.save_turn("c1", "acct-1", "q", "a", EVENTS, None)
        self.store.save_turn("c1", "acct-1", "charged twice", "a", EVENTS, "TCK-1001")
        self.store.save_turn("c2", "acct-2", "q", "a", EVENTS, "TCK-1002")

        self.assertEqual(self.store.ticket_turns(), {"TCK-1001": ("c1", 2), "TCK-1002": ("c2", 1)})

    def test_stored_events_are_a_copy(self):
        events = [dict(e) for e in EVENTS]
        self.store.save_turn("c1", "acct-1", "q", "a", events, None)
        events.append({"kind": "late"})

        self.assertEqual(len(self.store.get_conversation("c1").turns[0].events), 3)
