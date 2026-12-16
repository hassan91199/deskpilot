import unittest

from fastapi.testclient import TestClient
from test_api import ApiTestCase

from deskpilot.agent import AssistantMessage, ToolCall
from deskpilot.api import app
from deskpilot.auth import ADMIN

EVENTS = [
    {"kind": "tool_call", "name": "search_docs", "arguments": {"query": "rotate"}},
    {"kind": "tool_result", "name": "search_docs", "result": {"chunks": []}},
    {"kind": "final", "reply": "Done.", "sources": [{"doc_title": "Rotating an API Key"}]},
]
C1 = "0b6a4f0e-4c1d-4c84-9a52-1d3f6f7c9a10"
C2 = "7d1c2a9e-5a0b-4b43-8f7a-0f6f4d2f7a11"


class AdminTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = TestClient(app)
        self.login(self.admin, "admin@acme.example", ADMIN)
        self.conversation_store.save_turn(
            C1, "acct-1", "How do I rotate a key?", "Steps.", EVENTS, None
        )
        self.conversation_store.save_turn(
            C1, "acct-1", "Charged twice", "Filed.", EVENTS, "TCK-1001"
        )
        self.conversation_store.save_turn(
            C2, "acct-2", "What plan am I on?", "Starter.", EVENTS, None
        )


class AdminAccessTests(AdminTestCase):
    def test_every_admin_route_refuses_visitors_and_customers(self):
        for path in ("/admin/conversations", f"/admin/conversations/{C1}", "/admin/tickets"):
            self.assertEqual(TestClient(app).get(path).status_code, 401, path)
            self.assertEqual(self.client.get(path).status_code, 401, path)  # signed-in customer


class AdminConversationsTests(AdminTestCase):
    def test_lists_conversations_newest_first_with_the_account_name(self):
        rows = self.admin.get("/admin/conversations").json()

        self.assertEqual([r["id"] for r in rows], [C2, C1])
        self.assertEqual(rows[0]["account_id"], "acct-2")
        self.assertEqual(rows[1]["account_name"], "Aeon Robotics")
        self.assertEqual(rows[1]["first_question"], "How do I rotate a key?")
        self.assertEqual(rows[1]["turn_count"], 2)
        self.assertEqual(rows[1]["ticket_ids"], ["TCK-1001"])
        self.assertIn("started_at", rows[1])

    def test_can_filter_by_account(self):
        rows = self.admin.get("/admin/conversations", params={"account_id": "acct-1"}).json()

        self.assertEqual([r["id"] for r in rows], [C1])

    def test_one_conversation_comes_with_every_turn_and_its_full_trace(self):
        conversation = self.admin.get(f"/admin/conversations/{C1}").json()

        self.assertEqual(conversation["account_name"], "Aeon Robotics")
        self.assertEqual([t["seq"] for t in conversation["turns"]], [1, 2])
        turn = conversation["turns"][1]
        self.assertEqual((turn["user_query"], turn["reply"]), ("Charged twice", "Filed."))
        self.assertEqual(turn["ticket_id"], "TCK-1001")
        self.assertEqual([e["kind"] for e in turn["events"]], ["tool_call", "tool_result", "final"])
        self.assertEqual(turn["events"][2]["sources"][0]["doc_title"], "Rotating an API Key")

    def test_an_unknown_id_is_404_and_a_malformed_one_is_422(self):
        self.assertEqual(self.admin.get("/admin/conversations/nope").status_code, 422)
        self.assertEqual(
            self.admin.get("/admin/conversations/0b6a4f0e-4c1d-4c84-9a52-000000000000").status_code,
            404,
        )


class AdminTicketsTests(AdminTestCase):
    def test_tickets_say_which_conversation_and_turn_they_came_from(self):
        self.ticket_store.create_ticket("acct-1", "Double charge", "Charged twice", "high")
        self.ticket_store.create_ticket("acct-2", "Lost login", "Cannot sign in", "low")

        rows = self.admin.get("/admin/tickets").json()

        first, second = rows
        self.assertEqual((first["id"], first["account_name"]), ("TCK-1001", "Aeon Robotics"))
        self.assertEqual((first["conversation_id"], first["turn"]), (C1, 2))
        self.assertIsNone(second["conversation_id"])
        self.assertEqual(second["account_name"], "Blue Harbor Logistics")

    def test_can_filter_tickets_by_account(self):
        self.ticket_store.create_ticket("acct-1", "A", "A", "low")
        self.ticket_store.create_ticket("acct-2", "B", "B", "low")

        rows = self.admin.get("/admin/tickets", params={"account_id": "acct-2"}).json()

        self.assertEqual([r["subject"] for r in rows], ["B"])


class TicketFiledInChatTests(ApiTestCase):
    def test_a_ticket_filed_in_chat_shows_up_linked_to_its_conversation(self):
        self._use_chat_fn(
            [
                AssistantMessage(
                    content=None,
                    tool_calls=[
                        ToolCall(
                            id="c1",
                            name="create_ticket",
                            arguments={
                                "subject": "Double charge",
                                "summary": "x",
                                "priority": "high",
                            },
                        )
                    ],
                ),
                AssistantMessage(content="Filed.", tool_calls=[]),
            ]
        )
        self.client.post("/chat", json={"query": "charged twice", "conversation_id": C1})
        admin = TestClient(app)
        self.login(admin, "admin@acme.example", ADMIN)

        ticket = admin.get("/admin/tickets").json()[0]

        self.assertEqual((ticket["conversation_id"], ticket["turn"]), (C1, 1))


if __name__ == "__main__":
    unittest.main()
